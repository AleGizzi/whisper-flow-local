# whisper-flow-local — Architecture

A fully-local Wispr Flow clone for Linux. Push-to-talk voice dictation into any
focused app, with an LLM "zero-edit" cleanup pass. No cloud, no Claude — STT via
faster-whisper, cleanup via Ollama.

## Target environment (primary dev machine)

- Pop!_OS, **Wayland + COSMIC** desktop (X11 tools like xdotool will NOT work)
- NVIDIA Quadro P600, 4 GB VRAM (compute 6.1 — int8 OK on CTranslate2)
- PipeWire audio (PulseAudio compat layer present)
- Python 3.12, Ollama running locally with gemma3:4b, qwen2.5:7b, llama3.1:8b etc.
- User is NOT yet in the `input` group; ydotool/wtype/wl-clipboard NOT yet installed
  (setup.sh must handle all of this)

## Pipeline

```
hold hotkey ──► mic capture (sounddevice, 16 kHz mono) ──► release hotkey
      │                                                        │
      ▼                                                        ▼
 overlay/notify "recording"                       faster-whisper (small, int8,
                                                  CUDA if available else CPU,
                                                  initial_prompt = dictionary hotwords)
                                                               │
                                                               ▼
                                            dictionary replacements + snippet expansion
                                                               │
                                              ┌────────────────┴───────────────┐
                                              ▼ (cleanup enabled, default)     ▼ (raw mode / LLM timeout)
                                     Ollama cleanup pass                 skip cleanup
                                     (gemma3:4b default,
                                      hard timeout → fall back to raw)
                                              │
                                              └────────────────┬───────────────┘
                                                               ▼
                                                    text injection into focused app
                                              (wl-copy → simulated Ctrl+V → clipboard restore)
```

## Modules (package `flowlocal` under `src/flowlocal/`)

| File | Responsibility | Owner agent |
|---|---|---|
| `config.py` | Load/merge TOML config from `~/.config/whisper-flow-local/config.toml` with defaults; dataclasses | scaffold |
| `audio.py` | Mic capture via `sounddevice` InputStream; start/stop; returns float32 16 kHz mono numpy array; RMS check to skip empty recordings | core |
| `hotkeys.py` | Global hotkey listener via `evdev` (raw /dev/input, works on Wayland). Hold-to-talk AND toggle mode. Hot-plug rescan of keyboards. Configurable key combo (default: hold `KEY_RIGHTCTRL`... make it a config value, default `rightctrl`). Second combo toggles raw mode for next utterance | core |
| `stt.py` | faster-whisper wrapper. Lazy model load, `small` int8 default, device auto (cuda→cpu fallback with a logged warning), `language` config (default auto), pass dictionary hotwords via `initial_prompt`. VAD filter on | core |
| `inject.py` | Text injection with backend auto-detect: (1) clipboard via `wl-copy`, then paste keystroke via `wtype` if the compositor supports virtual-keyboard, else `ydotool key ctrl+v` (uinput), (2) restore prior clipboard after ~1 s, (3) last-resort: leave text in clipboard + desktop notification "press Ctrl+V". Must be Unicode-safe. Backends probed once at startup, result cached | core |
| `llm.py` | Ollama cleanup pass via HTTP `POST /api/chat` (use `requests`, base URL configurable, default `http://127.0.0.1:11434`). `keep_alive` set so model stays warm. Hard timeout (config, default 8 s) → return raw transcript. Temperature 0.2. MUST NOT change meaning — prompt does: filler-word removal, punctuation/casing, backtrack self-corrections ("at 2 actually 3" → "at 3"), spoken punctuation ("comma" → ","), list formatting ("first... second..." → numbered list), no commentary, output ONLY the cleaned text. Few-shot examples in prompt. Strip any model preamble/thinking defensively | llm |
| `dictionary.py` | Personal dictionary + snippets. `~/.config/whisper-flow-local/dictionary.toml`: `hotwords` (fed to STT initial_prompt), `replacements` (regex/word-boundary post-STT fixes, case-aware), `snippets` (trigger phrase → expansion, matched against the whole utterance or "snippet <name>" prefix) | llm |
| `daemon.py` | Wires everything: hotkey events → audio → stt → dictionary → llm → inject. State machine (IDLE/RECORDING/PROCESSING). Desktop notifications via `notify-send` for state + errors. Graceful SIGTERM. Single-instance lock file | core |
| `cli.py` | `flow` entry point (argparse): `flow start` (foreground daemon), `flow transcribe <file.wav>` (pipeline test without hotkey/mic), `flow say "text"` (LLM-cleanup test only), `flow inject "text"` (injection test only), `flow doctor` (checks: input group, /dev/uinput, wl-copy, wtype/ydotool, CUDA, Ollama reachable, model present), `flow status` | scaffold |
| `notify.py` | Thin wrapper over `notify-send` (subprocess, never crash if absent) | scaffold |

## Config defaults (TOML)

```toml
[hotkey]
combo = "rightctrl"          # evdev key name, hold-to-talk
mode = "hold"                # hold | toggle
raw_combo = "rightctrl+rightshift"  # dictate without LLM cleanup

[stt]
model = "small"              # any faster-whisper model id
device = "auto"              # auto | cuda | cpu
compute_type = "auto"        # int8 on cpu, int8_float32 on cuda
language = ""                # "" = autodetect; "en", "es", ...

[llm]
enabled = true
model = "gemma3:4b"
base_url = "http://127.0.0.1:11434"
timeout_seconds = 8
keep_alive = "30m"

[inject]
backend = "auto"             # auto | wtype | ydotool | clipboard-only
restore_clipboard = true

[audio]
device = ""                  # "" = default input
max_seconds = 120
```

## Setup script (`scripts/setup.sh`)

Idempotent; clearly separates sudo-needed steps. Must:
1. `apt install` wl-clipboard, wtype, ydotool, libnotify-bin (sudo)
2. Add user to `input` group; udev rule for `/dev/uinput` (`KERNEL=="uinput", GROUP="input", MODE="0660"`, + `uinput` module load) (sudo)
3. Create venv at `.venv`, `pip install -e .`
4. Enable/start `ydotoold` user service if ydotool path chosen
5. Print "log out/in required for group change" warning
6. Install `systemd --user` unit `whisper-flow-local.service` (template in `scripts/`), not enabled by default

## Non-goals for v1 (roadmap only)

- App-aware tone matching / context awareness (needs per-compositor toplevel protocol on Wayland — COSMIC-specific; later)
- Command Mode (edit selection by voice)
- Streaming partial transcripts / overlay bar UI (v1 uses notifications)

## Hard rules

- Zero cloud calls anywhere. Zero Anthropic/Claude/OpenAI dependencies.
- The LLM pass is an enhancer, never a gate: any LLM failure/timeout injects the raw transcript.
- Never auto-press Enter (nerd-dictation lesson: avoid accidental sends).
- Restore the user's clipboard.
- All subprocess tools (wl-copy, wtype, ydotool, notify-send) are optional at import time; degrade gracefully with actionable error messages.
- Python: type hints, dataclasses, stdlib logging (`flowlocal` logger), no framework bloat. Deps: faster-whisper, sounddevice, evdev, numpy, requests, tomli-w (only if writing config).
