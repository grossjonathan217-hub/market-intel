"""Live-Sprachgespräch („Anruf“) mit Gemini Live.
Browser (Mikrofon, 16 kHz PCM) <-> dein Server (hält den API-Schlüssel) <-> Gemini Live (Antwort 24 kHz PCM).
Das Gesprochene wird mitgeschrieben und landet im Chatverlauf, damit der Bot sich daran erinnert."""
from __future__ import annotations

import asyncio
import json
import logging

import httpx
import websockets
from fastapi import WebSocket, WebSocketDisconnect

from .aikey import current
from .services import Services

log = logging.getLogger(__name__)

LIVE_URL = ("wss://generativelanguage.googleapis.com/ws/"
            "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")


async def find_live_model(svc: Services) -> str:
    """Nimmt GEMINI_LIVE_MODEL oder sucht automatisch ein aktuelles Live-Modell bei Google."""
    if svc.settings.gemini_live_model:
        return svc.settings.gemini_live_model
    cached = svc.store.get("live_model")
    if cached:
        return cached
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1000},
                        headers={"x-goog-api-key": current(svc.settings.gemini_api_key)})
        r.raise_for_status()
    names = [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
             if "bidiGenerateContent" in m.get("supportedGenerationMethods", [])]
    if not names:
        raise RuntimeError("Google bietet für diesen Schlüssel kein Live-Modell an")

    def score(n: str) -> tuple:
        return ("native-audio" in n, "flash" in n, "latest" in n, n)
    model = sorted(names, key=score)[-1]
    svc.store.set("live_model", model)
    return model


async def bridge(ws: WebSocket, svc: Services) -> None:
    from .llm import memory_block, persona_block
    await ws.accept()
    from . import openai_ai
    if openai_ai.on():  # OpenAI aktiv: nichts an Google schicken
        await ws.send_text(json.dumps({"error": "Das Live-Gespräch gibt es mit OpenAI noch nicht."}))
        await ws.close()
        return
    try:
        model = await find_live_model(svc)
    except Exception as e:  # noqa: BLE001
        await ws.send_text(json.dumps({"error": f"Kein Live-Modell verfügbar: {e}"}))
        await ws.close()
        return
    now = svc.now()
    system = ("Du bist mein persönlicher Assistent und wir telefonieren gerade. Sprich natürlich, locker und "
              "kurz (1–3 Sätze), auf Deutsch, wie ein guter Freund. Keine Aufzählungen, kein Markdown. "
              f"Jetzt ist {now:%A, %d.%m.%Y, %H:%M} Uhr.\n" + persona_block(svc.store.get("persona"))
              + memory_block(svc.store.memories()))
    setup = {"setup": {
        "model": f"models/{model}",
        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": svc.settings.gemini_tts_voice}}}},
        "systemInstruction": {"parts": [{"text": system}]},
        "inputAudioTranscription": {}, "outputAudioTranscription": {},
    }}
    said, heard = [], []
    try:
        async with websockets.connect(f"{LIVE_URL}?key={current(svc.settings.gemini_api_key)}", max_size=None) as g:
            await g.send(json.dumps(setup))

            async def up():
                while True:
                    msg = await ws.receive_text()
                    await g.send(msg)

            async def down():
                async for raw in g:
                    text = raw.decode() if isinstance(raw, bytes) else raw
                    try:
                        sc = json.loads(text).get("serverContent") or {}
                        if sc.get("inputTranscription", {}).get("text"):
                            said.append(sc["inputTranscription"]["text"])
                        if sc.get("outputTranscription", {}).get("text"):
                            heard.append(sc["outputTranscription"]["text"])
                    except ValueError:
                        pass
                    await ws.send_text(text)

            tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                if t.exception() and not isinstance(t.exception(), WebSocketDisconnect):
                    log.warning("Anruf beendet: %s", t.exception())
    except websockets.exceptions.InvalidStatus as e:
        log.warning("Gemini Live lehnt ab: %s", e)
        svc.store.set("live_model", None)  # beim nächsten Mal neu suchen
        try:
            await ws.send_text(json.dumps({"error": "Google hat den Anruf abgelehnt – versuch es gleich nochmal."}))
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        log.exception("Anruf-Fehler")
    finally:
        if said or heard:
            svc.store.add_message("user", "📞 (Anruf) " + "".join(said).strip()[:3000])
            svc.store.add_message("model", "📞 (Anruf) " + "".join(heard).strip()[:3000])
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass


