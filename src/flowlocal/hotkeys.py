import logging
import select
import threading
import time
from typing import Callable, Optional

logger = logging.getLogger("flowlocal")

RESCAN_INTERVAL = 3.0


def parse_combo(combo: str) -> frozenset[int]:
    from evdev import ecodes

    codes = set()
    for part in combo.split("+"):
        name = part.strip().lower()
        if not name:
            continue
        key_name = f"KEY_{name.upper()}"
        code = getattr(ecodes, key_name, None)
        if code is None:
            raise ValueError(
                f"Unknown key '{part}' in hotkey combo '{combo}'. "
                "Use evdev names without the KEY_ prefix, e.g. 'rightctrl', 'f9', 'rightctrl+rightshift'."
            )
        codes.add(code)
    if not codes:
        raise ValueError(f"Empty hotkey combo: '{combo}'")
    return frozenset(codes)


class ComboTracker:
    """Pure key-state machine, separated from device I/O for testability.

    Emits via callbacks:
      on_start()  - dictation should begin
      on_raw()    - mark the current/starting utterance as raw (no LLM cleanup)
      on_stop()   - dictation should end
    """

    def __init__(
        self,
        combo: frozenset[int],
        raw_combo: frozenset[int],
        mode: str,
        on_start: Callable[[], None],
        on_stop: Callable[[], None],
        on_raw: Callable[[], None],
    ):
        self.combo = combo
        self.raw_combo = raw_combo
        self.mode = mode
        self.on_start = on_start
        self.on_stop = on_stop
        self.on_raw = on_raw
        self.pressed: set[int] = set()
        self.active = False
        self._raw_flagged = False

    def feed(self, code: int, value: int) -> None:
        if value == 2:
            return
        if value == 1:
            self.pressed.add(code)
            self._on_press(code)
        elif value == 0:
            self.pressed.discard(code)
            self._on_release(code)

    def _combo_down(self, combo: frozenset[int]) -> bool:
        return combo <= self.pressed

    def _on_press(self, code: int) -> None:
        relevant = code in self.combo or code in self.raw_combo
        if not relevant:
            return
        if self.mode == "toggle":
            if self._combo_down(self.combo) or self._combo_down(self.raw_combo):
                if self.active:
                    self.active = False
                    self.on_stop()
                else:
                    self.active = True
                    self._raw_flagged = False
                    self.on_start()
                    if self._combo_down(self.raw_combo) and self.raw_combo != self.combo:
                        self._raw_flagged = True
                        self.on_raw()
            return
        # hold mode
        if not self.active and self._combo_down(self.combo):
            self.active = True
            self._raw_flagged = False
            self.on_start()
        if (
            self.active
            and not self._raw_flagged
            and self.raw_combo != self.combo
            and self._combo_down(self.raw_combo)
        ):
            self._raw_flagged = True
            self.on_raw()

    def _on_release(self, code: int) -> None:
        if self.mode == "toggle":
            return
        if self.active and code in self.combo:
            self.active = False
            self.on_stop()


class HotkeyListener:
    def __init__(
        self,
        hotkey_config,
        on_start: Callable[[], None],
        on_stop: Callable[[], None],
        on_raw: Callable[[], None],
    ):
        self._tracker = ComboTracker(
            combo=parse_combo(hotkey_config.combo),
            raw_combo=parse_combo(hotkey_config.raw_combo),
            mode=hotkey_config.mode,
            on_start=on_start,
            on_stop=on_stop,
            on_raw=on_raw,
        )
        self._devices: dict[str, object] = {}
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def _scan_devices(self) -> None:
        from evdev import InputDevice, ecodes, list_devices

        seen_paths = set(self._devices)
        found_any = False
        for path in list_devices():
            found_any = True
            if path in seen_paths:
                continue
            try:
                device = InputDevice(path)
                caps = device.capabilities().get(ecodes.EV_KEY, [])
                if ecodes.KEY_A in caps:
                    self._devices[path] = device
                    logger.info(f"Listening on keyboard: {device.name} ({path})")
                else:
                    device.close()
            except PermissionError:
                raise
            except OSError:
                continue
        if not found_any and not self._devices:
            raise PermissionError("no readable input devices")

    def start(self) -> None:
        try:
            self._scan_devices()
        except PermissionError as e:
            raise RuntimeError(
                f"Cannot read input devices ({e}). You are probably not in the "
                "'input' group. Run scripts/setup.sh, then log out and back in. "
                "Verify with `flow doctor`."
            ) from e
        if not self._devices:
            raise RuntimeError(
                "No keyboard devices found under /dev/input. "
                "Run `flow doctor` and check permissions."
            )
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="hotkeys", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        from evdev import ecodes

        last_rescan = time.monotonic()
        while self._running:
            if not self._devices:
                time.sleep(RESCAN_INTERVAL)
            else:
                readable, _, _ = select.select(
                    list(self._devices.values()), [], [], 1.0
                )
                for device in readable:
                    try:
                        for event in device.read():
                            if event.type == ecodes.EV_KEY:
                                self._tracker.feed(event.code, event.value)
                    except OSError:
                        logger.info(f"Keyboard disconnected: {device.path}")
                        self._devices.pop(device.path, None)
                        try:
                            device.close()
                        except OSError:
                            pass
            now = time.monotonic()
            if now - last_rescan >= RESCAN_INTERVAL:
                last_rescan = now
                try:
                    self._scan_devices()
                except (PermissionError, OSError) as e:
                    logger.debug(f"Device rescan failed: {e}")

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        for device in self._devices.values():
            try:
                device.close()
            except OSError:
                pass
        self._devices.clear()
