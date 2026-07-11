import logging
import threading

import numpy as np

logger = logging.getLogger("flowlocal")

SAMPLE_RATE = 16000


class Recorder:
    def __init__(self, audio_config):
        self._config = audio_config
        self._chunks: list[np.ndarray] = []
        self._stream = None
        self._lock = threading.Lock()
        self._max_samples = int(audio_config.max_seconds * SAMPLE_RATE)
        self._sample_count = 0

    def _callback(self, indata, frames, time_info, status) -> None:
        if status:
            logger.debug(f"Audio stream status: {status}")
        with self._lock:
            if self._sample_count >= self._max_samples:
                return
            self._chunks.append(indata[:, 0].copy())
            self._sample_count += frames

    def start(self) -> None:
        import sounddevice as sd

        with self._lock:
            self._chunks = []
            self._sample_count = 0
        device = self._config.device or None
        try:
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                device=device,
                callback=self._callback,
            )
            self._stream.start()
        except Exception as e:
            self._stream = None
            raise RuntimeError(
                f"Could not open microphone (device={device or 'default'}): {e}. "
                "Check `pactl list sources` and the [audio] device setting."
            ) from e

    def stop(self) -> np.ndarray:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as e:
                logger.warning(f"Error closing audio stream: {e}")
            self._stream = None
        with self._lock:
            if not self._chunks:
                return np.array([], dtype=np.float32)
            audio = np.concatenate(self._chunks)
            self._chunks = []
        return audio


def is_silence(audio: np.ndarray, threshold_db: float = -45.0) -> bool:
    if audio.size == 0:
        return True
    rms = float(np.sqrt(np.mean(np.square(audio))))
    if rms <= 0:
        return True
    db = 20.0 * np.log10(rms)
    return db < threshold_db
