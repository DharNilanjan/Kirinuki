import sys
from PySide6.QtCore import Qt
from PySide6.QtWidgets import *
from app import App
from manga import Manga

class Main(QStackedWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle("AMV Cutout"); self.screens = {}
        menu = QWidget(); box = QVBoxLayout(menu); box.addStretch()
        for text, cls in [("AMV scene masking\nImport a video clip, get a transparent cutout", App),
                          ("Manga animation\nImport a panel, get a layered PSD", Manga)]:
            b = QPushButton(text); b.setMinimumSize(420, 90); b.clicked.connect(lambda _, c=cls: self.go(c))
            box.addWidget(b, alignment=Qt.AlignCenter)
        box.addStretch(); self.addWidget(menu)
    def go(self, cls):
        if cls not in self.screens:  # kept in memory, so switching never loses work
            page = QWidget(); box = QVBoxLayout(page); back = QPushButton("Main menu")
            back.clicked.connect(lambda: self.setCurrentIndex(0))
            box.addWidget(back, alignment=Qt.AlignLeft); screen = cls(); box.addWidget(screen)
            self.screens[cls] = page, screen; self.addWidget(page)
        self.setCurrentWidget(self.screens[cls][0])
    def closeEvent(self, e):
        for _, screen in self.screens.values():
            if isinstance(screen, App): screen.close()
            elif screen.job: screen.job.wait()

if __name__ == "__main__":
    q = QApplication(sys.argv); q.setStyle("Fusion"); q.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    w = Main(); w.resize(1200, 850); w.show(); sys.exit(q.exec())
