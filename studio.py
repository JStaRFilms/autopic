import os
from studio_engine import *
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt, QSize, QTimer, QThread, Signal
from PySide6.QtGui import QImage, QPixmap, QIcon, QFontDatabase, QFont
from functools import partial
from collections import OrderedDict
from copy import deepcopy

DATA = ROOT / "session.json"


def button(text, fn):
    b = QPushButton(text)
    b.clicked.connect(lambda: fn())
    return b


def row(layout, *widgets):
    r = QHBoxLayout()
    layout.addLayout(r)
    for w in widgets:
        r.addWidget(w) if w else r.addStretch()
    return r


def recipe(base="Signature"):
    return dict(base=base, values=ZERO.copy())


class Work(QThread):
    done = Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as e:
            self.done.emit(e)


class Photo(QLabel):
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(50, 50)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.image = None

    def show_array(self, a):
        self.image = QPixmap.fromImage(
            QImage(a.data, a.shape[1], a.shape[0], a.strides[0], QImage.Format_RGB888)
        )
        self.fit()

    def fit(self):
        if self.image:
            self.setPixmap(
                self.image.scaled(
                    self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
            )

    def resizeEvent(self, event):
        self.fit()


def theme(app):
    for font in ("segoeui.ttf", "segoeuib.ttf"):
        QFontDatabase.addApplicationFont(
            str(Path(os.environ.get("WINDIR", "C:/Windows"), "Fonts", font))
        )
    app.setFont(QFont("Segoe UI", 10))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)


