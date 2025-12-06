# utils/helpers.py

from datetime import datetime

def format_log(source: str, message: str, level: str = "BİLGİ") -> str:
    ts = datetime.now().strftime("%H:%M:%S")
    return f"[{ts}] [{level}] [{source}] {message}"
