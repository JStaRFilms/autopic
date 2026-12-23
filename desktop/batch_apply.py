from copy import deepcopy
from PySide6.QtWidgets import (
    QDialog,
    QComboBox,
    QCheckBox,
    QLabel,
    QVBoxLayout,
    QDialogButtonBox,
)


def scopes(p, selection, visible):
    return {
        "Selected frames": list(selection),
        "Shown frames": list(visible),
        "My picks only": [n for n in p.ids if p.state["marks"].get(n)],
        "Picks + suggestions": [n for n in p.ids if p.chosen(n)],
        "Entire shoot (including skips)": list(p.ids),
    }


def apply_batch(p, names, source, skin=True, color=False):
    if skin and not source.get("skin", {}).get("enabled"):
        raise ValueError(
            "Enable Skin Studio and click Apply on your source photo first."
        )
    if not (skin or color):
        raise ValueError("Choose settings to apply.")
    edits = p.state["edits"]
    changes = {}
    for n in dict.fromkeys(names):
        old = edits.get(n)
        new = deepcopy(p.recipe(n))
        if color:
            new.update(base=source["base"], values=source["values"].copy())
        if skin:
            # Position overrides belong to the destination, not to the source person.
            faces = new.get("skin", {}).get("faces", [])
            new["skin"] = deepcopy(source["skin"])
            new["skin"]["faces"] = faces
        if new != p.recipe(n):
            changes[n] = dict(before=old, after=deepcopy(new), sig=p.records[n]["sig"])
    if changes:
        previous = p.state.get("last_batch")
        p.state["last_batch"] = changes
        for n, d in changes.items():
            edits[n] = deepcopy(d["after"])
        try:
            p.save()
        except Exception:
            p.state["last_batch"] = previous
            for n, d in changes.items():
                if d["before"] is None:
                    edits.pop(n, None)
                else:
                    edits[n] = d["before"]
            raise
    return len(changes)


def undo_batch(p):
    edits = p.state["edits"]
    batch = p.state.get("last_batch") or {}
    restored = 0
    for n, d in batch.items():
        if (
            n not in p.ids
            or p.records[n]["sig"] != d["sig"]
            or edits.get(n) != d["after"]
        ):
            continue
        if d["before"] is None:
            edits.pop(n, None)
        else:
            edits[n] = d["before"]
        restored += 1
    p.state.pop("last_batch", None)
    p.save()
    return restored, len(batch) - restored


class ApplyDialog(QDialog):
    def __init__(self, parent, options, source, clipboard=None):
        super().__init__(parent)
        self.setWindowTitle("Batch apply")
        self.setMinimumWidth(430)
        layout = QVBoxLayout(self)
        self.sources = [source]
        self.origin = QComboBox()
        self.origin.addItem("Current photo · " + parent.n)
        if clipboard:
            self.sources.append(clipboard)
            self.origin.addItem("Copied look")
        self.scope = QComboBox()
        for label, names in options.items():
            if names:
                self.scope.addItem(f"{label}  ·  {len(names)}", names)
        self.skin = QCheckBox("Skin only · shared settings, including body skin")
        self.color = QCheckBox("Color · replace starting profile and sliders")
        self.skin.setText("Skin · shared settings, including body skin")
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.Apply | QDialogButtonBox.Cancel
        )
        self.buttons.button(QDialogButtonBox.Apply).clicked.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        for widget in [
            QLabel("Copy from"),
            self.origin,
            QLabel("Apply to"),
            self.scope,
            self.skin,
            self.color,
            self.summary,
            self.buttons,
        ]:
            layout.addWidget(widget)
        self.origin.currentIndexChanged.connect(self.source_changed)
        self.scope.currentIndexChanged.connect(self.update_count)
        self.skin.toggled.connect(self.update_count)
        self.color.toggled.connect(self.update_count)
        self.source_changed()

    def source_changed(self):
        self.source = self.sources[self.origin.currentIndex()]
        enabled = bool(self.source.get("skin", {}).get("enabled"))
        self.skin.setEnabled(enabled)
        self.skin.setChecked(enabled)
        self.color.setChecked(False)
        self.update_count()

    def update_count(self):
        self.names = self.scope.currentData() or []
        ok = self.skin.isChecked() or self.color.isChecked()
        self.buttons.button(QDialogButtonBox.Apply).setEnabled(bool(ok and self.names))
        tip = (
            ""
            if self.skin.isEnabled()
            else "Skin is off on this source. Enable it in Skin Studio first.\n"
        )
        self.summary.setText(
            tip
            + f"{len(self.names)} frames targeted. Per-face overrides, notes and picks stay intact. Saves settings now; rendering happens on preview or export. Only the latest batch can be undone."
        )
