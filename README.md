# Whisper Flow Local

A fully-local [Wispr Flow](https://www.wispr.ai/) clone for Linux. Hold a hotkey, speak, and get cleaned text injected into any focused application—powered by local speech-to-text (faster-whisper) and an optional LLM cleanup pass (Ollama). **Zero cloud, zero Claude.**

## Features

- **Local-first**: All processing happens on your machine. No cloud calls.
- **Push-to-talk**: Hold Right Ctrl (configurable) to record, release to transcribe.
- **LLM cleanup**: Optional Ollama-powered text enhancement—grammar, punctuation, filler-word removal, self-correction handling.
- **Wayland-native**: Works on COSMIC/Wayland (not X11-dependent).
- **Flexible injection**: Auto-detects clipboard tools; graceful fallback to clipboard-only mode.
- **CUDA support**: Accelerates faster-whisper and Ollama if you have an NVIDIA GPU.

## Installation

1. Clone the repository:
   ```bash
   cd ~/whisper-flow-local
   ```

2. Run the setup script (installs dependencies, creates venv, configures udev):
   ```bash
   bash scripts/setup.sh
   ```

3. **Log out and back in** (for group changes to take effect).

4. Verify setup:
   ```bash
   flow doctor
   ```

5. Initialize config (if not already present):
   ```bash
   flow init-config
   ```

6. Start the daemon:
   ```bash
   flow start
   ```

   Or enable as a user service:
   ```bash
   systemctl --user enable whisper-flow-local
   systemctl --user start whisper-flow-local
   ```

## Configuration

Config file: `~/.config/whisper-flow-local/config.toml`

**Default hotkey**: Hold **Right Ctrl** to record.

### Main settings

- `[hotkey] combo`: Key to hold for recording (evdev key name, e.g., `rightctrl`, `leftctrl`, `ralt`)
- `[hotkey] mode`: `hold` (push-to-talk) or `toggle` (press to start, press to stop)
- `[hotkey] raw_combo`: Key combo to bypass LLM cleanup (default: `rightctrl+rightshift`)
- `[stt] model`: faster-whisper model (tiny, base, small, medium, large)
- `[stt] device`: `auto`, `cuda`, or `cpu`
- `[llm] enabled`: Enable/disable LLM cleanup
- `[llm] model`: Ollama model ID (e.g., `gemma3:4b`, `qwen2.5:7b`)
- `[llm] base_url`: Ollama API URL (default: `http://127.0.0.1:11434`)
- `[inject] backend`: `auto`, `wtype`, `ydotool`, or `clipboard-only`

For a full commented config, see the output of `flow init-config`.

## Usage

### Record and transcribe

```bash
flow start
```
Hold Right Ctrl, speak, release. Text is cleaned (if enabled) and injected into the focused app.

### Test individual components

```bash
# Transcribe a WAV file (no hotkey, mic, or injection)
flow transcribe /path/to/audio.wav

# Test LLM cleanup on raw text
flow say "uh this is uh a test sentence"

# Test text injection
flow inject "Hello, world!"
```

### Check system health

```bash
flow doctor
```

Verifies: input group membership, /dev/uinput, required tools (wl-copy, wtype, ydotool, notify-send), Ollama reachability, GPU availability, microphone.

### Check daemon status

```bash
flow status
```

## Troubleshooting

### "User not in 'input' group"
- You must be in the `input` group to use /dev/uinput. Run `sudo usermod -aG input $USER` and then **log out and back in**.

### "/dev/uinput not found"
- Run `bash scripts/setup.sh` again (requires sudo). This installs udev rules and loads the `uinput` kernel module.

### "wl-copy/wtype/ydotool not on PATH"
- Install: `sudo apt install wl-clipboard wtype ydotool`

### "Ollama not reachable"
- Ensure Ollama is running: `ollama serve`
- Check the configured model is available: `ollama list`
- Pull a model if needed: `ollama pull gemma3:4b`

### Text not appearing in the app
- Ensure the app has focus.
- Check `flow inject "test"` works.
- Try a different injection backend in config: `backend = "ydotool"` or `"clipboard-only"`.

### Wayland/COSMIC issues
- This tool is built for Wayland. X11 users should use xdotool (via a fork or wrapper).
- Ensure you're on COSMIC or another Wayland compositor.

### Microphone not detected
- The Python `sounddevice` library needs the system PortAudio library: `sudo apt install libportaudio2` (setup.sh installs it).
- List audio devices: `pactl list sources`
- Explicitly set device in config: `[audio] device = "alsa_input.pci-0000_00_1f.3.analog-stereo"`

### First dictation is slow / LLM cleanup falls back to raw
- The daemon pre-warms the Ollama model and its prompt prefix at startup; the first call after a cold start can take 30s+ while that happens. Warm calls take ~1-3s.
- If another app loads a different Ollama model (this GPU fits only one), the cleanup model gets evicted; the next dictation falls back to the raw transcript (still injected!) and re-warms in the background.
- To skip LLM cleanup for one utterance, add the raw-mode key (default: Right Shift while holding Right Ctrl). To disable it entirely: `[llm] enabled = false`.

## Commands

- `flow start` — Start the daemon (foreground)
- `flow transcribe <file.wav>` — Transcribe a WAV file
- `flow say <text>` — LLM cleanup test
- `flow inject <text>` — Text injection test
- `flow doctor` — System diagnostics
- `flow status` — Check daemon status
- `flow init-config` — Create default config file

## Architecture

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for module responsibilities, pipeline details, and design rationale.

## License

[Your license here]
