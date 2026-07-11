import argparse
import logging
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

import requests

from flowlocal.config import load_config, write_default_config
from flowlocal.notify import notify

logger = logging.getLogger("flowlocal")


def _check_input_group() -> bool:
    try:
        import grp
        groups = [g.gr_name for g in grp.getgrall()]
        import os
        return "input" in groups and os.getgroups().__contains__(grp.getgrnam("input").gr_gid)
    except Exception:
        return False


def _check_uinput() -> bool:
    uinput_path = Path("/dev/uinput")
    if not uinput_path.exists():
        return False
    try:
        uinput_path.open().close()
        return True
    except Exception:
        return False


def _check_tool_on_path(tool: str) -> bool:
    return shutil.which(tool) is not None


def _check_ollama_reachable(base_url: str) -> bool:
    try:
        response = requests.get(
            f"{base_url}/api/tags",
            timeout=5,
        )
        return response.status_code == 200
    except Exception:
        return False


def _get_ollama_models(base_url: str) -> list:
    try:
        response = requests.get(
            f"{base_url}/api/tags",
            timeout=5,
        )
        if response.status_code == 200:
            data = response.json()
            if "models" in data:
                return [model["name"] for model in data["models"]]
    except Exception:
        pass
    return []


def _check_cuda_available() -> bool:
    return shutil.which("nvidia-smi") is not None


def _check_mic_available() -> bool:
    try:
        import sounddevice as sd
        return len(sd.query_devices()) > 0
    except Exception:
        return False


def cmd_doctor(args: argparse.Namespace) -> None:
    logging.basicConfig(level=logging.INFO)
    logger.info("Running system diagnostics...\n")

    config = load_config()
    checks = []

    input_group_ok = _check_input_group()
    checks.append(
        (
            input_group_ok,
            "User in 'input' group",
            "Run: sudo usermod -aG input $USER && logout/login",
        )
    )

    uinput_ok = _check_uinput()
    checks.append(
        (
            uinput_ok,
            "/dev/uinput exists and readable",
            "Run: scripts/setup.sh (requires sudo)",
        )
    )

    wl_copy_ok = _check_tool_on_path("wl-copy")
    checks.append(
        (
            wl_copy_ok,
            "wl-copy on PATH",
            "Run: sudo apt install wl-clipboard",
        )
    )

    wtype_ok = _check_tool_on_path("wtype")
    checks.append(
        (
            wtype_ok,
            "wtype on PATH",
            "Run: sudo apt install wtype",
        )
    )

    ydotool_ok = _check_tool_on_path("ydotool")
    checks.append(
        (
            ydotool_ok,
            "ydotool on PATH",
            "Run: sudo apt install ydotool",
        )
    )

    notify_send_ok = _check_tool_on_path("notify-send")
    checks.append(
        (
            notify_send_ok,
            "notify-send on PATH",
            "Run: sudo apt install libnotify-bin",
        )
    )

    ollama_ok = _check_ollama_reachable(config.llm.base_url)
    checks.append(
        (
            ollama_ok,
            f"Ollama reachable at {config.llm.base_url}",
            "Start Ollama: ollama serve",
        )
    )

    if ollama_ok:
        models = _get_ollama_models(config.llm.base_url)
        model_ok = config.llm.model in models
        if model_ok:
            checks.append(
                (
                    True,
                    f"Configured model '{config.llm.model}' is available",
                    "",
                )
            )
        else:
            checks.append(
                (
                    False,
                    f"Configured model '{config.llm.model}' not found",
                    f"Available models: {', '.join(models) if models else 'none'}. Pull one: ollama pull <model>",
                )
            )

    cuda_ok = _check_cuda_available()
    checks.append(
        (
            cuda_ok,
            "CUDA available (nvidia-smi)",
            "GPU not available, will use CPU (slower)",
        )
    )

    mic_ok = _check_mic_available()
    checks.append(
        (
            mic_ok,
            "Microphone available",
            "Check audio device: pactl list sources",
        )
    )

    print()
    for ok, message, hint in checks:
        symbol = "✓" if ok else "✗"
        print(f"{symbol} {message}")
        if hint and not ok:
            print(f"  → {hint}")

    all_ok = all(check[0] for check in checks)
    print()
    if all_ok:
        print("All checks passed!")
        sys.exit(0)
    else:
        print("Some checks failed. See hints above.")
        sys.exit(1)


def cmd_status(args: argparse.Namespace) -> None:
    logging.basicConfig(level=logging.INFO)
    lock_file = Path.home() / ".local" / "state" / "whisper-flow-local" / "daemon.lock"

    if not lock_file.exists():
        print("Daemon is not running")
        sys.exit(0)

    try:
        with open(lock_file, "r") as f:
            pid_str = f.read().strip()
        pid = int(pid_str)

        import os
        try:
            os.kill(pid, 0)
            print(f"Daemon is running (PID {pid})")
            sys.exit(0)
        except OSError:
            print(f"Daemon is not running (stale lock file)")
            sys.exit(1)
    except Exception as e:
        print(f"Error reading lock file: {e}")
        sys.exit(1)


