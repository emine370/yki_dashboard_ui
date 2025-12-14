# core/server_sender.py

import time
import json
import requests
import socketio
from datetime import datetime, timezone
from PyQt5.QtCore import QThread, pyqtSignal, pyqtSlot

from core.drone_state import DroneState

class ServerSender(QThread):
    """Sunucuya telemetri gönderen + WebSocket'ten telemetry alan thread"""

    status_changed = pyqtSignal(str)
    competitor_data_received = pyqtSignal(list)
    log_signal = pyqtSignal(str, str, str)
    telemetry_received = pyqtSignal(dict)   # YENİ: telemetry UI'ye iletilecek
    time_sync_result = pyqtSignal(int, int, int)  # local_ms, server_ms, diff_ms
    time_sync_request = pyqtSignal()  # Request time sync from UI

    kamikaze_request = pyqtSignal(dict)
    lock_request = pyqtSignal(dict)

    def __init__(self, ip: str, port: int, drone_state: DroneState,
                 username: str, password: str, team_number: int):
        super().__init__()
        self.ip = ip
        self.port = int(port)
        self.drone_state = drone_state
        self.username = username
        self.password = password
        self.team_number = int(team_number)
        self.running = False
        self.base_url = f"http://{self.ip}:{self.port}"
        self.session = requests.Session()
        self.server_time_skew_ms = 0

        # --- SOCKET.IO CLIENT ---
        self.sio = socketio.Client()

        # WebSocket eventleri
        self.sio.on("telemetry", self.on_telemetry_ws)

        self.kamikaze_request.connect(self.send_kamikaze_data)
        self.lock_request.connect(self.send_lock_data)
        self.time_sync_request.connect(self.sync_time)

    # ------------------------------------------------------------------
    # WEBSOCKET TELEMETRY EVENT HANDLER
    # ------------------------------------------------------------------
    def on_telemetry_ws(self, data):
        """Sunucudan gelen telemetry paketini UI'ye iletir."""
        try:
            self.telemetry_received.emit(data)
        except Exception as e:
            print("Telemetry emit error:", e)

    # ------------------------------------------------------------------
    # ANA THREAD
    # ------------------------------------------------------------------
    def run(self):
        self.running = True
        try:
            if not self.login():
                return

            # --- WebSocket bağlantısı ---
            try:
                ws_url = f"http://{self.ip}:{self.port}"
                self.sio.connect(ws_url)
                self.log_signal.emit("SUNUCU", "WebSocket bağlandı.", "BİLGİ")
            except Exception as e:
                self.log_signal.emit("SUNUCU", f"WebSocket bağlanamadı: {e}", "HATA")

            self.fetch_server_time()

            # --- Telemetri periyodik gönderimi ---
            while self.running:
                if self.drone_state.connected:
                    self.send_telemetry_http()
                time.sleep(1)

        except Exception as e:
            self.log_signal.emit("SUNUCU", f"Kritik hata: {e}", "HATA")
        finally:
            self.running = False
            try:
                self.sio.disconnect()
            except:
                pass
            self.log_signal.emit("SUNUCU", "Sunucu thread durdu.", "BİLGİ")

    # ------------------------------------------------------------------
    # TELEMETRI HTTP POST
    # ------------------------------------------------------------------
    def send_telemetry_http(self):
        try:
            packet = self.create_telemetry_packet()
            resp = self.session.post(
                f"{self.base_url}/api/telemetri_gonder",
                json=packet,
                timeout=5
            )
        except Exception as e:
            self.log_signal.emit("SUNUCU", f"Telemetri HTTP hatası: {e}", "HATA")

    # ------------------------------------------------------------------
    # LOGIN
    # ------------------------------------------------------------------
    def login(self) -> bool:
        try:
            self.status_changed.emit("Sunucuya giriş yapılıyor...")
            data = {"kadi": self.username, "sifre": self.password}
            r = self.session.post(
                f"{self.base_url}/api/giris",
                json=data,
                timeout=5
            )
            if r.status_code == 200:
                self.status_changed.emit("Giriş başarılı.")
                return True
            else:
                self.status_changed.emit(f"Giriş hatası: {r.status_code}")
                return False
        except Exception as e:
            self.status_changed.emit(f"Giriş bağlantı hatası: {e}")
            return False

    # ------------------------------------------------------------------
    # SUNUCU SAATİ
    # ------------------------------------------------------------------
    def fetch_server_time(self):
        try:
            r = self.session.get(f"{self.base_url}/api/sunucusaati", timeout=5)
            return True
        except:
            return False


    def sync_time(self):
        """Send local time to server and get server time, calculate difference"""
        try:
            from utils.helpers import get_local_time_ms
            local_ms = get_local_time_ms()

            # Request server time
            r = self.session.get(f"{self.base_url}/api/sunucusaati", timeout=5)

            if r.status_code == 200:
                response = r.json()
                server_ms = response.get("server_time_ms", local_ms)
                diff_ms = abs(local_ms - server_ms)
                self.time_sync_result.emit(local_ms, server_ms, diff_ms)
                return True
            else:
                self.log_signal.emit("SUNUCU", f"Time sync hatası: HTTP {r.status_code}", "HATA")
                return False

        except Exception as e:
            self.log_signal.emit("SUNUCU", f"Time sync bağlantı hatası: {e}", "HATA")
            return False

    # ------------------------------------------------------------------
    # TELEMETRY PACKET
    # ------------------------------------------------------------------
    def create_telemetry_packet(self) -> dict:
        return {
            "takim_numarasi": self.team_number,
            "iha_enlem": float(self.drone_state.latitude or 0.0),
            "iha_boylam": float(self.drone_state.longitude or 0.0),
            "iha_irtifa": int(self.drone_state.altitude or 0),
            "iha_hiz": float(self.drone_state.speed or 0.0),
            "iha_batarya": int(self.drone_state.battery_percent or 0),
        }

    # ------------------------------------------------------------------
    # KAMİKAZE
    # ------------------------------------------------------------------
    @pyqtSlot(dict)
    def send_kamikaze_data(self, data: dict):
        try:
            url = f"{self.base_url}/api/kamikaze_bilgisi"
            r = self.session.post(url, json=data, timeout=5)
        except:
            pass

    # ------------------ KİLİTLENME ------------------ #
    @pyqtSlot(dict)
    def send_lock_data(self, data: dict):
        """UI'den gelen kilitlenme paketini sunucuya yollar."""
        try:
            url = f"{self.base_url}/api/kilitlenme_bilgisi"
            self.status_changed.emit("Kilitlenme verisi gönderiliyor...")
            r = self.session.post(
                url,
                json=data,
                headers={"Content-Type": "application/json"},
                timeout=5,
           )
            if r.status_code == 200:
                self.status_changed.emit("Kilitlenme verisi gönderildi.")
                self.log_signal.emit("SUNUCU", "Kilitlenme verisi OK", "BİLGİ")
            else:
                self.status_changed.emit(
                    f"Kilitlenme hatası: HTTP {r.status_code} - {r.text}"
                )
                self.log_signal.emit(
                    "SUNUCU",
                    f"Kilitlenme HTTP {r.status_code}: {r.text}",
                    "HATA",
                )
        except requests.exceptions.RequestException as e:
            self.status_changed.emit(f"Kilitlenme bağlantı hatası: {e}")
            self.log_signal.emit("SUNUCU", f"Kilitlenme bağ. hatası: {e}", "HATA")



    def start_scenario(self):
        """Send a predefined scenario start request to the server."""
        try:
            data = {
                "drones": [
                    {
                        "id": 39,
                        "scenario": "hss_approach",
                        "lat": self.drone_state.latitude,
                        "lon": self.drone_state.longitude,
                    }
                ]
            }
            self.session.post(f"{self.base_url}/start_multiple", json=data)
            self.log_signal.emit("SUNUCU", "Scenario start request sent.", "BŽøLGŽø")
        except requests.exceptions.RequestException as exc:
            self.log_signal.emit("SUNUCU", f"Scenario start failed: {exc}", "HATA")

    # ------------------------------------------------------------------
    # STOP
    # ------------------------------------------------------------------
    def stop(self):
        self.running = False
        try:
            self.sio.disconnect()
        except:
            pass
        self.wait(2000)
