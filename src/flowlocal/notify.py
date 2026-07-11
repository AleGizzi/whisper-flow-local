import logging
import shutil
import subprocess
from typing import Optional

logger = logging.getLogger("flowlocal")

_notify_send_available: Optional[bool] = None


def _check_notify_send() -> bool:
    global _notify_send_available
    if _notify_send_available is None:
        _notify_send_available = shutil.which("notify-send") is not None
    return _notify_send_available


def notify(title: str, body: str = "", urgency: str = "normal") -> None:
    if not _check_notify_send():
        logger.debug("notify-send not available, skipping notification")
        return

    try:
        cmd = ["notify-send", "-u", urgency, title]
        if body:
            cmd.append(body)
        subprocess.run(cmd, check=False, capture_output=True, timeout=5)
    except Exception as e:
        logger.debug(f"Failed to send notification: {e}")
