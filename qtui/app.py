"""Qt 앱 시작: python main.py [프로젝트.bvepost]"""
import sys

from PySide6.QtWidgets import QApplication

from qtui.main_window import APP_NAME, MainWindow


def main(argv=None):
    argv = sys.argv if argv is None else argv
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    window = MainWindow()
    if len(argv) > 1:
        window.open_path(argv[1])
    window.show()
    return app.exec()
