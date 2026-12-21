"""Lizenzfreie Hintergrundmusik, hier erzeugt: weiche Flächen, Zupf-Arpeggio, leichter Beat.
python video/tools/musik.py <ausgabe.wav> <sekunden> [--bpm 100] [--seed 1]
"""
import sys, argparse
import numpy as np, soundfile as sf

SR = 44100
AKKORDE = [[60, 64, 67, 71], [57, 60, 64, 67], [53, 57, 60, 64], [55, 59, 62, 67]]  # Cmaj7 Am7 Fmaj7 G


def hz(n): return 440 * 2 ** ((n - 69) / 12)


def huelle(n, a, r):
    e = np.ones(n); ai = min(n, int(a * SR)); ri = min(n - ai, int(r * SR))
    e[:ai] = np.linspace(0, 1, ai); e[n - ri:] *= np.linspace(1, 0, ri) if ri else 1; return e


def tiefpass(x, k=0.08):
    y = np.empty_like(x); s = 0.0
    for i in range(len(x)): s += k * (x[i] - s); y[i] = s
    return y


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("sek", type=float)
    ap.add_argument("--bpm", type=float, default=100); ap.add_argument("--seed", type=int, default=1); ap.add_argument("--energie", action="store_true"); ap.add_argument("--ruhig", action="store_true"); a = ap.parse_args()
    rng = np.random.default_rng(a.seed); n = int(a.sek * SR); out = np.zeros((n, 2))
    beat = 60 / a.bpm; takt = 4 * beat
    t_all = np.arange(n) / SR
    # Flächen
    for i, start in enumerate(np.arange(0, a.sek, takt)):
        ak = AKKORDE[i % 4]; s0 = int(start * SR); m = min(n - s0, int((takt + 0.6) * SR))
        if m <= 0: break
        tt = np.arange(m) / SR; e = huelle(m, 0.5, 0.8)
        for j, note in enumerate(ak):
            f = hz(note - 12)
            sig = sum(np.sin(2 * np.pi * f * (1 + d) * tt + rng.random() * 6) for d in (-0.003, 0, 0.003)) / 3
            pan = 0.3 + 0.4 * (j / 3)
            out[s0:s0 + m, 0] += sig * e * 0.06 * (1 - pan); out[s0:s0 + m, 1] += sig * e * 0.06 * pan
        # Zupf-Arpeggio in Achteln
        for k in range(8):
            note = ak[[0, 1, 2, 3, 2, 1, 2, 3][k]] + 12; p0 = s0 + int(k * beat / 2 * SR); L = int(0.6 * SR)
            if p0 + L > n: continue
            tt2 = np.arange(L) / SR; env = np.exp(-tt2 * 7)
            sig = (np.sin(2 * np.pi * hz(note) * tt2) + 0.3 * np.sin(4 * np.pi * hz(note) * tt2)) * env * 0.05
            out[p0:p0 + L, k % 2] += sig; out[p0:p0 + L, 1 - k % 2] += sig * 0.5
    # Beat: weicher Kick auf 1 und 3, Hi-Hat auf den Off-Beats (erst ab Takt 2)
    for b in ([] if a.ruhig else np.arange(takt, a.sek, beat)):
        p0 = int(b * SR); idx = int(round(b / beat)) % 4
        if idx in (0, 2):
            L = min(n - p0, int(0.35 * SR)); tt = np.arange(L) / SR
            kick = np.sin(2 * np.pi * (45 + 60 * np.exp(-tt * 25)) * tt) * np.exp(-tt * 9) * 0.22
            out[p0:p0 + L] += kick[:, None]
        h0 = int((b + beat / 2) * SR); L = min(n - h0, int(0.05 * SR))
        if L > 0:
            hat = rng.standard_normal(L) * np.exp(-np.arange(L) / SR * 80) * 0.025
            out[h0:h0 + L] += np.diff(np.concatenate([[0], hat]))[:, None] * 3
    # Energie: Sub-Bass auf den Grundtönen (Achtel, pumpend) + Clap auf 2 und 4
    if a.energie:
        for i, start in enumerate(np.arange(takt, a.sek, takt)):
            root = AKKORDE[(i + 1) % 4][0] - 24
            for k in range(8):
                p0 = int((start + k * beat / 2) * SR); L = int(beat / 2 * SR * .9)
                if p0 + L > n: break
                tt = np.arange(L) / SR; env = np.minimum(1, tt * 60) * np.exp(-tt * 3) * (0.5 if k % 2 == 0 else 1)
                out[p0:p0 + L] += (np.tanh(2.5 * np.sin(2 * np.pi * hz(root) * tt)) * env * 0.16)[:, None]
            for q in (1, 3):
                p0 = int((start + q * beat) * SR); L = min(n - p0, int(.18 * SR))
                if L <= 0: continue
                cl = rng.standard_normal(L) * np.exp(-np.arange(L) / SR * 28) * 0.12
                out[p0:p0 + L] += np.diff(np.concatenate([[0], cl]))[:, None] * 2
    for c in range(2): out[:, c] = tiefpass(out[:, c], 0.35)
    fade = int(1.5 * SR); out[-fade:] *= np.linspace(1, 0, fade)[:, None]; out[:int(.3 * SR)] *= np.linspace(0, 1, int(.3 * SR))[:, None]
    out /= max(1e-6, np.abs(out).max()) / 0.8
    sf.write(a.out, out, SR); print(a.out)


if __name__ == "__main__":
    main()
