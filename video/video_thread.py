# video/video_thread.py

from PyQt5.QtCore import QThread, pyqtSignal
import time

class VideoStreamThread(QThread):
    """Webcam veya uzak stream'den görüntü alan thread"""

    frame_ready = pyqtSignal(bytes)
    status_changed = pyqtSignal(str)
    error_occurred = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.running = False
        self.stream_type = "webcam"   # "webcam" veya "remote"
        self.webcam_index = 0
        self.remote_url = ""
        self.cap = None

    def configure_webcam(self, index: int = 0):
        self.stream_type = "webcam"
        self.webcam_index = index

    def configure_remote(self, url: str):
        self.stream_type = "remote"
        self.remote_url = url

    def run(self):
        self.running = True
        try:
            if self.stream_type == "webcam":
                self._run_webcam()
            else:
                self._run_remote()
        except Exception as e:
            self.error_occurred.emit(f"Video hatası: {e}")
        finally:
            self.running = False

    def _run_webcam(self):
        try:
            import cv2
            self.cap = cv2.VideoCapture(self.webcam_index)
            if not self.cap.isOpened():
                self.error_occurred.emit("Webcam açılamadı.")
                return

            self.status_changed.emit("Webcam bağlı.")
            while self.running:
                ok, frame = self.cap.read()
                if not ok:
                    self.error_occurred.emit("Frame okunamadı.")
                    break
                ok, buf = cv2.imencode(".jpg", frame)
                if ok:
                    self.frame_ready.emit(buf.tobytes())
                self.msleep(33)
        finally:
            if self.cap:
                self.cap.release()

    def _run_remote(self):
        """HTTP MJPEG veya RTSP gibi senaryolar için basitleştirilmiş versiyon."""
        try:
            import cv2
            self.status_changed.emit(f"Uzak video: {self.remote_url}")
            self.cap = cv2.VideoCapture(self.remote_url)
            if not self.cap.isOpened():
                self.error_occurred.emit("Uzak akış açılamadı.")
                return

            while self.running:
                ok, frame = self.cap.read()
                if not ok:
                    self.error_occurred.emit("Uzak frame okunamadı.")
                    break
                ok, buf = cv2.imencode(".jpg", frame)
                if ok:
                    self.frame_ready.emit(buf.tobytes())
                self.msleep(33)
        finally:
            if self.cap:
                self.cap.release()

    def stop(self):
        self.running = False
        self.wait()
