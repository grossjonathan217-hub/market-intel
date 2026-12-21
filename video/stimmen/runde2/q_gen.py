import torch, soundfile as sf, gc
from qwen_tts import Qwen3TTSModel
torch.set_num_threads(4); torch.manual_seed(1)
text = open("text2.txt").read().strip()
def save(n, r): wavs, sr = r; sf.write(f"out/{n}.wav", wavs[0], sr); print("ok", n, flush=True)
m = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", dtype=torch.float32)
save("qwen_design_frau", m.generate_voice_design(text, language="German", instruct="Eine warme, freundliche deutsche Frauenstimme, Anfang dreißig, natürlich und entspannt wie eine gute Freundin, klare Aussprache, ruhiges Tempo, leichtes Lächeln in der Stimme. Werbesprecherin ohne übertriebene Betonung."))
save("qwen_design_mann", m.generate_voice_design(text, language="German", instruct="Eine warme, sympathische deutsche Männerstimme, Mitte dreißig, natürlich und vertrauenswürdig, klare Aussprache, ruhiges Tempo, freundlich und entspannt. Werbesprecher ohne übertriebene Betonung."))
del m; gc.collect()
m = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", dtype=torch.float32)
print(m.get_supported_speakers(), flush=True)
save("qwen_serena", m.generate_custom_voice(text, speaker="Serena", language="German", instruct="Freundlich, ruhig und klar sprechen."))
save("qwen_ryan", m.generate_custom_voice(text, speaker="Ryan", language="German", instruct="Freundlich, ruhig und klar sprechen."))
del m; gc.collect()
m = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-Base", dtype=torch.float32)
ref_text = "die empfehlung der k e f liegt bei achtzehn komma drei sechs euro. bislang regieren c s u und s p d mit den grünen als juniorpartner. das landratsamt im alb-donau-kreis bestätigte den vorfall."
save("qwen_klon_thorsten", m.generate_voice_clone(text, language="German", ref_audio="ref/thorsten_ref.wav", ref_text=ref_text))
