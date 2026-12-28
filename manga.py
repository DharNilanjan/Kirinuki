"""Manga mode: isolate a character, cut named parts, fill hidden areas, export a layered PSD."""
import tempfile
import cv2
import numpy as np
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import *
import core
from app import Canvas, Job

MODES = ["Character outline", "Select / edit part", "Paint hidden fill"]

class Manga(QWidget):
    def __init__(self):
        super().__init__()
        self.rgb = self.stroke = self.job = self.sam = self.state = None
        self.canvas, self.info = Canvas(self), QLabel("Import a panel (PNG or JPG).")
        self.list, self.mode, self.view = QListWidget(), QComboBox(), QComboBox()
        self.mode.addItems(MODES); self.view.addItems(["Overlay", "This layer", "All layers"])
        self.size = QSpinBox(); self.size.setRange(2, 80); self.size.setValue(10); self.size.setPrefix("Brush ")
        self.nudge = QSpinBox(); self.nudge.setRange(-200, 200); self.nudge.setPrefix("Nudge layer ")
        for w in (self.mode, self.view): w.currentIndexChanged.connect(self.draw)
        self.nudge.valueChanged.connect(self.draw)
        self.list.currentRowChanged.connect(self.draw)
        self.list.itemChanged.connect(self.rename)
        outer, side, bar = QHBoxLayout(self), QVBoxLayout(), QHBoxLayout()
        left = QVBoxLayout(); outer.addLayout(left, 1); outer.addLayout(side)
        left.addWidget(self.canvas, 1); left.addWidget(self.info); left.addLayout(bar)
        self.lasso = QCheckBox("Lasso"); self.smart = QCheckBox("Smart brush"); self.smart.setChecked(True)
        for w in (self.mode, self.view, self.size, self.smart, self.lasso, self.nudge): bar.addWidget(w)
        side.addWidget(QLabel("Layers (top is in front)")); side.addWidget(self.list)
        for name, fn in [("Import panel", self.open), ("Isolate character", self.isolate), ("Add part", self.add),
                         ("Delete part", self.delete), ("Move up", lambda: self.move(-1)), ("Move down", lambda: self.move(1)),
                         ("Clear selection / fill", self.clear), ("Fill color...", self.pick),
                         ("Blend fill from surroundings", self.blend), ("Undo", self.undo), ("Redo", self.redo),
                         ("Export PSD", self.export)]:
            b = QPushButton(name); b.clicked.connect(fn); side.addWidget(b)
        QShortcut(QKeySequence.Undo, self, self.undo); QShortcut(QKeySequence.Redo, self, self.redo)

    # layers
    def blank(self, name): 
        z = np.zeros(self.rgb.shape[:2], bool); return {"name": name, "mask": z, "fill": z.copy(), "color": None}
    def open(self):
        if self.rgb is not None and QMessageBox.question(self, "Replace", "Discard the current panel's parts?") != QMessageBox.Yes: return
        path, _ = QFileDialog.getOpenFileName(self, "Import panel", "", "Images (*.png *.jpg *.jpeg)")
        if not path: return
        im = Image.open(path).convert("RGBA")
        self.rgb = np.array(Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB"))
        self.state = None
        self.char = self.blank("character"); self.char["mask"][:] = True
        self.parts, self.history, self.redos = [self.blank("body")], [], []
        self.canvas.fit(); self.refresh(0); self.info.setText("Click Isolate character, or add a part.")
    def refresh(self, row):
        self.list.blockSignals(True); self.list.clear()
        for p in self.parts:
            item = QListWidgetItem(p["name"]); self.list.addItem(item)
            if p is not self.parts[-1]: item.setFlags(item.flags() | Qt.ItemIsEditable)
        self.list.setCurrentRow(row); self.list.blockSignals(False); self.draw()
    def rename(self, item): self.parts[self.list.row(item)]["name"] = item.text()
    def current(self): return self.parts[max(self.list.currentRow(), 0)]
    def add(self):
        if self.rgb is None: return
        name, ok = QInputDialog.getText(self, "New part", "Name (for example left arm):")
        if ok and name:
            self.parts.insert(0, self.blank(name)); self.mode.setCurrentIndex(1); self.refresh(0)
            self.info.setText("Click the part once, then brush to add (left) or erase (right).")
    def delete(self):
        row = self.list.currentRow()
        if self.rgb is not None and 0 <= row < len(self.parts) - 1: del self.parts[row]; self.refresh(row)
    def move(self, step):
        row = self.list.currentRow(); to = row + step
        if self.rgb is not None and 0 <= row < len(self.parts) - 1 and 0 <= to < len(self.parts) - 1:
            self.parts.insert(to, self.parts.pop(row)); self.refresh(to)
    def visible(self):
        """Each part's own pixels: parts in front take priority, body gets the rest."""
        taken, out = np.zeros(self.rgb.shape[:2], bool), []
        for n, p in enumerate(self.parts):
            own = self.char["mask"] & ~taken
            if n < len(self.parts) - 1: own &= p["mask"]
            taken |= own; out.append(own)
        return out
    def layers(self):
        return [(p["name"], core.render(self.rgb, own, p["fill"], p["color"])) for p, own in zip(self.parts, self.visible())]

    # models
    def run(self, fn, done, message):
        if self.job and self.job.isRunning(): return
        self.info.setText(message); self.setEnabled(False)
        job = self.job = Job(fn)
        def finished():
            self.setEnabled(True)
            if job.error: QMessageBox.critical(self, "Error", str(job.error))
            else: done(job.result)
        job.finished.connect(finished); job.start()
    def isolate(self):
        if self.rgb is None: return
        def work(tick):
            from rembg import new_session, remove
            alpha = remove(Image.fromarray(self.rgb), session=new_session("isnet-anime"), only_mask=True)
            return np.array(alpha) > 127
        def done(m):
            self.change(self.char, "mask", m); self.mode.setCurrentIndex(0)
            self.info.setText("Brush to fix the outline: left adds, right erases.")
        self.run(work, done, "Finding the character...")
    def select(self, part, x, y):
        def work(tick):
            # The video predictor on a one-frame "video": the image predictor needs torch.jit.script.
            import torch
            from sam2.sam2_video_predictor import SAM2VideoPredictor
            if self.sam is None:
                self.sam = SAM2VideoPredictor.from_pretrained(core.MODEL, device="cpu")  # MPS gave speckled masks
            if self.state is None:
                with tempfile.TemporaryDirectory() as d:
                    Image.fromarray(self.rgb).save(f"{d}/00000.jpg", quality=95)
                    self.state = self.sam.init_state(d)
            self.sam.reset_state(self.state)
            _, _, logits = self.sam.add_new_points_or_box(self.state, 0, 1,
                points=np.array([[x, y]], np.float32), labels=np.array([1]))
            return (logits[0, 0] > 0).cpu().numpy()
        def done(m):
            self.change(part, "mask", m & self.char["mask"])
            self.info.setText("Brush to add (left) or erase (right).")
        self.run(work, done, "Selecting...")

    # editing
    def change(self, target, key, new):
        self.history.append((target, key, target[key])); self.redos = []; target[key] = new; self.draw()
    def swap(self, source, dest):
        if self.rgb is None or not source: return
        target, key, value = source.pop(); dest.append((target, key, target[key])); target[key] = value; self.draw()
    def undo(self): self.swap(getattr(self, "history", []), getattr(self, "redos", []))
    def redo(self): self.swap(getattr(self, "redos", []), getattr(self, "history", []))
    def clear(self):
        if self.rgb is None or self.mode.currentIndex() == 0: return
        key = "fill" if self.mode.currentIndex() == 2 else "mask"
        self.change(self.current(), key, np.zeros_like(self.char["mask"]))
    def pick(self):
        if self.rgb is None: return
        c = QColorDialog.getColor(Qt.white, self)
        if c.isValid(): self.current()["color"] = (c.red(), c.green(), c.blue()); self.draw()
    def blend(self):
        if self.rgb is not None: self.current()["color"] = None; self.draw()
    def radius(self): return max(1, round(self.size.value() / self.canvas.zoom))
    def click(self, x, y, positive, press):
        if self.rgb is None: return
        if not press:
            if self.stroke: self.stroke.append((x, y)); self.draw()
            return
        part, mode = self.current(), self.mode.currentIndex()
        if mode == 1 and part is self.parts[-1]:
            return self.info.setText("Body is whatever is left over. Add a part, or switch to Paint hidden fill.")
        if mode == 1 and not self.lasso.isChecked() and not part["mask"].any(): return self.select(part, x, y)
        self.stroke, self.adding = [(x, y)], positive; self.draw()
    def release(self):
        if not self.stroke: return
        stroke, self.stroke = self.stroke, None
        mode = self.mode.currentIndex()
        target, key = (self.char if mode == 0 else self.current()), ("fill" if mode == 2 else "mask")
        if mode == 2 or not (self.smart.isChecked() or (mode == 1 and self.lasso.isChecked())):  # exact paint
            new = target[key].astype(np.uint8)
            cv2.polylines(new, [np.array(stroke, np.int32)], False, int(self.adding), 2 * self.radius())
            cv2.circle(new, stroke[0], self.radius(), int(self.adding), -1)
            new = new.astype(bool)
        elif mode == 1 and self.lasso.isChecked():  # fill whatever the outline encloses
            area = np.zeros(target[key].shape, np.uint8)
            cv2.fillPoly(area, [np.array(stroke, np.int32)], 1)
            new = target[key] | area.astype(bool) if self.adding else target[key] & ~area.astype(bool)
        else:
            new = core.smart_fill(self.rgb, target[key], stroke, self.radius(), self.adding)
        self.change(target, key, new)

    def draw(self):
        if self.rgb is None: return
        mode, view = self.mode.currentIndex(), self.view.currentIndex()
        row = max(self.list.currentRow(), 0)
        if view == 0:
            img = self.rgb.copy()
            m = self.char["mask"] if mode == 0 else self.visible()[row]
            img[m] = img[m] // 2 + np.array([0, 127, 60], np.uint8)
            if mode == 2:
                f = self.parts[row]["fill"]; img[f] = img[f] // 2 + np.array([127, 0, 100], np.uint8)
        else:
            img = np.full_like(self.rgb, 110)
            layers = self.layers()
            for n in reversed(range(len(layers))) if view == 2 else [row]:
                rgba = layers[n][1]
                if view == 2 and n == row and self.nudge.value(): rgba = np.roll(rgba, self.nudge.value(), axis=1)
                on = rgba[..., 3] > 0; img[on] = rgba[..., :3][on]
        if self.stroke:
            cv2.polylines(img, [np.array(self.stroke, np.int32)], False,
                          (255, 230, 0) if self.adding else (255, 40, 40), 2 * self.radius())
        self.picture = img; self.canvas.show_rgb(img)

    def export(self):
        if self.rgb is None: return
        path, _ = QFileDialog.getSaveFileName(self, "Export PSD", "character.psd", "Photoshop (*.psd)")
        if not path: return
        try:
            core.save_psd(self.layers(), (self.rgb.shape[1], self.rgb.shape[0]), path)
            self.info.setText(f"Saved {path}. In After Effects, import as Composition - Retain Layer Sizes.")
        except Exception as e:
            QMessageBox.critical(self, "Export failed", str(e))
