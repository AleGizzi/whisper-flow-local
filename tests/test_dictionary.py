from flowlocal.dictionary import Dictionary, load


def test_missing_file_returns_empty(tmp_path):
    d = load(str(tmp_path / "nope.toml"))
    assert d.hotwords == []
    assert d.apply_replacements("hello") == "hello"
    assert d.expand_snippets("hello") is None


def test_load_file(tmp_path):
    path = tmp_path / "dictionary.toml"
    path.write_text(
        'hotwords = ["Ollama", "COSMIC"]\n'
        "[replacements]\n"
        '"open a i" = "OpenAI"\n'
        '"eric" = "Erik"\n'
        "[snippets]\n"
        '"my email" = "a@b.com"\n'
    )
    d = load(str(path))
    assert d.hotwords == ["Ollama", "COSMIC"]
    assert d.replacements["eric"] == "Erik"


def test_hotwords_prompt():
    assert Dictionary(hotwords=["A", "B"]).hotwords_prompt() == "Vocabulary: A, B."
    assert Dictionary().hotwords_prompt() == ""


def test_replacement_case_insensitive_word_boundary():
    d = Dictionary(replacements={"eric": "Erik"})
    assert d.apply_replacements("tell Eric about eric") == "tell Erik about Erik"
    assert d.apply_replacements("America") == "America"


def test_multiword_replacement_longest_first():
    d = Dictionary(replacements={"open a i": "OpenAI", "open": "Open"})
    assert d.apply_replacements("we use open a i") == "we use OpenAI"


def test_snippet_exact_match():
    d = Dictionary(snippets={"my email": "a@b.com"})
    assert d.expand_snippets("My email.") == "a@b.com"
    assert d.expand_snippets("snippet my email") == "a@b.com"


def test_snippet_no_match():
    d = Dictionary(snippets={"my email": "a@b.com"})
    assert d.expand_snippets("send my email to Bob") is None
