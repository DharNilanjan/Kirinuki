import os
os.environ["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"
import shutil, sys, tempfile
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
from PySide6.QtCore import Qt, QThread, QTimer, Signal, QEvent
from PySide6.QtGui import QImage, QPixmap, QShortcut, QKeySequence
from PySide6.QtWidgets import *
import core
from core import pack, unpack

class Cancelled(Exception): pass

class Job(QThread):
    progress = Signal(int, int)
    def __init__(self, fn):
        super().__init__(); self.fn, self.error, self.result = fn, None, None; self.setStackSize(16 * 1024 * 1024)
    def tick(self, i, n):
        if self.isInterruptionRequested(): raise Cancelled()
        self.progress.emit(i, n)
    def run(self):
        try: self.result = self.fn(self.tick)
        except Exception as e: self.error = e

class Canvas(QLabel):
    def __init__(self, app):
        super().__init__(); self.app, self.size_px = app, None
        self.fit(); self.setAlignment(Qt.AlignCenter); self.setMinimumSize(800, 450)
    def fit(self): self.zoom, self.center, self.off = 1.0, None, (0, 0)
    def show_rgb(self, img):
        h, w, _ = img.shape
        cw, ch = max(1, round(w / self.zoom)), max(1, round(h / self.zoom))
        cx, cy = self.center or (w / 2, h / 2)
        x, y = int(min(max(cx - cw / 2, 0), w - cw)), int(min(max(cy - ch / 2, 0), h - ch))
        self.center, self.off, self.size_px, self.full = (x + cw / 2, y + ch / 2), (x, y), (cw, ch), (w, h)
        img = np.ascontiguousarray(img[y:y+ch, x:x+cw])
        q = QImage(img.data, cw, ch, 3 * cw, QImage.Format_RGB888)
        self.setPixmap(QPixmap.fromImage(q).scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
    def locate(self, pos):
        """Position within the shown picture, 0..1 on each axis."""
        pm = self.pixmap()
        s, t = pm.width() / pm.devicePixelRatio(), pm.height() / pm.devicePixelRatio()
        return (pos.x() - (self.width() - s) / 2) / s, (pos.y() - (self.height() - t) / 2) / t
    def zoom_at(self, factor, pos):
        if not self.size_px: return
        fx, fy = self.locate(pos); (x, y), (cw, ch) = self.off, self.size_px
        px, py = x + fx * cw, y + fy * ch
        old, self.zoom = self.zoom, min(max(self.zoom * factor, 1.0), 16.0)
        k = old / self.zoom
        self.center = px + (0.5 - fx) * cw * k, py + (0.5 - fy) * ch * k
        self.show_rgb(self.app.picture)
    def event(self, e):
        if e.type() == QEvent.NativeGesture and e.gestureType() == Qt.ZoomNativeGesture:
            self.zoom_at(1 + e.value(), e.position()); return True
        return super().event(e)
    def wheelEvent(self, e):
        if not self.size_px: return
        d = e.angleDelta()
        if e.modifiers() & Qt.ControlModifier:  # Cmd on macOS
            return self.zoom_at(1.0015 ** d.y(), e.position())
        self.center = self.center[0] - d.x() / self.zoom, self.center[1] - d.y() / self.zoom
        self.show_rgb(self.app.picture)
    def mouse(self, e, press):
        if not self.size_px or self.pixmap().isNull(): return
        fx, fy = self.locate(e.position())
        if 0 <= fx < 1 and 0 <= fy < 1:
            x, y = int(self.off[0] + fx * self.size_px[0]), int(self.off[1] + fy * self.size_px[1])
            erase = bool(e.buttons() & Qt.RightButton or e.modifiers() & Qt.AltModifier)  # Alt is Option on macOS
            self.app.click(x, y, not erase or bool(e.modifiers() & Qt.ShiftModifier), press)
    def mousePressEvent(self, e): self.mouse(e, True)
    def mouseMoveEvent(self, e):
        if e.buttons(): self.mouse(e, False)
    def mouseReleaseEvent(self, e): self.app.release()

class App(QWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle("Kirinuki"); self.setAcceptDrops(True)
        self.predictor = self.detector = self.tmp = self.job = self.stroke = None
        self.frames, self.history, self.redos = [], [], []
        self.canvas, self.info, self.bar = Canvas(self), QLabel("Import a clip to start."), QProgressBar()
        self.slider = QSlider(Qt.Horizontal); self.slider.valueChanged.connect(self.draw)
        self.view = QComboBox(); self.view.addItems(["Mask overlay", "Original", "Cutout"])
        self.view.currentIndexChanged.connect(self.draw)
        self.size = QSpinBox(); self.size.setRange(2, 60); self.size.setValue(10); self.size.setPrefix("Brush ")
        self.collect = QCheckBox("Save my corrections"); self.collect.setChecked(True)
        self.timer = QTimer(self); self.timer.timeout.connect(
            lambda: self.slider.setValue((self.slider.value() + 1) % len(self.frames)))
        layout = QVBoxLayout(self); layout.addWidget(self.canvas, 1)
        for w in (self.slider, self.info, self.bar): layout.addWidget(w)
        self.buttons = {}
        rows = [[("Import", self.pick), ("Detect characters", self.detect), ("Confirm and process", self.process),
                 ("Back to selection", self.back), ("Cancel", self.cancel)],
                [("Play / pause", self.play), ("Undo", self.undo), ("Redo", self.redo), ("Reset frame", self.reset),
                 ("Propagate fixes", self.propagate), ("Keep", self.keep), ("Revert", self.revert)],
                [("Export ProRes", lambda: self.export(False)), ("Export PNGs", lambda: self.export(True)),
                 ("New project", self.new), ("Delete saved corrections", self.delete)]]
        for n, items in enumerate(rows):
            row = QHBoxLayout(); layout.addLayout(row)
            for name, fn in items:
                b = QPushButton(name); b.clicked.connect(fn); row.addWidget(b); self.buttons[name] = b
            if n == 1: row.addWidget(self.view); row.addWidget(self.size)
        self.part = QCheckBox("Select a part (eye, hand...) instead of a whole character")
        self.hole = QCheckBox("Remove the selection and keep everything else (makes a hole)")
        self.part.toggled.connect(lambda _: self.state_name in ("select", "review") and self.back())
        self.hole.toggled.connect(self.draw)
        more = self.buttons["Add another part"] = QPushButton("Add another part")
        more.clicked.connect(self.add_part)
        self.smart = QCheckBox("Smart brush (fills the shape you paint over)"); self.smart.setChecked(True)
        self.fine = QCheckBox("Refine hair edges (whole characters only)")
        self.fine.toggled.connect(self.refine_all)
        for w in (self.fine, self.smart, self.part, self.hole, more, self.collect): layout.addWidget(w)
        QShortcut(QKeySequence.Redo, self, self.redo)
        for key, f in ((QKeySequence.ZoomIn, 1.5), (QKeySequence.ZoomOut, 1 / 1.5), (QKeySequence("Ctrl+0"), 0)):
            QShortcut(key, self, lambda f=f: self.canvas.zoom_at(f, self.canvas.rect().center()))
        QShortcut(QKeySequence.Undo, self, self.undo)
        self.new()

    def stage(self, name):
        self.state_name = name
        always = ["Import", "New project", "Delete saved corrections"]
        on = {"empty": always, "select": always + ["Detect characters", "Confirm and process", "Undo", "Redo"],
              "review": always + ["Back to selection", "Play / pause", "Undo", "Redo", "Reset frame", "Propagate fixes",
                                  "Export ProRes", "Export PNGs", "Add another part"],
              "pending": ["Play / pause", "Keep", "Revert"], "busy": ["Cancel"]}[name]
        for k, b in self.buttons.items(): b.setEnabled(k in on)
        self.slider.setEnabled(name not in ("empty", "busy")); self.bar.setVisible(name == "busy")

    def run(self, fn, done, fallback, message):
        self.timer.stop(); self.stage("busy"); self.info.setText(message); self.bar.setRange(0, 0)
        job = self.job = Job(fn)
        def progress(i, n):
            self.bar.setRange(0, n); self.bar.setValue(i); self.info.setText(f"{message} {i}/{n}")
        def finished():
            if job.error:
                fallback()
                self.info.setText("Cancelled.")
                if not isinstance(job.error, Cancelled):
                    self.info.setText("Failed."); QMessageBox.critical(self, "Error", str(job.error))
            else: done(job.result)
        job.progress.connect(progress); job.finished.connect(finished); job.start()

    def cancel(self):
        if self.job: self.job.requestInterruption()

    # import
    def new(self):
        self.timer.stop(); self.fine.setChecked(False)
        if self.tmp: self.tmp.cleanup()
        self.tmp, self.frames, self.masks, self.kept = None, [], {}, {}
        self.canvas.clear(); self.canvas.size_px = None; self.canvas.fit()
        self.canvas.setText("Drop an MP4 or MOV here, or choose Import (max 20 s)")
        self.info.setText("Import a clip to start."); self.stage("empty")
    def pick(self):
        p, _ = QFileDialog.getOpenFileName(self, "Import clip", "", "Video (*.mp4 *.mov)")
        if p: self.open(p)
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
    def dropEvent(self, e):
        if self.state_name != "busy": self.open(e.mimeData().urls()[0].toLocalFile())
    def open(self, path, after=None):
        self.new(); self.tmp = tempfile.TemporaryDirectory(); self.work = Path(self.tmp.name)
        try:  # keep our own copy so a project can be saved even if the original moves
            path = shutil.copy(path, self.work / ("source" + Path(path).suffix.lower()))
        except OSError as err:
            return QMessageBox.critical(self, "Could not open clip", str(err))
        def work(tick):
            frames, fps, sec = core.load(path, self.work)
            return frames, fps, sec, core.cuts(frames)
        def done(r):
            self.frames, self.fps, sec, self.cuts = r
            w, h = Image.open(self.frames[0]).size
            a, b = map(int, self.fps.split("/"))
            self.meta = f"{w}x{h}, {a/b:.3f} fps, {sec:.1f} s, {len(self.cuts)-1} shot(s)"
            self.slider.setRange(0, len(self.frames) - 1); self.slider.setValue(0); self.back(); after() if after else self.detect()
        self.run(work, done, self.new, "Reading video...")

    # selection
    def rgb(self, i):
        if getattr(self, "cached", (None,))[0] != self.frames[i]:
            self.cached = self.frames[i], np.array(Image.open(self.frames[i]).convert("RGB"))
        return self.cached[1].copy()
    def back(self):
        self.timer.stop(); self.masks, self.points, self.regions, self.seed = {}, [], None, None
        self.history, self.redos, self.before, self.fixed, self.stroke = [], [], {}, set(), None
        self.stage("select")
        self.info.setText(f"{self.meta}. Pick a clear frame, click a character (right-click excludes), then confirm.")
        self.draw()
    def models(self):
        if self.predictor is None:
            import torch
            from rembg import new_session
            from sam2.sam2_video_predictor import SAM2VideoPredictor
            device = "mps" if torch.backends.mps.is_available() and not os.environ.get("AMV_CPU") else "cpu"
            print("SAM 2 running on", device)
            self.detector = new_session("isnet-anime")
            self.predictor = SAM2VideoPredictor.from_pretrained(core.MODEL, device=device)
    def detect(self):
        i = self.slider.value()
        def work(tick):
            self.models()
            from rembg import remove
            from scipy import ndimage
            alpha = remove(Image.fromarray(self.rgb(i)), session=self.detector, only_mask=True)
            labels, n = ndimage.label(np.array(alpha) > 127)
            for k in range(1, n + 1):
                if (labels == k).sum() < labels.size * 0.005: labels[labels == k] = 0
            return labels
        def done(labels):
            self.masks, self.points, self.seed = {}, [], None
            self.regions = (i, labels); self.stage("select"); self.draw()
            self.info.setText("Click a coloured character. If none is right, click it anyway to select by points.")
        self.run(work, done, lambda: self.stage("select"), "Loading models and detecting...")
    def shot(self, i):
        k = max(n for n, c in enumerate(self.cuts[:-1]) if c <= i)
        return self.cuts[k], self.cuts[k + 1]
    def tracker(self, i):
        """SAM 2 state for this shot only, which bounds memory and stops tracking at cuts."""
        self.models()
        start, end = self.shot(i)
        d = self.work / f"shot{start}"
        if not d.exists():
            d.mkdir()
            for n in range(start, end): os.symlink(self.work / "jpg" / f"{n:05d}.jpg", d / f"{n-start:05d}.jpg")
        if getattr(self, "loaded", None) != d:
            self.sam = self.predictor.init_state(str(d), offload_video_to_cpu=True, offload_state_to_cpu=False)
            self.loaded, self.start = d, start

    def click(self, x, y, positive, press):
        i = self.slider.value()
        if not press and self.stroke:
            self.stroke.append((x, y)); return self.draw()
        if press and (self.state_name == "review" or
                      (self.state_name == "select" and i == self.seed and i in self.masks)):
            self.stroke, self.adding = [(x, y)], positive; return self.draw()
        if self.state_name == "select" and press:
            self.history, self.redos = [], []
            if i != self.seed: self.points, self.masks, self.seed = [], {}, i
            label = 0
            if not self.part.isChecked() and self.regions and self.regions[0] == i: label = self.regions[1][y, x]
            first = not self.points
            self.points.append((x, y, int(positive)))
            if first and positive and label:
                self.masks = {i: pack(self.regions[1] == label)}; self.draw(); self.info.setText("Brush to add or erase (pinch to zoom), then confirm."); return
            pts = list(self.points)
            def work(tick):
                self.tracker(i); self.predictor.reset_state(self.sam)
                _, _, logits = self.predictor.add_new_points_or_box(self.sam, i - self.start, 1,
                    points=np.array([p[:2] for p in pts], np.float32), labels=np.array([p[2] for p in pts]))
                return pack((logits[0, 0] > 0).cpu().numpy())
            def done(m):
                self.masks = {i: m}; self.stage("select"); self.draw()
                self.info.setText("Check the Cutout view, brush to add or erase, then confirm.")
            self.run(work, done, lambda: self.stage("select"), "Segmenting...")

    # tracking
    def track(self, seeds, tick):
        self.tracker(self.seed); self.predictor.reset_state(self.sam)
        for i, m in seeds.items(): self.predictor.add_new_mask(self.sam, i - self.start, 1, unpack(m))
        out, (a, b) = {}, self.shot(self.seed)
        for reverse in (False, True):
            for idx, _, logits in self.predictor.propagate_in_video(
                    self.sam, start_frame_idx=min(seeds) - self.start, reverse=reverse):
                out[idx + self.start] = pack((logits[0, 0] > 0).cpu().numpy()); tick(len(out), b - a)
        out.update(seeds)  # the user's frames stay exactly as drawn
        return out
    def process(self):
        if self.seed not in self.masks or not unpack(self.masks[self.seed]).any():
            return QMessageBox.information(self, "Select a character", "Click a character first.")
        seeds = {self.seed: self.masks[self.seed]}
        def done(out):
            self.masks, self.history, self.redos, self.before, self.fixed = out, [], [], {}, set()
            self.fine.setChecked(False); self.stage("review")
            self.info.setText("Review it. Left-drag adds, right-drag erases, pinch to zoom."
                              + (" Only the selected shot was cut; other shots are transparent." if len(self.cuts) > 2 else ""))
            self.draw()
        self.run(lambda t: self.track(seeds, t), done, lambda: self.stage("select"), "Cutting frames")
    def propagate(self):
        a, b = self.shot(self.seed)
        fixes = {i: self.masks[i] for i in self.fixed | {self.seed} if a <= i < b}
        old = dict(self.masks)
        def done(out):
            self.old = old; self.masks = {**old, **out}; self.stage("pending"); self.draw()
            self.info.setText("Scrub through the update, then Keep or Revert.")
        self.run(lambda t: self.track(fixes, t), done, lambda: self.stage("review"), "Propagating")
    def keep(self): self.stage("review")
    def revert(self): self.masks = self.old; self.stage("review"); self.draw()
    def radius(self): return max(1, round(self.size.value() / self.canvas.zoom))
    def release(self):
        if not self.stroke: return
        stroke, self.stroke = self.stroke, None
        i = self.slider.value(); rgb = self.rgb(i)
        m = unpack(self.masks[i]) if i in self.masks else np.zeros(rgb.shape[:2], bool)
        if self.smart.isChecked():
            new = core.smart_fill(rgb, m, stroke, self.radius(), self.adding)
        else:
            new = m.astype(np.uint8)
            cv2.polylines(new, [np.array(stroke, np.int32)], False, int(self.adding), 2 * self.radius())
            cv2.circle(new, stroke[0], self.radius(), int(self.adding), -1)
            new = new.astype(bool)
        step = (i, pack(m), pack(new), i in self.fixed)
        self.history.append(step); self.redos = []; self.apply(step, False)
    def apply(self, step, undoing):
        i, old, new, was_fixed = step
        self.masks[i] = old if undoing else new
        if self.state_name == "review":
            if not undoing: self.before.setdefault(i, old); self.fixed.add(i)
            elif not was_fixed: self.fixed.discard(i); self.before.pop(i, None)
        self.slider.setValue(i); self.draw()
    def undo(self):
        if self.state_name in ("select", "review") and self.history:
            step = self.history.pop(); self.redos.append(step); self.apply(step, True)
    def redo(self):
        if self.state_name in ("select", "review") and self.redos:
            step = self.redos.pop(); self.history.append(step); self.apply(step, False)
    def reset(self):
        i = self.slider.value()
        if i in self.before:
            self.masks[i] = self.before.pop(i); self.fixed.discard(i)
            self.history = [h for h in self.history if h[0] != i]; self.draw()

    def play(self):
        if self.timer.isActive(): return self.timer.stop()
        a, b = map(int, self.fps.split("/")); self.timer.start(int(1000 * b / a))
    def draw(self):
        if not self.frames: return
        i = self.slider.value(); img = self.rgb(i); mode = self.view.currentText()
        parts = [unpack(d[i]) for d in (self.kept, self.masks) if i in d]
        m = np.logical_or.reduce(parts) if parts else None
        alpha = None
        if m is not None and self.fine.isChecked() and self.state_name == "review":
            alpha = self.soft(i, m); m = alpha > 127
        if mode == "Cutout" and self.hole.isChecked():
            alpha = None if alpha is None else 255 - alpha
            m = ~m if m is not None else np.ones(img.shape[:2], bool)
        if mode == "Cutout":
            y, x = np.indices(img.shape[:2])
            bg = np.where(((x // 16 + y // 16) % 2)[..., None], 90, 140).astype(np.uint8)
            k = m[..., None].astype(np.float32) if m is not None else 0.0
            if alpha is not None: k = alpha[..., None] / 255
            img = (img * k + bg * (1 - k)).astype(np.uint8)
        elif mode == "Mask overlay":
            if m is not None: img[m] = img[m] // 2 + np.array([0, 127, 60], np.uint8)
            elif not self.part.isChecked() and self.state_name == "select" and self.regions and self.regions[0] == i:
                colors = np.array([[0,0,0],[255,0,120],[0,200,255],[255,200,0],[120,255,0]])
                lab = self.regions[1]; on = lab > 0
                img[on] = (img[on] // 2 + colors[(lab[on] - 1) % 4 + 1] // 2).astype(np.uint8)
        if self.stroke:
            cv2.polylines(img, [np.array(self.stroke, np.int32)], False,
                          (255, 230, 0) if self.adding else (255, 40, 40), 2 * self.radius())
        self.picture = img
        self.canvas.show_rgb(img)

    # parts
    def combined(self):
        """Finished parts plus the one being edited."""
        out = dict(self.kept)
        for i, m in self.masks.items():
            out[i] = pack(unpack(m) | unpack(out[i])) if i in out else m
        return out
    def add_part(self):
        if self.collect.isChecked(): core.save_feedback(self.frames, self.before, self.masks, self.points)
        self.kept = self.combined(); self.part.setChecked(True); self.back()
        self.info.setText("Part kept. Click the next one, then confirm.")

    # edge refinement
    def refine_all(self, on):
        if not on: return self.draw()
        if self.state_name != "review" or self.part.isChecked() or self.kept:
            self.info.setText("Cut out a whole character first, then tick Refine.")
            return self.fine.setChecked(False)
        folder = self.work / "det"; folder.mkdir(exist_ok=True)
        todo = [i for i in self.masks if not (folder / f"{i}.png").exists()]
        def work(tick):
            from rembg import remove
            for n, i in enumerate(todo):
                alpha = remove(Image.fromarray(self.rgb(i)), session=self.detector, only_mask=True)
                alpha.save(folder / f"{i}.png"); tick(n + 1, len(todo))
        def done(_):
            self.stage("review"); self.draw(); self.info.setText("Edges refined. Compare in the Cutout view.")
        def failed():
            self.fine.setChecked(False); self.stage("review")
        self.run(work, done, failed, "Refining edges")
    def soft(self, i, m):
        f = self.work / "det" / f"{i}.png"
        if not f.exists(): return m.astype(np.uint8) * 255
        old = unpack(self.before[i]) if i in self.before else None
        return core.refine(m, np.array(Image.open(f)), old)

    # export and feedback
    def export(self, sequence):
        if sequence:
            parent = QFileDialog.getExistingDirectory(self, "Choose where to create the PNG folder")
            if not parent: return
            name, ok = QInputDialog.getText(self, "Folder name", "Folder name:", text="cutout_png")
            if not ok or not name: return
            out = Path(parent) / name
        else:
            p, _ = QFileDialog.getSaveFileName(self, "Export", "cutout.mov", "QuickTime (*.mov)")
            if not p: return
            out = Path(p)
            if out.suffix.lower() != ".mov":
                out = Path(p + ".mov")
                if out.exists(): return QMessageBox.warning(self, "File exists", f"{out.name} already exists.")
        collect = self.collect.isChecked()
        masks, hole = self.combined(), self.hole.isChecked()
        soft = self.soft if self.fine.isChecked() and not self.kept else None
        def work(tick):
            core.export(self.frames, masks, self.fps, out, sequence, tick, hole, soft)
            if collect: core.save_feedback(self.frames, self.before, self.masks, self.points)
        def done(_):
            self.stage("review"); self.info.setText(f"Exported to {out}. Choose New project for the next clip.")
        self.run(work, done, lambda: self.stage("review"), "Exporting")
    def delete(self):
        if QMessageBox.question(self, "Delete", "Delete all saved corrections?") == QMessageBox.Yes:
            shutil.rmtree(core.DATA, ignore_errors=True)
    def closeEvent(self, e):
        if self.job and self.job.isRunning():
            self.cancel(); self.job.wait()
        if self.tmp: self.tmp.cleanup()

if __name__ == "__main__":
    q = QApplication(sys.argv); q.setStyle("Fusion"); q.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    w = App(); w.show(); sys.exit(q.exec())
