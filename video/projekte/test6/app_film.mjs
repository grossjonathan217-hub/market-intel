// Drehbuch für die echten App-Aufnahmen (siehe tools/app_film.mjs). Alle Inhalte stammen aus der laufenden App, Konto „Mia“.
// Alle Zeitpunkte kommen aus build/zeiten.json: „python regie.py“ rechnet sie aus der Sprachaufnahme aus (Sekunden ab Szenenbeginn) – so passt jede Bewegung zum gesprochenen Wort.
import fs from 'fs';
const Z = JSON.parse(fs.readFileSync(new URL('build/zeiten.json', import.meta.url)));
const ANTWORT = "Alles klar! 🙌 Ich hab's eingetragen:\n\n**Do** – Mathe-Prüfung 📐\n**Fr** – Zahnarzt um 15:00\n**Sa** – Lenas Geburtstag 🎁\n\nFür Mathe hab ich dir gleich einen Lernplan gemacht. Soll ich dich jeweils am Vorabend erinnern?";
const mit = (daten, fn) => `(t => { const Z = ${JSON.stringify(daten)}, s5 = x => { x = Math.max(0, Math.min(1, x)); return x * x * x * (x * (6 * x - 15) + 10); }; return (${fn.toString()})(t, Z, s5); })`;      // Szene bekommt ihre Zeiten als Z
const neuHeute = "localStorage.removeItem('ypa-today'); { const t = document.querySelector('#today'); if (t) t.innerHTML = ''; } show('today');";
const warte = ms => `await new Promise(r => setTimeout(r, ${ms}));`;
const reihen = (t, von, tempo, sel) => { document.querySelectorAll(sel).forEach((z, i) => { const h = z.lastElementChild; if (!h || h.classList.contains('grow')) return; const x = K.seg(t, von + i * tempo, von + .6 + i * tempo); h.style.transform = `scale(${K.feder(x)})`; h.style.opacity = x > 0 ? 1 : 0; }); };
const tarif = (wer, t, z) => ({wer, sek: z.sek, vor: `(async () => { window.reihen = ${reihen.toString()}; tarifPage('${t}', 'schueler'); ${warte(300)} const k = document.querySelector('.tf-page .tf-h-premium .small'); if (k) k.innerHTML = k.innerHTML.replace(' · 🎓', '<br>🎓'); window.ROLLE = [...document.querySelectorAll('.sheet,.page,.overlay,.tf-page,.sheet-bg')].filter(e => e.scrollHeight > e.clientHeight + 40 && e.offsetParent !== null && getComputedStyle(e).overflowY !== 'visible').at(-1) || document.scrollingElement; })()`,
  bild: mit(z, (t, Z, s5) => { reihen(t, .55, .11, '.tf-page .cell.ic'); if (Z.rollen) ROLLE.scrollTo(0, Z.rollen[2] * s5(K.seg(t, Z.rollen[0], Z.rollen[1]))); }),
  heben: {[t]: {sel: '.tf-page .tf-head', t: .3, weg: [.45, z.rollen ? z.rollen[0] - .02 : 99], rand: 0}}});

// ---------- eigene Seiten: Sperrbildschirm und Home-Bildschirm ----------
const sperre = (extra = '', wp = '') => `<!doctype html><meta charset=utf8><meta name=viewport content="width=device-width,initial-scale=1"><style>*{box-sizing:border-box;margin:0}body{width:402px;height:874px;overflow:hidden;font-family:Inter,sans-serif;color:#fff;background:${wp || 'transparent'};-webkit-font-smoothing:antialiased}
 .datum{position:absolute;top:84px;width:100%;text-align:center;font-weight:600;font-size:21px;opacity:.96}.uhr{position:absolute;top:104px;width:100%;text-align:center;font-weight:600;font-size:108px;letter-spacing:-5px;line-height:1.05;color:rgba(255,255,255,.94)}
 .oben{position:absolute;inset:0 0 auto;height:330px;background:linear-gradient(rgba(20,12,6,.46),rgba(20,12,6,.24) 55%,transparent)}
 .rund{position:absolute;bottom:52px;width:50px;height:50px;border-radius:50%;background:rgba(40,40,46,.42);backdrop-filter:blur(14px) saturate(1.5);display:grid;place-items:center;border:.5px solid rgba(255,255,255,.18)}
 .banner{position:absolute;left:12px;right:12px;padding:14px 15px 15px 13px;border-radius:26px;background:rgba(28,30,40,.74);backdrop-filter:blur(26px) saturate(1.7);border:.5px solid rgba(255,255,255,.2);display:flex;gap:12px;align-items:center}
 .banner img{width:42px;height:42px;border-radius:10px;flex:none}.banner .k{display:flex;justify-content:space-between;font-weight:650;font-size:16px;line-height:21px}.banner .k i{font-style:normal;font-weight:450;font-size:14px;opacity:.62}.banner .x{font-size:15.5px;line-height:20.5px;font-weight:450}</style>${extra}`;
