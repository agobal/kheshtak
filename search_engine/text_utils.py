import re
from difflib import SequenceMatcher

# Persian and Arabic punctuation variants that should not affect matching.
_PUNCT_RE = re.compile(r"[\u060C\u061B\u061F!.,;:\-()\[\]{}'\"`~@#$%^&*_+=|<>/\\]+")
_WS_RE = re.compile(r"\s+")

_TRANSLATION = str.maketrans(
    {
        "ي": "ی",
        "ى": "ی",
        "ك": "ک",
        "ؤ": "و",
        "إ": "ا",
        "أ": "ا",
        "ٱ": "ا",
        "ة": "ه",
        "ۀ": "ه",
        "‌": " ",  # zero-width non-joiner
    }
)

_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED]")


def normalize_persian(text: str) -> str:
    if not text:
        return ""

    cleaned = text.strip()
    cleaned = cleaned.translate(_TRANSLATION)
    cleaned = _DIACRITICS_RE.sub("", cleaned)
    cleaned = _PUNCT_RE.sub(" ", cleaned)
    cleaned = _WS_RE.sub(" ", cleaned)
    return cleaned.strip().lower()


def tokenize(text: str) -> list[str]:
    normalized = normalize_persian(text)
    if not normalized:
        return []
    return [part for part in normalized.split(" ") if part]


def sequence_ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()
