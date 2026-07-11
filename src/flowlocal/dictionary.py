import logging
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger("flowlocal")

DEFAULT_PATH = Path.home() / ".config" / "whisper-flow-local" / "dictionary.toml"

_EXAMPLE_CONTENT = '''# Whisper Flow Local - personal dictionary
# Location: ~/.config/whisper-flow-local/dictionary.toml

# Words the speech model should recognize (proper nouns, jargon).
# Fed to whisper as a vocabulary hint.
hotwords = []
# hotwords = ["Ollama", "COSMIC", "PipeWire"]

# Always-fix replacements applied after transcription (case-insensitive,
# whole words only). Left side = what whisper hears, right side = what you want.
[replacements]
# "open a i" = "OpenAI"
# "pop os" = "Pop!_OS"

# Snippets: say the trigger phrase alone (or "snippet <trigger>") to insert
# the expansion instead of the transcript.
[snippets]
# "my email" = "gizzialejandro@gmail.com"
# "standup" = """
# Yesterday:
# Today:
# Blockers:
# """
'''


@dataclass
class Dictionary:
    hotwords: list[str] = field(default_factory=list)
    replacements: dict[str, str] = field(default_factory=dict)
    snippets: dict[str, str] = field(default_factory=dict)

    def hotwords_prompt(self) -> str:
        if not self.hotwords:
            return ""
        return "Vocabulary: " + ", ".join(self.hotwords) + "."

    def apply_replacements(self, text: str) -> str:
        for wrong in sorted(self.replacements, key=len, reverse=True):
            pattern = r"\b" + re.escape(wrong) + r"\b"
            text = re.sub(pattern, self.replacements[wrong], text, flags=re.IGNORECASE)
        return text

    def expand_snippets(self, text: str) -> Optional[str]:
        normalized = text.strip().strip(".,!?;:").strip().lower()
        for trigger, expansion in self.snippets.items():
            trigger_norm = trigger.strip().lower()
            if normalized == trigger_norm or normalized == f"snippet {trigger_norm}":
                return expansion
        return None


def load(path: Optional[str] = None) -> Dictionary:
    dict_path = Path(path) if path else DEFAULT_PATH
    if not dict_path.exists():
        return Dictionary()
    try:
        with open(dict_path, "rb") as f:
            data = tomllib.load(f)
        return Dictionary(
            hotwords=[str(w) for w in data.get("hotwords", [])],
            replacements={str(k): str(v) for k, v in data.get("replacements", {}).items()},
            snippets={str(k): str(v) for k, v in data.get("snippets", {}).items()},
        )
    except Exception as e:
        logger.warning(f"Failed to load dictionary from {dict_path}: {e}, using empty")
        return Dictionary()


def ensure_default(path: Optional[str] = None) -> None:
    dict_path = Path(path) if path else DEFAULT_PATH
    if dict_path.exists():
        return
    dict_path.parent.mkdir(parents=True, exist_ok=True)
    dict_path.write_text(_EXAMPLE_CONTENT)
    logger.info(f"Example dictionary written to {dict_path}")
