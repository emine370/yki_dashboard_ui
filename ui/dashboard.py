# ui/dashboard.py

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QLabel, QPushButton, QLineEdit, QTextEdit, QComboBox, QSplitter
)
from PyQt5.QtCore import Qt
import time

from core.drone_state import DroneState
from core.serial_reader import SerialReader
from core.server_sender import ServerSender
from video.video_thread import VideoStreamThread
from video.qr_camera_thread import CameraQRThread
from ui.video_widget import VideoWidget
from ui.map_widget import MapWidget
from utils.config import load_config, save_config
from utils.helpers import format_log

class SimpleDashboard(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("USB Drone Dashboard (Basitleştirilmiş)")
        self.resize(1200, 700)

        self.drone_state = DroneState()
        self.serial_thread = None
        self.server_thread = None
        self.video_thread = None
        self.qr_thread = None

        self.config = load_config()

        self._build_ui()

    # ------------------ UI KURULUMU ------------------ #
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)

        main_layout = QVBoxLayout(central)
        splitter = QSplitter(Qt.Vertical)

        top_widget = QWidget()
        top_layout = QHBoxLayout(top_widget)

        # Sol panel: bağlantı + sunucu
        left_panel = self._build_left_panel()
        top_layout.addWidget(left_panel)

        # Orta panel: video
        center_panel = self._build_center_panel()
        top_layout.addWidget(center_panel, 2)

        # Sağ panel: harita + telemetri
        right_panel = self._build_right_panel()
        top_layout.addWidget(right_panel, 2)

        splitter.addWidget(top_widget)

        # Alt panel: log
        log_panel = self._build_log_panel()
        splitter.addWidget(log_panel)

        splitter.setSizes([500, 200])
        main_layout.addWidget(splitter)

    # ------------------ SOL PANEL ------------------ #
    def _build_left_panel(self) -> QWidget:
        box = QGroupBox("Bağlantı ve Sunucu")
        layout = QVBoxLayout(box)

        # Serial
        serial_group = QGroupBox("USB / MAVLink")
        s_layout = QVBoxLayout(serial_group)

        self.serial_port_input = QLineEdit(self.config.get("serial_port", "COM3"))
        self.serial_baud_input = QLineEdit(str(self.config.get("baudrate", 57600)))
        s_layout.addWidget(QLabel("Port:"))
        s_layout.addWidget(self.serial_port_input)
        s_layout.addWidget(QLabel("Baudrate:"))
        s_layout.addWidget(self.serial_baud_input)

        self.serial_status_label = QLabel("❌ Bağlı değil")
        self.serial_connect_btn = QPushButton("Bağlan")
        self.serial_connect_btn.clicked.connect(self.toggle_serial)

        s_layout.addWidget(self.serial_status_label)
        s_layout.addWidget(self.serial_connect_btn)

        layout.addWidget(serial_group)

        # Server
        server_group = QGroupBox("Sunucu")
        sv_layout = QVBoxLayout(server_group)

        self.server_ip_input = QLineEdit(self.config.get("server_ip", "127.0.0.1"))
        self.server_port_input = QLineEdit(str(self.config.get("server_port", 5000)))
        self.server_user_input = QLineEdit(self.config.get("username", "kgmtoy"))
        self.server_pass_input = QLineEdit(self.config.get("password", ""))
        self.server_pass_input.setEchoMode(QLineEdit.Password)
        self.team_no_input = QLineEdit(str(self.config.get("team_number", 39)))

        sv_layout.addWidget(QLabel("IP:"))
        sv_layout.addWidget(self.server_ip_input)
        sv_layout.addWidget(QLabel("Port:"))
        sv_layout.addWidget(self.server_port_input)
        sv_layout.addWidget(QLabel("Kullanıcı:"))
        sv_layout.addWidget(self.server_user_input)
        sv_layout.addWidget(QLabel("Şifre:"))
        sv_layout.addWidget(self.server_pass_input)
        sv_layout.addWidget(QLabel("Takım No:"))
        sv_layout.addWidget(self.team_no_input)

        self.server_status_label = QLabel("❌ Bağlı değil")
        self.server_connect_btn = QPushButton("Sunucuya Bağlan")
        self.server_connect_btn.clicked.connect(self.toggle_server)

        sv_layout.addWidget(self.server_status_label)
        sv_layout.addWidget(self.server_connect_btn)

        layout.addWidget(server_group)

        # Video butonları
        video_group = QGroupBox("Video")
        v_layout = QVBoxLayout(video_group)

        self.video_source_combo = QComboBox()
        self.video_source_combo.addItems(["Webcam 0", "Webcam 1"])
        v_layout.addWidget(self.video_source_combo)

        self.video_btn = QPushButton("Videoyu Başlat")
        self.video_btn.clicked.connect(self.toggle_video)
        v_layout.addWidget(self.video_btn)

        layout.addWidget(video_group)

        # KAMİKAZE
        kamikaze_group = QGroupBox("Kamikaze")
        k_layout = QVBoxLayout(kamikaze_group)

        self.kamikaze_btn = QPushButton("Kamikaze Onayla")
        self.kamikaze_btn.clicked.connect(self.on_kamikaze_clicked)

        k_layout.addWidget(self.kamikaze_btn)
        layout.addWidget(kamikaze_group)

        layout.addStretch()
        return box

    # ------------------ ORTA PANEL (VIDEO) ------------------ #
    def _build_center_panel(self) -> QWidget:
        box = QGroupBox("Video")
        layout = QVBoxLayout(box)

        self.video_widget = VideoWidget()
        layout.addWidget(self.video_widget)

        return box

    # ------------------ SAĞ PANEL (HARİTA + TELEMETRİ) ------------------ #
    def _build_right_panel(self) -> QWidget:
        box = QGroupBox("Harita ve Telemetri")
        layout = QVBoxLayout(box)

        self.map_widget = MapWidget()
        layout.addWidget(self.map_widget, 3)

        # Basit telemetri label'ları
        self.alt_label = QLabel("İrtifa: 0 m")
        self.speed_label = QLabel("Hız: 0 m/s")
        self.batt_label = QLabel("Batarya: 0 %")
        self.mode_label = QLabel("Mod: UNKNOWN")

        layout.addWidget(self.alt_label)
        layout.addWidget(self.speed_label)
        layout.addWidget(self.batt_label)
        layout.addWidget(self.mode_label)

        return box

    # ------------------ LOG PANEL ------------------ #
    def _build_log_panel(self) -> QWidget:
        box = QGroupBox("Log")
        layout = QVBoxLayout(box)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        layout.addWidget(self.log_text)
        return box

    # ------------------ LOG HELPER ------------------ #
    def append_log(self, source: str, msg: str, level: str = "BİLGİ"):
        line = format_log(source, msg, level)
        self.log_text.append(line)

    # ------------------ SERIAL TOGGLE ------------------ #
    def toggle_serial(self):
        if self.serial_thread and self.serial_thread.isRunning():
            self.serial_thread.stop()
            self.serial_thread = None
            self.serial_status_label.setText("❌ Bağlı değil")
            self.serial_connect_btn.setText("Bağlan")
            self.drone_state.connected = False
            return

        port = self.serial_port_input.text().strip()
        baud = int(self.serial_baud_input.text().strip() or "57600")

        self.serial_thread = SerialReader(port=port, baudrate=baud)
        self.serial_thread.status_changed.connect(self.on_serial_status)
        self.serial_thread.data_received.connect(self.on_serial_data)
        self.serial_thread.start()

        self.serial_connect_btn.setText("Kes")
        self.append_log("SERIAL", f"{port} @ {baud} ile bağlanıyor...")

    def on_serial_status(self, text: str):
        self.serial_status_label.setText(text)
        self.append_log("SERIAL", text)

        if "Bağlandı" in text:
            self.drone_state.connected = True

    def on_serial_data(self, d: dict):
        # DroneState'i güncelle
        if "battery_percent" in d:
            self.drone_state.battery_percent = d["battery_percent"]
        if "battery" in d:
            self.drone_state.battery = d["battery"]
        if "altitude" in d:
            self.drone_state.altitude = d["altitude"]
        if "speed" in d:
            self.drone_state.speed = d["speed"]
        if "mode" in d:
            self.drone_state.mode = d["mode"]
        if "latitude" in d:
            self.drone_state.latitude = d["latitude"]
        if "longitude" in d:
            self.drone_state.longitude = d["longitude"]
        if "heading" in d:
            self.drone_state.heading = d["heading"]

        # UI güncelle
        self.alt_label.setText(f"İrtifa: {self.drone_state.altitude:.1f} m")
        self.speed_label.setText(f"Hız: {self.drone_state.speed:.1f} m/s")
        self.batt_label.setText(f"Batarya: {self.drone_state.battery_percent} %")
        self.mode_label.setText(f"Mod: {self.drone_state.mode}")

        self.map_widget.update_own(
            self.drone_state.latitude,
            self.drone_state.longitude,
            self.drone_state.altitude,
            self.drone_state.heading,
        )

    # ------------------ SERVER TOGGLE ------------------ #
    def toggle_server(self):
        if self.server_thread and self.server_thread.isRunning():
            self.server_thread.stop()
            self.server_thread = None
            self.server_status_label.setText("❌ Bağlı değil")
            self.server_connect_btn.setText("Sunucuya Bağlan")
            self.append_log("SUNUCU", "Sunucu bağlantısı kesildi.")
            return

        ip = self.server_ip_input.text().strip()
        port = int(self.server_port_input.text().strip() or "5000")
        user = self.server_user_input.text().strip()
        pwd = self.server_pass_input.text().strip()
        team = int(self.team_no_input.text().strip() or "0")

        self.server_thread = ServerSender(
            ip=ip,
            port=port,
            drone_state=self.drone_state,
            username=user,
            password=pwd,
            team_number=team,
        )
        self.server_thread.status_changed.connect(self.on_server_status)
        self.server_thread.log_signal.connect(self.on_server_log)
        self.server_thread.competitor_data_received.connect(
            self.map_widget.update_competitors
        )
        self.server_thread.start()

        self.server_connect_btn.setText("Sunucuyu Kes")
        self.append_log("SUNUCU", f"{ip}:{port} sunucusuna bağlanılıyor...")

    def on_server_status(self, text: str):
        self.server_status_label.setText(text)
        self.append_log("SUNUCU", text)

    def on_server_log(self, source: str, message: str, level: str):
        self.append_log(source, message, level)

    # ------------------ VIDEO TOGGLE ------------------ #
    def toggle_video(self):
        if self.video_thread and self.video_thread.isRunning():
            self.video_thread.stop()
            self.video_thread = None
            self.video_btn.setText("Videoyu Başlat")
            self.append_log("VIDEO", "Video durduruldu.")
            return

        idx = self.video_source_combo.currentIndex()
        self.video_thread = VideoStreamThread()
        self.video_thread.configure_webcam(idx)
        self.video_thread.frame_ready.connect(self.video_widget.display_jpeg_bytes)
        self.video_thread.status_changed.connect(
            lambda t: self.append_log("VIDEO", t)
        )
        self.video_thread.error_occurred.connect(
            lambda e: self.append_log("VIDEO", e, "HATA")
        )
        self.video_thread.start()

        self.video_btn.setText("Videoyu Durdur")
        self.append_log("VIDEO", "Video başlatıldı.")

    def on_kamikaze_clicked(self):
        """Kamikaze onay butonuna basılınca çalışır."""
        data = {
            "takim_numarasi": int(self.team_no_input.text().strip() or "0"),
            "baslangic_zamani": int(time.time()),
            "bitis_zamani": int(time.time()) + 5,
            "qrMetni": "teknofest2025"
        }
        if self.server_thread:
            self.server_thread.kamikaze_request.emit(data)
            self.append_log("UI", "Kamikaze gönderildi.")
        else:
            self.append_log("UI", "❌ Sunucu bağlı değil!", "HATA")

    # ------------------ KAPATIRKEN ------------------ #
    def closeEvent(self, event):
        # Thread'leri temiz kapat
        try:
            if self.serial_thread and self.serial_thread.isRunning():
                self.serial_thread.stop()
            if self.server_thread and self.server_thread.isRunning():
                self.server_thread.stop()
            if self.video_thread and self.video_thread.isRunning():
                self.video_thread.stop()
            if self.qr_thread and self.qr_thread.isRunning():
                self.qr_thread.stop()
        except Exception:
            pass

        # Config kaydet
        cfg = {
            "server_ip": self.server_ip_input.text().strip(),
            "server_port": int(self.server_port_input.text().strip() or "5000"),
            "username": self.server_user_input.text().strip(),
            "password": self.server_pass_input.text().strip(),
            "team_number": int(self.team_no_input.text().strip() or "0"),
            "serial_port": self.serial_port_input.text().strip(),
            "baudrate": int(self.serial_baud_input.text().strip() or "57600"),
        }
        save_config(cfg)

        super().closeEvent(event)
