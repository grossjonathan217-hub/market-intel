"""Pronunciation control for the narrator, applied in order:

1. RESPELL: regex rewrites to how a person would SAY it (captions keep the original text).
   2:59 -> "two fifty-nine", 3:00 -> "three o'clock", 500K -> "five hundred thousand", Mrs. -> Missus ...
2. LEX: exact phonemes (misaki/Kokoro notation) for words that must sound one way, e.g. A.M. -> "ay-em"
   spoken as ONE fluent word (no "A. M." stop). Stories can add their own: "lexicon": {"Kofi": "kˈOfi"}.
3. Everything else: misaki dictionary; unknown words fall back to espeak per WORD (not per sentence).

Find risky words in a story with:  python tools/pron_check.py stories/NN.json
"""
import re

try:
    from num2words import num2words as _n2w
except Exception:  # pragma: no cover
    _n2w = None


def _num(n):
    n = int(n)
    return _n2w(n) if _n2w else str(n)


def _clock(m):
    h, mm = int(m.group(1)), int(m.group(2))
    if mm == 0:
        return f"{_num(h)} o'clock"
    if mm < 10:
        return f"{_num(h)} oh {_num(mm)}"
    return f"{_num(h)} {_num(mm)}"


RESPELL = [
    (r"\b(\d{1,2}):(\d\d)\b", _clock),
    (r"\b(\d+)\s*[kK]\b(?!m)", lambda m: f"{_num(m.group(1))} thousand"),
    (r"\b(\d+)\s*km\b", lambda m: f"{_num(m.group(1))} kilometers"),
    (r"\b(\d+)\s*×", lambda m: f"{_num(m.group(1))} times"),
    (r"\b(\d+)\s*%", lambda m: f"{_num(m.group(1))} percent"),
    (r"\bMrs\.", "Missus"), (r"\bMr\.", "Mister"), (r"\bDr\.", "Doctor"), (r"\bSt\.", "Saint"),
    (r"\bvs\.?", "versus"), (r"&", " and "),
    (r"\.\.\.", ","), (r"…", ","), (r"\s+[—–]\s+", ", "),
    # A.M./P.M. in any spelling -> one token the lexicon knows
    (r"\b([AaPp])\.?\s?[Mm]\.?(?=[\s,!?;:]|$)", lambda m: m.group(1).upper() + ".M."),
]

LEX = {
    "A.M.": "ˈAˌɛm", "P.M.": "pˈiˌɛm",
    "OK": "ˌOkˈA", "okay": "ˌOkˈA", "DJ": "dˈiʤˌA", "TV": "tˌivˈi", "WiFi": "wˈIfI", "wifi": "wˈIfI",
    "app": "ˈæp", "vlog": "vlˈɔɡ", "emoji": "əmˈOʤi",
}


def respell(text):
    for a, b in RESPELL:
        text = re.sub(a, b, text)
    return re.sub(r"\s{2,}", " ", text).strip()


def to_misaki(text, extra=None):
    """Wrap lexicon words as misaki links: [word](/phonemes/) so G2P uses exactly that."""
    lex = {**LEX, **(extra or {})}
    if not lex:
        return text
    keys = sorted(lex, key=len, reverse=True)
    pat = re.compile(r"(?<![\w\]])(" + "|".join(re.escape(k) for k in keys) + r")(?![\w\[])")
    return pat.sub(lambda m: f"[{m.group(1)}](/{lex[m.group(1)]}/)", text)
