import tempfile
from pathlib import Path

import pytest

from flowlocal.config import load_config, Config, HotkeyConfig, STTConfig, LLMConfig, InjectConfig, AudioConfig


def test_defaults_load_with_no_file():
    """Test that defaults load when no config file exists."""
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = str(Path(tmpdir) / "nonexistent.toml")
        config = load_config(config_path)

        assert isinstance(config, Config)
        assert config.hotkey.combo == "rightctrl"
        assert config.hotkey.mode == "hold"
        assert config.hotkey.raw_combo == "rightctrl+rightshift"

        assert config.stt.model == "small"
        assert config.stt.device == "auto"
        assert config.stt.compute_type == "auto"
        assert config.stt.language == ""

        assert config.llm.enabled is True
        assert config.llm.model == "gemma3:4b"
        assert config.llm.base_url == "http://127.0.0.1:11434"
        assert config.llm.timeout_seconds == 8
        assert config.llm.keep_alive == "30m"

        assert config.inject.backend == "auto"
        assert config.inject.restore_clipboard is True

        assert config.audio.device == ""
        assert config.audio.max_seconds == 120


def test_partial_toml_merge():
    """Test that partial TOML sections merge correctly over defaults."""
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "partial.toml"
        config_content = '[stt]\nmodel = "tiny"\n'
        config_path.write_text(config_content)

        config = load_config(str(config_path))

        # Check that the modified value is loaded
        assert config.stt.model == "tiny"

        # Check that other STT defaults are intact
        assert config.stt.device == "auto"
        assert config.stt.compute_type == "auto"
        assert config.stt.language == ""

        # Check that other sections still have defaults
        assert config.hotkey.combo == "rightctrl"
        assert config.llm.enabled is True
        assert config.inject.backend == "auto"
        assert config.audio.max_seconds == 120


def test_multiple_sections_partial_merge():
    """Test merging multiple partial sections."""
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "multi.toml"
        config_content = (
            '[hotkey]\n'
            'combo = "leftctrl"\n'
            '[llm]\n'
            'enabled = false\n'
            'model = "qwen2.5:7b"\n'
        )
        config_path.write_text(config_content)

        config = load_config(str(config_path))

        # Check hotkey changes
        assert config.hotkey.combo == "leftctrl"
        assert config.hotkey.mode == "hold"  # default
        assert config.hotkey.raw_combo == "rightctrl+rightshift"  # default

        # Check llm changes
        assert config.llm.enabled is False
        assert config.llm.model == "qwen2.5:7b"
        assert config.llm.base_url == "http://127.0.0.1:11434"  # default

        # Check unmodified sections
        assert config.stt.model == "small"  # default
        assert config.inject.backend == "auto"  # default
        assert config.audio.device == ""  # default
