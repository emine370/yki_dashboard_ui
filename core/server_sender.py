# core/server_sender.py

import time
import json
import requests
from datetime import datetime, timezone
from PyQt5.QtCore import QThread, pyqtSignal, pyqtSlot

from core.drone_state import DroneState

class ServerSender(QThread):
    """Sunucuya telemetri verisi gönderen thread"""

    status_changed = pyqtSignal(str)
    competitor_data_received = pyqtSignal(list)
    log_signal = pyqtSignal(str, str, str)      # kaynak, mesaj, seviye
    kamikaze_request = pyqtSignal(dict)        # UI'den gelen kamikaze için
    lock_request = pyqtSignal(dict)            # UI'den gelen kilitlenme için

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

        self.kamikaze_request.connect(self.send_kamikaze_data)
        self.lock_request.connect(self.send_lock_data)

    # ------------------ ANA THREAD ------------------ #
    def run(self):
        self.running = True
        try:
            if not self.login():
                return

            self.fetch_server_time()

            while self.running:
                if self.drone_state.connected:
                    try:
                        packet = self.create_telemetry_packet()
                        resp = self.session.post(
                            f"{self.base_url}/api/telemetri_gonder",
                            json=packet,
                            headers={"Content-Type": "application/json"},
                            timeout=5
                        )
                        if resp.status_code == 200:
                            self.log_signal.emit(
                                "SUNUCU", "Telemetri gönderildi.", "BİLGİ"
                            )
                            try:
                                data = resp.json()
                                if isinstance(data, dict) and "konumBilgileri" in data:
                                    self.competitor_data_received.emit(data["konumBilgileri"])
                            except Exception:
                                pass
                        elif resp.status_code == 401:
                            self.log_signal.emit(
                                "SUNUCU", "401 Yetki hatası, yeniden giriş deneniyor.", "UYARI"
                            )
                            if not self.login():
                                self.log_signal.emit(
                                    "SUNUCU", "Giriş yenileme başarısız.", "HATA"
                                )
                                time.sleep(5)
                        else:
                            self.log_signal.emit(
                                "SUNUCU",
                                f"Telemetri hatası HTTP {resp.status_code}: {resp.text}",
                                "HATA",
                            )
                    except requests.exceptions.RequestException as e:
                        self.log_signal.emit(
                            "SUNUCU", f" Bağlantı hatası: {e}", "HATA"
                        )
                        time.sleep(3)
                time.sleep(1)
        except Exception as e:
            self.log_signal.emit("SUNUCU", f"Kritik hata: {e}", "HATA")
        finally:
            self.running = False
            self.log_signal.emit("SUNUCU", "Sunucu thread durdu.", "BİLGİ")

    # ------------------ LOGIN ------------------ #
    def login(self) -> bool:
        try:
            self.status_changed.emit("Sunucuya giriş yapılıyor...")
            data = {"kadi": self.username, "sifre": self.password}
            r = self.session.post(
                f"{self.base_url}/api/giris",
                json=data,
                headers={"Content-Type": "application/json"},
                timeout=5,
            )
            if r.status_code == 200:
                text = r.text.strip()
                if text.isdigit():
                    self.status_changed.emit("Giriş başarılı (takım no döndü).")
                    return True
                try:
                    js = r.json()
                    token = js.get("token")
                    if token:
                        self.session.headers.update({"Authorization": f"Bearer {token}"})
                        self.status_changed.emit("Giriş başarılı (token alındı).")
                        return True
                except Exception:
                    pass
                self.status_changed.emit("Giriş başarılı.")
                return True
            else:
                self.status_changed.emit(
                    f"Giriş hatası: HTTP {r.status_code} - {r.text}"
                )
                return False
        except requests.exceptions.RequestException as e:
            self.status_changed.emit(f"Giriş bağlantı hatası: {e}")
            return False

    # ------------------ SUNUCU SAATİ ------------------ #
    def fetch_server_time(self) -> bool:
        try:
            self.status_changed.emit("Sunucu saati alınıyor...")
            r = self.session.get(f"{self.base_url}/api/sunucusaati", timeout=5)
            if r.status_code == 200:
                js = r.json()
                server_ms = (
                    ((js.get("gun", 0) * 24 + js.get("saat", 0)) * 60 + js.get("dakika", 0))
                    * 60
                    + js.get("saniye", 0)
                ) * 1000 + js.get("milisaniye", 0)
                now = datetime.now(timezone.utc)
                local_ms = (
                    ((now.day * 24 + now.hour) * 60 + now.minute) * 60 + now.second
                ) * 1000 + int(now.microsecond / 1000)
                self.server_time_skew_ms = local_ms - server_ms
                self.status_changed.emit(
                    f"Sunucu saati senkronize. Fark: {self.server_time_skew_ms} ms"
                )
                return True
            else:
                self.status_changed.emit(
                    f"Sunucu saati alınamadı: HTTP {r.status_code}"
                )
                return False
        except requests.exceptions.RequestException as e:
            self.status_changed.emit(f"Sunucu saati hatası: {e}")
            return False

    # ------------------ TELEMETRİ PAKETİ ------------------ #
    def create_telemetry_packet(self) -> dict:
        from math import degrees

        try:
            synced_ts = time.time() - self.server_time_skew_ms / 1000.0
            synced_dt = datetime.fromtimestamp(synced_ts, tz=timezone.utc)

            heading = (float(self.drone_state.heading) + 360.0) % 360.0

            packet = {
                "takim_numarasi": self.team_number,
                "iha_enlem": round(float(self.drone_state.latitude or 0.0), 7),
                "iha_boylam": round(float(self.drone_state.longitude or 0.0), 7),
                "iha_irtifa": int(round(float(self.drone_state.altitude or 0.0))),
                "iha_dikilme": int(round(degrees(float(self.drone_state.pitch or 0.0)))),
                "iha_yonelme": int(round(heading)),
                "iha_yatis": int(round(degrees(float(self.drone_state.roll or 0.0)))),
                "iha_hiz": float(round(float(self.drone_state.speed or 0.0), 1)),
                "iha_batarya": int(self.drone_state.battery_percent or 0),
                "iha_otonom": 1 if self.drone_state.mode and "AUTO" in self.drone_state.mode.upper() else 0,
                "iha_kilitlenme": 0,
                "hedef_merkez_X": 0,
                "hedef_merkez_Y": 0,
                "hedef_genislik": 0,
                "hedef_yukseklik": 0,
                "gps_saati": {
                    "saat": synced_dt.hour,
                    "dakika": synced_dt.minute,
                    "saniye": synced_dt.second,
                    "milisaniye": int(synced_dt.microsecond / 1000),
                },
            }
            return packet
        except Exception as e:
            self.log_signal.emit("SUNUCU", f"Telemetri paket hatası: {e}", "HATA")
            now = datetime.now()
            return {
                "takim_numarasi": self.team_number,
                "iha_enlem": 0.0,
                "iha_boylam": 0.0,
                "iha_irtifa": 0,
                "iha_dikilme": 0,
                "iha_yonelme": 0,
                "iha_yatis": 0,
                "iha_hiz": 0.0,
                "iha_batarya": 100,
                "iha_otonom": 0,
                "iha_kilitlenme": 0,
                "hedef_merkez_X": 0,
                "hedef_merkez_Y": 0,
                "hedef_genislik": 0,
                "hedef_yukseklik": 0,
                "gps_saati": {
                    "saat": now.hour,
                    "dakika": now.minute,
                    "saniye": now.second,
                    "milisaniye": int(now.microsecond / 1000),
                },
            }

    # ------------------ KAMİKAZE ------------------ #
    @pyqtSlot(dict)
    def send_kamikaze_data(self, data: dict):
        """UI'den gelen kamikaze paketini sunucuya yollar."""
        try:
            url = f"{self.base_url}/api/kamikaze_bilgisi"
            self.status_changed.emit("Kamikaze verisi gönderiliyor...")
            r = self.session.post(
                url,
                json=data,
                headers={"Content-Type": "application/json"},
                timeout=5,
            )
            if r.status_code == 200:
                self.status_changed.emit("Kamikaze verisi gönderildi.")
                self.log_signal.emit("SUNUCU", "Kamikaze verisi OK", "BİLGİ")
            else:
                self.status_changed.emit(
                    f"Kamikaze hatası: HTTP {r.status_code} - {r.text}"
                )
                self.log_signal.emit(
                    "SUNUCU",
                    f"Kamikaze HTTP {r.status_code}: {r.text}",
                    "HATA",
                )
        except requests.exceptions.RequestException as e:
            self.status_changed.emit(f"Kamikaze bağlantı hatası: {e}")
            self.log_signal.emit("SUNUCU", f"Kamikaze bağ. hatası: {e}", "HATA")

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

    def stop(self):
        self.running = False
        self.wait(2000)
