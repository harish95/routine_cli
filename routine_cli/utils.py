import os
import psutil
import time
import logging
import threading
from typing import Dict, Any, Tuple
from dotenv import load_dotenv

# Load env variables
load_dotenv()

# Env Constants
DB_PATH = os.getenv("ROUTIE_DB_PATH", "routine_scheduler.db")
PORT = int(os.getenv("ROUTIE_PORT", "18273"))
HOST = os.getenv("ROUTIE_HOST", "127.0.0.1")
LOG_LEVEL_STR = os.getenv("ROUTIE_LOG_LEVEL", "INFO").upper()

LOG_LEVEL = getattr(logging, LOG_LEVEL_STR, logging.INFO)

# Setup Logger
logger = logging.getLogger("routie")
logger.setLevel(LOG_LEVEL)

# Avoid duplicate handlers if imported multiple times
if not logger.handlers:
    formatter = logging.Formatter('[%(asctime)s] %(levelname)s [%(name)s] %(message)s')
    
    # File handler
    file_handler = logging.FileHandler("routie.log", encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

def get_system_stats() -> Dict[str, Any]:
    """Return current system-wide CPU and RAM stats."""
    vm = psutil.virtual_memory()
    return {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "ram_percent": vm.percent,
        "ram_used_mb": vm.used / (1024 * 1024),
        "ram_total_mb": vm.total / (1024 * 1024),
        "ram_used_gb": vm.used / (1024**3),
        "ram_total_gb": vm.total / (1024**3)
    }

class ProcessResourceMonitor:
    def __init__(self, pid: int, interval: float = 0.1):
        self.pid = pid
        self.interval = interval
        self.peak_cpu = 0.0
        self.peak_ram = 0.0
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._monitor)
        self.thread.daemon = True

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> Tuple[float, float]:
        self.stop_event.set()
        self.thread.join(timeout=1.0)
        return self.peak_cpu, self.peak_ram

    def _monitor(self) -> None:
        try:
            p = psutil.Process(self.pid)
            # Call cpu_percent first to baseline
            p.cpu_percent(interval=None)
            while not self.stop_event.is_set():
                if not p.is_running():
                    break
                try:
                    # Get CPU percent (relative to 100% for 1 CPU core)
                    cpu = p.cpu_percent(interval=None)
                    # Normalize CPU if multi-core, or keep it as overall process percentage
                    # psutil cpu_percent for a process can be > 100% on multicore systems
                    
                    # Memory info
                    mem_info = p.memory_info()
                    ram_mb = mem_info.rss / (1024 * 1024)
                    
                    if cpu > self.peak_cpu:
                        self.peak_cpu = cpu
                    if ram_mb > self.peak_ram:
                        self.peak_ram = ram_mb
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    break
                time.sleep(self.interval)
        except Exception as e:
            logger.debug(f"Exception in process monitor: {e}")
