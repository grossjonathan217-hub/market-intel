"""Tiefenkarten für Fotos (Depth Anything V2 Small, Apache-2.0) -> 2.5D-Parallax im Video.
python tiefe.py <projekt>   – erzeugt bilder/tiefe_<name>.png (hell = nah) für alle bilder/foto_*.jpg ohne aktuelle Tiefenkarte.
"""
import glob, os, sys
import numpy as np
from PIL import Image, ImageFilter


def main():
    p = os.path.abspath(sys.argv[1]); jobs = []
    for f in sorted(glob.glob(f"{p}/bilder/foto_*.jpg")):
        z = f.replace("foto_", "tiefe_").replace(".jpg", ".png")
        if not os.path.exists(z) or os.path.getmtime(z) < os.path.getmtime(f): jobs.append((f, z))
    if not jobs: print("alle Tiefenkarten aktuell"); return
    from transformers import pipeline
    pipe = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device="cpu")
    for f, z in jobs:
        img = Image.open(f).convert("RGB")
        d = np.asarray(pipe(img)["predicted_depth"].squeeze().float().numpy(), dtype=np.float32)
        d = (d - np.percentile(d, 1)) / (np.percentile(d, 99) - np.percentile(d, 1) + 1e-6)
        t = Image.fromarray((np.clip(d, 0, 1) * 255).astype(np.uint8)).resize(img.size, Image.BICUBIC)
        t = t.filter(ImageFilter.GaussianBlur(3))  # weiche Kanten -> weniger Risse beim Verschieben
        t.save(z); print(os.path.basename(z), flush=True)


if __name__ == "__main__":
    main()
