"""Turn any text into the characters the handwriting model knows, and into lines."""

import re
import textwrap
import unicodedata

from anyascii import anyascii

ALPHABET = (
    "\0 !\"#'(),-.0123456789:;?ABCDEFGHIJKLMNOPRSTUVWYabcdefghijklmnopqrstuvwxyz"
)
SIGNATURE_CHARS = 25

CURRENCIES = {"$": "dollars", "€": "euros", "£": "pounds", "¥": "yen"}
# Rewritten first, because compatibility normalisation would turn them into plain digits.
FRACTIONS_AND_POWERS = {
    "½": " half", "¼": " quarter", "¾": " three quarters", "²": " squared", "³": " cubed", "´": "'",
}
WORDS = {
    "&": " and ", "%": " percent", "+": " plus ", "=": " is ", "@": " at ", "°": " degrees",
    "⁄": " over ", "—": " - ", "×": "x",
    "•": "-", "~": "about ", "<": "(", ">": ")", "[": "(", "]": ")", "{": "(", "}": ")",
    "/": "-", "\\": "-", "|": "-", "_": " ", "`": "'", "*": "", "^": "",
}
MISSING_CAPITALS = str.maketrans("QXZ", "qxz")


def _calm(match):
    """An all-capitals word with a letter the model lacks reads better in small letters."""
    word = match[0]
    return word.capitalize() if word[0] not in "QXZ" else word.lower()


def normalise(text):
    """Rewrite text in the model's alphabet. Newlines are kept; every other character is in ALPHABET."""
    text = re.sub("\r\n?|[\x85\u2028\u2029]", "\n", text)
    text = re.sub("[^\\S\n]|\u200b", " ", text)
    text = re.sub("(?<=\\d) ?(?=[½¼¾⅐-⅞])", " and ", text)
    for char, word in FRACTIONS_AND_POWERS.items():
        text = text.replace(char, word)
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"([$€£¥]) ?(\d[\d.,]*\d|\d)", lambda m: f"{m[2]} {CURRENCIES[m[1]]}", text)
    for char, word in (CURRENCIES | WORDS).items():
        text = text.replace(char, word)
    # Emoji and other pictures have no handwritten form.
    text = "".join(c for c in text if unicodedata.category(c) not in ("So", "Sk", "Cf", "Co", "Cn"))
    text = "".join(c if c.isascii() else anyascii(c) for c in text)
    text = re.sub(r"\b(?=[A-Z]*[QXZ])[A-Z]{2,}\b", _calm, text).translate(MISSING_CAPITALS)
    text = "".join(c for c in text if c == "\n" or c in ALPHABET and c != "\0")
    return "\n".join(re.sub(" +", " ", line).strip() for line in text.split("\n")).strip("\n")


def split(text):
    """Normalised text to (source lines, index of the signature or None); "" marks a paragraph gap."""
    sources = re.sub("\n{3,}", "\n\n", text).split("\n")
    # The signature is the last line before any P.S., if it is short and not the only line.
    body = [i for i, source in enumerate(sources) if source]
    for n, i in enumerate(body):
        if n and re.match(r"P\.? ?S\b", sources[i], re.I):
            body = body[:n]
            break
    signed = len(body) > 1 and len(sources[body[-1]]) <= SIGNATURE_CHARS
    return sources, body[-1] if signed else None


def take_line(text, chars):
    """Cut one written line of at most `chars` letters off `text`: (line, the rest)."""
    line = textwrap.wrap(text[: chars + 1], chars)[0]
    return line, text[len(line) :].lstrip()
