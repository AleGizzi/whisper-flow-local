import pytest

from flowlocal.hotkeys import ComboTracker, parse_combo


class Events:
    def __init__(self):
        self.log: list[str] = []

    def tracker(self, combo, raw_combo, mode="hold"):
        return ComboTracker(
            combo=frozenset(combo),
            raw_combo=frozenset(raw_combo),
            mode=mode,
            on_start=lambda: self.log.append("start"),
            on_stop=lambda: self.log.append("stop"),
            on_raw=lambda: self.log.append("raw"),
        )


CTRL, SHIFT, A = 97, 54, 30


def test_parse_combo():
    from evdev import ecodes

    assert parse_combo("rightctrl") == frozenset({ecodes.KEY_RIGHTCTRL})
    assert parse_combo("rightctrl+rightshift") == frozenset(
        {ecodes.KEY_RIGHTCTRL, ecodes.KEY_RIGHTSHIFT}
    )
    with pytest.raises(ValueError):
        parse_combo("notakey")


def test_hold_press_release():
    ev = Events()
    t = ev.tracker({CTRL}, {CTRL, SHIFT})
    t.feed(CTRL, 1)
    t.feed(CTRL, 0)
    assert ev.log == ["start", "stop"]


def test_hold_autorepeat_ignored():
    ev = Events()
    t = ev.tracker({CTRL}, {CTRL, SHIFT})
    t.feed(CTRL, 1)
    t.feed(CTRL, 2)
    t.feed(CTRL, 2)
    t.feed(CTRL, 0)
    assert ev.log == ["start", "stop"]


def test_hold_raw_superset_flags_raw():
    ev = Events()
    t = ev.tracker({CTRL}, {CTRL, SHIFT})
    t.feed(CTRL, 1)
    t.feed(SHIFT, 1)
    t.feed(CTRL, 0)
    assert ev.log == ["start", "raw", "stop"]


def test_hold_raw_flagged_once():
    ev = Events()
    t = ev.tracker({CTRL}, {CTRL, SHIFT})
    t.feed(CTRL, 1)
    t.feed(SHIFT, 1)
    t.feed(SHIFT, 0)
    t.feed(SHIFT, 1)
    t.feed(CTRL, 0)
    assert ev.log == ["start", "raw", "stop"]


def test_hold_unrelated_keys_ignored():
    ev = Events()
    t = ev.tracker({CTRL}, {CTRL, SHIFT})
    t.feed(A, 1)
    t.feed(A, 0)
    assert ev.log == []


def test_toggle_mode():
    ev = Events()
    t = ev.tracker({CTRL}, {CTRL, SHIFT}, mode="toggle")
    t.feed(CTRL, 1)
    t.feed(CTRL, 0)
    assert ev.log == ["start"]
    t.feed(CTRL, 1)
    t.feed(CTRL, 0)
    assert ev.log == ["start", "stop"]


def test_toggle_raw_start():
    ev = Events()
    t = ev.tracker({CTRL}, {CTRL, SHIFT}, mode="toggle")
    t.feed(SHIFT, 1)
    t.feed(CTRL, 1)
    assert ev.log == ["start", "raw"]
