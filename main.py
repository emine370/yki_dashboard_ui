from PyQt5.QtWidgets import QApplication
from ui.dashboard import SimpleDashboard
import sys

if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = SimpleDashboard()
    win.show()
    sys.exit(app.exec_())
