import shutil
from pathlib import Path

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"


def clear_logs():
    shutil.rmtree(LOGS_DIR, ignore_errors=True)