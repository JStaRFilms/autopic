import os
import sys
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
from studio import *
from loupe import Loupe, decision
from group_review import GroupReview
from skin_dialog import SkinDialog
from batch_apply import scopes, ApplyDialog, apply_batch, undo_batch
from catalog import Project, HOME, time, groups, LIMITS
from PySide6.QtCore import QLockFile, QUrl
from PySide6.QtGui import QDesktopServices, QColor, QShortcut, QKeySequence, QPainter


class Batch(QThread):
    progress = Signal(int, int, str)
    done = Signal(object)

    def __init__(self, project, names=None, dest=None):
        super().__init__()
        self.p = project
        self.names = names
        self.dest = dest

    def run(self):
        try:
            if self.names is None:
                result = self.p.scan(self.progress.emit, self.isInterruptionRequested)
            else:
                count = 0
                errors = {}
                for i, n in enumerate(self.names, 1):
                    if self.isInterruptionRequested():
                        break
                    self.progress.emit(i, len(self.names), n)
                    try:
                        self.p.export(n, self.p.recipe(n), self.dest)
                        count += 1
                    except Exception as e:
                        errors[n] = str(e)
                result = {
                    "written": count,
                    "requested": len(self.names),
                    "errors": errors,
                    "output": str(self.dest),
                }
                write_json(self.dest / "report.json", result)
        except Exception as e:
            result = e
        self.result = result


class Editor(Studio):
    back = Signal()

    def __init__(self, p, names=None, selected=None):
        self.selection = selected or []
        self.scope = set(names or p.ids)
        super().__init__(p)
        self.setWindowTitle(p.folder.name + "   /   Develop")
        self.title.setText("DEVELOP")
        self.base.setToolTip(
            "Signature: V5-inspired automatic development. Camera: camera preview / standard RAW conversion. Sliders are relative to this base."
        )
        self.filter("")
        self.list.setFixedWidth(184)
        self.search.setFixedWidth(184)
        self.search.setPlaceholderText("Search filename")
        bar = QHBoxLayout()
        self.centralWidget().layout().insertLayout(1, bar)
        self.keep = button("Pick", self.mark)
        self.keep.setCheckable(True)
        self.keep.setStyleSheet("QPushButton:checked{background:#efc38a;color:#181818}")
        self.keep.setChecked(p.chosen(self.n))
        self.badge = QLabel(decision(p, self.n))
        self.skin_button = button("Skin Studio", self.open_skin)
        self.update_skin_label()
        self.closest = button("Match reference", self.match)
        self.closest.setToolTip(
            "Preview the nearest saved reference by brightness, color and composition. Undo to revert."
        )
        for b in [
            button("‹  Contact sheet", self.close),
            self.keep,
            self.badge,
            self.skin_button,
            button("Review", self.review_current),
            self.closest,
            button("Exports", lambda: open_dir(p.dir / "Exports")),
        ]:
            bar.addWidget(b)
        bar.addStretch()
        self.batch_button = button("Batch apply…", self.batch_apply)
        self.batch_button.setObjectName("accent")
        self.revert = button("Undo batch", self.undo_batch)
        self.revert.setEnabled(bool(self.state.get("last_batch")))
        bar.addWidget(self.batch_button)
        bar.addWidget(self.revert)

    def batch_apply(self):
        options = scopes(
            self.project,
            self.selection,
            [n for n, item in self.items.items() if not item.isHidden()],
        )
        if len(self.selection) < 2:
            options.pop("Selected frames")
        dialog = ApplyDialog(self, options, self.edit, self.copy)
        if not dialog.exec():
            return
        try:
            count = apply_batch(
                self.project,
                dialog.names,
                dialog.source,
                dialog.skin.isChecked(),
                dialog.color.isChecked(),
            )
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Batch apply", str(exc))
            return
        self.reload_batch(
            f"{count} recipes updated · {len(dialog.names) - count} already matched. Export from the contact sheet."
        )

    def reload_batch(self, message):
        self.edit = self.state["edits"].setdefault(
            self.n, recipe(self.project.bases[0])
        )
        self.undo_stack.clear()
        self.revert.setEnabled(bool(self.state.get("last_batch")))
        self.sync()
        self.status.setText(message)

    def undo_batch(self):
        restored, skipped = undo_batch(self.project)
        self.reload_batch(
            f"Restored {restored} frames. Left {skipped} changed or unavailable frames alone."
        )

    def select(self, item, *args):
        super().select(item, *args)
        if hasattr(self, "badge"):
            self.update_decision()

    def update_decision(self):
        self.keep.setChecked(self.project.chosen(self.n))
        self.badge.setText(decision(self.project, self.n))

    def sync(self):
        super().sync()
        if hasattr(self, "skin_button"):
            self.update_skin_label()

    def update_skin_label(self):
        self.skin_button.setText(
            "Skin Studio · On"
            if self.edit.get("skin", {}).get("enabled")
            else "Skin Studio"
        )

    def open_skin(self):
        dialog = SkinDialog(self, self.project, self.n, self.edit)
        dialog.showMaximized()
        if dialog.exec():
            self.snapshot()
            self.edit["skin"] = dialog.skin
            self.sync()
        dialog.deleteLater()

    def review_current(self):
        visible = [
            n for n, item in self.items.items() if not item.isHidden() or n == self.n
        ]
        dialog = Loupe(self, self.project, visible, self.n)
        dialog.showMaximized()
        dialog.exec()
        self.list.setCurrentItem(self.items[dialog.n])
        self.update_decision()
        dialog.deleteLater()

    def filter(self, t):
        for n, item in self.items.items():
            item.setHidden(
                n not in self.scope or t.strip().casefold() not in n.casefold()
            )

    def mark(self):
        self.state["marks"][self.n] = self.keep.isChecked()
        self.persist()
        self.update_decision()

    def match(self):
        k = self.project.match(self.n)
        if k is None:
            self.status.setText("Save a reference on another photo first.")
            return
        self.apply_look(self.state["refs"][k])
        self.status.setText("Matched " + k + "   /   Undo to revert")

    def closeEvent(self, e):
        super().closeEvent(e)
        if e.isAccepted():
            self.back.emit()


