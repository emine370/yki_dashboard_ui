from collections import deque
from threading import Lock
from PyQt5.QtCore import QThread, pyqtSignal
import time


class CameraQRThread(QThread):
    """Video akışından gelen frame'ler üzerinden QR okuyan thread."""

    qr_detected = pyqtSignal(str)
    error_signal = pyqtSignal(str)

    def __init__(self, index: int = 0, parent=None):
        super().__init__(parent)
        self.running = False
        self.cam_index = index
        self.parent = parent
        self.frame_queue = deque(maxlen=5)
        self._lock = Lock()

        # --- YENİ EKLEDİĞİMİZ FLAG ---
        # QR bir kez gönderildiyse tekrar gönderilmesin
        self.qr_already_sent = False

    def submit_frame(self, jpeg_bytes: bytes):
        """Video thread'den gelen frame'leri kuyruğa ekler."""
        if not self.running:
            return
        with self._lock:
            self.frame_queue.append(jpeg_bytes)

    def run(self):
        self.running = True
        try:
            import cv2
            import numpy as np
            from pyzbar.pyzbar import decode

            while self.running:
                frame_bytes = None
                with self._lock:
                    if self.frame_queue:
                        frame_bytes = self.frame_queue.pop()
                        self.frame_queue.clear()

                if frame_bytes is None:
                    self.msleep(10)
                    continue

                # QR zaten gönderildiyse bir daha okutma
                if self.qr_already_sent:
                    self.msleep(50)
                    continue

                np_frame = np.frombuffer(frame_bytes, dtype=np.uint8)
                gray = cv2.imdecode(np_frame, cv2.IMREAD_GRAYSCALE)
                if gray is None:
                    continue

                barcodes = decode(gray)
                for qr in barcodes:
                    qr_msg = qr.data.decode("utf-8")

                    # Flag'i setle → tekrar gönderilmez
                    self.qr_already_sent = True

                    # Sinyal gönder
                    self.qr_detected.emit(qr_msg)

                    try:
                        if self.parent is not None:
                            self.parent.append_log("QR", f"Kod okundu: {qr_msg}")
                            self.parent.send_qr_to_server(qr_msg)
                    except Exception:
                        pass

                    break

        except Exception as e:
            self.error_signal.emit(f"QR kamera hatası: {e}")
        finally:
            self.running = False

    def start_camera(self):
        self.running = True
        self.qr_already_sent = False  # Kamera her açıldığında resetle
        self.start()

    def stop_camera(self):
        self.running = False
        self.wait()

    def stop(self):
        """QThread stop alias for backward compatibility."""
        self.stop_camera()
