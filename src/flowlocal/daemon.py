import logging
import os
import signal
import threading
import time
from enum import Enum
from pathlib import Path

from flowlocal import audio, hotkeys, inject, stt
from flowlocal.notify import notify

logger = logging.getLogger("flowlocal")

LOCK_FILE = Path.home() / ".local" / "state" / "whisper-flow-local" / "daemon.lock"


class State(Enum):
    IDLE = "idle"
    RECORDING = "recording"
    PROCESSING = "processing"


def _acquire_lock() -> None:
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_FILE.exists():
        try:
            pid = int(LOCK_FILE.read_text().strip())
            os.kill(pid, 0)
            raise SystemExit(
                f"Daemon already running (PID {pid}). Stop it first or check `flow status`."
            )
        except (ValueError, ProcessLookupError, PermissionError):
            logger.info("Removing stale lock file")
    LOCK_FILE.write_text(str(os.getpid()))


def _release_lock() -> None:
    try:
        if LOCK_FILE.exists() and LOCK_FILE.read_text().strip() == str(os.getpid()):
            LOCK_FILE.unlink()
    except OSError:
        pass


class Daemon:
    def __init__(self, config):
        self.config = config
        self.state = State.IDLE
        self.raw_mode = False
        self._state_lock = threading.Lock()
        self._stop_event = threading.Event()
        self.recorder = audio.Recorder(config.audio)
        self.dictionary = None
        self.listener = hotkeys.HotkeyListener(
            config.hotkey,
            on_start=self.on_dictate_start,
            on_stop=self.on_dictate_stop,
            on_raw=self.on_raw_flag,
        )

    def _load_dictionary(self):
        try:
            from flowlocal import dictionary as dictionary_mod

            return dictionary_mod.load()
        except ImportError:
            logger.warning("dictionary module unavailable, skipping")
            return None

    def on_dictate_start(self) -> None:
        with self._state_lock:
            if self.state == State.PROCESSING:
                notify("Still processing", "Previous dictation is being transcribed")
                return
            if self.state == State.RECORDING:
                return
            self.state = State.RECORDING
            self.raw_mode = False
        try:
            self.recorder.start()
            notify("● Recording…", urgency="low")
        except RuntimeError as e:
            logger.error(str(e))
            notify("Microphone error", str(e), urgency="critical")
            with self._state_lock:
                self.state = State.IDLE

    def on_raw_flag(self) -> None:
        self.raw_mode = True
        notify("Raw mode", "LLM cleanup skipped for this dictation", urgency="low")

    def on_dictate_stop(self) -> None:
        with self._state_lock:
            if self.state != State.RECORDING:
                return
            self.state = State.PROCESSING
        threading.Thread(target=self._process, name="process", daemon=True).start()

    def _process(self) -> None:
        try:
            record_start = time.monotonic()
            captured = self.recorder.stop()
            duration = captured.size / audio.SAMPLE_RATE
            if audio.is_silence(captured):
                notify("Nothing heard", urgency="low")
                return

            hotwords = self.dictionary.hotwords_prompt() if self.dictionary else ""
            stt_start = time.monotonic()
            text = stt.transcribe(self.config, captured, initial_prompt=hotwords)
            stt_ms = (time.monotonic() - stt_start) * 1000
            if not text:
                notify("Nothing heard", urgency="low")
                return

            if self.dictionary:
                text = self.dictionary.apply_replacements(text)
                snippet = self.dictionary.expand_snippets(text)
            else:
                snippet = None

            llm_ms = 0.0
            if snippet is not None:
                text = snippet
            elif self.config.llm.enabled and not self.raw_mode:
                try:
                    from flowlocal import llm

                    llm_start = time.monotonic()
                    text = llm.cleanup(self.config, text)
                    llm_ms = (time.monotonic() - llm_start) * 1000
                except ImportError:
                    logger.warning("llm module unavailable, using raw transcript")

            inject_start = time.monotonic()
            inject.inject_text(self.config, text)
            inject_ms = (time.monotonic() - inject_start) * 1000

            preview = text if len(text) <= 60 else text[:57] + "…"
            notify("✓ " + preview, urgency="low")
            logger.info(
                f"dictation: audio={duration:.1f}s stt={stt_ms:.0f}ms "
                f"llm={llm_ms:.0f}ms inject={inject_ms:.0f}ms "
                f"total={(time.monotonic() - record_start) * 1000:.0f}ms"
            )
        except Exception as e:
            logger.exception("Dictation pipeline failed")
            notify("Dictation failed", str(e), urgency="critical")
        finally:
            with self._state_lock:
                self.state = State.IDLE

    def run(self) -> None:
        _acquire_lock()
        try:
            self.dictionary = self._load_dictionary()

            def preload_stt() -> None:
                try:
                    stt.preload(self.config)
                    notify("Whisper Flow Local ready", urgency="low")
                except Exception as e:
                    logger.error(f"STT preload failed: {e}")
                    notify("STT model failed to load", str(e), urgency="critical")

            threading.Thread(target=preload_stt, name="stt-preload", daemon=True).start()

            if self.config.llm.enabled:
                try:
                    from flowlocal import llm

                    threading.Thread(
                        target=llm.warmup, args=(self.config,), name="llm-warmup", daemon=True
                    ).start()
                except ImportError:
                    pass

            self.listener.start()
            mode = self.config.hotkey.mode
            logger.info(
                f"Daemon running. Hotkey: {self.config.hotkey.combo} ({mode}), "
                f"raw: {self.config.hotkey.raw_combo}"
            )

            def handle_signal(signum, frame) -> None:
                logger.info(f"Received signal {signum}, shutting down")
                self._stop_event.set()

            signal.signal(signal.SIGTERM, handle_signal)
            signal.signal(signal.SIGINT, handle_signal)
            self._stop_event.wait()
        finally:
            self.listener.stop()
            _release_lock()
            logger.info("Daemon stopped")


def run(config) -> None:
    Daemon(config).run()
