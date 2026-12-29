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
TOOLS = ["Smart brush", "Brush", "Lasso / bucket (circle an area)", "Wand (inside ink lines)", "Stamp (fill only)"]

class Manga(QWidget):
    def __init__(self):
        super().__init__()
        self.rgb = self.stroke = self.job = self.sam = self.state = self.source = None
        self.color = None  # None means blend from surroundings
        self.canvas, self.info = Canvas(self), QLabel("Import a panel (PNG or JPG).")
        self.list, self.mode, self.view, self.tool = QListWidget(), QComboBox(), QComboBox(), QComboBox()
        self.mode.addItems(MODES); self.view.addItems(["Overlay", "This layer", "All layers"]); self.tool.addItems(TOOLS)
        self.size = QSpinBox(); self.size.setRange(2, 80); self.size.setValue(10); self.size.setPrefix("Brush ")
        self.nudge = QSpinBox(); self.nudge.setRange(-200, 200); self.nudge.setPrefix("Nudge ")
        self.reach = QSpinBox(); self.reach.setRange(5, 200); self.reach.setValue(30); self.reach.setPrefix("Overlap ")
        for w in (self.mode, self.view): w.currentIndexChanged.connect(self.draw)
        for w in (self.nudge, self.reach): w.valueChanged.connect(self.draw)
        self.list.currentRowChanged.connect(self.draw); self.list.itemChanged.connect(self.rename)
        outer, left, side, bar = QHBoxLayout(self), QVBoxLayout(), QVBoxLayout(), QHBoxLayout()
        outer.addLayout(left, 1); outer.addLayout(side)
        left.addWidget(self.canvas, 1); left.addWidget(self.info); left.addLayout(bar)
        for w in (self.mode, self.tool, self.view, self.size, self.nudge): bar.addWidget(w)
        side.addWidget(QLabel("Layers (top is in front)")); side.addWidget(self.list); self.buttons = {}
        for name, fn in [("Import panel", self.open), ("Isolate character", self.isolate), ("Add part", self.add), ("Split selected part", self.split), ("Duplicate layer", self.duplicate),
                         ("Delete part", self.delete), ("Move up", lambda: self.shift(-1)), ("Move down", lambda: self.shift(1)),
                         ("Auto-fill gaps (all layers)", self.autofill), ("Fill with a color...", self.pick),
                         ("Fill from surroundings", self.surround), ("Clear selection / fill", self.clear),
                         ("Undo", self.undo), ("Redo", self.redo), ("Export PSD", self.export)]:
            b = self.buttons[name] = QPushButton(name); b.clicked.connect(fn); side.addWidget(b)
        side.addWidget(self.reach)
        QShortcut(QKeySequence.Undo, self, self.undo); QShortcut(QKeySequence.Redo, self, self.redo)

    # layers
    def blank(self, name, body=False):
        z = np.zeros(self.rgb.shape[:2], bool)
        return {"name": name, "body": body, "within": None, "copy": False, "mask": z, "fill": z.copy(), "paint": np.zeros_like(self.rgb)}
    def open(self):
        if self.rgb is not None and QMessageBox.question(self, "Replace", "Discard the current panel's parts?") != QMessageBox.Yes: return
        path, _ = QFileDialog.getOpenFileName(self, "Import panel", "", "Images (*.png *.jpg *.jpeg)")
        if not path: return
        im = Image.open(path).convert("RGBA")
        self.load(np.array(Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")))
    def load(self, rgb):
        self.rgb, self.state, self.source = rgb, None, None
        self.char = self.blank("character"); self.char["mask"][:] = True
        self.parts, self.history, self.redos = [self.blank("body", True)], [], []
        self.canvas.fit(); self.refresh(0); self.info.setText("Click Isolate character, then Add part.")
    def refresh(self, row):
        self.list.blockSignals(True); self.list.clear()
        for p in self.parts:
            item = QListWidgetItem(p["name"]); item.setFlags(item.flags() | Qt.ItemIsEditable); self.list.addItem(item)
        self.list.setCurrentRow(row); self.list.blockSignals(False); self.draw()
    def rename(self, item): self.parts[self.list.row(item)]["name"] = item.text()
    def row(self): return max(self.list.currentRow(), 0)
    def add(self):
        if self.rgb is None: return
        name, ok = QInputDialog.getText(self, "New part", "Name (for example left arm):")
        if ok and name:
            self.parts.insert(0, self.blank(name)); self.mode.setCurrentIndex(1); self.refresh(0)
    def split(self):
        """A new part that can only take pixels from the selected one."""
        if self.rgb is None: return
        row, parent = self.row(), self.parts[self.row()]
        if parent["body"] or not parent["mask"].any():
            return self.info.setText("Select a part that already has a mask, then split it.")
        name, ok = QInputDialog.getText(self, "Split part", "Name of the new piece:", text=f"{parent['name']} piece")
        if ok and name:
            child = self.blank(name); child["within"], child["copy"] = parent, parent["copy"]
            self.parts.insert(row, child); self.mode.setCurrentIndex(1); self.tool.setCurrentIndex(2); self.refresh(row)
            self.info.setText(f"Circle a piece of {parent['name']}. Anything outside it is ignored.")
    def duplicate(self):
        """An independent copy: it may overlap other layers, so each can be trimmed differently."""
        if self.rgb is None: return
        row, p = self.row(), self.parts[self.row()]
        new = self.blank(f"{p['name']} copy")
        new.update(copy=True, mask=self.visible()[row], fill=p["fill"].copy(), paint=p["paint"].copy())
        self.parts.insert(row, new); self.mode.setCurrentIndex(1); self.refresh(row)
        self.info.setText("Copied. Erase what this layer shouldn't keep (Option-drag, or Option-lasso).")
    def limit(self, p):
        parent = p["within"]
        return self.char["mask"] if parent is None else parent["mask"] & self.limit(parent)
    def delete(self):
        if self.rgb is not None and not self.parts[self.row()]["body"]:
            row = self.row(); del self.parts[row]; self.refresh(min(row, len(self.parts) - 1))
    def shift(self, step):
        if self.rgb is None: return
        row, to = self.row(), self.row() + step
        if not 0 <= to < len(self.parts):
            return self.info.setText("That layer is already at the end. Add more parts to reorder.")
        self.parts.insert(to, self.parts.pop(row)); self.refresh(to)
        self.info.setText(f"Moved {self.parts[to]['name']} to position {to + 1} of {len(self.parts)}.")
    def visible(self):
        """Each layer's own pixels: pieces come out of their parent, then parts in front win overlaps."""
        areas = {id(p): p["mask"] & self.limit(p) for p in self.parts if not p["body"]}
        for p in self.parts:
            piece, parent = areas.get(id(p)), p["within"]
            while parent is not None:
                if id(parent) in areas: areas[id(parent)] = areas[id(parent)] & ~piece
                parent = parent["within"]
        claimed = np.zeros(self.rgb.shape[:2], bool)
        for a in areas.values(): claimed |= a  # copies count, so body is only what no layer holds
        taken, out = np.zeros_like(claimed), []
        for p in self.parts:
            own = self.char["mask"] & ~claimed if p["body"] else areas[id(p)] if p["copy"] else areas[id(p)] & ~taken
            if not p["copy"]: taken |= own
            out.append(own)
        return out
    def covered(self, n, owns):
        """Where layers in front hide layer n's likely continuation."""
        front = np.logical_or.reduce([np.zeros_like(owns[n])] + owns[:n])
        r = self.reach.value()
        return front & cv2.dilate(owns[n].astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*r+1, 2*r+1))).astype(bool)
    def layers(self):
        return [(p["name"], core.render(self.rgb, own, p["fill"], p["paint"])) for p, own in zip(self.parts, self.visible())]

    # filling
    def filled(self, p, own, area):
        area = area & ~own
        new = p["paint"].copy(); new[area] = core.paint(self.rgb, own, area, self.color)[area]
        return {"fill": p["fill"] | area, "paint": new}
    def autofill(self):
        if self.rgb is None: return
        owns = self.visible()
        steps = [(p, self.filled(p, owns[n], self.covered(n, owns))) for n, p in enumerate(self.parts) if owns[n].any()]
        self.change(steps); self.view.setCurrentIndex(2)
        self.info.setText("Gaps filled under front layers. Select a front part and use Nudge to check.")
    def pick(self):
        c = QColorDialog.getColor(Qt.white, self)
        if c.isValid():
            self.color = (c.red(), c.green(), c.blue()); self.refill()
    def surround(self): self.color = None; self.refill()
    def refill(self):
        if self.rgb is None: return
        n, owns = self.row(), self.visible(); p = self.parts[n]
        if p["fill"].any() and owns[n].any(): self.change([(p, self.filled(p, owns[n], p["fill"]))])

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
            self.change([(self.char, {"mask": m})]); self.mode.setCurrentIndex(0)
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
            self.change([(part, {"mask": m & self.char["mask"]})])
            self.info.setText("Fix it with any tool: Shift adds, Option removes.")
        self.run(work, done, "Selecting...")

    # editing
    def change(self, steps):
        self.history.append([(t, {k: t[k] for k in new}) for t, new in steps]); self.redos = []
        for t, new in steps: t.update(new)
        self.draw()
    def swap(self, source, dest):
        if not source: return
        steps = source.pop(); dest.append([(t, {k: t[k] for k in old}) for t, old in steps])
        for t, old in steps: t.update(old)
        self.draw()
    def undo(self): self.swap(getattr(self, "history", []), getattr(self, "redos", []))
    def redo(self): self.swap(getattr(self, "redos", []), getattr(self, "history", []))
    def clear(self):
        if self.rgb is None or self.mode.currentIndex() == 0: return
        key = "fill" if self.mode.currentIndex() == 2 else "mask"
        self.change([(self.parts[self.row()], {key: np.zeros_like(self.char["mask"])})])
    def radius(self): return max(1, round(self.size.value() / self.canvas.zoom))
    def click(self, x, y, positive, press):
        if self.rgb is None: return
        if not press:
            if self.stroke: self.stroke.append((x, y)); self.draw()
            return
        p, mode, tool = self.parts[self.row()], self.mode.currentIndex(), self.tool.currentIndex()
        if mode == 1 and p["body"]:
            return self.info.setText("Body is the leftover. Add or select a part first.")
        if tool == 4:
            if mode != 2: return self.info.setText("The stamp works in Paint hidden fill mode.")
            if not positive:
                self.source = (x, y); return self.info.setText("Stamp source set. Now drag where to paint.")
            if self.source is None: return self.info.setText("Option-click first to choose what to copy.")
            self.offset = self.source[0] - x, self.source[1] - y
        if tool == 3:
            target = self.char if mode == 0 else p
            area = core.wand(self.rgb, x, y)
            if mode == 2:
                own = self.visible()[self.row()]
                return self.change([(p, self.filled(p, own, area) if positive else {"fill": p["fill"] & ~area})])
            return self.change([(target, {"mask": target["mask"] | area if positive else target["mask"] & ~area})])
        if tool == 0 and mode == 1 and not p["mask"].any(): return self.select(p, x, y)
        self.stroke, self.adding = [(x, y)], positive; self.draw()
    def area(self, stroke, lasso):
        a = np.zeros(self.rgb.shape[:2], np.uint8); pts = np.array(stroke, np.int32)
        if lasso: cv2.fillPoly(a, [pts], 1)
        else:
            cv2.polylines(a, [pts], False, 1, 2 * self.radius()); cv2.circle(a, stroke[0], self.radius(), 1, -1)
        return a.astype(bool)
    def release(self):
        if not self.stroke: return
        stroke, self.stroke = self.stroke, None
        mode, tool = self.mode.currentIndex(), self.tool.currentIndex()
        p = self.char if mode == 0 else self.parts[self.row()]
        area = self.area(stroke, tool == 2)
        if mode != 2:
            if tool == 0: new = core.smart_fill(self.rgb, p["mask"], stroke, self.radius(), self.adding)
            else: new = p["mask"] | area if self.adding else p["mask"] & ~area
            return self.change([(p, {"mask": new})])
        own = self.visible()[self.row()]
        if not self.adding: return self.change([(p, {"fill": p["fill"] & ~area})])
        if tool != 4: return self.change([(p, self.filled(p, own, area))])
        ys, xs = np.nonzero(area & ~own); h, w = own.shape; dx, dy = self.offset
        new = p["paint"].copy(); new[ys, xs] = self.rgb[np.clip(ys + dy, 0, h - 1), np.clip(xs + dx, 0, w - 1)]
        self.change([(p, {"fill": p["fill"] | (area & ~own), "paint": new})])

    def draw(self):
        if self.rgb is None: return
        mode, view, row = self.mode.currentIndex(), self.view.currentIndex(), self.row()
        if view == 0:
            img = self.rgb.copy(); owns = self.visible()
            m = self.char["mask"] if mode == 0 else owns[row]
            if mode == 2:  # blue: probably needs fill; then show the fill itself
                need = self.covered(row, owns) & ~self.parts[row]["fill"]
                img[need] = img[need] // 2 + np.array([0, 60, 127], np.uint8)
                f = self.parts[row]["fill"]; img[f] = self.parts[row]["paint"][f]
            img[m] = img[m] // 2 + np.array([0, 127, 60], np.uint8)
        else:
            img = np.full_like(self.rgb, 110); layers = self.layers()
            for n in reversed(range(len(layers))) if view == 2 else [row]:
                rgba = layers[n][1]
                if view == 2 and n == row and self.nudge.value(): rgba = np.roll(rgba, self.nudge.value(), axis=1)
                on = rgba[..., 3] > 0; img[on] = rgba[..., :3][on]
        if self.stroke:
            cv2.polylines(img, [np.array(self.stroke, np.int32)], False, (255, 230, 0) if self.adding else (255, 40, 40),
                          2 if self.tool.currentIndex() == 2 else 2 * self.radius())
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
