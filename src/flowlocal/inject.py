import logging
import os
import shutil
import subprocess
import threading
import time
from typing import Optional

from flowlocal.notify import notify

logger = logging.getLogger("flowlocal")

SUBPROCESS_TIMEOUT = 5.0
RESTORE_DELAY = 1.0

_backend: Optional[str] = None
_ydotool_legacy: Optional[bool] = None


def _run(cmd: list[str], input_bytes: Optional[bytes] = None) -> subprocess.CompletedProcess:
    env = None
    if cmd[0] == "ydotool" and "YDOTOOL_SOCKET" not in os.environ:
        runtime_dir = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        env = {**os.environ, "YDOTOOL_SOCKET": f"{runtime_dir}/.ydotool_socket"}
    return subprocess.run(
        cmd,
        input=input_bytes,
        capture_output=True,
        timeout=SUBPROCESS_TIMEOUT,
        env=env,
    )


def _read_clipboard() -> Optional[bytes]:
    if shutil.which("wl-paste") is None:
        return None
    try:
        result = _run(["wl-paste", "--no-newline"])
        if result.returncode == 0:
            return result.stdout
        return b""  # empty clipboard
    except Exception as e:
        logger.debug(f"Clipboard read failed: {e}")
        return None


def _write_clipboard(data: bytes) -> bool:
    if shutil.which("wl-copy") is None:
        return False
    # wl-copy forks a child that keeps serving the clipboard; capturing its
    # output would block until that child exits, so discard it instead.
    try:
        result = subprocess.run(
            ["wl-copy"] if data else ["wl-copy", "--clear"],
            input=data or None,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=SUBPROCESS_TIMEOUT,
        )
        return result.returncode == 0
    except Exception as e:
        logger.debug(f"Clipboard write failed: {e}")
        return False


def _ydotool_is_legacy() -> bool:
    """ydotool 0.1.x (daemon-less, key names) vs 1.x+ (ydotoold, key codes)."""
    global _ydotool_legacy
    if _ydotool_legacy is None:
        try:
            result = _run(["ydotool", "--version"])
            _ydotool_legacy = result.returncode != 0
        except Exception:
            _ydotool_legacy = True
    return _ydotool_legacy


def _paste_keystroke(backend: str) -> bool:
    try:
        if backend == "wtype":
            result = _run(["wtype", "-M", "ctrl", "-k", "v", "-m", "ctrl"])
        elif backend == "ydotool":
            if _ydotool_is_legacy():
                result = _run(["ydotool", "key", "ctrl+v"])
            else:
                # 29 = LEFTCTRL, 47 = V
                result = _run(["ydotool", "key", "29:1", "47:1", "47:0", "29:0"])
        else:
            return False
        if result.returncode != 0:
            logger.debug(
                f"{backend} failed (rc={result.returncode}): {result.stderr.decode(errors='replace').strip()}"
            )
            return False
        return True
    except Exception as e:
        logger.debug(f"{backend} failed: {e}")
        return False


def _candidate_backends(configured: str) -> list[str]:
    if configured in ("wtype", "ydotool"):
        return [configured]
    if configured == "clipboard-only":
        return []
    return [b for b in ("wtype", "ydotool") if shutil.which(b) is not None]


def _restore_later(old_clipboard: bytes) -> None:
    def restore() -> None:
        time.sleep(RESTORE_DELAY)
        _write_clipboard(old_clipboard)

    threading.Thread(target=restore, name="clipboard-restore", daemon=True).start()


def inject_text(config, text: str) -> None:
    global _backend
    if not text:
        return

    old_clipboard: Optional[bytes] = None
    if config.inject.restore_clipboard:
        old_clipboard = _read_clipboard()

    if not _write_clipboard(text.encode()):
        logger.error(
            f"wl-copy unavailable — could not inject. Transcript:\n{text}\n"
            "Install it with: sudo apt install wl-clipboard"
        )
        notify("Injection failed", "wl-clipboard is not installed; see log for your text")
        return

    backends = _candidate_backends(config.inject.backend)
    if _backend in backends:
        backends = [_backend] + [b for b in backends if b != _backend]

    for backend in backends:
        if _paste_keystroke(backend):
            if _backend != backend:
                logger.info(f"Using injection backend: {backend}")
                _backend = backend
            if config.inject.restore_clipboard and old_clipboard is not None:
                _restore_later(old_clipboard)
            return

    _backend = None
    notify("Copied to clipboard", "Press Ctrl+V to paste (no injection backend available)")
    logger.warning(
        "No paste backend worked (tried: %s). Text left in clipboard. "
        "Install wtype or ydotool (with ydotoold running) — see scripts/setup.sh.",
        ", ".join(backends) or "none",
    )
