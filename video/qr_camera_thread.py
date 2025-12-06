# video/qr_camera_thread.py

from PyQt5.QtCore import QThread, pyqtSignal
import time

class CameraQRThread(QThread):
    """Webcam'den QR kod okuyan thread"""

    qr_detected = pyqtSignal(str)
    error_signal = pyqtSignal(str)

    def __init__(self, index: int = 0):
        super().__init__()
        self.running = False
        self.cam_index = index
        self.cap = None
        self.last_qr_time = 0
        self.qr_cooldown = 5  # sn

    def run(self):
        try:
            import cv2
            from pyzbar.pyzbar import decode

            self.cap = cv2.VideoCapture(self.cam_index)
            if not self.cap.isOpened():
                self.error_signal.emit("QR için kamera açılamadı.")
                return

            while self.running:
                ok, frame = self.cap.read()
                if not ok:
                    continue

                now = time.time()
                if now - self.last_qr_time > self.qr_cooldown:
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    barcodes = decode(gray)
                    for bc in barcodes:
                        txt = bc.data.decode("utf-8")
                        self.last_qr_time = now
                        self.qr_detected.emit(txt)
                        break

                self.msleep(30)
        except Exception as e:
            self.error_signal.emit(f"QR kamera hatası: {e}")
        finally:
            if self.cap:
                self.cap.release()

    def start_camera(self):
        self.running = True
        self.start()

    def stop_camera(self):
        self.running = False
        self.wait()
