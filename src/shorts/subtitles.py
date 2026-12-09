"""ASS-Untertitel: Hook-Titel oben + große Wort-für-Wort-Untertitel mit Hervorhebung."""
from __future__ import annotations

from .tts import Word


def _ts(t: float) -> str:
    t = max(t, 0)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def group_words(words: list[Word], max_words: int = 3, max_chars: int = 18) -> list[list[Word]]:
    groups: list[list[Word]] = []
    cur: list[Word] = []
    for w in words:
        if cur and (len(cur) >= max_words or len(" ".join(x.text for x in cur + [w])) > max_chars):
            groups.append(cur)
            cur = []
        cur.append(w)
        if w.text[-1:] in ".!?":  # Satzende beendet die Gruppe
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def build_ass(words: list[Word], title: str, duration: float, vcfg: dict) -> str:
    W, H = vcfg.get("width", 1080), vcfg.get("height", 1920)
    font = vcfg.get("font", "DejaVu Sans")
    base, hi = vcfg.get("caption_color", "&H00FFFFFF"), vcfg.get("highlight_color", "&H0000E5FF")
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font},92,{base},{base},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1
Style: Title,{font},72,&H00000000,&H00000000,&H00FFFFFF,&H00FFFFFF,-1,0,0,0,100,100,0,0,3,18,0,8,90,90,230,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    # Hook-Titel: die ersten Sekunden groß oben (weiße Box, schwarze Schrift)
    title_end = min(4.0, duration)
    ev.append(f"Dialogue: 1,{_ts(0)},{_ts(title_end)},Title,,0,0,0,,{{\\fad(0,250)}}{_esc(title)}")

    groups = group_words(words, vcfg.get("words_per_caption", 3))
    for gi, g in enumerate(groups):
        g_end = groups[gi + 1][0].start if gi + 1 < len(groups) else min(g[-1].end + 0.4, duration)
        for wi, w in enumerate(g):
            start = w.start if wi else g[0].start
            end = g[wi + 1].start if wi + 1 < len(g) else g_end
            if end <= start:
                continue
            parts = []
            for k, x in enumerate(g):
                t = _esc(x.text.upper())
                parts.append(f"{{\\c{hi}}}{t}{{\\c{base}}}" if k == wi else t)
            pop = "{\\fscx112\\fscy112\\t(0,90,\\fscx100\\fscy100)}" if wi == 0 else ""
            ev.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Caption,,0,0,0,,{pop}{' '.join(parts)}")
    return header + "\n".join(ev) + "\n"
