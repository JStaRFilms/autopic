from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QGraphicsView,
    QGraphicsScene,
    QFrame,
)
from PySide6.QtGui import QPixmap, QImage, QKeySequence, QShortcut, QTransform
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from catalog import decode


def decision(p, n):
    mark = p.state["marks"].get(n)
    if mark is not None:
        return "YOUR PICK" if mark else "SKIPPED"
    return "SUGGESTED" if p.records[n]["suggested"] else "ALTERNATE"


class Decode(QThread):
    def __init__(self, p, n):
        super().__init__()
        self.n = n
        self.path = p.folder / n

    def run(self):
        try:
            im = decode(self.path, False)
            self.result = QImage(
                im.tobytes(), im.width, im.height, im.width * 3, QImage.Format_RGB888
            ).copy()
        except Exception as e:
            self.result = str(e)


class Canvas(QGraphicsView):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.pic = self.scene().addPixmap(QPixmap())
        self.setFrameShape(QFrame.NoFrame)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setStyleSheet("background:#101113")
        self.zoom = 0.0
        self.native = 1.0
        self.pic.setTransformationMode(Qt.SmoothTransformation)

    def put(self, pix, keep=False):
        center = self.mapToScene(self.viewport().rect().center())
        old = self.sceneRect()
        x, y = (
            (center.x() / old.width(), center.y() / old.height())
            if keep and old.width()
            else (0.5, 0.5)
        )
        self.pic.setPixmap(pix)
        self.setSceneRect(self.pic.boundingRect())
        self.arrange()
        self.centerOn(pix.width() * x, pix.height() * y)

    def fit_scale(self):
        r = self.sceneRect()
        return min(
            self.viewport().width() / max(1, r.width()),
            self.viewport().height() / max(1, r.height()),
        )

    def arrange(self):
        scale = self.zoom * self.native if self.zoom else self.fit_scale()
        self.setTransform(QTransform.fromScale(scale, scale))
        self.changed.emit()

    def set_zoom(self, value):
        self.zoom = value
        self.arrange()

    def step(self, d):
        z = (self.zoom or self.fit_scale() / self.native) * 1.35**d
        self.set_zoom(0 if z <= self.fit_scale() / self.native else min(8, z))

    def wheelEvent(self, e):
        self.step(1 if e.angleDelta().y() > 0 else -1)
        e.accept()

    def mouseDoubleClickEvent(self, e):
        self.set_zoom(0 if self.zoom else 1)
        e.accept()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self.zoom:
            self.arrange()


