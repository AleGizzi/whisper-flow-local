from unittest.mock import MagicMock, patch

import flowlocal.inject as inject
from flowlocal.config import load_config


def _config(backend="auto", restore=True):
    config = load_config("/nonexistent")
    config.inject.backend = backend
    config.inject.restore_clipboard = restore
    return config


def _proc(rc=0, stdout=b""):
    proc = MagicMock()
    proc.returncode = rc
    proc.stdout = stdout
    proc.stderr = b""
    return proc


def setup_function(function):
    inject._backend = None
    inject._ydotool_legacy = None


def test_wtype_preferred(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return _proc(stdout=b"old clip" if cmd[0] == "wl-paste" else b"")

    monkeypatch.setattr(inject.subprocess, "run", fake_run)
    monkeypatch.setattr(inject.shutil, "which", lambda t: f"/usr/bin/{t}")
    with patch.object(inject, "_restore_later") as restore:
        inject.inject_text(_config(), "hello")
        restore.assert_called_once_with(b"old clip")
    assert any(c[0] == "wl-copy" for c in calls)
    assert any(c[0] == "wtype" for c in calls)
    assert inject._backend == "wtype"


def test_fallback_to_ydotool(monkeypatch):
    def fake_run(cmd, **kwargs):
        if cmd[0] == "wtype":
            return _proc(rc=1)
        return _proc()

    monkeypatch.setattr(inject.subprocess, "run", fake_run)
    monkeypatch.setattr(inject.shutil, "which", lambda t: f"/usr/bin/{t}")
    inject.inject_text(_config(restore=False), "hello")
    assert inject._backend == "ydotool"


def test_all_backends_fail_leaves_clipboard(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[0] in ("wtype", "ydotool"):
            return _proc(rc=1)
        return _proc()

    monkeypatch.setattr(inject.subprocess, "run", fake_run)
    monkeypatch.setattr(inject.shutil, "which", lambda t: f"/usr/bin/{t}")
    with patch.object(inject, "notify") as notified:
        inject.inject_text(_config(restore=False), "hello")
        notified.assert_called_once()
    assert any(c[0] == "wl-copy" for c in calls)
    assert inject._backend is None


def test_no_wl_copy_notifies_failure(monkeypatch):
    monkeypatch.setattr(inject.shutil, "which", lambda t: None)
    with patch.object(inject, "notify") as notified:
        inject.inject_text(_config(restore=False), "hello")
        notified.assert_called_once()


def test_empty_clipboard_restore(monkeypatch):
    def fake_run(cmd, **kwargs):
        if cmd[0] == "wl-paste":
            return _proc(rc=1)  # empty clipboard
        return _proc()

    monkeypatch.setattr(inject.subprocess, "run", fake_run)
    monkeypatch.setattr(inject.shutil, "which", lambda t: f"/usr/bin/{t}")
    with patch.object(inject, "_restore_later") as restore:
        inject.inject_text(_config(), "hello")
        restore.assert_called_once_with(b"")


def test_empty_text_noop(monkeypatch):
    run = MagicMock()
    monkeypatch.setattr(inject.subprocess, "run", run)
    inject.inject_text(_config(), "")
    run.assert_not_called()