PAGE = """<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Anruf</title>
<style>body{font-family:-apple-system,system-ui,sans-serif;background:#111;color:#eee;display:flex;flex-direction:column;
align-items:center;justify-content:center;height:100vh;margin:0}button{width:180px;height:180px;border-radius:50%;
border:0;font-size:22px;color:#fff;background:#1a7f37}button.on{background:#c62828}#s{margin-top:24px;opacity:.8;
text-align:center;padding:0 20px}.talk{box-shadow:0 0 0 12px rgba(26,127,55,.35)}</style></head><body>
<button id="b">📞 Anrufen</button><div id="s">Tippe, um mit deinem Assistenten zu sprechen.</div>
<script>
const b=document.getElementById('b'),s=document.getElementById('s');let ws,mic,inCtx,outCtx,node,next=0,srcs=[];
function b64(buf){let x='';const u=new Uint8Array(buf);for(let i=0;i<u.length;i+=32768)x+=String.fromCharCode.apply(null,u.subarray(i,i+32768));return btoa(x)}
function play(data){const bin=atob(data),n=bin.length/2,dv=new DataView(new ArrayBuffer(bin.length));
for(let i=0;i<bin.length;i++)dv.setUint8(i,bin.charCodeAt(i));const f=new Float32Array(n);
for(let i=0;i<n;i++)f[i]=dv.getInt16(i*2,true)/32768;const buf=outCtx.createBuffer(1,n,24000);buf.copyToChannel(f,0);
const src=outCtx.createBufferSource();src.buffer=buf;src.connect(outCtx.destination);next=Math.max(next,outCtx.currentTime);
src.start(next);next+=buf.duration;srcs.push(src);src.onended=()=>{srcs=srcs.filter(x=>x!==src);if(!srcs.length)b.classList.remove('talk')};b.classList.add('talk')}
function stopAudio(){srcs.forEach(x=>{try{x.stop()}catch(e){}});srcs=[];next=0}
async function start(){s.textContent='Verbinde …';outCtx=new AudioContext({sampleRate:24000});
inCtx=new AudioContext({sampleRate:16000});mic=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}});
const code="class P extends AudioWorkletProcessor{constructor(){super();this.b=[]}process(i){const c=i[0][0];if(c){for(const v of c)this.b.push(v);if(this.b.length>=1600){this.port.postMessage(this.b.splice(0,1600))}}return true}}registerProcessor('p',P)";
await inCtx.audioWorklet.addModule(URL.createObjectURL(new Blob([code],{type:'application/javascript'})));
node=new AudioWorkletNode(inCtx,'p');inCtx.createMediaStreamSource(mic).connect(node);
ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/api/live'+location.search);
ws.onopen=()=>{s.textContent='Verbunden – sprich einfach los 🎙️';b.textContent='Auflegen';b.classList.add('on')};
ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.error){s.textContent='⚠️ '+m.error;return}
const sc=m.serverContent;if(!sc)return;if(sc.interrupted)stopAudio();
for(const p of (sc.modelTurn&&sc.modelTurn.parts)||[]){if(p.inlineData)play(p.inlineData.data)}};
ws.onclose=()=>{stop();s.textContent='Aufgelegt. Das Gespräch steht jetzt im Chat-Gedächtnis.'};
node.port.onmessage=e=>{if(!ws||ws.readyState!==1)return;const f=e.data,pcm=new Int16Array(f.length);
for(let i=0;i<f.length;i++){const v=Math.max(-1,Math.min(1,f[i]));pcm[i]=v<0?v*32768:v*32767}
ws.send(JSON.stringify({realtimeInput:{audio:{data:b64(pcm.buffer),mimeType:'audio/pcm;rate=16000'}}}))}}
function stop(){try{ws&&ws.close()}catch(e){}ws=null;mic&&mic.getTracks().forEach(t=>t.stop());stopAudio();
inCtx&&inCtx.close();outCtx&&outCtx.close();inCtx=outCtx=null;b.textContent='📞 Anrufen';b.classList.remove('on','talk')}
b.onclick=()=>{if(ws)stop();else start().catch(e=>{s.textContent='⚠️ '+e.message;stop()})};
</script></body></html>"""
