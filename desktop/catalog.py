"""Local, non-destructive shoot catalogs. No event-specific image IDs."""

from studio_engine import ROOT, ZERO, ICC, render, make_source, write_json
from pathlib import Path
import hashlib, io, json, re, time, threading
from PIL import Image, ImageOps, ImageCms
import rawpy, numpy as np, cv2 as cv
import vivid
from skin import refine

RAW = {".arw", ".cr2", ".cr3", ".nef", ".nrw", ".raf", ".rw2", ".orf", ".dng", ".pef"}
EXT = RAW | {".jpg", ".jpeg", ".png"}
HOME = ROOT / "Projects"
GRADE_LOCK = threading.Lock()


def identity(text):
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def natural(n):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n.casefold())]


def signature(p):
    st = p.stat()
    return [st.st_size, st.st_mtime_ns]


def decode(p, preview, embedded=True):
    if p.suffix.lower() not in RAW:
        with Image.open(p) as im:
            if preview:
                im.draft("RGB", (700, 700))
            im = ImageOps.exif_transpose(im)
            if im.info.get("icc_profile"):
                im = ImageCms.profileToProfile(
                    im,
                    ImageCms.ImageCmsProfile(io.BytesIO(im.info["icc_profile"])),
                    ImageCms.createProfile("sRGB"),
                    outputMode="RGB",
                )
            return im.convert("RGB")
    with rawpy.imread(str(p)) as raw:
        if preview and embedded:
            try:
                t = raw.extract_thumb()
                im = (
                    Image.open(io.BytesIO(t.data))
                    if t.format == rawpy.ThumbFormat.JPEG
                    else Image.fromarray(t.data)
                )
                return im.rotate(
                    {3: 180, 5: 90, 6: -90}.get(raw.sizes.flip, 0), expand=True
                ).convert("RGB")
            except (
                rawpy.LibRawNoThumbnailError,
                rawpy.LibRawUnsupportedThumbnailError,
                OSError,
            ):
                pass
        return Image.fromarray(
            raw.postprocess(
                use_camera_wb=True,
                half_size=preview,
                output_color=rawpy.ColorSpace.sRGB,
            )
        )


def analyze(im):
    im.thumbnail((512, 512))
    a = np.asarray(im)
    g = cv.cvtColor(a, cv.COLOR_RGB2GRAY)
    small = cv.resize(g, (16, 16), interpolation=cv.INTER_AREA)
    sharp = float(cv.Laplacian(cv.GaussianBlur(g, (3, 3), 0), cv.CV_32F).var())
    clipped = float(((g < 5) | (g > 250)).mean())
    median = float(np.median(g))
    sat = float(cv.cvtColor(a, cv.COLOR_RGB2HSV)[:, :, 1].mean())
    return dict(
        sharp=round(sharp, 2),
        clip=round(clipped, 4),
        level=median,
        sat=round(sat, 2),
        score=round(float(np.log1p(sharp)) - 2 * clipped - abs(115 - median) / 170, 4),
        pattern=small.flatten().tolist(),
        aspect=round(im.width / im.height, 2),
    )


LIMITS = {"Strict duplicates": 12, "Similar bursts": 21, "Wide groups": 32}


def groups(ids, records, mode="Strict duplicates"):
    # Anchor the whole group on its first frame to avoid chaining unrelated moments.
    runs = []
    for n in ids:
        r = records[n]
        start = records[runs[-1][0]] if runs else None
        if (
            start
            and abs(start["aspect"] - r["aspect"]) < 0.05
            and np.mean(np.abs(np.subtract(start["pattern"], r["pattern"])))
            < LIMITS[mode]
        ):
            runs[-1].append(n)
        else:
            runs.append([n])
    for i, run in enumerate(runs, 1):
        best = max(run, key=lambda n: records[n]["score"])
        for n in run:
            records[n].update(group=i, count=len(run), suggested=n == best)


def auto_image(p, full, skin=None, inspector=None):
    if p.suffix.lower() in RAW:
        with rawpy.imread(str(p)) as raw:
            a = raw.postprocess(
                use_camera_wb=True,
                no_auto_bright=True,
                output_bps=16,
                gamma=(1, 1),
                half_size=not full,
                output_color=rawpy.ColorSpace.sRGB,
                highlight_mode=rawpy.HighlightMode.Blend,
            )
        if not full:
            scale = min(1, 1500 / max(a.shape))
            a = cv.resize(a, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)

        def finish_after_metering(source, *args):
            refine(source, skin, inspector)
            return vivid.vivid(source, *args)

        # YuNet input size and the legacy grade flags are shared by the renderer.
        with GRADE_LOCK:
            prior = vivid.current, vivid.bold, vivid.daylight
            try:
                vivid.current = ""
                vivid.bold = True
                vivid.daylight = False
                img, _ = vivid.grade(a, {}, finish_after_metering)
            finally:
                vivid.current, vivid.bold, vivid.daylight = prior
        return img
    im = decode(p, not full)
    if not full:
        im.thumbnail((1500, 1500))
    return refine(np.array(im), skin, inspector)


