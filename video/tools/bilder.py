"""Fotorealistische Szenenbilder lokal erzeugen (RealVisXL V5 Lightning, Lizenz openrail++ = kommerziell nutzbar).
python bilder.py <projekt> [name ...]
Liest <projekt>/bilder.json: {"stil": "...", "negativ": "...", "bilder": {"name": {"prompt": "...", "seed": 1, "w": 768, "h": 1344}}}
Schreibt <projekt>/bilder/foto_<name>.jpg; vorhandene Bilder mit gleichem Prompt+Seed werden übersprungen (Cache).
"""
import hashlib, json, os, sys, time
import torch
from diffusers import StableDiffusionXLPipeline, DPMSolverMultistepScheduler

MODELL = "SG161222/RealVisXL_V5.0_Lightning"


def main():
    p = os.path.abspath(sys.argv[1]); nur = sys.argv[2:]
    cfg = json.load(open(f"{p}/bilder.json")); os.makedirs(f"{p}/bilder", exist_ok=True)
    stil, neg = cfg.get("stil", ""), cfg.get("negativ", "")
    jobs = []
    for name, b in cfg["bilder"].items():
        if nur and name not in nur: continue
        h = hashlib.sha1(json.dumps([stil, neg, b], sort_keys=True).encode()).hexdigest()[:8]
        out = f"{p}/bilder/foto_{name}.jpg"; marke = f"{p}/bilder/.foto_{name}.hash"
        if os.path.exists(out) and os.path.exists(marke) and open(marke).read() == h: continue
        jobs.append((name, b, out, marke, h))
    if not jobs: print("alle Bilder aktuell"); return
    torch.set_num_threads(os.cpu_count() or 4)
    pipe = StableDiffusionXLPipeline.from_pretrained(MODELL, torch_dtype=torch.bfloat16, variant="fp16", use_safetensors=True)
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config, algorithm_type="sde-dpmsolver++", use_karras_sigmas=True)
    pipe.set_progress_bar_config(disable=True)
    for name, b, out, marke, h in jobs:
        t0 = time.time(); g = torch.Generator().manual_seed(int(b.get("seed", 1)))
        with torch.inference_mode():
            img = pipe(prompt=f"{b['prompt']}, {stil}", negative_prompt=neg, width=int(b.get("w", 768)), height=int(b.get("h", 1344)),
                       num_inference_steps=int(b.get("schritte", 6)), guidance_scale=float(b.get("cfg", 1.8)), generator=g).images[0]
        img.save(out, quality=94); open(marke, "w").write(h)
        print(f"{name}: {time.time() - t0:.0f} s -> {out}", flush=True)


if __name__ == "__main__":
    main()
