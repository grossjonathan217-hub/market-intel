import torch, torchaudio as ta
from chatterbox.mtl_tts import ChatterboxMultilingualTTS
torch.set_num_threads(4); torch.manual_seed(1)
m = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
text = open("text2.txt").read().strip()
for name, ex, cfg in [("cb_human_ruhig", 0.4, 0.3), ("cb_human_warm", 0.55, 0.35)]:
    wav = m.generate(text, language_id="de", audio_prompt_path="ref/thorsten_ref.wav", exaggeration=ex, cfg_weight=cfg)
    ta.save(f"out/{name}.wav", wav, m.sr); print("ok", name, flush=True)
