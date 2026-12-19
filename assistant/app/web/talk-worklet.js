// Gesprächsmodus: Mikrofon -> 16 kHz, 16 Bit (alle ~100 ms ein Stück an die App)
class YpaMic extends AudioWorkletProcessor {
  constructor(){ super(); this.ratio = sampleRate / 16000; this.acc = 0; this.sum = 0; this.n = 0; this.out = []; }
  process(inputs){
    const ch = inputs[0] && inputs[0][0];
    if (ch){
      for (let i = 0; i < ch.length; i++){
        this.sum += ch[i]; this.n++; this.acc += 1;
        if (this.acc >= this.ratio){ this.acc -= this.ratio; const v = Math.max(-1, Math.min(1, this.sum / this.n));
          this.out.push(v < 0 ? v * 32768 : v * 32767); this.sum = 0; this.n = 0; }
      }
      if (this.out.length >= 1600){ const a = Int16Array.from(this.out.splice(0, 1600)); this.port.postMessage(a.buffer, [a.buffer]); }
    }
    return true;
  }
}
registerProcessor("ypa-mic", YpaMic);
