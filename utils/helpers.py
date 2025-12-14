# utils/helpers.py

from datetime import datetime
import time

def format_log(source: str, message: str, level: str = "BİLGİ") -> str:
    ts = datetime.now().strftime("%H:%M:%S")
    return f"[{ts}] [{level}] [{source}] {message}"

def get_local_time_ms() -> int:
    """Get current local time in milliseconds since epoch"""
    return int(time.time() * 1000)

def format_time_ms(timestamp_ms: int) -> str:
    """Format timestamp in milliseconds to readable string"""
    dt = datetime.fromtimestamp(timestamp_ms / 1000.0)
    return dt.strftime("%H:%M:%S.%f")[:-3]  # Include milliseconds

def calculate_time_diff_ms(local_ms: int, server_ms: int) -> int:
    """Calculate time difference between local and server time in milliseconds"""
    return abs(local_ms - server_ms)
