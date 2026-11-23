import pytest

from penpal.hand.text import ALPHABET, LINE_CHARS, normalise, wrap


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Zoë ate crème brûlée in Łódź", "zoe ate creme brulee in Lodz"),
        ("Straße, Ærø, Þór", "Strasse, Aero, Thor"),
        ("Quiet Xander", "quiet xander"),
        ("TAXI! A QUIZ. PIZZA; NATO", "Taxi! A quiz. Pizza; NATO"),
        ("“Yes” — it’s ‘so’… well", "\"Yes\" - it's 'so'... well"),
        ("It cost €3,50 or $12.", "It cost 3,50 euros or 12 dollars."),
        ("5% off & 21°", "5 percent off and 21 degrees"),
        ("*really* [sic] and/or", "really (sic) and-or"),
        ("hello 😀👍🏽 there", "hello there"),
        ("Ζάκυνθος", "zakynthos"),
        ("one\r\ntwo\tthree\n\nfour\n", "one\ntwo three\n\nfour"),
        ("⅓ cup, 1½ or 2 ⅔, 10² m²", "1 over 3 cup, 1 and half or 2 and 2 over 3, 10 squared m squared"),
        ("＄12 and 21％", "12 dollars and 21 percent"),
        ("one\u200btwo\x0bthree\u2028four it´s", "one two three\nfour it's"),
        ("\0\x07bell", "bell"),
    ],
)
def test_normalise(text, expected):
    assert normalise(text) == expected


def test_normalise_only_ever_leaves_the_alphabet():
    text = "".join(map(chr, [*range(0x0, 0xD800), *range(0xE000, 0x20000)]))
    assert set(normalise(text)) <= set(ALPHABET) | {"\n"} - {"\0"}


def test_wrap():
    lines, _ = wrap(normalise("word " * 60 + "\n\n\n\n" + "x" * 100 + "\nLove,\nJan"))
    assert max(map(len, lines)) <= LINE_CHARS
    assert lines.count("") == 1
    assert lines[-2:] == ["Love,", "Jan"]
    assert "".join(lines).count("x") == 100 and " ".join(lines).split().count("word") == 60


@pytest.mark.parametrize(
    "text, signature",
    [
        ("Dear friend,\n\nHello.\n\nLove,\nJan", "Jan"),
        ("Dear friend,\n\nLove,\nJan\n\nP.S. Hello\nagain", "Jan"),
        ("Dear friend,\n\nLove,\nJan\nps hello", "Jan"),
        ("Dear friend,\n\nThis paragraph is long enough to end on a short wrapped line", None),
        ("Hello.", None),
    ],
)
def test_signature(text, signature):
    lines, at = wrap(text)
    assert (None if at is None else lines[at]) == signature
