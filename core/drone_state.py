# core/drone_state.py

from PyQt5.QtCore import QObject, pyqtSignal


class DroneState(QObject):
    """Drone'un tüm telemetri durum bilgileri ve mission state sinyali."""

    mission_state_changed = pyqtSignal(str)

    def __init__(self):
        super().__init__()

        # Connection / mode
        self.connected: bool = False
        self.armed: bool = False
        self.mode: str = "UNKNOWN"
        self.state: str = ""
        self._mission_state: str = "IDLE"

        # Battery
        self.battery: float = 0.0
        self.battery_percent: int = 0
        self.battery_current: float = 0.0
        self.battery_health: str = "Bilinmiyor"
        self.battery_temperature: float = 0.0
        self.power_consumption: float = 0.0

        # Battery details
        self.cell_count: int = 0
        self.min_cell_voltage: float = 0.0
        self.cell_balance: str = "Bilinmiyor"

        # Flight data
        self.altitude: float = 0.0
        self.latitude: float = 0.0
        self.longitude: float = 0.0
        self.speed: float = 0.0
        self.heading: float = 0.0
        self.absolute_altitude: float = 0.0
        self.relative_altitude: float = 0.0
        self.ground_speed: float = 0.0
        self.climb_rate: float = 0.0

        # Environment
        self.satellites: int = 0
        self.rssi: int = -1
        self.temperature: float = 0.0
        self.pressure: float = 0.0

        # Attitude
        self.roll: float = 0.0
        self.pitch: float = 0.0
        self.yaw: float = 0.0

    @property
    def mission_state(self) -> str:
        return self._mission_state

    @mission_state.setter
    def mission_state(self, value: str) -> None:
        if value is None:
            return
        new_state = str(value).upper()
        if new_state == self._mission_state:
            return
        self._mission_state = new_state
        self.mission_state_changed.emit(new_state)
