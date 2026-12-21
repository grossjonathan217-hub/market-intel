"""Moderne, druckvolle Werbemusik (lizenzfrei, hier erzeugt): gefiltertes Intro -> Riser -> Stopp -> Drop mit
Supersaw-Akkorden, 808-Sub, Kick/Clap/Hats, Sidechain-Pumpen, Pluck-Melodie -> Schlussakkord.
python musik_pop.py <out.wav> <sekunden> --bpm 120 --drop <s> [--stopp <s>] [--ende <s>] [--seed 1]
Der Drop liegt immer auf einer Eins; das Taktraster wird daran ausgerichtet.
"""
import argparse
import numpy as np, soundfile as sf
from scipy.signal import butter, sosfilt, fftconvolve

SR = 44100
# Am – F – C – G (tonart a-moll, Grundtöne als MIDI), Akkordtöne über den Grundtönen
PROG = [(57, [0, 3, 7, 12]), (53, [0, 4, 7, 12]), (48, [0, 4, 7, 12]), (55, [0, 4, 7, 11])]
MELO = [12, 15, 19, 15, 24, 19, 15, 12]  # Pluck-Muster relativ zum Akkord (in Halbtönen über Grundton+12)


def hz(n): return 440 * 2 ** ((n - 69) / 12)


def lp(x, f, o=2): return sosfilt(butter(o, min(f, SR / 2 - 100) / (SR / 2), "low", output="sos"), x, axis=0)
def hp(x, f, o=2): return sosfilt(butter(o, f / (SR / 2), "high", output="sos"), x, axis=0)


def saege(f, tt, rng):
    """Bandbegrenzte Säge (additiv), leicht zufällige Phase."""
    y = np.zeros_like(tt); ph = rng.random() * 6.28
    for k in range(1, int(9000 / f) + 1): y += np.sin(2 * np.pi * f * k * tt + ph * k) / k
    return y * .6