const knoepfe = `<div class="rund" style="left:46px"><svg width="22" height="22" viewBox="0 0 24 24" fill="#fff"><path d="M8 2h8v2.500H8zM8 6h8c0 2-1.700 3.200-1.700 5.200V21a1 1 0 0 1-1 1h-2.600a1 1 0 0 1-1-1v-9.800C9.700 9.200 8 8 8 6zm4 6.200a1.100 1.100 0 1 0 0 2.300 1.100 1.100 0 0 0 0-2.300z"/></svg></div><div class="rund" style="right:46px"><svg width="24" height="24" viewBox="0 0 24 24" fill="#fff"><path d="M8.600 4.500 7.300 6.500H4.500A2.500 2.500 0 0 0 2 9v8.500A2.500 2.500 0 0 0 4.500 20h15a2.500 2.500 0 0 0 2.500-2.500V9a2.500 2.500 0 0 0-2.500-2.500h-2.800l-1.300-2zM12 9a4.200 4.200 0 1 1 0 8.400A4.200 4.200 0 0 1 12 9zm0 1.700a2.500 2.500 0 1 0 0 5 2.500 2.500 0 0 0 0-5z"/></svg></div>`;
const zuhause = (himmel, versteckt = '') => p => sperre(`<style>#ios-unten{display:none}</style><div style="position:absolute;inset:0;background:${himmel}"></div><img id="icon" ${versteckt} src="${p}/bilder/komet.svg" style="position:absolute;left:157px;top:350px;width:88px;height:88px;border-radius:20px;box-shadow:0 6px 18px rgba(0,0,0,.28)">`, '#6b4a35');
const ABENDHIMMEL = 'radial-gradient(130% 60% at 50% 108%,#ffd2a6 0,rgba(255,190,150,.85) 30%,rgba(240,170,160,0) 100%),linear-gradient(#6f8bd0 0,#97a3d6 38%,#c4aecb 68%,#e9b9a6 100%)', MORGENHIMMEL = 'radial-gradient(120% 55% at 78% 104%,#fff1cf 0,rgba(255,221,170,.9) 26%,rgba(255,205,160,0) 100%),linear-gradient(#5b9be6 0,#8fbdf0 36%,#c9dcf3 66%,#fbe3c6 100%)';

// ---------- Tastatur (dunkel, deutsch), Tasten leuchten beim Tippen auf ----------
const TASTATUR = (() => {
  const r = ['qwertzuiopü', 'asdfghjklöä', 'yxcvbnm'], g = 5.4, taste = (c, w, x, y, k = '') => `<div class="ta ${k}" data-t="${c}" style="left:${x.toFixed(2)}px;top:${y}px;width:${w.toFixed(2)}px"><span>${c}</span></div>`, w = (402 - 8 - 10 * g) / 11; let h = '';
  [...r[0]].forEach((c, i) => h += taste(c, w, 4 + i * (w + g), 52)); [...r[1]].forEach((c, i) => h += taste(c, w, 4 + i * (w + g), 106)); const w3 = (402 - 8 - 2 * 46 - 12 - 6 * g) / 7; [...r[2]].forEach((c, i) => h += taste(c, w3, 56 + i * (w3 + g), 160));
  h += `<div class="ta dk" style="left:4px;top:160px;width:44px"><span>⇧</span></div><div class="ta dk" style="right:4px;top:160px;width:44px"><span style="font-size:19px">⌫</span></div><div class="ta dk" style="left:4px;top:214px;width:92px"><span style="font-size:16px">123</span></div><div class="ta" data-t=" " style="left:102px;top:214px;width:198px"><span style="font-size:16px">Leerzeichen</span></div><div class="ta dk" style="right:4px;top:214px;width:92px"><span style="font-size:16px">Return</span></div>`;
  return `<style>#tast{position:fixed;left:0;right:0;bottom:0;height:336px;z-index:60;background:linear-gradient(#2c2d33,#232429);border-top:.5px solid rgba(255,255,255,.10);border-radius:22px 22px 0 0;transform:translateY(340px);font-family:Inter,sans-serif;color:#fff;box-shadow:0 -10px 30px rgba(0,0,0,.35)}
  #tast .ta{position:absolute;height:44px;border-radius:8px;background:#6c6d73;box-shadow:0 1px 0 rgba(0,0,0,.45);display:grid;place-items:center;font-size:23px;font-weight:400}#tast .ta.dk{background:#46474d}#tast .vor{position:absolute;top:0;height:46px;width:33.33%;display:grid;place-items:center;font-size:17px;opacity:.92}
  #tast .blase{position:absolute;width:52px;height:58px;border-radius:12px;background:#8a8b91;display:grid;place-items:center;font-size:32px;box-shadow:0 4px 14px rgba(0,0,0,.45);opacity:0;z-index:3}</style><div class="vor" style="left:0">Heute</div><div class="vor" style="left:33.33%;border-left:.5px solid rgba(255,255,255,.18);border-right:.5px solid rgba(255,255,255,.18);height:26px;top:10px">Morgen</div><div class="vor" style="right:0">Donnerstag</div>${h}<div class="blase"></div>`; })();
