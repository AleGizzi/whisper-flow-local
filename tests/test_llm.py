from unittest.mock import MagicMock, patch

import requests

from flowlocal.config import load_config
from flowlocal.llm import _sanitize, cleanup


def _config():
    return load_config("/nonexistent")


def _mock_response(content: str, status: int = 200):
    response = MagicMock()
    response.status_code = status
    response.json.return_value = {"message": {"content": content}}
    return response


def test_happy_path():
    with patch("flowlocal.llm.requests.post", return_value=_mock_response("Hello, world.")):
        assert cleanup(_config(), "um hello world") == "Hello, world."


def test_timeout_falls_back_to_raw():
    with patch("flowlocal.llm.requests.post", side_effect=requests.Timeout("timeout")):
        assert cleanup(_config(), "um hello world") == "um hello world"


def test_non_200_falls_back_to_raw():
    with patch("flowlocal.llm.requests.post", return_value=_mock_response("x", status=500)):
        assert cleanup(_config(), "hello") == "hello"


def test_think_block_stripped():
    raw = "<think>the user wants cleanup</think>Hello there."
    assert _sanitize(raw, "um hello there") == "Hello there."


def test_surrounding_quotes_stripped():
    assert _sanitize('"Hello there."', "um hello there") == "Hello there."


def test_label_stripped():
    assert _sanitize("Cleaned text: Hello.", "um hello") == "Hello."


def test_overlong_output_rejected():
    original = "short input"
    bloated = " ".join(["word"] * 200)
    assert _sanitize(bloated, original) == original


def test_empty_output_falls_back():
    assert _sanitize("", "original text") == "original text"
    assert _sanitize("<think>only thoughts</think>", "original text") == "original text"


def test_empty_input_skips_call():
    with patch("flowlocal.llm.requests.post") as post:
        assert cleanup(_config(), "  ") == "  "
        post.assert_not_called()