class Project:
    bases = ["Signature", "Camera"]

    def __init__(self, folder, home=None):
        self.folder = Path(folder).resolve()
        self.dir = (home or HOME) / identity(str(self.folder).casefold())
        self.dir.mkdir(exist_ok=True, parents=True)
        self.file = self.dir / "project.json"
        self.ids = []
        self.state = (
            json.loads(self.file.read_text(encoding="utf8"))
            if self.file.exists()
            else dict(
                folder=str(self.folder),
                records={},
                edits={},
                pins=[],
                refs={},
                marks={},
            )
        )
        self.records = self.state["records"]
        self.errors = {}

    def thumb(self, n):
        return self.dir / (identity(n) + ".jpg")

    def save(self):
        write_json(self.file, self.state)

    def scan(self, progress=lambda *args: None, stop=lambda: False):
        files = sorted(
            [
                p
                for p in self.folder.iterdir()
                if p.is_file() and p.suffix.lower() in EXT
            ],
            key=lambda p: natural(p.name),
        )
        self.ids = []
        self.errors = {}
        for i, p in enumerate(files, 1):
            if stop():
                return False
            n = p.name
            progress(i, len(files), n)
            try:
                sig = signature(p)
                prev = self.records.get(n)
                if not prev or prev["sig"] != sig or not self.thumb(n).exists():
                    im = decode(p, True)
                    r = analyze(im)
                    im.save(self.thumb(n), quality=90)
                    if prev and prev["sig"] != sig:
                        self.state.setdefault("replaced", []).append(
                            dict(
                                name=n,
                                old={
                                    k: self.state[k].pop(n, None)
                                    for k in ["edits", "refs", "marks"]
                                },
                            )
                        )
                    self.records[n] = dict(r, sig=sig)
                self.ids.append(n)
            except Exception as e:
                self.errors[n] = str(e)
            if i % 50 == 0:
                self.save()
        groups(self.ids, self.records, self.state.get("mode", "Strict duplicates"))
        self.state["pins"] = [n for n in self.state["pins"] if n in self.ids]
        if self.state.get("last") not in self.ids:
            self.state.pop("last", None)
        self.state["errors"] = self.errors
        self.save()
        return True

    def chosen(self, n):
        return self.state["marks"].get(n, self.records[n]["suggested"])

    def recipe(self, n):
        return self.state["edits"].get(n, dict(base="Signature", values=ZERO.copy()))

    def match(self, n):
        def distance(k):
            a, b = self.records[n], self.records[k]
            return (
                abs(a["level"] - b["level"])
                + abs(a["sat"] - b["sat"])
                + 0.45 * np.mean(np.abs(np.subtract(a["pattern"], b["pattern"])))
            )

        refs = [k for k in self.state["refs"] if k != n and k in self.ids]
        return min(refs, key=distance) if refs else None

    def prepare(self, n, base, full=False, skin=None, inspector=None):
        p = self.folder / n
        if signature(p) != self.records[n]["sig"]:
            raise RuntimeError("Source changed. Reopen the folder to rescan.")
        if base == "Camera":
            if (
                p.suffix.lower() in RAW
                and skin
                and (skin.get("enabled") or inspector is not None)
            ):
                with rawpy.imread(str(p)) as raw:
                    a = raw.postprocess(
                        use_camera_wb=True,
                        half_size=not full,
                        output_bps=16,
                        output_color=rawpy.ColorSpace.sRGB,
                    )
                if not full:
                    scale = min(1, 1500 / max(a.shape))
                    a = cv.resize(
                        a, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA
                    )
                return make_source((refine(a, skin, inspector) >> 8).astype("uint8"))
            im = decode(p, not full, embedded=False)
            if not full:
                im.thumbnail((1500, 1500))
            return make_source(refine(np.array(im), skin, inspector))
        src = make_source(auto_image(p, full, skin, inspector))
        r = self.records[n]
        v = ZERO.copy()
        # Infer strength from color density, not a filename or wedding scene number.
        v["Vibrance"] = int(np.interp(r["sat"], [30, 60, 95, 145], [38, 30, 17, 3]))
        if r["level"] < 78:
            v["Shadows"] = min(23, int((78 - r["level"]) * 0.45))
        if p.suffix.lower() not in RAW:
            v["Contrast"] = 12
        return (render(src, v), *src[1:])

    def export(self, n, recipe, dest=None):
        dest = dest or (self.dir / "Exports" / str(time.time_ns()))
        dest.mkdir(exist_ok=True, parents=True)
        target = dest / (n + ".jpg")
        tmp = dest / (n + ".partial")
        if target.exists():
            raise FileExistsError(target)
        a = render(
            self.prepare(n, recipe["base"], True, recipe.get("skin")), recipe["values"]
        )
        try:
            Image.fromarray(a).save(
                tmp, "JPEG", quality=96, subsampling=0, icc_profile=ICC
            )
            tmp.rename(target)
        finally:
            tmp.unlink(missing_ok=True)
        write_json(
            dest / (n + ".json"),
            dict(source=n, signature=self.records[n]["sig"], recipe=recipe, engine=1),
        )
        return str(target.resolve())
