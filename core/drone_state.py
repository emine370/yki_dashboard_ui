# core/drone_state.py

from dataclasses import dataclass

@dataclass
class DroneState:
    """Drone'un tüm telemetri durum bilgileri"""
    connected: bool = False
    armed: bool = False
    mode: str = "UNKNOWN"

    battery: float = 0.0
    battery_percent: int = 0
    battery_current: float = 0.0
    battery_health: str = "Bilinmiyor"
    battery_temperature: float = 0.0
    power_consumption: float = 0.0

    cell_count: int = 0
    min_cell_voltage: float = 0.0
    cell_balance: str = "Bilinmiyor"

    altitude: float = 0.0
    latitude: float = 0.0
    longitude: float = 0.0
    speed: float = 0.0
    heading: float = 0.0

    satellites: int = 0
    rssi: int = -1
    temperature: float = 0.0
    pressure: float = 0.0

    roll: float = 0.0
    pitch: float = 0.0
    yaw: float = 0.0
