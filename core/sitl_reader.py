# core/sitl_reader.py

import time
from PyQt5.QtCore import QThread, pyqtSignal
from typing import Optional

# Try to import dronekit (preferred)
try:
    from dronekit import connect, VehicleMode, LocationGlobalRelative
    DRONEKIT_AVAILABLE = True
except ImportError:
    DRONEKIT_AVAILABLE = False

# Try to import pymavlink (fallback)
try:
    from pymavlink import mavutil
    PYMAVLINK_AVAILABLE = True
except ImportError:
    PYMAVLINK_AVAILABLE = False
    mavutil = None


class SITLThread(QThread):
    """ArduPilot SITL MAVLink connection thread using dronekit (preferred) or pymavlink"""

    telemetry_received = pyqtSignal(dict)
    status_changed = pyqtSignal(str)
    error_occurred = pyqtSignal(str)

    def __init__(self, connection_string: str = "udp:127.0.0.1:14550", parent=None):
        super().__init__(parent)
        self.connection_string = connection_string
        self.running = False
        self.vehicle = None
        self.mavlink_connection = None
        self.use_dronekit = False
        self._last_flight_mode = ""
        # Last-known values for stable telemetry emission
        self._last_is_armed = False
        self._last_abs_alt = None
        self._last_rel_alt = None
        self._last_climb = None
        self._last_lat = None
        self._last_lon = None
        self._last_ground_speed = None
        self._last_heading = None
        self._last_battery_voltage = None
        self._last_battery_current = None
        # Debug flag for logging first non-zero relative altitude
        self._rel_alt_logged = False
        # Stream rate requested flag
        self._stream_requested = False

    def run(self):
        """Main thread loop - connects to SITL and reads telemetry"""
        self.running = True
        self.status_changed.emit("SITL'ye bağlanıyor...")

        try:
            if self.use_dronekit:
                self._run_dronekit()
            else:
                self._run_pymavlink()
        except Exception as e:
            self.error_occurred.emit(f"SITL bağlantı hatası: {e}")
            self.status_changed.emit(f"❌ SITL bağlantı hatası: {e}")
        finally:
            self.running = False
            self._cleanup()

    def _run_dronekit(self):
        """Connect using dronekit (preferred method)"""
        try:
            self.vehicle = connect(self.connection_string, wait_ready=False, timeout=10)
            self.status_changed.emit("✅ SITL bağlandı (dronekit)")

            # Wait for vehicle to be ready
            while not self.vehicle.armed and self.running:
                time.sleep(0.1)

            # Main telemetry loop
            while self.running:
                if self.vehicle is None:
                    break

                try:
                    # Read all telemetry data
                    telemetry = {
                        "timestamp": time.time(),
                        "latitude": self.vehicle.location.global_frame.lat if self.vehicle.location.global_frame else 0.0,
                        "longitude": self.vehicle.location.global_frame.lon if self.vehicle.location.global_frame else 0.0,
                        "absolute_altitude": self.vehicle.location.global_frame.alt if self.vehicle.location.global_frame else 0.0,
                        "relative_altitude": self.vehicle.location.global_relative_frame.alt if self.vehicle.location.global_relative_frame else 0.0,
                        "ground_speed": self.vehicle.groundspeed if hasattr(self.vehicle, 'groundspeed') else 0.0,
                        "heading": self.vehicle.heading if hasattr(self.vehicle, 'heading') else 0.0,
                        "battery_voltage": self.vehicle.battery.voltage if hasattr(self.vehicle, 'battery') and self.vehicle.battery else 0.0,
                        "battery_current": self.vehicle.battery.current if hasattr(self.vehicle, 'battery') and self.vehicle.battery else 0.0,
                        "flight_mode": self.vehicle.mode.name if hasattr(self.vehicle, 'mode') else "UNKNOWN",
                        "is_armed": self.vehicle.armed if hasattr(self.vehicle, 'armed') else False,
                        "climb_rate": self.vehicle.velocity[2] if hasattr(self.vehicle, 'velocity') and len(self.vehicle.velocity) > 2 else 0.0,
                    }

                    self.telemetry_received.emit(telemetry)
                    self.msleep(50)  # 20 Hz update rate

                except Exception as e:
                    self.error_occurred.emit(f"Telemetry okuma hatası: {e}")
                    self.msleep(500)

        except Exception as e:
            raise Exception(f"Dronekit bağlantı hatası: {e}")

    def _run_pymavlink(self):
        """Connect using pure pymavlink (fallback method) - OPTIMIZED FOR SPEED"""
        if not PYMAVLINK_AVAILABLE or mavutil is None:
            raise Exception("pymavlink not available. Please install: pip install pymavlink")
            
        try:
            self.mavlink_connection = mavutil.mavlink_connection(self.connection_string)
            self.status_changed.emit("✅ SITL bağlandı (pymavlink)")

            # Wait for heartbeat
            self.mavlink_connection.wait_heartbeat()
            
            # REQUEST HIGH-SPEED DATA STREAMS (20 Hz)
            self._request_data_streams(20)

            # Main telemetry loop
            last_emit_time = 0.0
            emit_interval = 0.05  # 50ms = 20 Hz telemetry emission
            
            while self.running:
                # NON-BLOCKING read with NO timeout (instant return)
                msg = self.mavlink_connection.recv_match(blocking=False)
                
                if msg:
                    self._parse_mavlink_message(msg)

                # Emit telemetry at 20 Hz with always-present last-known values
                current_time = time.time()
                if current_time - last_emit_time >= emit_interval:
                    # Always include relative_altitude (AGL) from GLOBAL_POSITION_INT
                    # Default to 0.0 if not yet received
                    rel_alt_value = float(self._last_rel_alt if self._last_rel_alt is not None else 0.0)
                    
                    telemetry_out = {
                        "timestamp": current_time,
                        "is_armed": bool(self._last_is_armed),
                        "flight_mode": self._last_flight_mode or "UNKNOWN",
                        "absolute_altitude": float(self._last_abs_alt if self._last_abs_alt is not None else 0.0),
                        "relative_altitude": rel_alt_value,
                        "climb_rate": float(self._last_climb if self._last_climb is not None else 0.0),
                    }
                    # Include lat/lon if available
                    if self._last_lat is not None:
                        telemetry_out["latitude"] = float(self._last_lat)
                    if self._last_lon is not None:
                        telemetry_out["longitude"] = float(self._last_lon)
                    # Include other fields if available
                    if self._last_ground_speed is not None:
                        telemetry_out["ground_speed"] = float(self._last_ground_speed)
                    if self._last_heading is not None:
                        telemetry_out["heading"] = float(self._last_heading)
                    if self._last_battery_voltage is not None:
                        telemetry_out["battery_voltage"] = float(self._last_battery_voltage)
                    if self._last_battery_current is not None:
                        telemetry_out["battery_current"] = float(self._last_battery_current)
                    
                    self.telemetry_received.emit(telemetry_out)
                    last_emit_time = current_time
                
                # Small sleep to prevent CPU thrashing (10ms)
                self.msleep(10)

        except Exception as e:
            raise Exception(f"Pymavlink bağlantı hatası: {e}")

    def _request_data_streams(self, rate_hz: int):
        """Request high-speed data streams from SITL"""
        if not self.mavlink_connection or self._stream_requested:
            return
        
        try:
            # Request all message types at specified rate
            stream_types = [
                mavutil.mavlink.MAV_DATA_STREAM_ALL,
                mavutil.mavlink.MAV_DATA_STREAM_RAW_SENSORS,
                mavutil.mavlink.MAV_DATA_STREAM_EXTENDED_STATUS,
                mavutil.mavlink.MAV_DATA_STREAM_RC_CHANNELS,
                mavutil.mavlink.MAV_DATA_STREAM_POSITION,
                mavutil.mavlink.MAV_DATA_STREAM_EXTRA1,
                mavutil.mavlink.MAV_DATA_STREAM_EXTRA2,
                mavutil.mavlink.MAV_DATA_STREAM_EXTRA3,
            ]
            
            for stream_id in stream_types:
                self.mavlink_connection.mav.request_data_stream_send(
                    self.mavlink_connection.target_system,
                    self.mavlink_connection.target_component,
                    stream_id,
                    rate_hz,  # Hz
                    1  # Enable
                )
            
            self._stream_requested = True
            self.status_changed.emit(f"🔥 Stream rate: {rate_hz} Hz")
            
        except Exception as e:
            self.error_occurred.emit(f"Stream request error: {e}")

    def _parse_mavlink_message(self, msg):
        """Parse MAVLink messages (pymavlink fallback) and update last-known values"""
        if not PYMAVLINK_AVAILABLE or mavutil is None:
            return
            
        msg_type = msg.get_type()

        if msg_type == "HEARTBEAT":
            base_mode = getattr(msg, "base_mode", 0)
            self._last_is_armed = bool(
                base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED
            )
            mapped_mode = self._map_custom_mode(getattr(msg, "custom_mode", None))
            if mapped_mode:
                self._last_flight_mode = mapped_mode

        elif msg_type == "SYS_STATUS":
            if msg.voltage_battery > 0:
                self._last_battery_voltage = msg.voltage_battery / 1000.0
            if msg.current_battery >= 0:
                self._last_battery_current = msg.current_battery / 100.0

        elif msg_type == "VFR_HUD":
            # DO NOT overwrite relative_altitude using msg.alt (that's AMSL for ArduPilot)
            # Only update speed/heading/climb
            self._last_climb = msg.climb
            self._last_ground_speed = msg.groundspeed
            self._last_heading = msg.heading

        elif msg_type == "GLOBAL_POSITION_INT":
            # Use ONLY GLOBAL_POSITION_INT for AGL (relative_altitude)
            # relative_alt is in millimeters, convert to meters
            self._last_abs_alt = msg.alt / 1000.0
            self._last_rel_alt = msg.relative_alt / 1000.0
            self._last_lat = msg.lat / 1e7
            self._last_lon = msg.lon / 1e7
            
            # Log once when relative_altitude becomes > 0 for debugging
            if not self._rel_alt_logged and self._last_rel_alt is not None and self._last_rel_alt > 0:
                print(f"[SITL] 🚀 Relative altitude (AGL) detected: {self._last_rel_alt:.2f} m")
                self._rel_alt_logged = True

        elif msg_type == "GPS_RAW_INT":
            # Only update if GLOBAL_POSITION_INT hasn't set them
            if self._last_lat is None:
                self._last_lat = msg.lat / 1e7
            if self._last_lon is None:
                self._last_lon = msg.lon / 1e7

    def _map_custom_mode(self, custom_mode) -> str:
        """Map ArduCopter custom_mode to readable flight mode."""
        mapping = {
            0: "STABILIZE",
            3: "AUTO",
            4: "GUIDED",
            5: "LOITER",
            6: "RTL",
            9: "LAND",
        }
        try:
            code = int(custom_mode)
        except (TypeError, ValueError):
            return ""
        return mapping.get(code, f"UNKNOWN ({code})")

    def _cleanup(self):
        """Clean up connections"""
        try:
            if self.vehicle:
                self.vehicle.close()
                self.vehicle = None
            if self.mavlink_connection:
                self.mavlink_connection.close()
                self.mavlink_connection = None
        except Exception:
            pass
        self._last_flight_mode = ""
        self._last_is_armed = False
        self._last_abs_alt = None
        self._last_rel_alt = None
        self._last_climb = None
        self._last_lat = None
        self._last_lon = None
        self._last_ground_speed = None
        self._last_heading = None
        self._last_battery_voltage = None
        self._last_battery_current = None
        self._rel_alt_logged = False
        self._stream_requested = False

    def stop(self):
        """Stop the thread"""
        self.running = False
        self._cleanup()
        self.wait(3000)
