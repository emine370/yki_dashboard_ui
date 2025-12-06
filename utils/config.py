# utils/config.py

import json
import os

DEFAULT_CONFIG = {
    "server_ip": "127.0.0.1",
    "server_port": 5000,
    "username": "kgmtoy",
    "password": "W2naaUEUR6",
    "team_number": 39,
    "serial_port": "COM3",
    "baudrate": 57600,
}

CONFIG_FILE = "config.json"

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            cfg = DEFAULT_CONFIG.copy()
            cfg.update(data)
            return cfg
        except Exception:
            return DEFAULT_CONFIG
    return DEFAULT_CONFIG

def save_config(cfg: dict):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception:
        pass
