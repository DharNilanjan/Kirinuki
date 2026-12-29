import sys
from PySide6.QtCore import Qt
from PySide6.QtWidgets import *
from app import App
from manga import Manga
import projects

class Main(QStackedWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle("Kirinuki"); self.screens = {}
        menu = QWidget(); box = QVBoxLayout(menu); box.addStretch()
        for text, cls in [("AMV scene masking\nImport a video clip, get a transparent cutout", App),
                          ("Manga animation\nImport a panel, get a layered PSD", Manga)]:
            b = QPushButton(text); b.setMinimumSize(420, 90); b.clicked.connect(lambda _, c=cls: self.go(c))
            box.addWidget(b, alignment=Qt.AlignCenter)
        saved = QPushButton("Saved projects"); saved.setMinimumSize(420, 50); saved.clicked.connect(self.browse)
        box.addWidget(saved, alignment=Qt.AlignCenter)
        box.addStretch(); self.addWidget(menu)
        self.saved = QWidget(); box = QVBoxLayout(self.saved); self.files = QListWidget()
        self.files.itemDoubleClicked.connect(self.reopen)
        box.addWidget(QLabel("Saved projects")); box.addWidget(self.files)
        for name, fn in (("Open", self.reopen), ("Delete", self.delete), ("Main menu", lambda: self.setCurrentIndex(0))):
            b = QPushButton(name); b.clicked.connect(fn); box.addWidget(b)
        self.addWidget(self.saved)

    def browse(self):
        self.files.clear()
        self.files.addItems(sorted(p.stem for p in projects.FOLDER.glob("*.npz")))
        self.setCurrentWidget(self.saved)
    def chosen(self):
        item = self.files.currentItem()
        return projects.FOLDER / f"{item.text()}.npz" if item else None
    def reopen(self):
        path = self.chosen()
        if not path: return
        try:
            meta, z = projects.read(path)
            cls, load = (Manga, projects.load_manga) if meta["mode"] == "manga" else (App, projects.load_amv)
            busy = cls in self.screens
            if busy and QMessageBox.question(self, "Open", "Replace the work open in that mode?") != QMessageBox.Yes: return
            self.go(cls); load(self.screens[cls][1], meta, z)
        except Exception as e:
            QMessageBox.critical(self, "Could not open project", str(e))
    def delete(self):
        path = self.chosen()
        if path and QMessageBox.question(self, "Delete", f"Delete {path.stem}?") == QMessageBox.Yes:
            path.unlink(); self.browse()
    def save(self, screen):
        name, ok = QInputDialog.getText(self, "Save project", "Project name:")
        name = name.strip().replace("/", "-")
        if not ok or not name: return
        path = projects.FOLDER / f"{name}.npz"
        if path.exists() and QMessageBox.question(self, "Save", f"Overwrite {name}?") != QMessageBox.Yes: return
        try:
            (projects.save_manga if isinstance(screen, Manga) else projects.save_amv)(screen, path)
            screen.info.setText(f"Saved project {name}.")
        except Exception as e:
            QMessageBox.critical(self, "Save failed", str(e))
    def go(self, cls):
        if cls not in self.screens:  # kept in memory, so switching never loses work
            page = QWidget(); box = QVBoxLayout(page); back = QPushButton("Main menu")
            back.clicked.connect(lambda: self.setCurrentIndex(0))
            screen = cls(); store = QPushButton("Save project"); store.clicked.connect(lambda: self.save(screen))
            top = QHBoxLayout(); top.addWidget(back); top.addWidget(store); top.addStretch()
            box.addLayout(top); box.addWidget(screen)
            self.screens[cls] = page, screen; self.addWidget(page)
        self.setCurrentWidget(self.screens[cls][0])
    def closeEvent(self, e):
        for _, screen in self.screens.values():
            if isinstance(screen, App): screen.close()
            elif screen.job: screen.job.wait()

if __name__ == "__main__":
    q = QApplication(sys.argv); q.setStyle("Fusion"); q.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    w = Main(); w.resize(1200, 850); w.show(); sys.exit(q.exec())
