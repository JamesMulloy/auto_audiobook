from studio.pronunciation import Lexicon
from studio.term_finder import _candidates


def test_unicode_matches_refer_to_original_script():
    text = "İ, Straße, Cafe\u0301, ΟΣ, O’Neill and Éva."
    line = {"text": text}
    entries = [
        dict(word=word, fallback=str(i), ipa="")
        for i, word in enumerate(["STRASSE", "CAFÉ", "ος", "o'neill", "E\u0301va"])
    ]
    lex = Lexicon(entries)
    assert [text[a:b] for a, b, _ in lex.matches(line)] == [
        "Straße",
        "Cafe\u0301",
        "ΟΣ",
        "O’Neill",
        "Éva",
    ]
    assert lex.apply(line, False) == ("İ, 0, 1, 2, 3 and 4.", {})
    assert line == {"text": text}


def test_no_partial_expansions_or_accent_stripping():
    lex = Lexicon([{"word": w} for w in ["s", "i", "cafe", "lan", "क"]])
    assert not list(lex.matches({"text": "ß İ café cafe\u0301 e\u0301lan कि"}))


def test_equivalent_spellings_keep_scope_order_and_original_ipa_keys():
    lex = Lexicon(
        [
            dict(word="D’Été", line="one", ipa="/dete/", fallback="line"),
            dict(word="d'été", actor="Claire", ipa="", fallback="actor"),
            dict(word="D'ÉTÉ", ipa="", fallback="default"),
        ]
    )
    word = "D'E\u0301te\u0301"
    line = dict(text=word, id="one", speaker="Claire")
    assert lex.apply(line, True) == (word, {word: "dete"})
    assert lex.apply(line, False) == ("line", {})
    assert lex.apply(dict(line, id="two"), False) == ("actor", {})
    assert lex.apply(dict(text=word), False) == ("default", {})


def test_term_finder_skips_only_the_covered_phrase():
    lex = Lexicon([dict(word="Éva O'Neill", actor="Claire")])
    line = dict(text="We saw E\u0301va O’Neill and Zelda.", speaker="Claire")

    def names(speaker):
        return [term[1] for term in _candidates(dict(line, speaker=speaker), lex, set())]

    assert names("Claire") == ["Zelda"]
    assert names("Paul") == ["E\u0301va", "O’Neill", "Zelda"]
