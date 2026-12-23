"""Offline smoke test; needs models.py setup, never a client shoot."""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from PIL import Image
import numpy as np
import shoot as ui
import catalog
from skin import refine


def wait(app, editor):
    start = time.monotonic()
    while editor.timer.isActive() or editor.jobs or editor.loading:
        app.processEvents()
        time.sleep(0.01)
        if time.monotonic() - start > 60:
            raise TimeoutError("Preview did not finish")
    assert not editor.failed, editor.status.text()


def smoke():
    app = ui.QApplication([])
    ui.theme(app)
    with TemporaryDirectory() as t:
        root = Path(t)
        src = root / "photos"
        src.mkdir()
        for i in [1, 2, 10]:
            Image.new("RGB", (500, 600), (120, 100 if i < 10 else 210, 85)).save(
                src / f"test{i}.jpg"
            )
        (src / "bad.png").write_bytes(b"not an image")
        p = catalog.Project(src, root / "cache")
        assert p.scan()
        assert len(p.ids) == 3 and "bad.png" in p.errors
        a, b, c = p.ids
        assert p.chosen(a) and not p.chosen(b) and p.chosen(c)
        editor = ui.Editor(p)
        editor.show()
        wait(app, editor)
        editor.sliders["Vibrance"].setValue(28)
        editor.reference()
        editor.mode.setCurrentIndex(1)
        editor.before_source.setCurrentText("Camera")
        wait(app, editor)
        assert editor.panel_recipe(0)[0] == "Camera"
        editor.swap_sources()
        wait(app, editor)
        assert editor.panel_recipe(1)[0] == "Camera"
        assert ui.apply_batch(p, [b, c], editor.edit, False, True) == 2
        assert p.recipe(b)["values"]["Vibrance"] == 28
        assert ui.undo_batch(p) == (2, 0)
        group = ui.GroupReview(editor, p, [a], a)
        assert len(group.names) == 2
        group.step(1)
        group.only()
        assert p.chosen(b) and not p.chosen(a)
        group.undo()
        assert p.chosen(a)
        group.reject()
        editor.close()
        img = np.full((320, 280, 3), 100, np.uint8)
        inspect = {}
        assert np.array_equal(
            refine(img.copy(), {"enabled": True, "body": 25}, inspect), img
        )
        assert not inspect["faces"]
        batch = ui.Batch(p, [a, b], root / "exports")
        batch.run()
        assert batch.result["written"] == 2
        with Image.open(root / "exports" / (a + ".jpg")) as out:
            assert out.size == (500, 600) and out.info.get("icc_profile")
        assert (
            catalog.Project(src, root / "cache").recipe(a)["values"]["Vibrance"] == 28
        )
    print("PASS")


if __name__ == "__main__":
    smoke()