class Studio(QMainWindow):
    def __init__(self, project):
        self.project = project
        self.prepare = project.prepare
        self.export_fn = project.export
        super().__init__()
        self.setWindowTitle("Freedom   /   Color Studio")
        self.resize(1440, 900)
        self.state = project.state
        self.jobs = []
        self.cache = OrderedDict()
        self.loading = set()
        self.failed = set()
        self.copy = None
        self.n = ""
        self.sliders = {}
        self.labels = {}
        self.undo_stack = []
        self.lock = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.draw)
        main = QWidget()
        self.setCentralWidget(main)
        outer = QVBoxLayout(main)
        outer.setSpacing(10)
        self.title = QLabel("FREEDOM   /   COLOR STUDIO")
        self.title.setObjectName("brand")
        self.base = QComboBox()
        self.base.addItems(project.bases)
        self.base.currentTextChanged.connect(self.change_base)
        self.mode = QComboBox()
        self.mode.addItems(["Single", "Before / After", "Test on pins"])
        self.mode.currentIndexChanged.connect(self.refresh)
        self.warn = QCheckBox("Clip alert")
        self.warn.toggled.connect(self.refresh)
        self.save = button("Save reference", self.reference)
        self.save.setObjectName("accent")
        self.output = button("Export JPEG", self.export_current)
        row(
            outer,
            self.title,
            None,
            QLabel("Start from"),
            self.base,
            self.mode,
            self.warn,
            self.save,
            self.output,
        )
        body = QHBoxLayout()
        outer.addLayout(body, 1)
        left = QVBoxLayout()
        body.addLayout(left)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find photo #")
        self.search.setFixedWidth(134)
        self.search.textChanged.connect(self.filter)
        left.addWidget(self.search)
        self.list = QListWidget()
        self.list.setIconSize(QSize(48, 66))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setFixedWidth(134)
        self.list.setSpacing(2)
        left.addWidget(self.list)
        self.items = {}
        for n in project.ids:
            item = QListWidgetItem(QIcon(str(project.thumb(n))), n)
            item.setToolTip(n)
            item.setData(Qt.UserRole, n)
            self.list.addItem(item)
            self.items[n] = item
        self.list.currentItemChanged.connect(self.select)
        self.pin = button("Pin", self.toggle_pin)
        left.addWidget(self.pin)
        center = QVBoxLayout()
        body.addLayout(center, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        center.addWidget(self.info)
        self.grid = QGridLayout()
        center.addLayout(self.grid, 1)
        self.tiles = []
        for i in range(4):
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            photo = Photo()
            lab = QLabel()
            lab.setAlignment(Qt.AlignCenter)
            v.addWidget(photo, 1)
            v.addWidget(lab)
            self.tiles.append((box, photo, lab))
        self.compare_bar = QWidget()
        pair = QHBoxLayout(self.compare_bar)
        pair.setContentsMargins(0, 0, 0, 0)
        self.before_source = QComboBox()
        self.after_source = QComboBox()
        sources = ["Edit base", "Current edit"] + ([*project.bases])
        for menu in (self.before_source, self.after_source):
            menu.addItems(sources)
            menu.currentIndexChanged.connect(self.refresh)
        self.after_source.blockSignals(True)
        self.after_source.setCurrentIndex(1)
        self.after_source.blockSignals(False)
        for control in (
            QLabel("Before"),
            self.before_source,
            button("Swap", self.swap_sources),
            QLabel("After"),
            self.after_source,
        ):
            pair.addWidget(control, 1 if isinstance(control, QComboBox) else 0)
        center.insertWidget(1, self.compare_bar)
        self.levels = QLabel()
        center.addWidget(self.levels)
        self.note = QLineEdit()
        self.note.setPlaceholderText(
            "What works here?  e.g. Keep the forehead bright, deepen the jacket."
        )
        self.note.textEdited.connect(self.notes)
        center.addWidget(self.note)
        self.paste = button("Paste", self.paste_look)
        self.paste.setEnabled(False)
        row(
            center,
            button("Copy look", self.copy_look),
            self.paste,
            button("Undo", self.undo),
            button("Reset", self.reset),
            button("Recall reference", self.recall),
        )
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(306)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(scroll)
        panel = QWidget()
        scroll.setWidget(panel)
        controls = QVBoxLayout(panel)
        controls.setSpacing(5)
        for header, keys in CONTROLS.items():
            group = QLabel(header)
            group.setObjectName("group")
            controls.addWidget(group)
            for key in keys:
                s = QSlider(Qt.Horizontal)
                s.setRange(
                    0
                    if key in ["Roll-off", "Skin guard"]
                    else (-200 if key == "Exposure" else -100),
                    200 if key in ["Exposure", "Saturation"] else 100,
                )
                s.setMinimumWidth(93)
                lab = QLabel()
                lab.setFixedWidth(42)
                lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                name = QLabel(key)
                name.setFixedWidth(79)
                row(controls, name, s, lab)
                self.sliders[key] = s
                self.labels[key] = lab
                hint = {
                    "Skin guard": "Reduces the saturation and vibrance boost on faces and warm tones.",
                    "Roll-off": "Zero leaves bright highlights alone. Increase to soften them.",
                    "Pop": "Adds local contrast, with a lighter touch on faces.",
                    "Face light": "Brightens or darkens midtones near detected faces.",
                }.get(key, "Double-click the slider to reset.")
                name.setToolTip(hint)
                s.setToolTip(hint)
                s.valueChanged.connect(partial(self.adjust, key))
                s.sliderPressed.connect(self.snapshot)
                s.sliderReleased.connect(self.persist)
                s.mouseDoubleClickEvent = lambda e, slider=s: slider.setValue(0)
        controls.addStretch()
        self.status = QLabel("Local edits only   /   Double-click a slider to reset it")
        outer.addWidget(self.status)
        self.list.setCurrentItem(self.items[self.state.get("last", project.ids[0])])
        self.list.scrollToItem(self.list.currentItem())
        self.update_marks()

    def filter(self, t):
        for n, item in self.items.items():
            item.setHidden(t.strip() not in n)

    def update_marks(self):
        for n, item in self.items.items():
            item.setText(n + (" ★" if n in self.state["refs"] else ""))
        self.pin.setText("Unpin" if self.n in self.state["pins"] else "Pin for test")

    def select(self, item, *args):
        if not item:
            return
        self.n = item.data(Qt.UserRole)
        self.state["last"] = self.n
        self.undo_stack = []
        self.edit = self.state["edits"].setdefault(
            self.n, recipe(self.project.bases[0] if self.project else "V4")
        )
        self.note.setText(self.edit.get("note", ""))
        self.sync()
        self.update_marks()

    def sync(self):
        self.lock = True
        self.base.setCurrentText(self.edit["base"])
        for k, s in self.sliders.items():
            s.setValue(self.edit["values"][k])
            self.label(k, s.value())
        self.lock = False
        self.persist()
        self.refresh()

    def notes(self, t):
        self.edit["note"] = t
        self.persist()

    def persist(self):
        write_json(self.project.file if self.project else DATA, self.state)

    def snapshot(self):
        self.undo_stack = (self.undo_stack + [deepcopy(self.edit)])[-50:]

    def undo(self):
        if self.undo_stack:
            note = self.note.text()
            self.edit.clear()
            self.edit.update(self.undo_stack.pop())
            self.edit["note"] = note
            self.sync()

    def change_base(self, b):
        if not self.lock:
            self.snapshot()
            self.edit["base"] = b
            self.sync()

    def label(self, k, v):
        self.labels[k].setText(f"{v / 100:+.2f}" if k == "Exposure" else f"{v:+d}")

    def adjust(self, k, v):
        if self.lock:
            return
        if not self.sliders[k].isSliderDown():
            self.snapshot()
        self.label(k, v)
        self.edit["values"][k] = v
        if not self.sliders[k].isSliderDown():
            self.persist()
        if not self.timer.isActive():
            self.timer.start(22)

    def reset(self):
        self.snapshot()
        self.edit["values"] = ZERO.copy()
        self.edit.pop("skin", None)
        self.sync()

    def copy_look(self):
        self.copy = deepcopy(self.edit)
        self.paste.setEnabled(True)
        self.status.setText("Copied base and controls from " + self.n)

    def apply_look(self, d, local=False):
        self.snapshot()
        self.edit.update(base=d["base"], values=d["values"].copy())
        if self.project:
            skin = deepcopy(d.get("skin", {}))
            if not local:
                skin.pop("faces", None)
            self.edit["skin"] = skin
        self.sync()

    def paste_look(self):
        self.apply_look(self.copy)

    def reference(self):
        self.state["refs"][self.n] = deepcopy(self.edit)
        self.persist()
        self.update_marks()
        self.status.setText(
            f"Saved ★ {self.n} and note   /   {len(self.state['refs'])} references saved locally"
        )

    def recall(self):
        if self.n in self.state["refs"]:
            self.apply_look(self.state["refs"][self.n], local=True)
        else:
            self.status.setText("No saved reference for " + self.n)

    def toggle_pin(self):
        p = self.state["pins"]
        p.remove(self.n) if self.n in p else p.append(self.n)
        self.state["pins"] = p[-3:]
        self.persist()
        self.update_marks()
        self.refresh()

    def run(self, fn, callback):
        worker = Work(fn)
        self.jobs.append(worker)
        worker.done.connect(callback)
        worker.finished.connect(lambda: self.jobs.remove(worker))
        worker.start()

    def swap_sources(self):
        left, right = (
            self.before_source.currentIndex(),
            self.after_source.currentIndex(),
        )
        self.before_source.blockSignals(True)
        self.before_source.setCurrentIndex(right)
        self.before_source.blockSignals(False)
        self.after_source.setCurrentIndex(left)
        self.refresh()

    def panel_recipe(self, i):
        choice = (
            (self.before_source if i == 0 else self.after_source).currentText()
            if self.mode.currentIndex() == 1
            else "Current edit"
        )
        base = self.edit["base"] if choice in ("Edit base", "Current edit") else choice
        adjusted = choice == "Current edit"
        return (
            base,
            self.edit["values"] if adjusted else ZERO,
            ("Edit · " + base if adjusted else base),
        )

    def refresh(self, *args):
        mode = self.mode.currentIndex()
        self.view = [self.n]
        self.compare_bar.setVisible(mode == 1)
        if mode == 1:
            self.view.append(self.n)
        if mode == 2:
            self.view.extend(n for n in self.state["pins"] if n != self.n)
        for i, (box, photo, lab) in enumerate(self.tiles):
            self.grid.removeWidget(box)
            box.setVisible(i < len(self.view))
            photo.image = None
            photo.clear()
            if i < len(self.view):
                self.grid.addWidget(box, i // 2, i % 2)
                photo.setText("Loading…")
                lab.setText(self.view[i])
        self.info.setText(
            self.n
            + "   /   "
            + self.base.currentText()
            + (
                "   ·   Testing this look on pins, not changing their edits"
                if mode == 2
                else ""
            )
            + "   ·   Pins: "
            + ", ".join(self.state["pins"])
        )
        self.timer.start(35)

    def draw(self):
        self.levels.clear()
        for i, n in enumerate(self.view):
            base, values, caption = self.panel_recipe(i)
            skin = (
                deepcopy(self.edit.get("skin", {}))
                if self.project and values is self.edit["values"]
                else {}
            )
            if n != self.n:
                skin.pop("faces", None)
            key = (
                (n, base, json.dumps(skin, sort_keys=True))
                if skin.get("enabled")
                else (n, base)
            )
            if len(key) == 3:
                caption += " + Skin"
            box, photo, lab = self.tiles[i]
            lab.setText(n + "   /   " + caption)
            if key not in self.cache:
                if key in self.failed:
                    photo.setText("Could not load")
                    continue
                if key not in self.loading and len(self.loading) < 2:
                    self.loading.add(key)
                    self.run(
                        lambda k=key: (
                            k,
                            self.prepare(*k[:2], skin=json.loads(k[2]))
                            if len(k) == 3
                            else self.prepare(*k),
                        ),
                        partial(self.loaded, key),
                    )
                continue
            self.cache.move_to_end(key)
            src = self.cache[key]
            a = render(src, values)
            sample = a[::4, ::4]
            high = np.max(sample, axis=2) >= 254
            low = np.max(sample, axis=2) <= 3
            if self.warn.isChecked():
                a[a.max(2) >= 254] = [255, 20, 118]
                a[a.max(2) <= 3] = [0, 190, 255]
            photo.show_array(a)
            lab.setText(n + "   /   " + caption + f"   ·   {src[4]} faces")
            if i == int(self.mode.currentIndex() == 1):
                self.levels.setText(
                    f"{caption}   /   Any channel ≥254: {high.mean() * 100:.2f}%  (pink)     Blacks ≤3: {low.mean() * 100:.2f}%  (blue)"
                )

    def loaded(self, key, result):
        self.loading.discard(key)
        if isinstance(result, Exception):
            self.failed.add(key)
            self.status.setText(str(result))
        else:
            self.cache[key] = result[1]
            while len(self.cache) > 7:
                self.cache.popitem(last=False)
        self.timer.start(1)

    def export_current(self):
        n = self.n
        d = deepcopy(self.edit)
        self.output.setEnabled(False)
        self.status.setText("Exporting " + n + " at full resolution…")
        self.run(lambda: self.export_fn(n, d), self.exported)

    def exported(self, result):
        self.output.setEnabled(True)
        self.status.setText(str(result))

    def closeEvent(self, e):
        self.persist()
        if self.jobs:
            e.ignore()
            self.status.setText("Finishing image processing. Close again in a moment.")
            return
        e.accept()


STYLE = """QWidget{background:#191a1c;color:#e8e6e1;font:13px "Segoe UI"}QLabel#brand{font-weight:bold;letter-spacing:1px;color:#f6c688}QLabel#group{color:#dbaf79;font-weight:bold;padding:10px 0 5px}QPushButton,QComboBox,QLineEdit{background:#292b30;border:1px solid #414246;padding:7px;border-radius:5px}QPushButton:hover{background:#404247}QPushButton:disabled{color:#717479}QPushButton#accent{background:#efc38a;color:#191919;font-weight:bold}QListWidget,QScrollArea{border:0}QListWidget::item{padding:4px}QListWidget::item:selected{background:#594634;color:white}QSlider{min-height:23px}QSlider::groove:horizontal{height:3px;background:#525357}QSlider::handle:horizontal{background:#edc493;width:11px;margin:-4px 0;border-radius:5px}"""