const HTAST = 336;

export default {
  port: 8766, cookies: (process.env.YPA_APP || process.env.HOME + '/ypa-film/app') + '/assistant/dev/.cookies_8766.json', zeit: '2027-01-12T07:12:00+01:00', uhr: '7:12', fps: 30, status: {m: ['7:12', true], mh: ['7:12', false], n: ['18:00', true], leer: ['', true], home: ['20:30', false]},
  css: '*{caret-color:transparent!important}::-webkit-scrollbar{display:none}.ubadge,.busy-bar{display:none!important}',
  nach: () => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n; while ((n = w.nextNode())) if (n.nodeValue.includes('☁')) n.nodeValue = n.nodeValue.replace('☁', '☀️'); },
  szenen: {
    tarif_free: tarif('free', 'free', Z.tarif_free), tarif_pro: tarif('pro', 'pro', Z.tarif_pro), tarif_premium: tarif('guest', 'premium', Z.tarif_premium),

    // Chat: leer (hundert Sachen im Kopf) -> Tastatur, Text wächst mit den gesprochenen Wörtern -> senden -> Antwort
    chat: {wer: 'guest', sek: Z.chat.sek, css: '#composer .gl{backdrop-filter:none!important;background:#0b1535!important;transition:none!important}#msgs .msg{margin-top:9px!important}#composer{transition:none!important}', vor: `(async () => { window.shootStar = () => {}; show('chat'); ${warte(900)} document.querySelector('#chips').innerHTML = ''; lastTs = 0;
        document.body.insertAdjacentHTML('beforeend', '<div id="tast"></div>'); document.querySelector('#tast').innerHTML = ${JSON.stringify(TASTATUR)}; window.ANTWORT = ${JSON.stringify(ANTWORT)};
        window.neu = (role, text, art) => { document.querySelectorAll('#msgs .chat-empty').forEach(e => e.remove()); addMsg({role, text, ts: new Date(Math.floor((Date.parse('2027-01-12T07:12:00+01:00') + 9000 * +art[1]) / 3000) * 3000 + 1000).toISOString()}); const m = document.querySelector('#msgs'), d = m.lastElementChild.classList.contains('msg') ? m.lastElementChild : [...m.querySelectorAll('.msg')].pop(); d.id = art;
          d.animate([{transform: 'translateY(46px) scale(.9)', opacity: 0, transformOrigin: role === 'user' ? '100% 100%' : '0 100%'}, {transform: 'none', opacity: 1, transformOrigin: role === 'user' ? '100% 100%' : '0 100%'}], {duration: 460, easing: 'cubic-bezier(.2,1.25,.35,1)', fill: 'backwards'}); return d; };
        document.querySelector('#typing').style.transition = 'none';
        const i = document.querySelector('#input'), mess = v => { i.style.height = ''; i.value = v; i.dispatchEvent(new Event('input', {bubbles: true})); return parseFloat(getComputedStyle(i).height); }, W = ${JSON.stringify(Z.chat.worte)}; window.H0 = mess(''); let v = '', h = H0; window.TEXT = []; window.STUFEN = [];
        W.forEach(([w, a, e], n) => { const h2 = mess(v + (v ? ' ' : '') + w); if (h2 > h + 1 && v) { v += '\\n'; STUFEN.push([a, h2 - h]); h = h2; TEXT.push(['\\n', a - .01]); } else if (v) { v += ' '; TEXT.push([' ', a - .01]); } [...w].forEach((c, k, l) => TEXT.push([c, a + (e - a) * (k + .5) / l.length])); v += w; }); window.VOLL = W.map(x => x[0]).join(' '); mess(''); })()`,
      bild: mit({...Z.chat, HT: HTAST}, (t, Z, s5) => {
        const $ = s => document.querySelector(s), i = $('#input'), k = s5(K.seg(t, Z.tast[0], Z.tast[0] + .46)) * (1 - s5(K.seg(t, Z.tast[1], Z.tast[1] + .42)));
        $('#tast').style.transform = `translateY(${((1 - k) * (Z.HT + 24)).toFixed(2)}px)`; $('#composer').style.bottom = (88 + (Z.HT - 88) * k).toFixed(2) + 'px';
        const leer = $('#msgs .chat-empty'); if (leer) { leer.style.transform = `translateY(${(-178 * k).toFixed(2)}px)`; leer.style.opacity = 1 - .9 * s5(K.seg(t, Z.worte[0][1] - .1, Z.worte[1][2])); }
        if (t < Z.senden) { const n = TEXT.filter(x => x[1] <= t).length, v = TEXT.slice(0, n).map(x => x[0]).join(''); if (i.value !== v) { i.style.height = ''; i.value = v; i.dispatchEvent(new Event('input', {bubbles: true})); }
          const b = $('#tast .blase'); document.querySelectorAll('#tast .ta[data-t]').forEach(e => { const l = TEXT.filter(x => x[0].toLowerCase() === e.dataset.t && x[1] <= t).at(-1), q = l ? Math.max(0, 1 - (t - l[1]) / .16) : 0; e.style.background = q > 0 ? `rgb(${108 + 92 * q},${109 + 92 * q},${115 + 90 * q})` : ''; });
          const l = TEXT.slice(0, n).at(-1), e = l && /[a-zäöüß]/i.test(l[0]) && document.querySelector(`#tast .ta[data-t="${l[0].toLowerCase()}"]`); if (e && t - l[1] < .13) { b.textContent = l[0].toLowerCase(); b.style.left = Math.max(2, Math.min(402 - 54, e.offsetLeft + e.offsetWidth / 2 - 26)) + 'px'; b.style.top = e.offsetTop - 62 + 'px'; b.style.opacity = 1; } else b.style.opacity = 0; }
        else $('#tast .blase').style.opacity = 0;
        const zaehl = n => { const q = $('.quota .qt'); if (q) q.textContent = `${n} ${n === 1 ? 'Nachricht' : 'Nachrichten'} heute · unbegrenzt`; };                      // zählt mit wie die echte App
        K.einmal('sende', t >= Z.senden, () => { zaehl(1); i.value = ''; i.dispatchEvent(new Event('input', {bubbles: true})); neu('user', VOLL, 'b1'); });
        K.einmal('schnuppe', t >= Z.schnuppe, () => { const s = $('#sparks .shoot'); if (s) { s.style.left = '10%'; s.style.top = innerHeight * .20 + 'px'; s.classList.add('go'); } });       // die Sternschnuppe des Premium-Himmels
        K.einmal('tippt', t >= Z.denkt, () => $('#typing').classList.remove('hidden'));
        K.einmal('antwort', t >= Z.antwort, () => { $('#typing').classList.add('hidden'); const d = neu('model', ANTWORT, 'b2');
          const teile = [[]]; [...d.childNodes].forEach(k => { if (k.nodeName === 'BR') { teile[teile.length - 1].push(k); teile.push([]); } else if (k.nodeName !== 'BUTTON') teile[teile.length - 1].push(k); });
          teile.filter(z => z.length).forEach((z, j) => { const s = document.createElement('span'); s.className = 'zl'; z[0].before(s); s.append(...z); s.animate([{opacity: 0, filter: 'blur(5px)'}, {opacity: 1, filter: 'blur(0)'}], {duration: 300, delay: 90 + j * 95, fill: 'backwards'}); }); });
        let h = H0; STUFEN.forEach(([a, d]) => { h += d * s5(K.seg(t, a - .25, a)); }); if (t >= Z.senden - .02) h = H0 + (h - H0) * (1 - s5(K.seg(t, Z.senden - .02, Z.senden + .28)));
        i.style.height = h.toFixed(2) + 'px'; i.scrollTop = 0; window.scrollTo(0, 0);
      }), finger: [{t: Z.chat.senden, sel: '#btn-send'}], heben: {eingabe: {sel: '#composer .field', live: [Math.max(0, Z.chat.tast[0]), Z.chat.senden + .1]}, frage: {sel: '#b1', live: [Z.chat.senden + .34, Z.chat.sek]}, antwort: {sel: '#b2', live: [Z.chat.antwort + .5, Z.chat.sek]}}},

    kalender: {wer: 'guest', sek: Z.kalender.sek, vor: `(async () => { ${neuHeute} ${warte(600)} todayPage('planung'); })()`,
      bild: mit(Z.kalender, (t, Z) => {
        const z = [...document.querySelectorAll('.sheet .cell.lesson')]; z.forEach((e, i) => { const g = e.closest('.group'), s = g.previousElementSibling, x = K.seg(t, .15 + i * .26, .95 + i * .26), y = K.aus(x); g.id = 'termin' + i; [g, s].forEach(q => { if (q) { q.style.opacity = K.seg(x, 0, .35); q.style.transform = `translateY(${(1 - y) * 70}px)`; } }); });
        document.querySelectorAll('.calm-d span.c').forEach(e => { const tag = +e.closest('.calm-d').textContent.match(/\d+/)[0]; if (tag >= 14 && tag <= 16) { const x = K.seg(t, .9 + (tag - 14) * .22, 1.5 + (tag - 14) * .22); e.style.transform = `scale(${K.feder(x)})`; e.style.opacity = x > 0 ? 1 : 0; } });
      }), heben: {termin0: {sel: '#termin0', live: [.7, Z.kalender.sek]}, termin1: {sel: '#termin1', live: [.9, Z.kalender.sek]}, termin2: {sel: '#termin2', live: [1.1, Z.kalender.sek]}}},

    // Lernplan zur Prüfung: Klausur-Karte, kleine Einheiten, eine abhaken -> der Wochen-Ring wächst
    lernen: {wer: 'guest', sek: Z.lernen.sek, css: '.ln-u .ln-card,.ln-ok{transition:none!important}.ln-del{visibility:hidden}', vor: `(async () => { ${neuHeute} ${warte(500)} lernPage(); ${warte(900)} window.PG = [...document.querySelectorAll('.sheet-bg')].reverse().find(x => x._lern); window.marke = () => { const m = [...document.querySelectorAll('.ln-u')].find(e => /Mathe/.test(e.textContent)); if (m) m.id = 'einheit'; const x = document.querySelector('.ln-exam'), r = document.querySelector('.ln-head'), w = document.querySelector('.ln-week'); if (x) x.id = 'klausur'; if (r) r.id = 'ringkarte'; if (w) w.id = 'woche'; }; marke(); })()`,
      bild: mit(Z.lernen, (t, Z, s5) => {
        const ein = (e, a, hub = 46) => { if (!e) return; const x = K.seg(t, a, a + .75), y = K.aus(x); e.style.opacity = K.seg(x, 0, .35); e.style.transform = x < 1 ? `translateY(${(1 - y) * hub}px)` : ''; };
        K.einmal('fertig', t >= Z.haken + .10, () => { const u = Object.values(lernData.days).flat().find(x => x.fach === 'Mathe' && x.date === lernData.today); u.done = true; lernData.woche = {...lernData.woche, done: lernData.woche.done + 1, min: lernData.woche.min + u.min}; lernDraw(PG); marke(); toast('Stark! ✓'); });
        const u = [...document.querySelectorAll('.ln-u')]; if (t < Z.haken + .1) { ein(document.querySelector('.ln-week'), .10); ein(document.querySelector('.ln-exam'), .22); u.forEach((e, i) => ein(e, .42 + i * .14)); }
        document.querySelectorAll('.ln-week i').forEach((e, i) => { const x = K.seg(t, Z.tage + i * .09, Z.tage + .7 + i * .09); e.style.display = 'inline-block'; e.style.transform = t < Z.tage ? '' : `scale(${1 + .9 * Math.sin(Math.PI * x)})`; });
        const r = document.querySelector('.ln-ring'), p = 25 * s5(K.seg(t, .25, 1.25)) + 25 * s5(K.seg(t, Z.haken + .12, Z.haken + 1.0)); if (r) r.style.setProperty('--p', p.toFixed(2));
        const b = document.querySelector('#einheit .ln-ok'); if (b) { const x = K.seg(t, Z.haken - .16, Z.haken + .10); b.style.transform = `scale(${1 - .10 * Math.sin(Math.PI * x)})`; b.style.filter = x > 0 ? `brightness(${1 + 1.2 * Math.sin(Math.PI * x)})` : ''; }
        const f = document.querySelector('#einheit.done .ln-card'); if (f) f.style.opacity = 1 - .45 * s5(K.seg(t, Z.haken + .1, Z.haken + .6));
      }), finger: [{t: Z.lernen.haken + .06, sel: '#einheit .ln-ok'}], heben: {klausur: {sel: '#klausur', live: [1.0, Z.lernen.sek]}, einheit: {sel: '#einheit .ln-card', live: [1.3, Z.lernen.sek]}, ringkarte: {sel: '#ringkarte', live: [.5, Z.lernen.sek]}, woche: {sel: '#woche', live: [.9, Z.lernen.sek]}}},

    // Heute: der ganze Tag auf einen Blick, dann Stundenplan, Hausaufgaben, Termine
    heute: {wer: 'guest', sek: Z.heute.sek, vor: `(async () => { window.shootStar = () => {}; ${neuHeute} ${warte(900)} ['Stundenplan', 'Hausaufgaben', 'Termine'].forEach((k, i) => { const e = [...document.querySelectorAll('#today .cell.tbar[data-k="' + k + '"]')].find(x => x.offsetParent); if (e) e.id = 'zeile' + i; }); const e = document.querySelector('#zeile1').getBoundingClientRect(); window.ROLL = Math.round(e.top + e.height / 2 + scrollY - 452); })()`,
      bild: mit(Z.heute, (t, Z, s5) => {
        const z = [...document.querySelectorAll('.hero2 .hs > *')]; z.forEach((e, i) => { e.id = 'kachel' + i; const x = K.seg(t, .15 + i * .13, .85 + i * .13); e.style.transform = `translateY(${(1 - K.aus(x)) * 40}px) scale(${.85 + .15 * K.aus(x)})`; e.style.opacity = K.seg(x, 0, .3); });
        window.scrollTo(0, Math.round(3 * ROLL * s5(K.seg(t, Z.rollen[0], Z.rollen[1]))) / 3);
      }), finger: [{von: Z.heute.rollen[0], bis: Z.heute.rollen[1] - .46, xy: [322, 700]}], heben: Object.fromEntries([...[0, 1, 2].map(i => ['kachel' + i, {sel: '#kachel' + i, live: [.6, Z.heute.rollen[0] + .5]}]), ...[0, 1, 2].map(i => ['zeile' + i, {sel: '#zeile' + i, r: 16, live: [Z.heute.rollen[1] - .3, Z.heute.sek]}])])},

    // Abends auf dem Sperrbildschirm: Erinnerung, dann die Warnung zum Probe-Abo (Texte wie in der App: planner.py)
    erinnerung: {html: p => sperre(`<div class="datum">Donnerstag, 14. Januar</div><div class="uhr">18:00</div>${knoepfe}
        <div id="banner" class="banner" style="top:262px"><img src="${p}/bilder/komet.svg"><div style="flex:1"><div class="k"><span>Assistent</span><i>jetzt</i></div><div class="x" style="white-space:nowrap">⏰ Erinnerung: Zahnarzt morgen 15 Uhr</div></div></div>
        <div id="abowarnung" class="banner" style="top:350px;align-items:flex-start"><img src="${p}/bilder/komet.svg" style="margin-top:2px"><div style="flex:1"><div class="k"><span>Assistent</span><i>09:04</i></div><div class="x">📌 Fristen & Abos<br>Streaming-Dienst: Probe endet morgen – jetzt kündigen, sonst wird es kostenpflichtig.</div></div></div>`,
        `radial-gradient(120% 46% at 50% 104%,#ffd9a0 0,#f7a56b 24%,rgba(214,104,98,.75) 52%,rgba(214,104,98,0) 100%),linear-gradient(#070b26 0,#141a4c 34%,#3c2f6e 58%,#8a4a78 76%,#d86f66 100%)`), sek: Z.erinnerung.sek, uhr: '',
      bild: mit(Z.erinnerung, (t, Z) => { const zeig = (id, a, von) => { const x = K.seg(t, a, a + .85), b = document.querySelector(id); b.style.transform = `translateY(${((1 - K.feder(x)) * von).toFixed(2)}px) scale(${.86 + .14 * K.aus(x)})`; b.style.opacity = K.seg(x, 0, .22); }; zeig('#banner', Z.eins, -120); zeig('#abowarnung', Z.zwei, 150); }),
      heben: {banner: {sel: '#banner', t: Z.erinnerung.eins + .55, weg: [Z.erinnerung.eins + .58, Z.erinnerung.einsweg]}, abowarnung: {sel: '#abowarnung', t: Z.erinnerung.zwei + .55, weg: [Z.erinnerung.zwei + .58, 99]}}},

    abos: {wer: 'guest', sek: Z.abos.sek, vor: `(async () => { ${neuHeute} ${warte(500)} finPage(); ${warte(700)} finAbos(); ${warte(800)} window.PG = [...document.querySelectorAll('.sheet-bg')].at(-1); const c = PG.querySelector('.group .cell'); c.id = 'probeabo'; window.XN = PG.querySelector('.xtop .xn'); window.XH = XN.innerHTML; window.XJ = [...PG.querySelectorAll('.xtop *')].find(e => !e.children.length && /im Jahr/.test(e.textContent)); window.XJT = XJ ? XJ.textContent : ''; })()`,
      bild: mit(Z.abos, (t, Z, s5) => { const q = s5(K.seg(t, Z.zaehl[0], Z.zaehl[1])); XN.innerHTML = q >= 1 ? XH : XH.replace(/[\d]+,[\d]{2}/, (40.97 * q).toFixed(2).replace('.', ',')); if (XJ) XJ.textContent = q >= 1 ? XJT : XJT.replace(/[\d.]+,[\d]{2}/, (491.64 * q).toFixed(2).replace('.', ',')); [...PG.querySelectorAll('.group .cell')].forEach((e, i) => { const x = K.seg(t, .12 + i * .1, .85 + i * .1); e.style.opacity = K.seg(x, 0, .35); e.style.transform = x < 1 ? `translateY(${(1 - K.aus(x)) * 40}px)` : ''; }); }),
      heben: {probeabo: {sel: '#probeabo', r: 16, live: [.75, Z.abos.sek]}}},

    bericht: {wer: 'guest', sek: Z.bericht.sek, vor: `(async () => { ${neuHeute} ${warte(700)} monthReport(); ${warte(900)} const c = document.querySelector('.mr-big').closest('.card'); c.id = 'bericht'; window.GROSS = document.querySelector('.mr-big').textContent; })()`,
      bild: mit(Z.bericht, (t, Z) => {
        const q = K.aus(K.seg(t, .1, 1.5)), min = Math.round(400 * q), b = document.querySelector('.mr-big'); b.textContent = q >= 1 ? GROSS : 'ca. ' + (min >= 60 ? Math.floor(min / 60) + ' Std ' : '') + (min % 60) + ' Min';
        document.querySelectorAll('.mr-bars i').forEach((e, i) => { e.style.transformOrigin = '50% 100%'; e.style.transform = `scaleY(${Math.max(.02, K.feder(K.seg(t, .15 + i * .1, 1.15 + i * .12)))})`; });
      }), heben: {bericht: {sel: '#bericht', live: [.8, Z.bericht.sek]}}},

    sperre_oben: {html: () => sperre(`<div class="oben"></div><div class="datum">Dienstag, 12. Januar</div><div class="uhr">7:12</div>${knoepfe}`), sek: .04, frei: true, uhr: ''},
    sperre_abend: {html: () => sperre(`<div class="oben"></div><div class="datum">Freitag, 15. Januar</div><div class="uhr">20:30</div>${knoepfe}`), sek: .04, frei: true, uhr: ''},
    home_morgen: {html: zuhause(MORGENHIMMEL), sek: .1, uhr: '7:12', heben: {icon: {sel: '#icon', t: 0, weg: [.05, 99]}}},
    home: {html: zuhause(ABENDHIMMEL), sek: .04, uhr: '20:30'},
    home_leer: {html: zuhause(ABENDHIMMEL, 'hidden'), sek: .04, uhr: '20:30'},
  }};