def cmd_mic(args: argparse.Namespace) -> None:
    logging.basicConfig(level=logging.WARNING)
    import time

    import numpy as np

    from flowlocal import audio

    config = load_config()
    recorder = audio.Recorder(config.audio)
    seconds = args.seconds
    print(f"Recording {seconds}s from device "
          f"'{config.audio.device or 'default'}' — SPEAK NOW")
    recorder.start()
    peak_db = -120.0
    try:
        for _ in range(seconds * 4):
            time.sleep(0.25)
            with recorder._lock:
                chunk = (
                    np.concatenate(recorder._chunks[-4:])
                    if recorder._chunks
                    else np.array([0.0], dtype=np.float32)
                )
            rms = float(np.sqrt(np.mean(np.square(chunk))))
            db = 20.0 * np.log10(rms) if rms > 0 else -120.0
            peak_db = max(peak_db, db)
            bar = "#" * max(0, int((db + 60) / 60 * 40))
            print(f"  {db:7.1f} dB |{bar:<40}|")
    finally:
        captured = recorder.stop()
    print()
    print(f"Peak level: {peak_db:.1f} dB  (silence threshold: -45.0 dB)")
    if audio.is_silence(captured):
        print("✗ This recording would be discarded as SILENCE.")
        print("  → No usable signal. Check: is a microphone actually connected?")
        print("  → Try another source: pactl list sources short, then set")
        print('    [audio] device = "<source name>" in ~/.config/whisper-flow-local/config.toml')
        sys.exit(1)
    else:
        print("✓ Signal detected — this recording would be transcribed.")


def cmd_init_config(args: argparse.Namespace) -> None:
    logging.basicConfig(level=logging.INFO)
    config_path = str(
        Path.home() / ".config" / "whisper-flow-local" / "config.toml"
    )
    write_default_config(config_path)
    print(f"Default config written to {config_path}")
    try:
        from flowlocal import dictionary

        dictionary.ensure_default()
        print(f"Example dictionary written to {dictionary.DEFAULT_PATH}")
    except ImportError:
        pass


def cmd_start(args: argparse.Namespace) -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        from flowlocal import daemon
        config = load_config()
        daemon.run(config)
    except ImportError:
        print("Error: daemon module not built yet", file=sys.stderr)
        sys.exit(1)


def cmd_transcribe(args: argparse.Namespace) -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        from flowlocal import stt
        config = load_config()
        result = stt.transcribe_file(config, args.file)
        print(result)
    except ImportError:
        print("Error: stt module not built yet", file=sys.stderr)
        sys.exit(1)


def cmd_say(args: argparse.Namespace) -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        from flowlocal import llm
        config = load_config()
        result = llm.cleanup(config, args.text)
        print(result)
    except ImportError:
        print("Error: llm module not built yet", file=sys.stderr)
        sys.exit(1)


def cmd_inject(args: argparse.Namespace) -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        from flowlocal import inject
        config = load_config()
        inject.inject_text(config, args.text)
        print("Text injected")
    except ImportError:
        print("Error: inject module not built yet", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="flow",
        description="Whisper Flow Local - local voice dictation",
    )

    subparsers = parser.add_subparsers(dest="command", help="Subcommands")

    subparsers.add_parser("start", help="Start the daemon (foreground)")

    transcribe_parser = subparsers.add_parser(
        "transcribe", help="Transcribe an audio file"
    )
    transcribe_parser.add_argument("file", help="Path to audio file")

    say_parser = subparsers.add_parser("say", help="LLM cleanup test")
    say_parser.add_argument("text", help="Text to clean up")

    inject_parser = subparsers.add_parser("inject", help="Text injection test")
    inject_parser.add_argument("text", help="Text to inject")

    mic_parser = subparsers.add_parser("mic", help="Live mic level meter (speak while it runs)")
    mic_parser.add_argument("--seconds", type=int, default=5)

    subparsers.add_parser("doctor", help="Run system diagnostics")
    subparsers.add_parser("status", help="Check daemon status")
    subparsers.add_parser("init-config", help="Initialize default config file")

    args = parser.parse_args()

    if args.command == "start":
        cmd_start(args)
    elif args.command == "transcribe":
        cmd_transcribe(args)
    elif args.command == "say":
        cmd_say(args)
    elif args.command == "inject":
        cmd_inject(args)
    elif args.command == "mic":
        cmd_mic(args)
    elif args.command == "doctor":
        cmd_doctor(args)
    elif args.command == "status":
        cmd_status(args)
    elif args.command == "init-config":
        cmd_init_config(args)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
