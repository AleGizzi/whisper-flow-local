import logging
import tomllib
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

logger = logging.getLogger("flowlocal")


@dataclass
class HotkeyConfig:
    combo: str = "rightctrl"
    mode: str = "hold"
    raw_combo: str = "rightctrl+rightshift"


@dataclass
class STTConfig:
    model: str = "small"
    device: str = "auto"
    compute_type: str = "auto"
    language: str = ""


@dataclass
class LLMConfig:
    enabled: bool = True
    model: str = "gemma3:4b"
    base_url: str = "http://127.0.0.1:11434"
    timeout_seconds: int = 8
    keep_alive: str = "30m"


@dataclass
class InjectConfig:
    backend: str = "auto"
    restore_clipboard: bool = True


@dataclass
class AudioConfig:
    device: str = ""
    max_seconds: int = 120


@dataclass
class Config:
    hotkey: HotkeyConfig
    stt: STTConfig
    llm: LLMConfig
    inject: InjectConfig
    audio: AudioConfig


def load_config(path: Optional[str] = None) -> Config:
    if path is None:
        path = str(Path.home() / ".config" / "whisper-flow-local" / "config.toml")

    hotkey_config = HotkeyConfig()
    stt_config = STTConfig()
    llm_config = LLMConfig()
    inject_config = InjectConfig()
    audio_config = AudioConfig()

    config_path = Path(path)
    if config_path.exists():
        try:
            with open(config_path, "rb") as f:
                data = tomllib.load(f)

            if "hotkey" in data:
                hotkey_dict = data["hotkey"]
                hotkey_config = HotkeyConfig(
                    combo=hotkey_dict.get("combo", hotkey_config.combo),
                    mode=hotkey_dict.get("mode", hotkey_config.mode),
                    raw_combo=hotkey_dict.get("raw_combo", hotkey_config.raw_combo),
                )

            if "stt" in data:
                stt_dict = data["stt"]
                stt_config = STTConfig(
                    model=stt_dict.get("model", stt_config.model),
                    device=stt_dict.get("device", stt_config.device),
                    compute_type=stt_dict.get("compute_type", stt_config.compute_type),
                    language=stt_dict.get("language", stt_config.language),
                )

            if "llm" in data:
                llm_dict = data["llm"]
                llm_config = LLMConfig(
                    enabled=llm_dict.get("enabled", llm_config.enabled),
                    model=llm_dict.get("model", llm_config.model),
                    base_url=llm_dict.get("base_url", llm_config.base_url),
                    timeout_seconds=llm_dict.get("timeout_seconds", llm_config.timeout_seconds),
                    keep_alive=llm_dict.get("keep_alive", llm_config.keep_alive),
                )

            if "inject" in data:
                inject_dict = data["inject"]
                inject_config = InjectConfig(
                    backend=inject_dict.get("backend", inject_config.backend),
                    restore_clipboard=inject_dict.get("restore_clipboard", inject_config.restore_clipboard),
                )

            if "audio" in data:
                audio_dict = data["audio"]
                audio_config = AudioConfig(
                    device=audio_dict.get("device", audio_config.device),
                    max_seconds=audio_dict.get("max_seconds", audio_config.max_seconds),
                )

        except Exception as e:
            logger.warning(f"Failed to load config from {path}: {e}, using defaults")

    return Config(
        hotkey=hotkey_config,
        stt=stt_config,
        llm=llm_config,
        inject=inject_config,
        audio=audio_config,
    )


def write_default_config(path: str) -> None:
    config_path = Path(path)
    config_path.parent.mkdir(parents=True, exist_ok=True)

    content = '''# Whisper Flow Local Configuration
# Configuration file location: ~/.config/whisper-flow-local/config.toml

[hotkey]
# Hotkey to activate recording (hold-to-talk or toggle mode)
# See evdev key names: https://github.com/torvalds/linux/blob/master/include/uapi/linux/input-event-codes.h
combo = "rightctrl"          # evdev key name, hold-to-talk

# Mode: "hold" = hold to talk, "toggle" = press to start, press to stop
mode = "hold"                # hold | toggle

# Hotkey to bypass LLM cleanup and use raw transcript
raw_combo = "rightctrl+rightshift"  # dictate without LLM cleanup

[stt]
# Faster-whisper speech-to-text settings
model = "small"              # any faster-whisper model id: tiny, base, small, medium, large
device = "auto"              # auto | cuda | cpu
compute_type = "auto"        # int8 on cpu, int8_float32 on cuda
language = ""                # "" = autodetect; "en", "es", etc.

[llm]
# Ollama LLM cleanup settings
enabled = true               # Enable/disable LLM cleanup pass
model = "gemma3:4b"          # Ollama model ID
base_url = "http://127.0.0.1:11434"  # Ollama API base URL
timeout_seconds = 8          # Hard timeout for LLM call; fallback to raw transcript
keep_alive = "30m"           # Keep model loaded for this duration

[inject]
# Text injection settings
backend = "auto"             # auto | wtype | ydotool | clipboard-only
restore_clipboard = true     # Restore user's clipboard after injection

[audio]
# Audio capture settings
device = ""                  # "" = default input device
max_seconds = 120            # Maximum recording duration in seconds
'''

    with open(config_path, "w") as f:
        f.write(content)

    logger.info(f"Default config written to {path}")
