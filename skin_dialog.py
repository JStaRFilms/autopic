from copy import deepcopy
import numpy as np
from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtGui import QImage, QPixmap, QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QCheckBox,
    QComboBox,
    QSlider,
)
from loupe import Canvas
from studio_engine import render
from skin import DEFAULT


class Preview(QThread):
    def __init__(self, dialog):
        super().__init__()
        self.project = dialog.project
        self.name = dialog.name
        self.full = dialog.full.isChecked()
        self.recipe = deepcopy(dialog.recipe)
        self.skin = deepcopy(dialog.skin)
        self.skin["enabled"] = True
        self.need_base = dialog.base is None
        self.revision = dialog.revision

    def run(self):
        try:
            info = {}
            self.before = None

            def frame(skin=None, inspect=None):
                src = self.project.prepare(
                    self.name, self.recipe["base"], self.full, skin, inspect
                )
                return render(src, self.recipe["values"])

            if self.need_base:
                self.before = frame()
            self.after = frame(self.skin, info)
            self.info = info
            self.error = None
        except Exception as exc:
            self.error = str(exc)


class SkinDialog(QDialog):
    def __init__(self, parent, project, name, recipe):
        super().__init__(parent)
        self.setWindowTitle("Skin Studio   /   " + name)
        self.resize(1260, 830)
        self.project = project
        self.name = name
        self.recipe = recipe
        self.skin = deepcopy(recipe.get("skin") or {})
        self.skin["all"] = {**DEFAULT, **self.skin.get("all", {})}
        self.skin.setdefault("faces", [])
        for override in self.skin["faces"]:
            override["values"] = {**DEFAULT, **override["values"]}
        self.base = None
        self.after = None
        self.faces = []
        self.worker = None
        self.revision = 0
        self.leaving = False
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        title = QLabel("SKIN STUDIO    /    " + recipe["base"])
        title.setObjectName("brand")
        bar.addWidget(title)
        bar.addStretch()
        self.view = QComboBox()
        self.view.addItems(["After", "Before", "Skin mask"])
        bar.addWidget(self.view)
        self.full = QCheckBox("Full resolution")
        bar.addWidget(self.full)
        self.photo = Canvas()
        self.photo.native = 1 / self.devicePixelRatioF()
        self.photo.setToolTip(
            "Drag to pan · Wheel to zoom · Space compares the same area"
        )

        def btn(text, fn, container):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda: fn())
            container.addWidget(b)
            return b

        btn("Fit", lambda: self.photo.set_zoom(0), bar)
        btn("100%", lambda: self.photo.set_zoom(1), bar)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        body.addWidget(self.photo, 1)
        panel = QVBoxLayout()
        body.addLayout(panel)
        self.enabled = QCheckBox("Enable on this photo")
        self.enabled.setChecked(bool(self.skin.get("enabled")))
        panel.addWidget(self.enabled)
        self.target = QComboBox()
        self.target.addItem("All faces")
        panel.addWidget(self.target)
        self.controls = {}
        grid = QGridLayout()
        panel.addLayout(grid)
        for i, k in enumerate(DEFAULT):
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, 100)
            slider.setMinimumWidth(135)
            value = QLabel()
            value.setFixedWidth(32)
            grid.addWidget(QLabel(k), i, 0)
            grid.addWidget(slider, i, 1)
            grid.addWidget(value, i, 2)
            self.controls[k] = (slider, value)
            slider.valueChanged.connect(lambda v, key=k: self.adjust(key, v))
        self.controls["Blemishes"][0].setToolTip(
            "Softens small dark or red spots. May affect freckles or moles; inspect first."
        )
        self.controls["Under eyes"][0].setToolTip(
            "Lift darker areas below the eyes, not the eyelids."
        )
        btn("Reset target", self.reset, panel)
        bodybar = QHBoxLayout()
        panel.addLayout(bodybar)
        bodybar.addWidget(QLabel("Body skin"))
        self.body = QSlider(Qt.Horizontal)
        self.body.setRange(0, 100)
        self.body.setValue(self.skin.get("body", 0))
        self.body.setToolTip(
            "Strength on exposed skin below the face. Uses shared smoothing, texture, tone and shine settings."
        )
        self.body_val = QLabel(str(self.body.value()))
        bodybar.addWidget(self.body)
        bodybar.addWidget(self.body_val)
        self.body.valueChanged.connect(self.change_body)
        help_text = QLabel(
            "After previews the effect even when off.\nEnable to include it in your edits and exports.\n\nFaces are numbered left to right.\nIndividual settings override All faces.\nReset a face to inherit the group settings.\n\nBody uses shared settings. 0 = faces only.\nTexture 100 keeps the fine detail layer.\nGreen shows the estimated skin mask.\n\nSpace   Before / After\nM          Show mask\nWheel   Zoom   ·   Drag to pan"
        )
        help_text.setStyleSheet("color:#bbbec5;line-height:1.5")
        panel.addWidget(help_text)
        panel.addStretch()
        self.status = QLabel()
        self.status.setWordWrap(True)
        panel.addWidget(self.status)
        buttons = QHBoxLayout()
        panel.addLayout(buttons)
        btn("Cancel", self.reject, buttons)
        self.apply = btn("Apply", self.accept, buttons)
        self.apply.setObjectName("accent")
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start)
        self.view.currentIndexChanged.connect(self.paint_view)
        self.full.toggled.connect(self.change_size)
        self.target.currentIndexChanged.connect(self.target_changed)
        QShortcut(QKeySequence("Space"), self).activated.connect(
            lambda: self.view.setCurrentIndex(0 if self.view.currentIndex() else 1)
        )
        QShortcut(QKeySequence("M"), self).activated.connect(
            lambda: self.view.setCurrentIndex(0 if self.view.currentIndex() == 2 else 2)
        )
        self.sync()
        self.schedule()

    def change_body(self, value):
        self.skin["body"] = value
        self.body_val.setText(str(value))
        self.enabled.setChecked(True)
        self.schedule()

    def override(self, create=False):
        i = self.target.currentIndex() - 1
        if i < 0:
            return None
        at = self.faces[i]
        for r in self.skin["faces"]:
            anchors = self.centers if "center" in r else self.faces
            distances = np.linalg.norm(
                np.subtract(anchors, r.get("center", r["at"])), axis=1
            )
            if distances[i] < 0.035 and i == np.argmin(distances):
                return r
        if create:
            entry = {
                "at": at,
                "center": self.centers[i],
                "values": self.skin["all"].copy(),
            }
            self.skin["faces"].append(entry)
            return entry

    def sync(self):
        d = self.override()
        values = d["values"] if d else self.skin["all"]
        for k, (slider, val) in self.controls.items():
            slider.blockSignals(True)
            slider.setValue(values[k])
            slider.blockSignals(False)
            val.setText(str(values[k]))

    def target_changed(self):
        self.sync()
        i = self.target.currentIndex() - 1
        if i >= 0 and self.after is not None:
            x, y = self.faces[i]
            h, w = self.after.shape[:2]
            self.photo.set_zoom(max(1, self.photo.zoom))
            self.photo.centerOn(x * w, y * h)
        else:
            self.photo.set_zoom(0)

    def adjust(self, key, v):
        d = self.override(True)
        values = d["values"] if d else self.skin["all"]
        values[key] = v
        self.controls[key][1].setText(str(v))
        self.enabled.setChecked(True)
        self.schedule()

    def reset(self):
        d = self.override()
        if d:
            self.skin["faces"].remove(d)
        elif not self.target.currentIndex():
            self.skin["all"] = DEFAULT.copy()
        self.sync()
        self.schedule()

    def change_size(self):
        self.base = None
        self.after = None
        self.schedule()

    def schedule(self):
        self.revision += 1
        self.status.setText("Rendering locally…")
        self.apply.setEnabled(False)
        self.timer.start(200)

    def start(self):
        if self.worker or self.leaving:
            return
        self.worker = Preview(self)
        self.worker.finished.connect(self.finished_preview)
        self.worker.start()

    def finished_preview(self):
        job = self.worker
        self.worker = None
        if self.leaving:
            super().reject()
            return
        if job.revision != self.revision:
            self.timer.start(10)
            return
        if job.error:
            self.status.setText(job.error)
            self.apply.setEnabled(not self.enabled.isChecked())
            return
        if job.before is not None:
            self.base = job.before
        self.after = job.after
        self.mask = job.info["mask"]
        self.centers = job.info["centers"]
        self.faces = job.info["faces"]
        count = len(self.faces)
        idx = self.target.currentIndex()
        self.target.blockSignals(True)
        self.target.clear()
        self.target.addItem("All faces")
        for i in range(count):
            self.target.addItem("Face " + str(i + 1))
        self.target.setCurrentIndex(min(idx, count))
        self.target.blockSignals(False)
        self.sync()
        self.status.setText(
            f"{count} faces   /   {self.after.shape[1]} × {self.after.shape[0]}"
            if count
            else (
                "No faces · Check body mask"
                if self.skin.get("body")
                else "No suitable face found. No smoothing applied."
            )
        )
        self.apply.setEnabled(True)
        self.paint_view()

    def paint_view(self):
        if self.after is None:
            return
        mode = self.view.currentIndex()
        a = self.base if mode else self.after
        if mode == 2:
            a = a.copy()
            for i in range(0, len(a), 256):
                sl = slice(i, i + 256)
                m = self.mask[sl, :, None].astype("f") / 340
                a[sl] = a[sl] * (1 - m) + m * np.array([25, 255, 140], "f")
        h, w = a.shape[:2]
        pix = QPixmap.fromImage(
            QImage(a.data, w, h, a.strides[0], QImage.Format_RGB888)
        )
        self.photo.put(pix, True)

    def accept(self):
        if self.worker or self.timer.isActive():
            return
        self.skin["enabled"] = self.enabled.isChecked()
        super().accept()

    def reject(self):
        self.timer.stop()
        self.leaving = True
        if self.worker:
            self.status.setText("Finishing current preview…")
            return
        super().reject()
