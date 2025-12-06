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

        self.competitors = {}   # {takim_no: dict}
        self.last_update = 0

        self.temp_dir = tempfile.mkdtemp()
        self.map_file = os.path.join(self.temp_dir, "map.html")

        self.update_map(force=True)

    def update_own(self, lat: float, lon: float, alt: float, heading: float):
        self.current_lat = lat
        self.current_lon = lon
        self.current_alt = alt
        self.current_heading = heading
        self.update_map()

    def update_competitors(self, competitor_list):
        """ServerSender'dan gelen rakip listesi"""
        self.competitors.clear()
        for c in competitor_list:
            if isinstance(c, dict) and "takim_numarasi" in c:
                self.competitors[c["takim_numarasi"]] = c
        self.update_map()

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

        # Drone marker
        folium.CircleMarker(
            [self.current_lat, self.current_lon],
            radius=7,
            color="#00aaff",
            fill=True,
            fill_opacity=0.9,
            popup=f"Bizim IHA\nAlt: {self.current_alt} m\nHeading: {self.current_heading}",
        ).add_to(m)

        # Rakipler
        for team_id, c in self.competitors.items():
            lat = c.get("iha_enlem", 0)
            lon = c.get("iha_boylam", 0)
            alt = c.get("iha_irtifa", 0)
            if lat == 0 and lon == 0:
                continue
            folium.CircleMarker(
                [lat, lon],
                radius=6,
                color="#ff3333",
                fill=True,
                fill_opacity=0.9,
                popup=f"Rakip {team_id}\nAlt: {alt} m",
            ).add_to(m)

        m.save(self.map_file)
        self.load(QUrl.fromLocalFile(self.map_file))

    def closeEvent(self, event):
        try:
            if os.path.exists(self.map_file):
                os.remove(self.map_file)
            os.rmdir(self.temp_dir)
        except Exception:
            pass
        super().closeEvent(event)
