# core/serial_reader.py

import time
from datetime import datetime
from PyQt5.QtCore import QThread, pyqtSignal
from pymavlink import mavutil

class SerialReader(QThread):
    """USB Pixhawk MAVLink okuyucu thread"""

    data_received = pyqtSignal(dict)
    status_changed = pyqtSignal(str)

    def __init__(self, port="/dev/ttyUSB0", baudrate=57600):
        super().__init__()
        self.port = port
        self.baudrate = baudrate
        self.running = False
        self.connection = None
        self.mavlink_connection = None

    def run(self):
        self.running = True
        self.status_changed.emit("Bağlanıyor...")

        try:
            self.connection = mavutil.mavlink_connection(self.port, baud=self.baudrate)
            self.mavlink_connection = self.connection

            self.connection.wait_heartbeat()
            self.status_changed.emit(
                f"Bağlandı: SYS={self.connection.target_system}, COMP={self.connection.target_component}"
            )

            # Güvenlik parametreleri (senin kodundan)
            try:
                self.connection.mav.param_set_send(
                    self.connection.target_system,
                    self.connection.target_component,
                    b'BRD_SAFETYENABLE',
                    0.0,
                    mavutil.mavlink.MAV_PARAM_TYPE_REAL32
                )
                self.connection.mav.param_set_send(
                    self.connection.target_system,
                    self.connection.target_component,
                    b'ARMING_CHECK',
                    4.0,
                    mavutil.mavlink.MAV_PARAM_TYPE_REAL32
                )
                self.connection.mav.param_set_send(
                    self.connection.target_system,
                    self.connection.target_component,
                    b'FS_THR_ENABLE',
                    0.0,
                    mavutil.mavlink.MAV_PARAM_TYPE_REAL32
                )
            except Exception as e:
                print("Parametre gönderim hatası:", e)

            while self.running:
                msg = self.connection.recv_match(blocking=True, timeout=1)
                if msg:
                    parsed = self.parse_mavlink_message(msg)
                    if parsed:
                        self.data_received.emit(parsed)

        except Exception as e:
            self.status_changed.emit(f"Bağlantı hatası: {e}")
            print("SerialReader error:", e)

    # -----------------------------
    # MAVLINK MESAJ PARSE FONKSİYONU
    # -----------------------------
    def parse_mavlink_message(self, msg):
        msg_type = msg.get_type()
        data = {}

        if msg_type == "HEARTBEAT":
            data["armed"] = (msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED) != 0
            data["mode"] = mavutil.mode_string_v10(msg)

        elif msg_type == "SYS_STATUS":
            if msg.voltage_battery > 0:
                data["battery"] = msg.voltage_battery / 1000.0
            if msg.battery_remaining >= 0:
                data["battery_percent"] = msg.battery_remaining
            if msg.current_battery >= 0:
                data["battery_current"] = msg.current_battery / 100.0

        elif msg_type == "BATTERY_STATUS":
            if msg.voltages[0] != 65535:
                data["battery"] = msg.voltages[0] / 1000.0

        elif msg_type == "VFR_HUD":
            data["altitude"] = msg.alt
            data["speed"] = msg.groundspeed
            data["heading"] = msg.heading

        elif msg_type == "GPS_RAW_INT":
            data["latitude"] = msg.lat / 1e7
            data["longitude"] = msg.lon / 1e7
            data["satellites"] = msg.satellites_visible

        elif msg_type == "ATTITUDE":
            data["roll"] = msg.roll
            data["pitch"] = msg.pitch
            data["yaw"] = msg.yaw

        if data:
            data["timestamp"] = time.time()
            return data

        return None

    def stop(self):
        self.running = False
        if self.connection:
            self.connection.close()
        self.wait()
