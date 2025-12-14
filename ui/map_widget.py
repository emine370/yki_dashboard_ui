# ui/map_widget.py

import os
import tempfile
import time
import folium

from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtCore import QUrl


class MapWidget(QWebEngineView):
    """Drone ve rakipleri gösteren harita widget'i"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 240)

        self.current_lat = 39.9334
        self.current_lon = 32.8597
        self.current_alt = 0.0
        self.current_heading = 0.0
        self.markers = {}  # key: marker_id, value: marker payload
        self.last_update = 0

        self.temp_dir = tempfile.mkdtemp()
        self.map_file = os.path.join(self.temp_dir, "map.html")

        self.update_map(force=True)

    def update_own(self, lat: float, lon: float, alt: float, heading: float):
        self._upsert_marker(
            marker_id="OUR_DRONE",
            lat=lat,
            lon=lon,
            alt=alt,
            heading=heading,
            color="#00aaff",
            radius=7,
            label="Bizim IHA",
        )
        self.current_lat = lat
        self.current_lon = lon
        self.current_alt = alt
        self.current_heading = heading
        self.update_map()

    def update_competitors(self, competitor_list):
        """ServerSender'dan gelen rakip listesi"""
        # Eski rakip marker'larını temizle (kilitli hedef hariç)
        self.markers = {
            k: v for k, v in self.markers.items()
            if not (k.startswith("TARGET_") and k != "TARGET_LOCKED")
        }

        for c in competitor_list:
            if isinstance(c, dict) and "takim_numarasi" in c:
                team_id = c["takim_numarasi"]
                lat = c.get("iha_enlem", 0)
                lon = c.get("iha_boylam", 0)
                alt = c.get("iha_irtifa", 0)
                heading = c.get("heading", 0)
                self._upsert_marker(
                    marker_id=f"TARGET_{team_id}",
                    lat=lat,
                    lon=lon,
                    alt=alt,
                    heading=heading,
                    color="#ff3333",
                    radius=6,
                    label=f"Rakip {team_id}",
                )
        self.update_map()

    def update_locked_target(self, lat: float, lon: float, alt: float, heading: float):
        """Kilitli hedefi güncel konumuyla tek marker olarak tut."""
        self._upsert_marker(
            marker_id="TARGET_LOCKED",
            lat=lat,
            lon=lon,
            alt=alt,
            heading=heading,
            color="#ffa500",
            radius=7,
            label="Kilitli Hedef",
        )
        self.update_map(force=True)

    def update_custom_marker(self, marker_id: str, lat: float, lon: float, alt: float, heading: float, color: str = "#8e44ad", radius: int = 6, label: str = None, force: bool = False):
        """Özel marker upsert; OUR_DRONE haricindeki noktalar için kullan."""
        label = label or marker_id
        self._upsert_marker(
            marker_id=marker_id,
            lat=lat,
            lon=lon,
            alt=alt,
            heading=heading,
            color=color,
            radius=radius,
            label=label,
        )
        self.update_map(force=force)

    def update_map(self, force: bool = False):
        now = time.time()
        if not force and now - self.last_update < 3:
            return
        self.last_update = now

        center = [self.current_lat, self.current_lon]

        m = folium.Map(location=center, zoom_start=16, tiles=None)
        folium.TileLayer(
            tiles="https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}",
            attr="Google Satellite",
            name="Uydu",
            overlay=False,
            control=True,
        ).add_to(m)

        for marker in self.markers.values():
            lat = marker.get("lat", 0)
            lon = marker.get("lon", 0)
            if lat == 0 and lon == 0:
                continue
            alt = marker.get("alt", 0.0)
            heading = marker.get("heading", 0.0)
            label = marker.get("label", "Marker")
            popup = f"{label}\nAlt: {alt} m\nHeading: {heading}"
            folium.CircleMarker(
                [lat, lon],
                radius=marker.get("radius", 6),
                color=marker.get("color", "#007bff"),
                fill=True,
                fill_opacity=0.9,
                popup=popup,
            ).add_to(m)

        m.save(self.map_file)
        self.load(QUrl.fromLocalFile(self.map_file))

    def _upsert_marker(self, marker_id: str, lat: float, lon: float, alt: float, heading: float, color: str, radius: int, label: str):
        """Tek bir marker'ı ID bazlı upsert eder."""
        if marker_id is None:
            return
        self.markers[marker_id] = {
            "lat": lat,
            "lon": lon,
            "alt": alt,
            "heading": heading,
            "color": color,
            "radius": radius,
            "label": label,
        }

    def closeEvent(self, event):
        try:
            if os.path.exists(self.map_file):
                os.remove(self.map_file)
            os.rmdir(self.temp_dir)
        except Exception:
            pass
        super().closeEvent(event)
