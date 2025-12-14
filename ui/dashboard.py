# ui/dashboard.py

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QLabel, QPushButton, QLineEdit, QTextEdit, QComboBox, QSplitter, QGridLayout
)
from PyQt5.QtCore import Qt, pyqtSlot, QTimer
from PyQt5.QtGui import QColor, QPalette
import requests
import time

from core.drone_state import DroneState
from core.serial_reader import SerialReader
from core.server_sender import ServerSender
from core.sitl_reader import SITLThread
from video.video_thread import VideoStreamThread
from video.qr_camera_thread import CameraQRThread
from ui.video_widget import VideoWidget
from ui.map_widget import MapWidget
from utils.config import load_config, save_config
from utils.helpers import format_log, format_time_ms, calculate_time_diff_ms, get_local_time_ms

class SimpleDashboard(QMainWindow):
    def __init__(self):
        super().__init__()      

        self.setWindowTitle("Mission Dashboard - ArduPilot SITL")
        self.resize(1400, 900)

        self.drone_state = DroneState()
        self.serial_thread = None
        self.server_thread = None
        self.sitl_thread = None
        self.video_thread = None
        self.qr_thread = None
        self.kamikaze_timer = None
        # SITL connection status - two stages: socket connected and telemetry active
        self.sitl_socket_connected = False
        self.sitl_telemetry_active = False
        self.last_qr_text = None
        self.last_qr_team = None
        self.mission_state = "IDLE"  # Will be set via set_mission_state() after init
        # AGL-based state transition thresholds and debouncing
        self._agl_takeoff_threshold = 1.5
        self._agl_search_threshold = 8.0
        self._takeoff_confirm_samples = 3
        self._search_confirm_samples = 3
        self._agl_takeoff_hits = 0
        self._agl_search_hits = 0
        self._takeoff_just_started = False
        # Log throttling for AGL detection
        self._last_agl_log_time = 0.0
        self._last_agl_log_state = None
        self._last_agl_log_rel_alt = None

        self.config = load_config()
        
        # Time sync variables
        self.local_time_ms = 0
        self.server_time_ms = 0
        self.time_diff_ms = 0

        self._build_ui()
        self.drone_state.mission_state_changed.connect(self.update_mission_state)
        # Initialize mission state properly via set_mission_state
        self.set_mission_state("IDLE", reason="Initialization")
        self.drone_state.mission_state_changed.emit(self.drone_state.mission_state)
        
        # UI güncelleme zamanlayıcısı - mission state kontrolü için
        self.ui_update_timer = QTimer(self)
        self.ui_update_timer.timeout.connect(self._force_ui_update)
        self.ui_update_timer.start(100)  # 100ms = saniyede 10 kez kontrol

    # ------------------ UI KURULUMU ------------------ #
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)

        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)
        
        splitter = QSplitter(Qt.Vertical)

        top_widget = QWidget()
        top_layout = QHBoxLayout(top_widget)
        top_layout.setContentsMargins(10, 10, 10, 10)
        top_layout.setSpacing(10)

        # Sol panel: bağlantılar
        left_panel = self._build_left_panel()
        left_panel.setMinimumWidth(440)
        top_layout.addWidget(left_panel)

        # Orta panel: video
        center_panel = self._build_center_panel()
        top_layout.addWidget(center_panel, 1)

        # Sağ panel: harita + telemetri + mission state
        right_panel = self._build_right_panel()
        top_layout.addWidget(right_panel, 1)

        splitter.addWidget(top_widget)

        # Alt panel: log
        log_panel = self._build_log_panel()
        splitter.addWidget(log_panel)

        splitter.setSizes([600, 200])
        main_layout.addWidget(splitter)

    # ------------------ SOL PANEL ------------------ #
    def _build_left_panel(self) -> QWidget:
        box = QGroupBox("Bağlantılar")
        left_main_layout = QVBoxLayout(box)
        left_main_layout.setContentsMargins(10, 10, 10, 10)
        left_main_layout.setSpacing(12)

        # TOP SECTION: 2-column grid layout
        top_section_layout = QVBoxLayout()
        top_section_layout.setSpacing(10)
        
        top_grid = QGridLayout()
        top_grid.setHorizontalSpacing(15)
        top_grid.setVerticalSpacing(12)

        # 1. Server Connection Group (Manual IP + PORT)
        server_group = QGroupBox("Server Connection")
        sv_layout = QVBoxLayout(server_group)
        sv_layout.setSpacing(5)

        self.manual_ip_input = QLineEdit(self.config.get("server_ip", "127.0.0.1"))
        self.manual_port_input = QLineEdit(str(self.config.get("server_port", 8000)))
        
        sv_layout.addWidget(QLabel("IP Address:"))
        sv_layout.addWidget(self.manual_ip_input)
        sv_layout.addWidget(QLabel("Port:"))
        sv_layout.addWidget(self.manual_port_input)

        self.server_status_label = QLabel("❌ Disconnected")
        self.server_connect_btn = QPushButton("Connect")
        self.server_connect_btn.clicked.connect(self.toggle_server)

        sv_layout.addWidget(self.server_status_label)
        sv_layout.addWidget(self.server_connect_btn)

        # Additional server fields (for existing functionality)
        self.server_user_input = QLineEdit(self.config.get("username", "kgmtoy"))
        self.server_pass_input = QLineEdit(self.config.get("password", ""))
        self.server_pass_input.setEchoMode(QLineEdit.Password)
        self.team_no_input = QLineEdit(str(self.config.get("team_number", 39)))

        sv_layout.addWidget(QLabel("Username:"))
        sv_layout.addWidget(self.server_user_input)
        sv_layout.addWidget(QLabel("Password:"))
        sv_layout.addWidget(self.server_pass_input)
        sv_layout.addWidget(QLabel("Team Number:"))
        sv_layout.addWidget(self.team_no_input)

        # 2. SITL Telemetry Group
        sitl_group = QGroupBox("SITL Telemetry")
        sitl_layout = QVBoxLayout(sitl_group)
        sitl_layout.setSpacing(5)

        self.sitl_connection_input = QLineEdit("udp:127.0.0.1:14550")
        sitl_layout.addWidget(QLabel("Connection String:"))
        sitl_layout.addWidget(self.sitl_connection_input)

        self.sitl_status_label = QLabel("❌ Disconnected")
        self.sitl_connect_btn = QPushButton("Connect SITL")
        self.sitl_connect_btn.clicked.connect(self.toggle_sitl)

        sitl_layout.addWidget(self.sitl_status_label)
        sitl_layout.addWidget(self.sitl_connect_btn)

        # 3. Serial/USB (keep existing)
        serial_group = QGroupBox("USB / MAVLink")
        s_layout = QVBoxLayout(serial_group)
        s_layout.setSpacing(5)

        self.serial_port_input = QLineEdit(self.config.get("serial_port", "COM3"))
        self.serial_baud_input = QLineEdit(str(self.config.get("baudrate", 57600)))
        s_layout.addWidget(QLabel("Port:"))
        s_layout.addWidget(self.serial_port_input)
        s_layout.addWidget(QLabel("Baudrate:"))
        s_layout.addWidget(self.serial_baud_input)

        self.serial_status_label = QLabel("❌ Disconnected")
        self.serial_connect_btn = QPushButton("Connect")
        self.serial_connect_btn.clicked.connect(self.toggle_serial)

        s_layout.addWidget(self.serial_status_label)
        s_layout.addWidget(self.serial_connect_btn)

        # 4. Server Time Sync Group
        time_sync_group = QGroupBox("Server Time Sync")
        ts_layout = QVBoxLayout(time_sync_group)
        ts_layout.setSpacing(5)

        self.local_time_label = QLabel("Local Time: --:--:--")
        self.server_time_label = QLabel("Server Time: --:--:--")
        self.time_diff_label = QLabel("Difference: -- ms")
        
        ts_layout.addWidget(self.local_time_label)
        ts_layout.addWidget(self.server_time_label)
        ts_layout.addWidget(self.time_diff_label)

        self.sync_time_btn = QPushButton("Sync Time")
        self.sync_time_btn.clicked.connect(self.on_sync_time_clicked)
        ts_layout.addWidget(self.sync_time_btn)

        # Add groupboxes to grid: row 0, row 1
        top_grid.addWidget(server_group, 0, 0)
        top_grid.addWidget(sitl_group, 0, 1)
        top_grid.addWidget(serial_group, 1, 0)
        top_grid.addWidget(time_sync_group, 1, 1)

        top_section_layout.addLayout(top_grid)

        # BOTTOM SECTION: Video + Kamikaze (vertically stacked)
        bottom_section_layout = QVBoxLayout()
        bottom_section_layout.setSpacing(12)

        # 5. Video (keep existing)
        video_group = QGroupBox("Video")
        v_layout = QVBoxLayout(video_group)
        v_layout.setSpacing(5)

        self.video_source_combo = QComboBox()
        self.video_source_combo.addItems(["Webcam 0", "Webcam 1"])
        v_layout.addWidget(self.video_source_combo)

        self.video_btn = QPushButton("Start Video")
        self.video_btn.clicked.connect(self.toggle_video)
        v_layout.addWidget(self.video_btn)

        bottom_section_layout.addWidget(video_group)

        # 6. Kamikaze (keep existing)
        kamikaze_group = QGroupBox("Kamikaze")
        k_layout = QVBoxLayout(kamikaze_group)
        k_layout.setSpacing(5)

        self.kamikaze_btn = QPushButton("Kamikaze Confirm")
        self.kamikaze_btn.clicked.connect(self.on_kamikaze_clicked)
        k_layout.addWidget(self.kamikaze_btn)

        bottom_section_layout.addWidget(kamikaze_group)

        # Combine top and bottom sections
        left_main_layout.addLayout(top_section_layout)
        left_main_layout.addLayout(bottom_section_layout)
        left_main_layout.addStretch()

        return box

    # ------------------ ORTA PANEL (VIDEO) ------------------ #
    def _build_center_panel(self) -> QWidget:
        box = QGroupBox("Video")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        self.video_widget = VideoWidget()
        self.video_widget.setMinimumHeight(280)
        layout.addWidget(self.video_widget)

        return box

    # ------------------ SAĞ PANEL (HARİTA + TELEMETRİ + MISSION STATE) ------------------ #
    def _build_right_panel(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # Map widget with height limits
        self.map_widget = MapWidget()
        self.map_widget.setMinimumHeight(400)
        self.map_widget.setMaximumHeight(480)
        layout.addWidget(self.map_widget, 3)

        # Mission State Panel
        mission_group = QGroupBox("")
        mission_layout = QVBoxLayout(mission_group)
        mission_layout.setSpacing(5)
        
        self.mission_state_label = QLabel("IDLE")
        self.mission_state_label.setStyleSheet(
            "font-size: 20px; font-weight: bold; color: white; padding: 12px 16px; background-color: #808080;"
        )
        self.mission_state_label.setAlignment(Qt.AlignCenter)
        mission_layout.addWidget(self.mission_state_label)
        
        self.start_scenario_btn = QPushButton("Görevi Başlat")
        self.start_scenario_btn.clicked.connect(self.on_start_scenario_clicked)
        mission_layout.addWidget(self.start_scenario_btn)
        
        layout.addWidget(mission_group, 1)

        # Full Telemetry Panel
        telemetry_group = QGroupBox("SITL Telemetry")
        telemetry_layout = QGridLayout(telemetry_group)
        telemetry_layout.setSpacing(5)

        # Row 1
        telemetry_layout.addWidget(QLabel("Latitude:"), 0, 0)
        self.lat_label = QLabel("0.000000")
        telemetry_layout.addWidget(self.lat_label, 0, 1)

        telemetry_layout.addWidget(QLabel("Longitude:"), 0, 2)
        self.lon_label = QLabel("0.000000")
        telemetry_layout.addWidget(self.lon_label, 0, 3)

        # Row 2
        telemetry_layout.addWidget(QLabel("Absolute Altitude:"), 1, 0)
        self.abs_alt_label = QLabel("0.0 m")
        telemetry_layout.addWidget(self.abs_alt_label, 1, 1)

        telemetry_layout.addWidget(QLabel("Relative Altitude:"), 1, 2)
        self.rel_alt_label = QLabel("0.0 m")
        telemetry_layout.addWidget(self.rel_alt_label, 1, 3)

        # Row 3
        telemetry_layout.addWidget(QLabel("Ground Speed:"), 2, 0)
        self.ground_speed_label = QLabel("0.0 m/s")
        telemetry_layout.addWidget(self.ground_speed_label, 2, 1)

        telemetry_layout.addWidget(QLabel("Heading:"), 2, 2)
        self.heading_label = QLabel("0.0°")
        telemetry_layout.addWidget(self.heading_label, 2, 3)

        # Row 4
        telemetry_layout.addWidget(QLabel("Battery Voltage:"), 3, 0)
        self.batt_voltage_label = QLabel("0.0 V")
        telemetry_layout.addWidget(self.batt_voltage_label, 3, 1)

        telemetry_layout.addWidget(QLabel("Battery Current:"), 3, 2)
        self.batt_current_label = QLabel("0.0 A")
        telemetry_layout.addWidget(self.batt_current_label, 3, 3)

        # Row 5
        telemetry_layout.addWidget(QLabel("Flight Mode:"), 4, 0)
        self.flight_mode_label = QLabel("UNKNOWN")
        telemetry_layout.addWidget(self.flight_mode_label, 4, 1)

        telemetry_layout.addWidget(QLabel("ARM/DISARM:"), 4, 2)
        self.armed_label = QLabel("DISARMED")
        telemetry_layout.addWidget(self.armed_label, 4, 3)

        # Row 6
        telemetry_layout.addWidget(QLabel("Climb Rate:"), 5, 0)
        self.climb_rate_label = QLabel("0.0 m/s")
        telemetry_layout.addWidget(self.climb_rate_label, 5, 1)

        layout.addWidget(telemetry_group)

        return box

    # ------------------ LOG PANEL ------------------ #
    def _build_log_panel(self) -> QWidget:
        box = QGroupBox("Log")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        layout.addWidget(self.log_text)
        return box

    # ------------------ LOG HELPER ------------------ #
    def append_log(self, source: str, msg: str, level: str = "BİLGİ"):
        line = format_log(source, msg, level)
        self.log_text.append(line)

    def log(self, msg: str, level: str = "BİLGİ", source: str = "UI"):
        self.append_log(source, msg, level)

    def send_qr_to_server(self, qr_text):
        ip = self.manual_ip_input.text().strip()
        port = self.manual_port_input.text().strip()
        url = f"http://{ip}:{port}/api/qr"
        team_no = int(self.team_no_input.text().strip())
        data = {"team": team_no, "qrMesaj": qr_text}
        try:
            requests.post(url, json=data, timeout=5)
            self.append_log("SUNUCU", f"QR gönderildi: {qr_text}")
        except Exception as e:
            self.append_log("SUNUCU", f"QR gönderilemedi: {e}", "HATA")

    # ------------------ SERVER TOGGLE ------------------ #
    def toggle_server(self):
        if self.server_thread and self.server_thread.isRunning():
            self.server_thread.stop()
            self.server_thread = None
            self.server_status_label.setText("Disconnected")
            self.server_connect_btn.setText("Connect")
            self.append_log("SUNUCU", "Server connection closed.")
            return

        ip = self.manual_ip_input.text().strip()
        port = int(self.manual_port_input.text().strip() or "8000")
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
        self.server_thread.telemetry_received.connect(self.on_server_telemetry)
        self.server_thread.time_sync_result.connect(self.on_time_sync_result)

        self.server_thread.start()

        self.server_connect_btn.setText("Disconnect")
        self.append_log("SUNUCU", f"Connecting to {ip}:{port}...")

    @pyqtSlot(str)
    def on_server_status(self, text: str):
        self.server_status_label.setText(text)
        self.append_log("SUNUCU", text)

        lower_text = text.lower()
        if "kilitlenme verisi gönderildi" in lower_text:
            self.set_mission_state("LOCK", reason="Kilitlenme verisi OK")

    @pyqtSlot(str, str, str)
    def on_server_log(self, source: str, message: str, level: str):
        self.append_log(source, message, level)

    @pyqtSlot(dict)
    def on_server_telemetry(self, d):
        """WebSocket üzerinden gelen telemetry paketini işler."""
        try:
            # Mission state alanları sunucudan okunmaz; sadece kendi olaylarımız kullanılır
            if "lat" in d and "lon" in d:
                self.map_widget.update_custom_marker(
                    marker_id="MISSION_START",
                    lat=d["lat"],
                    lon=d["lon"],
                    alt=d.get("alt", 0),
                    heading=d.get("heading", 0),
                    color="#8e44ad",
                    radius=6,
                    label="Server Noktası",
                    force=False,
                )
        except Exception as e:
            self.append_log("UI", f"Telemetry işleme hatası: {e}", "HATA")

    def on_start_scenario_clicked(self):
        if self.server_thread and self.server_thread.isRunning():
            try:
                self.server_thread.start_scenario()
                self.append_log("UI", "Gorev senaryosu baslatildi.")
            except Exception as exc:
                self.append_log("UI", f"Gorev senaryosu baslatilamadi: {exc}", "HATA")
        else:
            self.append_log("UI", "Server not connected!", "HATA")

    # ------------------ SITL TOGGLE ------------------ #
    def toggle_sitl(self):
        if self.sitl_thread and self.sitl_thread.isRunning():
            self.sitl_thread.stop()
            self.sitl_thread = None
            # Reset flags and update UI to DISCONNECTED when SITL is fully stopped
            self.sitl_socket_connected = False
            self.sitl_telemetry_active = False
            self.sitl_status_label.setText("❌ DISCONNECTED")
            self.sitl_connect_btn.setText("Connect SITL")
            self._update_flight_mode("DISCONNECTED", source="sitl")
            self.set_mission_state("IDLE", reason="SITL kapatıldı")
            self.append_log("SITL", "SITL connection closed.")
            return

        connection_string = self.sitl_connection_input.text().strip() or "udp:127.0.0.1:14550"
        
        self.sitl_thread = SITLThread(connection_string=connection_string)
        self.sitl_thread.telemetry_received.connect(self.on_sitl_telemetry)
        self.sitl_thread.status_changed.connect(self.on_sitl_status)
        self.sitl_thread.error_occurred.connect(self.on_sitl_error)
        self.sitl_thread.start()

        # After SITLThread is started successfully, mark socket as connected
        self.sitl_socket_connected = True
        # DO NOT update UI label here - let on_sitl_telemetry() set it when telemetry arrives
        self.append_log("SITL", "Socket connected, waiting for telemetry")

        self.sitl_connect_btn.setText("Disconnect SITL")
        self.append_log("SITL", f"Connecting to {connection_string}...")

    @pyqtSlot(str)
    def on_sitl_status(self, text: str):
        # DO NOT update UI label here - it will override CONNECTED status
        # Only log the status message
        self.append_log("SITL", text)
        
    @pyqtSlot(str)
    def on_sitl_error(self, text: str):
        self.append_log("SITL", text, "HATA")
        # Reset flags and update UI to DISCONNECTED only when SITL is fully stopped
        self.sitl_socket_connected = False
        self.sitl_telemetry_active = False
        self.sitl_status_label.setText("❌ DISCONNECTED")

    @pyqtSlot(dict)
    def on_sitl_telemetry(self, telemetry: dict):
        """SITL'den gelen telemetry verilerini UI'ye güncelle"""
        try:
            # SITL TELEMETRY ACTIVE: On FIRST telemetry packet, mark telemetry as active
            if not self.sitl_telemetry_active:
                self.sitl_telemetry_active = True
                self.sitl_status_label.setText("✅ CONNECTED")
                self.append_log("SITL", "[SITL] CONNECTED (telemetry active)")

            # TAKEOFF detection uses relative_altitude (AGL) only, not absolute_altitude (AMSL)

            # Update drone state
            if "latitude" in telemetry:
                self.drone_state.latitude = telemetry["latitude"]
            if "longitude" in telemetry:
                self.drone_state.longitude = telemetry["longitude"]
            if "absolute_altitude" in telemetry:
                self.drone_state.absolute_altitude = telemetry["absolute_altitude"]
            if "relative_altitude" in telemetry:
                self.drone_state.relative_altitude = telemetry["relative_altitude"]
            if "ground_speed" in telemetry:
                self.drone_state.ground_speed = telemetry["ground_speed"]
            if "heading" in telemetry:
                self.drone_state.heading = telemetry["heading"]
            if "battery_voltage" in telemetry:
                self.drone_state.battery = telemetry["battery_voltage"]
            if "battery_current" in telemetry:
                self.drone_state.battery_current = telemetry["battery_current"]
            if "flight_mode" in telemetry:
                self._update_flight_mode(telemetry["flight_mode"], source="sitl")
            if "is_armed" in telemetry:
                self.drone_state.armed = telemetry["is_armed"]
            if "climb_rate" in telemetry:
                self.drone_state.climb_rate = telemetry["climb_rate"]

            # Update UI labels
            self.lat_label.setText(f"{telemetry.get('latitude', 0.0):.6f}")
            self.lon_label.setText(f"{telemetry.get('longitude', 0.0):.6f}")
            self.abs_alt_label.setText(f"{telemetry.get('absolute_altitude', 0.0):.1f} m")
            self.rel_alt_label.setText(f"{telemetry.get('relative_altitude', 0.0):.1f} m")
            self.ground_speed_label.setText(f"{telemetry.get('ground_speed', 0.0):.2f} m/s")
            self.heading_label.setText(f"{telemetry.get('heading', 0.0):.1f}°")
            self.batt_voltage_label.setText(f"{telemetry.get('battery_voltage', 0.0):.2f} V")
            self.batt_current_label.setText(f"{telemetry.get('battery_current', 0.0):.2f} A")
            self.armed_label.setText("ARMED" if telemetry.get('is_armed', False) else "DISARMED")
            self.climb_rate_label.setText(f"{telemetry.get('climb_rate', 0.0):.2f} m/s")

            # Update map
            self.map_widget.update_own(
                telemetry.get('latitude', 0.0),
                telemetry.get('longitude', 0.0),
                telemetry.get('relative_altitude', 0.0),
                telemetry.get('heading', 0.0),
            )

            if self.sitl_telemetry_active:
                self._maybe_detect_takeoff(telemetry)

        except Exception as e:
            self.append_log("UI", f"SITL telemetry işleme hatası: {e}", "HATA")

    def _update_flight_mode(self, mode: str, source: str = "unknown"):
        """SITL bağlıysa sadece MAVLink modunu kullan, değişmediyse dokunma."""
        if mode is None:
            return
        if self.sitl_telemetry_active and source != "sitl":
            return
        mode_upper = str(mode).upper()
        if mode_upper == (self.drone_state.mode or "").upper():
            return
        self.drone_state.mode = mode_upper
        self.flight_mode_label.setText(mode_upper)

    # ------------------ MISSION STATE UPDATE ------------------ #
    @pyqtSlot(str)
    def update_mission_state(self, state: str):
        """UI'yi güncel mission state ile senkronize eder."""
        state_upper = (state or "IDLE").upper()

        color_map = {
            "IDLE": "#808080",
            "TAKEOFF": "#f7d358",
            "SEARCH": "#2ecc71",
            "LOCK": "#9b59b6",
            "KAMIKAZE": "#ff0000",
            "FINISH": "#000000",
        }

        bg_color = color_map.get(state_upper, "#808080")

        self.mission_state_label.setText(state_upper)
        self.mission_state_label.setStyleSheet(
            f"background-color: {bg_color}; color: white; font-size: 20px; font-weight: bold; padding: 12px 16px;"
        )

    def set_mission_state(self, new_state: str, reason: str = ""):
        """STRICT STATE AUTHORITY: The ONLY function allowed to change mission_state.
        
        Hard blocks invalid transitions:
        - IDLE -> SEARCH: BLOCKED
        - Any -> SEARCH (if not from TAKEOFF): BLOCKED
        """
        if not new_state:
            return
        new_upper = str(new_state).upper()
        old_state = (self.mission_state or "").upper()
        
        # HARD BLOCK: IDLE -> SEARCH must NEVER happen
        if old_state == "IDLE" and new_upper == "SEARCH":
            self.append_log("STATE", f"BLOCKED: {old_state} -> {new_upper} (IDLE cannot transition to SEARCH)", "HATA")
            return
        
        # HARD BLOCK: SEARCH can only come from TAKEOFF
        if new_upper == "SEARCH" and old_state != "TAKEOFF":
            self.append_log("STATE", f"BLOCKED: {old_state} -> {new_upper} (SEARCH can only come from TAKEOFF)", "HATA")
            return
        
        # Prevent duplicate transitions
        if new_upper == old_state:
            return
        
        # One-way forward progression (allow IDLE reset)
        order = {"IDLE": 0, "TAKEOFF": 1, "SEARCH": 2, "LOCK": 3, "KAMIKAZE": 4, "FINISH": 5}
        cur_order = order.get(old_state, -1)
        new_order = order.get(new_upper, -1)
        
        # Allow IDLE reset, but block backward transitions otherwise
        if new_upper != "IDLE" and cur_order >= 0 and new_order >= 0 and new_order < cur_order:
            self.append_log("STATE", f"BLOCKED: {old_state} -> {new_upper} (backward transition not allowed)", "HATA")
            return
        
        # Execute valid transition
        old_state = self.mission_state
        self.mission_state = new_upper
        self.drone_state.mission_state = new_upper
        
        # Reset AGL debouncing counters when transitioning to IDLE
        if new_upper == "IDLE":
            self._agl_takeoff_hits = 0
            self._agl_search_hits = 0
            self._takeoff_just_started = False
        
        # Log valid transition ONCE
        reason_text = f" ({reason})" if reason else ""
        self.append_log("STATE", f"{old_state} -> {new_upper}{reason_text}")

    # ------------------ TIME SYNC ------------------ #
    def on_sync_time_clicked(self):
        """Sync time with server"""
        if not self.server_thread or not self.server_thread.isRunning():
            self.append_log("UI", "❌ Server not connected!", "HATA")
            return
        
        self.append_log("UI", "Syncing time with server...")
        self.server_thread.time_sync_request.emit()

    @pyqtSlot(int, int, int)
    def on_time_sync_result(self, local_ms: int, server_ms: int, diff_ms: int):
        """Handle time sync result"""
        self.local_time_ms = local_ms
        self.server_time_ms = server_ms
        self.time_diff_ms = diff_ms

        self.local_time_label.setText(f"Local Time: {format_time_ms(local_ms)}")
        self.server_time_label.setText(f"Server Time: {format_time_ms(server_ms)}")
        self.time_diff_label.setText(f"Difference: {diff_ms} ms")

        # Highlight if difference > 100ms
        if diff_ms > 100:
            self.time_diff_label.setStyleSheet("color: red; font-weight: bold;")
            self.append_log("UI", f"⚠️ Time difference: {diff_ms} ms (> 100ms)", "UYARI")
        else:
            self.time_diff_label.setStyleSheet("color: green; font-weight: bold;")
            self.append_log("UI", f"✅ Time synced. Difference: {diff_ms} ms", "BİLGİ")

    # ------------------ SERIAL TOGGLE ------------------ #
    def toggle_serial(self):
        if self.serial_thread and self.serial_thread.isRunning():
            self.serial_thread.stop()
            self.serial_thread = None
            self.serial_status_label.setText("❌ Disconnected")
            self.serial_connect_btn.setText("Connect")
            self.drone_state.connected = False
            return

        port = self.serial_port_input.text().strip()
        baud = int(self.serial_baud_input.text().strip() or "57600")

        self.serial_thread = SerialReader(port=port, baudrate=baud)
        self.serial_thread.status_changed.connect(self.on_serial_status)
        self.serial_thread.data_received.connect(self.on_serial_data)
        self.serial_thread.start()

        self.serial_connect_btn.setText("Disconnect")
        self.append_log("SERIAL", f"Connecting to {port} @ {baud}...")

    @pyqtSlot(str)
    def on_serial_status(self, text: str):
        self.serial_status_label.setText(text)
        self.append_log("SERIAL", text)

        if "Bağlandı" in text or "connected" in text.lower():
            self.drone_state.connected = True

    @pyqtSlot(dict)
    def on_serial_data(self, d: dict):
        if "battery_percent" in d:
            self.drone_state.battery_percent = d["battery_percent"]
        if "battery" in d:
            self.drone_state.battery = d["battery"]
        if "altitude" in d:
            self.drone_state.altitude = d["altitude"]
        if "speed" in d:
            self.drone_state.speed = d["speed"]
        if "mode" in d:
            self._update_flight_mode(d["mode"], source="serial")
        if "latitude" in d:
            self.drone_state.latitude = d["latitude"]
        if "longitude" in d:
            self.drone_state.longitude = d["longitude"]
        if "heading" in d:
            self.drone_state.heading = d["heading"]
        if "state" in d:
            self.drone_state.state = d["state"]

    # ------------------ VIDEO TOGGLE ------------------ #
    def toggle_video(self):
        if self.video_thread and self.video_thread.isRunning():
            self.video_thread.stop()
            self.video_thread = None
            if self.qr_thread and self.qr_thread.isRunning():
                self.qr_thread.stop_camera()
                self.qr_thread = None
            self.video_btn.setText("Start Video")
            self.append_log("VIDEO", "Video stopped.")
            return

        idx = self.video_source_combo.currentIndex()
        self.video_thread = VideoStreamThread()
        if self.qr_thread and self.qr_thread.isRunning():
            self.qr_thread.stop_camera()
        self.qr_thread = CameraQRThread(parent=self, index=idx)
        self.video_thread.configure_webcam(idx)
        self.video_thread.frame_ready.connect(self.video_widget.display_jpeg_bytes)
        self.video_thread.frame_ready.connect(self.qr_thread.submit_frame)
        self.video_thread.status_changed.connect(
            lambda t: self.append_log("VIDEO", t)
        )
        self.video_thread.error_occurred.connect(
            lambda e: self.append_log("VIDEO", e, "HATA")
        )
        self.qr_thread.error_signal.connect(
            lambda e: self.append_log("QR", e, "HATA")
        )
        self.qr_thread.qr_detected.connect(self.on_qr_detected)
        self.qr_thread.start_camera()
        self.video_thread.start()

        self.video_btn.setText("Stop Video")
        self.append_log("VIDEO", "Video started.")

    def on_kamikaze_clicked(self):
        from utils.helpers import get_local_time_ms
        if not self.last_qr_text:
            self.append_log("UI", "QR okunmadan kamikaze başlatılamaz", "HATA")
            return
        team_no = self.last_qr_team or int(self.team_no_input.text().strip() or "0")
        data = {
            "takim_numarasi": team_no,
            "baslangic_zamani": int(get_local_time_ms() / 1000),
            "bitis_zamani": int(get_local_time_ms() / 1000) + 5,
            "qrMetni": self.last_qr_text
        }
        if self.server_thread:
            self.server_thread.kamikaze_request.emit(data)
            self.append_log("UI", "Kamikaze sent.")
            self.set_mission_state("KAMIKAZE", reason="Kamikaze isteği gönderildi")
            self._schedule_kamikaze_finish(data["bitis_zamani"] - data["baslangic_zamani"])
        else:
            self.append_log("UI", "❌ Server not connected!", "HATA")

    def on_qr_detected(self, qr_text: str):
        """QR okunduğunda mission state'i setle"""
        try:
            self.last_qr_text = qr_text
            self.last_qr_team = int(self.team_no_input.text().strip() or "0")
        except Exception:
            self.last_qr_team = None
        
        # QR-based LOCK transition: SEARCH -> LOCK
        if self.mission_state == "SEARCH":
            self.set_mission_state("LOCK", reason="QR confirmed")
            self.append_log("STATE", "SEARCH -> LOCK (QR confirmed)")

    def _schedule_kamikaze_finish(self, seconds: int):
        """Kamikaze bitiş zamanına kadar mission state zamanlayıcısı"""
        if self.kamikaze_timer:
            self.kamikaze_timer.stop()
        self.kamikaze_timer = QTimer(self)
        self.kamikaze_timer.setSingleShot(True)
        self.kamikaze_timer.timeout.connect(lambda: self.set_mission_state("FINISH", reason="Kamikaze süresi doldu"))
        self.kamikaze_timer.start(max(0, int(seconds * 1000)))

    def _log_agl(self, rel_alt: float):
        """Debug logging for AGL (relative altitude) - throttled to max 2 per second"""
        current_time = time.monotonic()
        should_log = False
        # Throttle to max 2 per second (0.5 second interval)
        if (current_time - self._last_agl_log_time >= 0.5 or
            self.mission_state != self._last_agl_log_state or
            abs(rel_alt - (self._last_agl_log_rel_alt or 0.0)) > 0.1):
            should_log = True
            self._last_agl_log_time = current_time
            self._last_agl_log_state = self.mission_state
            self._last_agl_log_rel_alt = rel_alt
        
        if should_log:
            self.append_log("DEBUG", f"[AGL] rel_alt={rel_alt:.2f} state={self.mission_state}")

    def _maybe_detect_takeoff(self, telemetry: dict):
        """
        State machine: IDLE -> TAKEOFF -> SEARCH (AGL-based).
        - IDLE -> TAKEOFF: confirmed when relative_altitude (AGL) >= 1.5m for N consecutive samples
        - TAKEOFF -> SEARCH: confirmed when AGL >= 8.0m for N consecutive samples
        - Prevent same-cycle TAKEOFF->SEARCH using _takeoff_just_started flag
        """

        rel_alt = float(telemetry.get("relative_altitude", 0.0) or 0.0)

        # Debug log (throttled)
        self._log_agl(rel_alt)

        # Small clamp to avoid tiny negative noise
        if rel_alt < 0:
            rel_alt = 0.0

        # -------------------------
        # IDLE -> TAKEOFF
        # -------------------------
        if self.mission_state == "IDLE":
            # reset search counters in IDLE
            self._agl_search_hits = 0

            if rel_alt >= self._agl_takeoff_threshold:
                self._agl_takeoff_hits += 1
            else:
                self._agl_takeoff_hits = 0

            if self._agl_takeoff_hits >= self._takeoff_confirm_samples:
                self.set_mission_state("TAKEOFF", reason=f"AGL >= {self._agl_takeoff_threshold}m (confirmed)")
                self._takeoff_just_started = True
                self._agl_takeoff_hits = 0
                # IMPORTANT: return so SEARCH can't happen in same telemetry packet
                return

            return  # stay in IDLE

        # -------------------------
        # TAKEOFF -> SEARCH
        # -------------------------
        if self.mission_state == "TAKEOFF":
            # skip SEARCH check for one cycle right after TAKEOFF
            if self._takeoff_just_started:
                self._takeoff_just_started = False
                return

            if rel_alt >= self._agl_search_threshold:
                self._agl_search_hits += 1
            else:
                self._agl_search_hits = 0

            if self._agl_search_hits >= self._search_confirm_samples:
                self.set_mission_state("SEARCH", reason=f"AGL >= {self._agl_search_threshold}m (confirmed)")
                self._agl_search_hits = 0
                return

            return

        # If already SEARCH or other states, do nothing here
        return

    # ------------------ KAPATIRKEN ------------------ #
    def closeEvent(self, event):
        try:
            if self.serial_thread and self.serial_thread.isRunning():
                self.serial_thread.stop()
            if self.server_thread and self.server_thread.isRunning():
                self.server_thread.stop()
            if self.sitl_thread and self.sitl_thread.isRunning():
                self.sitl_thread.stop()
            if self.video_thread and self.video_thread.isRunning():
                self.video_thread.stop()
            if self.qr_thread and self.qr_thread.isRunning():
                self.qr_thread.stop_camera()
            if self.kamikaze_timer:
                self.kamikaze_timer.stop()
        except Exception:
            pass

        cfg = {
            "server_ip": self.manual_ip_input.text().strip(),
            "server_port": int(self.manual_port_input.text().strip() or "8000"),
            "username": self.server_user_input.text().strip(),
            "password": self.server_pass_input.text().strip(),
            "team_number": int(self.team_no_input.text().strip() or "0"),
            "serial_port": self.serial_port_input.text().strip(),
            "baudrate": int(self.serial_baud_input.text().strip() or "57600"),
        }
        save_config(cfg)

        super().closeEvent(event)

    def _force_ui_update(self):
        """UI'ı zorla güncelle - mission state geçişlerini kontrol et"""
        if not self.sitl_telemetry_active:
            return
        
        # TAKEOFF durumundayken sürekli kontrol et
        if self.mission_state == "TAKEOFF":
            if hasattr(self, 'drone_state') and self.drone_state.relative_altitude is not None:
                # Güncel relative_altitude ile takeoff kontrolü
                telemetry_mock = {
                    "relative_altitude": self.drone_state.relative_altitude
                }
                self._maybe_detect_takeoff(telemetry_mock)
