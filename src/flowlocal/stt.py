import logging
import threading
from typing import Optional

import numpy as np

logger = logging.getLogger("flowlocal")

_model = None
_model_lock = threading.Lock()
_model_key: Optional[tuple] = None


def _resolve(stt_config, device: str) -> tuple[str, str]:
    if stt_config.compute_type != "auto":
        return device, stt_config.compute_type
    return device, ("int8_float32" if device == "cuda" else "int8")


def _preload_cuda_libs() -> None:
    """Make pip-installed nvidia-cublas/cudnn visible to ctranslate2, which
    dlopens them by soname (they are not on the default linker path)."""
    import ctypes
    from pathlib import Path

    try:
        import nvidia
    except ImportError:
        return
    for package_dir in nvidia.__path__:
        for so_path in sorted(Path(package_dir).glob("*/lib/*.so*")):
            try:
                ctypes.CDLL(str(so_path), mode=ctypes.RTLD_GLOBAL)
            except OSError:
                continue


def _load_model(stt_config):
    from faster_whisper import WhisperModel

    global _model, _model_key
    key = (stt_config.model, stt_config.device, stt_config.compute_type)
    with _model_lock:
        if _model is not None and _model_key == key:
            return _model
        devices = (
            ["cuda", "cpu"] if stt_config.device == "auto" else [stt_config.device]
        )
        if "cuda" in devices:
            _preload_cuda_libs()
        last_error: Optional[Exception] = None
        for device in devices:
            resolved_device, compute_type = _resolve(stt_config, device)
            try:
                logger.info(
                    f"Loading whisper model '{stt_config.model}' on {resolved_device} ({compute_type})..."
                )
                _model = WhisperModel(
                    stt_config.model, device=resolved_device, compute_type=compute_type
                )
                _model_key = key
                logger.info("Whisper model loaded")
                return _model
            except Exception as e:
                last_error = e
                logger.warning(f"Failed to load model on {resolved_device}: {e}")
        raise RuntimeError(f"Could not load whisper model: {last_error}")


def preload(config) -> None:
    _load_model(config.stt)


def transcribe(config, audio: np.ndarray, initial_prompt: str = "") -> str:
    if audio.size == 0:
        return ""
    model = _load_model(config.stt)
    language = config.stt.language or None
    try:
        segments, _info = model.transcribe(
            audio,
            language=language,
            initial_prompt=initial_prompt or None,
            vad_filter=True,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
    except Exception as e:
        if config.stt.device == "auto" and _model_key is not None:
            logger.warning(f"Transcription failed ({e}), retrying on CPU")
            _reset_to_cpu(config)
            model = _load_model(config.stt)
            segments, _info = model.transcribe(
                audio,
                language=language,
                initial_prompt=initial_prompt or None,
                vad_filter=True,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()
        raise


def _reset_to_cpu(config) -> None:
    global _model, _model_key
    with _model_lock:
        _model = None
        _model_key = None
    config.stt.device = "cpu"


def transcribe_file(config, path: str) -> str:
    from faster_whisper.audio import decode_audio

    from flowlocal import dictionary as dictionary_mod
    from flowlocal import llm

    audio = decode_audio(path, sampling_rate=16000)
    personal_dict = dictionary_mod.load()
    raw_text = transcribe(config, audio, initial_prompt=personal_dict.hotwords_prompt())
    print(f"[raw]     {raw_text}")
    text = personal_dict.apply_replacements(raw_text)
    snippet = personal_dict.expand_snippets(text)
    if snippet is not None:
        return snippet
    if config.llm.enabled:
        text = llm.cleanup(config, text)
    return text
