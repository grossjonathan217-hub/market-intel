"""Macht aus Fotos kurze echte Videoclips (FastWan2.2-TI2V-5B, Apache-2.0, 3 Schritte, läuft auf CPU mit AMX).
  python clips.py text   <projekt>            1) Beschreibungen kodieren (11 GB RAM)  -> build/clips/text.pt
  python clips.py bild   <projekt>            2) Startbilder kodieren                 -> build/clips/<name>_start.pt
  python clips.py video  <projekt> [namen]    3) Bewegung berechnen                   -> build/clips/<name>_lat.pt
  python clips.py dekod  <projekt> [namen]    4) Einzelbilder schreiben               -> build/clips/<name>/0000.png
projekt/clips.json: {"clips": {name: {"foto": "bilder/x.jpg"|null, "text": "...", "w": 704, "h": 1280, "bilder": 57, "seed": 1, "mitte": [.5, .5]}}}"""
import json, os, sys, time, torch, numpy as np
MODELL = os.environ.get("WAN", os.path.expanduser("~/ypa-film/wan"))
modus, projekt = sys.argv[1], os.path.abspath(sys.argv[2]); nur = sys.argv[3:]
CL = json.load(open(os.path.join(projekt, "clips.json")))["clips"]; B = os.path.join(projekt, "build", "clips"); os.makedirs(B, exist_ok=True)
torch.set_num_threads(int(os.environ.get("FAEDEN", os.cpu_count()))); torch.set_grad_enabled(False)
auswahl = [n for n in CL if not nur or n in nur]

if modus == "text":
    from transformers import AutoTokenizer, UMT5EncoderModel
    tok = AutoTokenizer.from_pretrained(MODELL + "/tokenizer")
    t0 = time.time(); m = UMT5EncoderModel.from_pretrained(MODELL + "/text_encoder", dtype=torch.bfloat16, low_cpu_mem_usage=True).eval(); print("geladen %.0f s" % (time.time() - t0), flush=True)
    aus = {}
    for n in CL:
        x = tok([CL[n]["text"]], padding="max_length", max_length=512, truncation=True, add_special_tokens=True, return_attention_mask=True, return_tensors="pt")
        l = int(x.attention_mask.sum()); e = m(x.input_ids[:, :l], x.attention_mask[:, :l]).last_hidden_state[0].float()
        aus[n] = torch.cat([e, e.new_zeros(512 - l, e.shape[1])])[None]; print(n, l, "Token", round(time.time() - t0), "s", flush=True)
    torch.save(aus, B + "/text.pt")

def vae():
    from diffusers import AutoencoderKLWan
    v = AutoencoderKLWan.from_pretrained(MODELL + "/vae", torch_dtype=torch.bfloat16).eval(); c = v.config
    return v, torch.tensor(c.latents_mean).view(1, c.z_dim, 1, 1, 1), torch.tensor(c.latents_std).view(1, c.z_dim, 1, 1, 1)

if modus == "bild":
    from PIL import Image
    v, mw, st = vae()
    for n in auswahl:
        c = CL[n]
        if not c.get("foto"): continue
        im = Image.open(os.path.join(projekt, c["foto"])).convert("RGB"); w, h = c["w"], c["h"]; s = max(w / im.width, h / im.height)
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS); mx, my = c.get("mitte", [.5, .5]); x, y = round((im.width - w) * mx), round((im.height - h) * my)
        a = torch.from_numpy(np.asarray(im.crop((x, y, x + w, y + h)))).float().permute(2, 0, 1)[None, :, None] / 127.5 - 1
        torch.save((v.encode(a.bfloat16()).latent_dist.mode().float() - mw) / st, f"{B}/{n}_start.pt"); print(n, "Startbild ok", flush=True)

if modus == "video":
    from diffusers import WanTransformer3DModel
    t0 = time.time(); m = WanTransformer3DModel.from_pretrained(MODELL + "/transformer", torch_dtype=torch.bfloat16, low_cpu_mem_usage=True).eval(); print("geladen %.0f s" % (time.time() - t0), flush=True)
    T = torch.load(B + "/text.pt")
    for n in auswahl:
        c = CL[n]; ziel = f"{B}/{n}_lat.pt"
        if os.path.exists(ziel) and not nur: continue
        f, h, w = (c["bilder"] - 1) // 4 + 1, c["h"] // 16, c["w"] // 16; g = torch.Generator().manual_seed(c.get("seed", 1))
        x = torch.randn(1, 48, f, h, w, generator=g); maske = torch.ones(1, 1, f, h, w); start = torch.zeros(1, 48, 1, h, w)
        if c.get("foto"): start = torch.load(f"{B}/{n}_start.pt"); maske[:, :, 0] = 0
        sig = c.get("sigmas", [1.0, .757, .522])
        for i, s in enumerate(sig):                                       # Destilliertes Verfahren: x0 schätzen, neu verrauschen
            t1 = time.time(); ein = (1 - maske) * start + maske * x; ts = (maske[0, 0, :, ::2, ::2] * s * 1000).flatten()[None]
            v = m(hidden_states=ein.bfloat16(), timestep=ts, encoder_hidden_states=T[n].bfloat16(), return_dict=False)[0].float()
            x0 = ein - s * v
            x = x0 if i == len(sig) - 1 else (1 - sig[i + 1]) * x0 + sig[i + 1] * torch.randn(x.shape, generator=g)
            print(n, "Schritt", i + 1, "%.0f s" % (time.time() - t1), flush=True)
        torch.save((1 - maske) * start + maske * x, ziel)

if modus == "dekod":
    from PIL import Image
    v, mw, st = vae()
    if os.environ.get("KACHELN"): v.enable_tiling()
    from diffusers.models.autoencoders.autoencoder_kl_wan import unpatchify
    for n in auswahl:                                                     # Stück für Stück: spart Speicher, fertige Bilder liegen sofort auf der Platte; "bis" in clips.json begrenzt die Bildzahl
        t1 = time.time(); z = torch.load(f"{B}/{n}_lat.pt") * st + mw; bis = CL[n].get("bis", CL[n]["bilder"]); os.makedirs(f"{B}/{n}", exist_ok=True); nr = 0
        x = v.post_quant_conv(z.bfloat16()); v.clear_cache()
        for i in range(x.shape[2]):
            if nr >= bis: break
            v._conv_idx = [0]; d = v.decoder(x[:, :, i:i + 1], feat_cache=v._feat_map, feat_idx=v._conv_idx, **({"first_chunk": True} if i == 0 else {})); d = unpatchify(d, patch_size=v.config.patch_size)[0].float().clamp(-1, 1)
            for k in range(d.shape[1]): Image.fromarray(((d[:, k].permute(1, 2, 0) + 1) * 127.5).round().byte().numpy()).save(f"{B}/{n}/{nr:04d}.png"); nr += 1
            print(n, nr, "Bilder %.0f s" % (time.time() - t1), flush=True)
        v.clear_cache()