def sweep_lp(x, f0, f1):
    """Tiefpass mit zeitlich steigender Grenzfrequenz (blockweise)."""
    out = np.zeros_like(x); B = 2048; n = len(x)
    for i in range(0, n, B):
        f = f0 * (f1 / f0) ** (i / max(1, n - 1)); out[i:i + B] = lp(x[i:i + B], f, 1)
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("sek", type=float)
    ap.add_argument("--bpm", type=float, default=120); ap.add_argument("--drop", type=float, default=6)
    ap.add_argument("--stopp", type=float, default=None); ap.add_argument("--ende", type=float, default=None)
    ap.add_argument("--seed", type=int, default=1); a = ap.parse_args()
    rng = np.random.default_rng(a.seed); n = int(a.sek * SR); beat = 60 / a.bpm; takt = 4 * beat
    stopp = a.stopp if a.stopp is not None else a.drop - beat / 2
    ende = a.ende if a.ende is not None else a.sek - 2.2
    # Raster: Beats ab (drop - k*takt) so dass drop auf einer Eins liegt
    t0 = a.drop - np.ceil(a.drop / takt) * takt
    beats = [t0 + i * beat for i in range(int((a.sek - t0) / beat) + 2)]
    beats = [b for b in beats if b >= -1e-6 and b < a.sek]
    bar_of = lambda t: int(np.floor((t - t0) / takt + 1e-6))
    drums = np.zeros((n, 2)); synth = np.zeros((n, 2)); bass = np.zeros(n); fx = np.zeros((n, 2))

    def put(buf, p0, sig, gain=1.0, pan=0.0):
        p0 = int(p0);
        if p0 >= n: return
        if p0 < 0: sig = sig[-p0:]; p0 = 0
        m = min(len(sig), n - p0)
        if buf.ndim == 1: buf[p0:p0 + m] += sig[:m] * gain
        else: buf[p0:p0 + m, 0] += sig[:m] * gain * (1 - max(0, pan)); buf[p0:p0 + m, 1] += sig[:m] * gain * (1 + min(0, pan))

    T = lambda d: np.arange(int(d * SR)) / SR
    tk = T(.45); kick = np.sin(2 * np.pi * np.cumsum(48 + 170 * np.exp(-tk * 32)) / SR) * np.exp(-tk * 7)
    kick = np.tanh(kick * 2.2) * .9; kick[:200] += rng.standard_normal(200) * np.linspace(.5, 0, 200)
    tc = T(.35); clap = hp(rng.standard_normal(len(tc)), 900) * (np.exp(-tc * 22) + .5 * np.exp(-np.maximum(0, tc - .012) * 30) * (tc > .012))
    clap = clap / np.abs(clap).max() * .5
    th = T(.06); hat = hp(rng.standard_normal(len(th)), 7000, 4) * np.exp(-th * 70) * .35
    toh = T(.25); ohat = hp(rng.standard_normal(len(toh)), 6000, 4) * np.exp(-toh * 14) * .2
    ts = T(.18); snare = (hp(rng.standard_normal(len(ts)), 1500) * .5 + np.sin(2 * np.pi * 190 * ts) * .6) * np.exp(-ts * 26) * .45

    drop_bar = bar_of(a.drop)
    for b in beats:
        i = int(round((b - t0) / beat)); q = i % 4; bar = i // 4; p = b * SR
        if stopp - .01 <= b < a.drop - .01: continue          # Stopp: Stille vor dem Drop
        if b >= ende + takt: continue
        im_drop = b >= a.drop - .01
        if im_drop or q in (0, 2): put(drums, p, kick, 1.0 if im_drop else .55)
        if im_drop and q in (1, 3): put(drums, p, clap, .9, .1)
        if not im_drop and q in (1, 3) and bar >= 1: put(drums, p, snare, .35)
        put(drums, p + beat / 2 * SR, ohat if im_drop else hat, .9 if im_drop else .6, -.2)
        if im_drop:
            for s in (1, 3): put(drums, p + s * beat / 4 * SR, hat, .45, .3)
    # Snare-Wirbel im letzten Takt vor dem Stopp
    roll_a = max(0, stopp - takt)
    for k in range(16):
        tt_ = roll_a + k * (stopp - roll_a) / 16; put(drums, tt_ * SR, snare, .15 + .45 * k / 16, .0)

    # Akkorde (Supersaw) taktweise, Pump-Hüllkurve, vor dem Drop gefiltert
    for b in [x for x in beats if abs(((x - t0) / beat) % 4) < 1e-6]:
        bar = bar_of(b); root, iv = PROG[bar % 4]; L = int(takt * SR)
        tt = np.arange(L) / SR; sig = np.zeros((L, 2))
        for j, s in enumerate(iv):
            f = hz(root + s)
            for d in (-.012, -.006, 0, .006, .012):
                v = saege(f * (1 + d * .5), tt, rng); pan = d * 40
                sig[:, 0] += v * (1 - max(0, pan) * .6); sig[:, 1] += v * (1 + min(0, pan) * .6)
        sig *= .035 * np.minimum(1, tt / .02)[:, None]
        if b < a.drop - .01:
            k = (b - max(0, a.drop - 3 * takt)) / (3 * takt); f0 = 350 + 2500 * max(0, k) ** 2
            sig = sweep_lp(sig, f0, f0 * 1.8)
        else:
            sig = lp(sig, 7000)
        put(synth, b * SR, sig[:, 0], 1, 1); put(synth, b * SR, sig[:, 1], 1, -1)
        # 808-Sub: Achtel, nach dem Drop
        if b >= a.drop - .01 and b < ende:
            for k in range(8):
                Lb = int(beat / 2 * SR); tb = np.arange(Lb) / SR
                s_ = np.tanh(1.8 * np.sin(2 * np.pi * hz(root - 24) * tb)) * np.minimum(1, tb * 200) * np.exp(-tb * 2)
                put(bass, b * SR + k * Lb, s_, .5 if k % 2 == 0 else .3)
            # Pluck-Melodie in Achteln
            for k in range(8):
                Lp = int(.4 * SR); tp = np.arange(Lp) / SR; f = hz(root + 12 + MELO[(k + bar * 3) % 8] - (12 if root > 54 else 0))
                pl = (np.sin(2 * np.pi * f * tp) + .5 * np.sin(4 * np.pi * f * tp) + .25 * np.sin(6 * np.pi * f * tp)) * np.exp(-tp * 9) * .07
                put(synth, (b + k * beat / 2) * SR, pl, 1, .4 if k % 2 else -.4)
    # Sidechain-Pumpen (Akkorde + Bass) ab Drop
    pump = np.ones(n); tn = np.arange(n) / SR
    for b in beats:
        if b >= a.drop - .01:
            p0 = int(b * SR); m = min(n - p0, int(beat * SR)); pump[p0:p0 + m] = 1 - .75 * np.exp(-np.arange(m) / SR * 9)
    synth *= pump[:, None]; bass *= pump
    # Stille im Stopp
    st0, st1 = int(stopp * SR), int(a.drop * SR); synth[st0:st1] *= 0; bass[st0:st1] = 0
    # Riser (Rauschen, Hochpass steigt) vor dem Stopp, Impact auf dem Drop und am Ende
    rl = int(min(stopp, 2 * takt) * SR)
    if rl > 0:
        rz = rng.standard_normal(rl); rz = np.concatenate([hp(rz[i:i + 2048], 200 + 7000 * (i / rl) ** 2, 1) for i in range(0, rl, 2048)])
        rz *= np.linspace(0, 1, rl) ** 2 * .22; put(fx, stopp * SR - rl, rz, 1, .3); put(fx, stopp * SR - rl, rz[::-1][::-1], .8, -.3)
    ti = T(2.2); imp = (np.sin(2 * np.pi * np.cumsum(30 + 80 * np.exp(-ti * 9)) / SR) * np.exp(-ti * 2.2) + lp(rng.standard_normal(len(ti)), 1500) * np.exp(-ti * 5) * .6) * .7
    put(fx, a.drop * SR, imp, 1); put(fx, ende * SR, imp, .9)
    # Schlussakkord am Ende: offener Akkord, ausklingend
    L = int((a.sek - ende) * SR)
    if L > 0:
        tt = np.arange(L) / SR; ch = np.zeros(L)
        for s in (0, 7, 12, 16, 19):
            for d in (-.004, 0, .004): ch += saege(hz(45 + s) * (1 + d), tt, rng)
        ch = lp(ch, 4000) * np.exp(-tt * 1.1) * .03; put(synth, ende * SR, ch, 1, 1); put(synth, ende * SR, ch, 1, -1)

    # Hall (Faltung mit abklingendem Rauschen, links/rechts verschieden)
    ir = lambda: rng.standard_normal(int(1.6 * SR)) * np.exp(-np.arange(int(1.6 * SR)) / SR * 3.5)
    hall_in = synth * .5 + drums * np.array([.08, .08])
    hall = np.stack([fftconvolve(hall_in[:, c], ir())[:n] for c in range(2)], 1); hall = hp(hall, 250) * .025
    # Vor dem Drop: gesamter Beat etwas gedämpft (Tiefpass) – öffnet sich beim Drop
    pre = int(a.drop * SR); drums[:pre] = lp(drums[:pre], 2500) * 1.0
    mix = drums * .9 + synth + bass[:, None] * .9 + fx + hall
    mix = hp(mix, 28)
    mix = np.tanh(mix * 1.4) / np.tanh(1.4)
    fade = int(.6 * SR); mix[-fade:] *= np.linspace(1, 0, fade)[:, None]
    mix /= max(1e-6, np.abs(mix).max()) / .89
    sf.write(a.out, mix.astype(np.float32), SR); print(a.out, f"Drop {a.drop:.2f}s Stopp {stopp:.2f}s Ende {ende:.2f}s")


if __name__ == "__main__":
    main()