def open_dir(p):
    p.mkdir(exist_ok=True, parents=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.resolve())))


class Library(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Freedom Studio    /    Library")
        self.resize(1360, 840)
        self.p = None
        self.job = None
        self.editor = None
        main = QWidget()
        self.setCentralWidget(main)
        layout = QVBoxLayout(main)
        layout.setContentsMargins(22, 16, 22, 16)
        layout.setSpacing(14)
        brand = QLabel("FREEDOM   /   STUDIO")
        brand.setObjectName("brand")
        self.title = QLabel("No shoot open")
        self.open = button("Open folder…", self.choose)
        self.open.setObjectName("accent")
        self.recent = QComboBox()
        self.recent.setMaximumWidth(260)
        self.recents()
        self.recent.activated.connect(self.reopen)
        row(layout, brand, self.title, None, self.recent, self.open)
        self.toolbar = QWidget()
        bar = QHBoxLayout(self.toolbar)
        bar.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        self.filter = QComboBox()
        self.filter.addItems(
            [
                "All frames",
                "My picks only",
                "Picks + suggestions",
                "Suggested only",
                "Skipped by me",
                "Alternates",
                "References",
                "Edited",
            ]
        )
        self.filter.currentIndexChanged.connect(self.display)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find filename")
        self.search.setMaximumWidth(136)
        self.search.textChanged.connect(self.display)
        self.grouping = QComboBox()
        self.grouping.addItems(list(LIMITS))
        self.grouping.activated.connect(self.regroup)
        self.grouping.setToolTip(
            "Wider groups suggest fewer frames. Manual picks and skips always win."
        )
        self.count = QLabel()
        self.group_button = button("Group review", self.review_groups)
        self.review_button = button("Review", self.review)
        self.develop = button("Develop", self.edit)
        self.send = button("Export…", self.export)
        self.send.setObjectName("accent")
        for b in [self.filter, self.search, self.grouping]:
            bar.addWidget(b)
        bar.addStretch()
        layout.addWidget(self.count)
        for b in [
            button("Pick", lambda: self.mark(True)),
            button("Skip", lambda: self.mark(False)),
            button("Use suggestion", lambda: self.mark(None)),
            self.review_button,
            self.group_button,
            self.develop,
            self.send,
        ]:
            tips = {
                "Pick": "P · Keep selected frames",
                "Skip": "X · Skip selected frames",
                "Use suggestion": "U · Reset to system choice",
                "Review": "Space · Inspect one photo at full resolution",
                "Group review": "G · Compare picks with every alternate in each visible group",
                "Develop": "Enter · Edit the filtered set",
                "Export…": "Render selected frames, the filtered list, picks, or the entire shoot",
            }
            b.setToolTip(tips[b.text()])
            bar.addWidget(b)
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setMovement(QListView.Static)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setUniformItemSizes(True)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.setIconSize(QSize(192, 166))
        self.grid.setGridSize(QSize(223, 229))
        self.grid.itemDoubleClicked.connect(lambda item: self.review())
        self.grid.setWordWrap(False)
        layout.addWidget(self.grid, 1)
        self.welcome = QLabel(
            "Start with a shoot folder\n\nOpen a folder of RAWs, JPEGs or PNGs. Files stay where they are.\nReview suggestions, develop your favorites and export a new set."
        )
        self.welcome.setAlignment(Qt.AlignCenter)
        self.welcome.setStyleSheet("font-size:17px;color:#c8c6c2")
        layout.addWidget(self.welcome, 1)
        self.grid.hide()
        self.toolbar.setEnabled(False)
        self.status = QLabel(
            "Local processing   /   One folder at a time, no subfolders"
        )
        self.status.setWordWrap(True)
        self.cancel = button("Stop after this photo", self.stop)
        self.cancel.hide()
        self.details = button("Skipped files", self.errors)
        self.details.hide()
        self.errors_map = {}
        row(layout, self.status, None, self.details, self.cancel)
        for key, fn in [
            ("P", lambda: self.mark(True)),
            ("X", lambda: self.mark(False)),
            ("Space", self.review),
            ("G", self.review_groups),
            ("U", lambda: self.mark(None)),
            ("Return", self.edit),
        ]:
            shortcut = QShortcut(QKeySequence(key), self.grid)
            shortcut.setContext(Qt.WidgetShortcut)
            shortcut.activated.connect(fn)

    def recents(self):
        self.recent.clear()
        self.recent.addItem("Recent shoots…")
        for f in sorted(
            HOME.glob("*/project.json"), key=lambda x: x.stat().st_mtime, reverse=True
        )[:12]:
            try:
                path = json.loads(f.read_text(encoding="utf8"))["folder"]
                self.recent.addItem(Path(path).name, path)
                self.recent.setItemData(self.recent.count() - 1, path, Qt.ToolTipRole)
            except (ValueError, KeyError, OSError):
                continue

    def reopen(self, index):
        if index:
            self.load(self.recent.itemData(index))

    def choose(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Open a shoot", str(Path.cwd().parent)
        )
        if folder:
            self.load(folder)

    def load(self, folder):
        try:
            self.start(Batch(Project(folder)))
        except Exception as e:
            QMessageBox.warning(self, "Could not open shoot", str(e))

    def start(self, job):
        self.job = job
        self.open.setEnabled(False)
        self.recent.setEnabled(False)
        self.toolbar.setEnabled(False)
        self.grid.setEnabled(False)
        self.cancel.show()
        self.details.hide()
        self.cancel.setEnabled(True)
        self.status.setText("Preparing…")
        job.progress.connect(self.progress)
        job.finished.connect(self.complete)
        job.start()

    def progress(self, i, total, n):
        self.status.setText(
            f"{'Exporting' if self.job.names else 'Indexing'}    {i} / {total}    {n}"
        )

    def stop(self):
        self.job.requestInterruption()
        self.cancel.setEnabled(False)

    def complete(self):
        job = self.job
        self.job = None
        self.open.setEnabled(True)
        self.recent.setEnabled(True)
        self.cancel.hide()
        self.grid.setEnabled(True)
        result = job.result
        self.errors_map = {}
        if isinstance(result, Exception):
            self.status.setText(str(result))
        elif job.names is not None:
            self.errors_map = result["errors"]
            self.status.setText(
                f"Exported {result['written']} of {result['requested']}   /   {job.dest}"
            )
            open_dir(job.dest)
        elif not result:
            self.status.setText(
                "Scan stopped. Reopen to resume from cached thumbnails."
            )
        else:
            self.p = job.p
            self.errors_map = self.p.errors
            self.recents()
            self.title.setText(self.p.folder.name[:44])
            self.title.setToolTip(str(self.p.folder))
            self.grid.clear()
            self.cards = {}
            self.grouping.setCurrentText(self.p.state.get("mode", "Strict duplicates"))
            for n in self.p.ids:
                tile = QPixmap(192, 166)
                tile.fill(QColor("#131416"))
                pic = QPixmap(str(self.p.thumb(n))).scaled(
                    192, 166, Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
                painter = QPainter(tile)
                painter.drawPixmap(
                    (192 - pic.width()) // 2, (166 - pic.height()) // 2, pic
                )
                painter.end()
                card = QListWidgetItem(QIcon(tile), n)
                card.setData(Qt.UserRole, n)
                self.cards[n] = card
                self.grid.addItem(card)
            self.filter.setCurrentIndex(0)
            self.search.clear()
            self.display()
            self.welcome.setVisible(not self.p.ids)
            self.grid.setVisible(bool(self.p.ids))
            self.status.setText(
                "Camera previews   /   Space review · P pick · X skip · U reset · Enter develop · Ctrl/Shift multi-select   /   Suggestions favor sharpness within similar runs."
                if self.p.ids
                else "No readable photos found in this folder."
            )
        self.details.setVisible(bool(self.errors_map))
        self.toolbar.setEnabled(bool(self.p and self.p.ids))

    def errors(self):
        box = QMessageBox(self)
        box.setText(f"{len(self.errors_map)} files skipped")
        box.setDetailedText("\n".join(f"{k}: {v}" for k, v in self.errors_map.items()))
        box.exec()

    def regroup(self, *args):
        mode = self.grouping.currentText()
        groups(self.p.ids, self.p.records, mode)
        self.p.state["mode"] = mode
        self.p.save()
        self.display()
        self.status.setText(
            "Updated suggestions only. Your own picks and skips are unchanged."
        )

    def display(self, *args):
        if not self.p:
            return
        q = self.search.text().casefold()
        idx = self.filter.currentIndex()
        picked = 0
        visible = []
        for n, card in self.cards.items():
            r = self.p.records[n]
            chosen = self.p.chosen(n)
            picked += int(chosen)
            manual = n in self.p.state["marks"]
            star = n in self.p.state["refs"]
            edit = self.p.recipe(n)
            show = (
                q in n.casefold()
                and [
                    True,
                    manual and chosen,
                    chosen,
                    not manual and chosen,
                    manual and not chosen,
                    not manual and not chosen,
                    star,
                    any(edit["values"].values())
                    or edit["base"] != "Signature"
                    or edit.get("skin", {}).get("enabled", False),
                ][idx]
            )
            card.setHidden(not show)
            if not show:
                card.setSelected(False)
                continue
            visible.append(card)
            label = (
                ("PICK" if chosen else "SKIP")
                if manual
                else ("SUGGESTED" if chosen else "ALTERNATE")
            )
            if r["count"] > 1:
                label += f"  ·  #{r['group']} ×{r['count']}"
            card.setText(n + "\n" + label + ("  ★" if star else ""))
            card.setForeground(QColor("#efc38a" if chosen else "#a4a4aa"))
            card.setToolTip(
                f"{n}\nSharpness {r['sharp']} · extreme tones {r['clip']:.1%}\nDouble-click or Space: zoom review · G: group review · P: pick · X: skip · U: reset · Enter: develop"
            )
        if visible and (
            not self.grid.currentItem() or self.grid.currentItem().isHidden()
        ):
            self.grid.setCurrentItem(visible[0])
        mine = len(self.export_names(True))
        self.count.setText(
            f"{len(visible)} shown in Develop    /    {mine} my picks    +    {picked - mine} suggestions    =    {picked} included    ·    Space to review"
        )
        self.send.setEnabled(bool(self.p.ids))
        self.develop.setEnabled(bool(visible))
        self.review_button.setEnabled(bool(visible))
        self.group_button.setEnabled(bool(visible))

    def mark(self, value):
        for item in self.grid.selectedItems():
            if item.isHidden():
                continue
            n = item.data(Qt.UserRole)
            if value is None:
                self.p.state["marks"].pop(n, None)
            else:
                self.p.state["marks"][n] = value
        self.p.save()
        self.display()

    def review_groups(self):
        self.review(GroupReview)

    def review(self, viewer=Loupe):
        item = self.grid.currentItem()
        if not item or item.isHidden() or self.job:
            return
        visible = [n for n in self.p.ids if not self.cards[n].isHidden()]
        dialog = viewer(self, self.p, visible, item.data(Qt.UserRole))
        dialog.showMaximized()
        dialog.exec()
        n = dialog.n
        develop = dialog.develop
        dialog.deleteLater()
        self.display()
        if not self.cards[n].isHidden():
            self.grid.setCurrentItem(self.cards[n])
            self.grid.scrollToItem(self.cards[n])
        self.grid.setFocus()
        if develop and self.cards[n].isHidden():
            self.open_editor(n, [n])
            return
        if develop:
            self.open_editor(
                n, [k for k in visible if not self.cards[k].isHidden() or k == n]
            )

    def edit(self):
        item = self.grid.currentItem()
        if not item or item.isHidden() or self.job:
            return
        self.open_editor(
            item.data(Qt.UserRole),
            [n for n in self.p.ids if not self.cards[n].isHidden()],
        )

    def open_editor(self, n, names):
        self.p.state["last"] = n
        self.editor = Editor(self.p, names, self.selection())
        self.editor.back.connect(self.returned)
        self.editor.showMaximized()
        self.hide()

    def returned(self):
        self.showMaximized()
        self.display()
        item = self.cards[self.p.state["last"]]
        if not item.isHidden():
            self.grid.setCurrentItem(item)
            self.grid.scrollToItem(item)
        self.editor.deleteLater()
        self.editor = None

    def selection(self):
        return [
            item.data(Qt.UserRole)
            for item in self.grid.selectedItems()
            if not item.isHidden()
        ]

    def export_names(self, manual):
        return [
            n
            for n in self.p.ids
            if self.p.chosen(n) and (not manual or n in self.p.state["marks"])
        ]

    def export(self):
        choices = scopes(
            self.p,
            self.selection(),
            [n for n, item in self.cards.items() if not item.isHidden()],
        )
        order = [
            "My picks only",
            "Picks + suggestions",
            "Selected frames",
            "Shown frames",
            "Entire shoot (including skips)",
        ]
        options = {
            f"{key} ({len(choices[key])})": choices[key]
            for key in order
            if choices[key]
        }
        choice, ok = QInputDialog.getItem(
            self,
            "Export scope",
            "Render saved settings to new JPEGs:",
            list(options),
            0,
            False,
        )
        if not ok:
            return
        names = options[choice]
        path = QFileDialog.getExistingDirectory(
            self, f"Export {len(names)} frames into a new subfolder", str(self.p.folder)
        )
        if not path:
            return
        dest = Path(path) / (
            "Freedom-" + time.strftime("%Y%m%d-%H%M%S") + "-" + str(time.time_ns())[-5:]
        )
        try:
            dest.mkdir()
        except OSError as e:
            self.status.setText(str(e))
            return
        self.start(Batch(self.p, names, dest))

    def closeEvent(self, e):
        if self.job:
            self.stop()
            e.ignore()
            self.status.setText(
                "Stopping after current photo. Close again when finished."
            )


if __name__ == "__main__":
    app = QApplication([])
    theme(app)
    lock = QLockFile(str(ROOT / "library.lock"))
    if not lock.tryLock(50):
        QMessageBox.information(None, "Freedom Studio", "A library is already open.")
        sys.exit()
    window = Library()
    window.showMaximized()
    app.exec()