class Loupe(QDialog):
    def __init__(self, parent, p, names, n):
        super().__init__(parent)
        self.setWindowTitle("Freedom Studio   /   Review")
        self.setModal(True)
        self.p = p
        self.names = names
        self.i = names.index(n)
        self.worker = None
        self.leaving = False
        self.develop = False
        self.canvas = Canvas()
        self.badge = QLabel()
        self.info = QLabel()
        self.info.setTextFormat(Qt.PlainText)
        self.scale = QLabel()
        self.msg = QLabel()
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        bottom = QHBoxLayout()
        layout.addLayout(top)
        layout.addWidget(self.canvas, 1)
        layout.addLayout(bottom)

        def add(bar, label, action):
            b = QPushButton(label)
            b.setFocusPolicy(Qt.NoFocus)
            b.setAutoDefault(False)
            b.clicked.connect(lambda: action())
            bar.addWidget(b)
            b.setToolTip(
                {
                    "←": "Left arrow · Previous photo",
                    "→": "Right arrow · Next photo",
                    "‹  Grid   Esc": "Esc or Space · Return to previous view",
                    "Fit   0": "0 · Fit photo to window",
                    "100%   1": "1 · Full resolution",
                    "Develop   Enter": "Enter · Develop this frame",
                    "Pick   P": "P · Keep this frame",
                    "Skip   X": "X · Exclude this frame",
                    "Use system   U": "U · Restore the suggestion",
                }[label]
            )

        add(top, "‹  Grid   Esc", self.reject)
        top.addWidget(self.info, 1)
        top.addWidget(self.badge)
        top.addStretch()
        top.addWidget(self.scale)
        add(top, "Fit   0", lambda: self.canvas.set_zoom(0))
        add(top, "100%   1", lambda: self.canvas.set_zoom(1))
        add(top, "Develop   Enter", self.open_edit)
        add(bottom, "←", lambda: self.move_by(-1))
        add(bottom, "→", lambda: self.move_by(1))
        bottom.addWidget(self.msg, 1)
        add(bottom, "Pick   P", lambda: self.mark(True))
        add(bottom, "Skip   X", lambda: self.mark(False))
        add(bottom, "Use system   U", lambda: self.mark(None))
        self.canvas.setToolTip(
            "Wheel or +/- to zoom · Drag to pan · Double-click to toggle 100% · Left/right to browse"
        )
        self.canvas.changed.connect(self.scale_text)
        for key, fn in [
            ("Left", lambda: self.move_by(-1)),
            ("Right", lambda: self.move_by(1)),
            ("P", lambda: self.mark(True)),
            ("X", lambda: self.mark(False)),
            ("U", lambda: self.mark(None)),
            ("0", lambda: self.canvas.set_zoom(0)),
            ("1", lambda: self.canvas.set_zoom(1)),
            ("+", lambda: self.canvas.step(1)),
            ("=", lambda: self.canvas.step(1)),
            ("-", lambda: self.canvas.step(-1)),
            ("Space", self.reject),
            ("Return", self.open_edit),
            ("Enter", self.open_edit),
        ]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(fn)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.load)
        self.show_frame()

    @property
    def n(self):
        return self.names[self.i]

    def scale_text(self):
        self.scale.setText(f"{self.canvas.zoom:.0%}" if self.canvas.zoom else "Fit")

    def status(self):
        r = self.p.records[self.n]
        system = "Suggested" if r["suggested"] else "Alternate"
        self.info.setText(f"{self.i + 1} / {len(self.names)}    {self.n}")
        self.badge.setText(
            f"{decision(self.p, self.n)}    ·    System: {system}    ·    Group {r['group']} ({r['count']})"
        )
        color = "#a8e6ba" if self.p.chosen(self.n) else "#ffb3a5"
        self.badge.setStyleSheet(f"color:{color};font-weight:bold")

    def mark(self, val):
        if val is None:
            self.p.state["marks"].pop(self.n, None)
        else:
            self.p.state["marks"][self.n] = val
        self.p.save()
        self.status()

    def move_by(self, d):
        if 0 <= self.i + d < len(self.names):
            self.i += d
            self.show_frame()

    def show_frame(self):
        self.status()
        self.msg.setText("Preview  ·  Loading full resolution…")
        pix = QPixmap(str(self.p.thumb(self.n)))
        self.canvas.native = 1.0
        self.canvas.put(pix)
        self.timer.start(95)

    def load(self):
        if self.worker or self.leaving:
            return
        self.worker = Decode(self.p, self.n)
        self.worker.finished.connect(self.loaded)
        self.worker.start()

    def loaded(self):
        w = self.worker
        self.worker = None
        if self.leaving:
            super().reject()
            return
        if w.n != self.n:
            self.timer.start(1)
            return
        if isinstance(w.result, str):
            self.msg.setText("Preview only: " + w.result)
            return
        pix = QPixmap.fromImage(w.result)
        self.canvas.native = 1 / self.devicePixelRatioF()
        self.canvas.put(pix, True)
        self.msg.setText(
            f"Source  ·  {pix.width()} × {pix.height()}    /    Wheel to zoom · Drag to pan · Double-click for 1:1"
        )

    def open_edit(self):
        self.develop = True
        self.reject()

    def reject(self):
        self.timer.stop()
        self.leaving = True
        if self.worker:
            self.msg.setText("Finishing current decode…")
            return
        super().reject()
