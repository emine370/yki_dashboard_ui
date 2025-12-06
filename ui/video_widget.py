# ui/video_widget.py

from PyQt5.QtWidgets import QLabel
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QPixmap, QPainter, QPen, QColor

class VideoWidget(QLabel):
    """Video akışını ve nişangahı gösteren widget"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 240)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet("""
            QLabel {
                background-color: #1a1a1a;
                border: 2px solid #4a90e2;
                border-radius: 8px;
                color: #ffffff;
            }
        """)
        self.setText("📹 Video burada görünecek")

    def display_jpeg_bytes(self, data: bytes):
        pix = QPixmap()
        if pix.loadFromData(data):
            scaled = pix.scaled(
                self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            self.setPixmap(scaled)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.pixmap():
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor(255, 0, 0), 2))
            center = self.rect().center()
            r = 12
            painter.drawEllipse(center, r, r)
            length = 30
            painter.drawLine(center.x() - length, center.y(), center.x() + length, center.y())
            painter.drawLine(center.x(), center.y() - length, center.x(), center.y() + length)
            painter.end()
