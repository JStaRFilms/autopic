"""Compare complete bursts, even when the library hides the alternates."""

from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QListWidget,
    QListWidgetItem,
    QListView,
    QAbstractItemView,
    QCheckBox,
)
from PySide6.QtGui import QPixmap, QIcon, QPainter, QColor, QShortcut, QKeySequence
from loupe import Loupe, decision


class GroupReview(QDialog):
    def __init__(self, parent, p, visible, start):
        super().__init__(parent)
        self.setWindowTitle("Freedom Studio   /   Group review")
        self.p = p
        self.history = []
        self.develop = False
        allowed = {p.records[n]["group"] for n in visible}
        self.groups = {}
        for n in p.ids:
            g = p.records[n]["group"]
            if g in allowed:
                self.groups.setdefault(g, []).append(n)
        self.group = p.records[start]["group"]
        self.n = start
        layout = QVBoxLayout(self)
        nav = QHBoxLayout()
        layout.addLayout(nav)
        self.title = QLabel()
        self.title.setObjectName("brand")

        def action(bar, label, key, tip, fn):
            b = QPushButton(label)
            b.setAutoDefault(False)
            b.setFocusPolicy(Qt.NoFocus)
            b.setToolTip(f"{tip}   ·   {key}")
            b.clicked.connect(lambda: fn())
            bar.addWidget(b)
            if key != "Esc":
                QShortcut(QKeySequence(key), self).activated.connect(fn)
            return b

        action(nav, "‹  Grid", "Esc", "Return to library", self.reject)
        nav.addWidget(self.title)
        nav.addStretch()
        self.multi = QCheckBox("Hide singles")
        self.multi.setToolTip("Only visit groups with at least two photos")
        self.multi.setChecked(any(len(v) > 1 for v in self.groups.values()))
        self.multi.setEnabled(self.multi.isChecked())
        self.multi.toggled.connect(self.rebuild)
        nav.addWidget(self.multi)
        self.prev = action(
            nav, "←  Previous", "Left", "Previous group", lambda: self.jump(-1)
        )
        self.next = action(nav, "Next  →", "Right", "Next group", lambda: self.jump(1))
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setMovement(QListView.Static)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.grid.setStyleSheet(
            "QListWidget::item{border:2px solid transparent;padding:3px} QListWidget::item:selected{border-color:#efc38a;background:#302b25}"
        )
        self.grid.currentItemChanged.connect(self.focus_frame)
        self.grid.itemDoubleClicked.connect(lambda *_: self.inspect())
        self.grid.setToolTip(
            "Click to focus, double-click or Space to zoom. The border is focus, not a pick."
        )
        layout.addWidget(self.grid, 1)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.PlainText)
        layout.addWidget(self.summary)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        action(
            bar,
            "Inspect",
            "Space",
            "Open full-resolution review for this group",
            self.inspect,
        )
        action(
            bar,
            "Keep also",
            "P",
            "Pick the focused photo without dropping any other frame",
            lambda: self.mark(True),
        )
        action(
            bar,
            "Keep only this",
            "K",
            "Pick this frame and explicitly skip every other frame in this group",
            self.only,
        )
        action(
            bar, "Skip", "X", "Skip only the focused frame", lambda: self.mark(False)
        )
        action(
            bar,
            "Use system",
            "U",
            "Clear just this frame’s override",
            lambda: self.mark(None),
        )
        self.undo_button = action(
            bar, "Undo", "Ctrl+Z", "Undo the last group decision", self.undo
        )
        bar.addStretch()
        bar.addWidget(QLabel("← → groups   ·   ↑ ↓ frames   ·   Space zoom"))
        for key, d in [("Up", -1), ("Down", 1)]:
            QShortcut(QKeySequence(key), self).activated.connect(
                lambda step=d: self.step(step)
            )
        self.rebuild()

    def rebuild(self):
        self.order = [
            g
            for g, v in self.groups.items()
            if not self.multi.isChecked() or len(v) > 1
        ]
        if self.group not in self.order:
            self.group = next((g for g in self.order if g > self.group), self.order[-1])
        self.populate()

    def jump(self, delta):
        pos = self.order.index(self.group) + delta
        if 0 <= pos < len(self.order):
            self.group = self.order[pos]
            self.populate()

    def step(self, delta):
        i = self.grid.currentRow() + delta
        if 0 <= i < len(self.names):
            self.grid.setCurrentRow(i)

    def populate(self):
        p = self.p
        members = self.groups[self.group]
        self.names = sorted(
            members, key=lambda n: (not p.chosen(n), not p.records[n]["suggested"])
        )
        if self.n not in members:
            self.n = self.names[0]
        self.grid.blockSignals(True)
        self.grid.clear()
        for n in self.names:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, n)
            item.setTextAlignment(Qt.AlignCenter)
            self.grid.addItem(item)
        self.resize_tiles()
        self.grid.setCurrentRow(self.names.index(self.n))
        self.grid.blockSignals(False)
        self.grid.scrollToItem(self.grid.currentItem())
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "names"):
            self.resize_tiles()

    def resize_tiles(self):
        cols = min(
            len(self.names),
            2 if len(self.names) <= 4 else 3 if len(self.names) <= 9 else 4,
        )
        rows = 1 if len(self.names) <= 2 else 2
        w = max(165, (self.grid.width() - 30) // cols)
        h = max(220, (self.grid.height() - 12) // rows)
        self.grid.setGridSize(QSize(w, h))
        self.grid.setIconSize(QSize(w - 20, h - 70))
        for i, n in enumerate(self.names):
            pix = QPixmap(w - 20, h - 70)
            pix.fill(QColor("#111214"))
            thumb = QPixmap(str(self.p.thumb(n))).scaled(
                pix.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            painter = QPainter(pix)
            painter.drawPixmap(
                (pix.width() - thumb.width()) // 2,
                (pix.height() - thumb.height()) // 2,
                thumb,
            )
            painter.end()
            icon = QIcon(pix)
            icon.addPixmap(pix, QIcon.Selected)
            self.grid.item(i).setIcon(icon)

    def focus_frame(self, item, *_):
        if item:
            self.n = item.data(Qt.UserRole)
            self.refresh()

    def refresh(self):
        i = self.order.index(self.group)
        self.prev.setEnabled(i > 0)
        self.next.setEnabled(i + 1 < len(self.order))
        self.undo_button.setEnabled(bool(self.history))
        self.title.setText(f"GROUP {self.group}    /    {i + 1} of {len(self.order)}")
        for j, n in enumerate(self.names):
            item = self.grid.item(j)
            system = self.p.records[n]["suggested"]
            label = decision(self.p, n)
            if n in self.p.state["marks"]:
                label += "   ·   " + ("System pick" if system else "Alternate")
            item.setText(n + "\n" + label)
            item.setForeground(
                QColor(
                    "#a8e6ba"
                    if self.p.chosen(n)
                    else "#f6a49b"
                    if label.startswith("SKIP")
                    else "#bcbcc2"
                )
            )
            item.setToolTip(
                f"{n} · {label}\nSpace: inspect   P: keep also   K: keep only this   X: skip   U: reset"
            )
        count = sum(self.p.chosen(n) for n in self.names)
        self.summary.setText(
            f"{count} of {len(self.names)} included   /   Focus: {self.n}   ·   {decision(self.p, self.n)}   /   Showing all members, including filtered-out alternates"
        )

    def change(self, updates):
        marks = self.p.state["marks"]
        self.history.append((self.group, self.n, {n: marks.get(n) for n in updates}))
        self.apply(updates)
        self.refresh()

    def apply(self, updates):
        for n, value in updates.items():
            if value is None:
                self.p.state["marks"].pop(n, None)
            else:
                self.p.state["marks"][n] = value
        self.p.save()

    def mark(self, value):
        self.change({self.n: value})

    def only(self):
        self.change({n: n == self.n for n in self.names})

    def undo(self):
        if not self.history:
            return
        self.group, self.n, updates = self.history.pop()
        self.apply(updates)
        if self.group not in self.order:
            self.multi.setChecked(False)
        else:
            self.populate()

    def inspect(self):
        previous = {n: self.p.state["marks"].get(n) for n in self.names}
        dlg = Loupe(self, self.p, self.names, self.n)
        dlg.showMaximized()
        dlg.exec()
        if any(self.p.state["marks"].get(n) != v for n, v in previous.items()):
            self.history.append((self.group, self.n, previous))
        self.n = dlg.n
        self.grid.setCurrentRow(self.names.index(self.n))
        self.refresh()
        self.develop = dlg.develop
        dlg.deleteLater()
        if self.develop:
            self.accept()
