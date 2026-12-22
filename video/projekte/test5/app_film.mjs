// Drehbuch für die echten App-Aufnahmen (siehe tools/app_film.mjs). Alle Inhalte stammen aus der laufenden App, Konto „Mia“.
const FRAGE = 'Donnerstag hab ich Mathe-Prüfung, Freitag um 15 Uhr Zahnarzt und Samstag ist Lenas Geburtstag 🎂';
const ANTWORT = "Alles klar! 🙌 Ich hab's eingetragen:\n\n**Do** – Mathe-Prüfung (Lernplan startet heute)\n**Fr** – Zahnarzt um 15:00\n**Sa** – Lenas Geburtstag 🎁\n\nSoll ich dich jeweils am Vorabend erinnern?";
const neuHeute = "localStorage.removeItem('ypa-today'); { const t = document.querySelector('#today'); if (t) t.innerHTML = ''; } show('today');";
const tarif = (wer, t) => ({wer, sek: 2.6, vor: `(async () => { tarifPage('${t}', 'schueler'); await new Promise(r => setTimeout(r, 300)); const k = document.querySelector('.tf-page .tf-h-premium .small'); if (k) k.innerHTML = k.innerHTML.replace(' · 🎓', '<br>🎓'); })()`,
  bild: t => { document.querySelectorAll('.tf-page .cell.ic').forEach((z, i) => { const h = z.lastElementChild; if (!h || h.classList.contains('grow')) return; const x = K.seg(t, .55 + i * .11, 1.15 + i * .11); h.style.transform = `scale(${K.feder(x)})`; h.style.opacity = x > 0 ? 1 : 0; }); },
  heben: {[t]: {sel: '.tf-page .tf-head', t: .3, weg: [.45, 99], rand: 0}}});
const sperre = (extra = '', wp = '') => `<!doctype html><meta charset=utf8><meta name=viewport content="width=device-width,initial-scale=1"><style>*{box-sizing:border-box;margin:0}body{width:402px;height:874px;overflow:hidden;font-family:Inter,sans-serif;color:#fff;background:${wp || 'transparent'};-webkit-font-smoothing:antialiased}
 .datum{position:absolute;top:84px;width:100%;text-align:center;font-weight:600;font-size:21px;opacity:.96}.uhr{position:absolute;top:104px;width:100%;text-align:center;font-weight:600;font-size:108px;letter-spacing:-5px;line-height:1.05;color:rgba(255,255,255,.94)}
 .oben{position:absolute;inset:0 0 auto;height:330px;background:linear-gradient(rgba(20,12,6,.46),rgba(20,12,6,.24) 55%,transparent)}
 .rund{position:absolute;bottom:52px;width:50px;height:50px;border-radius:50%;background:rgba(40,40,46,.42);backdrop-filter:blur(14px) saturate(1.5);display:grid;place-items:center;border:.5px solid rgba(255,255,255,.18)}</style>${extra}`;
const knoepfe = `<div class="rund" style="left:46px"><svg width="22" height="22" viewBox="0 0 24 24" fill="#fff"><path d="M8 2h8v2.500H8zM8 6h8c0 2-1.700 3.200-1.700 5.200V21a1 1 0 0 1-1 1h-2.600a1 1 0 0 1-1-1v-9.800C9.700 9.200 8 8 8 6zm4 6.200a1.100 1.100 0 1 0 0 2.300 1.100 1.100 0 0 0 0-2.300z"/></svg></div><div class="rund" style="right:46px"><svg width="24" height="24" viewBox="0 0 24 24" fill="#fff"><path d="M8.600 4.500 7.300 6.500H4.500A2.500 2.500 0 0 0 2 9v8.500A2.500 2.500 0 0 0 4.500 20h15a2.500 2.500 0 0 0 2.500-2.500V9a2.500 2.500 0 0 0-2.500-2.500h-2.800l-1.300-2zM12 9a4.200 4.200 0 1 1 0 8.400A4.200 4.200 0 0 1 12 9zm0 1.700a2.500 2.500 0 1 0 0 5 2.500 2.500 0 0 0 0-5z"/></svg></div>`;
export default {
  port: 8766, cookies: (process.env.YPA_APP || process.env.HOME + '/ypa-film/app') + '/assistant/dev/.cookies_8766.json', zeit: '2027-01-12T07:12:00+01:00', uhr: '7:12', fps: 30, status: {m: ['7:12', true], n: ['18:00', true], leer: ['', true], home: ['20:30', false]},
  css: '*{caret-color:transparent!important}::-webkit-scrollbar{display:none}.ubadge,.busy-bar{display:none!important}',
  nach: () => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n; while ((n = w.nextNode())) if (n.nodeValue.includes('☁')) n.nodeValue = n.nodeValue.replace('☁', '☀️'); },
  szenen: {
    tarif_free: tarif('free', 'free'), tarif_pro: tarif('pro', 'pro'), tarif_premium: tarif('guest', 'premium'),
    chat: {wer: 'guest', sek: 5.0, css: '#composer .gl{backdrop-filter:none!important;background:#0b1535!important;transition:none!important}#msgs .msg{margin-top:9px!important}', vor: `(async () => { window.shootStar = () => {}; show('chat'); await new Promise(r => setTimeout(r, 700)); document.querySelector('#msgs').innerHTML = ''; document.querySelector('#chips').innerHTML = ''; lastTs = 0;
        window.FRAGE = ${JSON.stringify(FRAGE)}; window.ANTWORT = ${JSON.stringify(ANTWORT)};
        window.neu = (role, text, art) => { addMsg({role, text, ts: new Date(Math.floor((Date.parse('2027-01-12T07:12:00+01:00') + 9000 * +art[1]) / 3000) * 3000 + 1000).toISOString()}); const m = document.querySelector('#msgs'), d = m.lastElementChild.classList.contains('msg') ? m.lastElementChild : [...m.querySelectorAll('.msg')].pop(); d.id = art;
          d.animate([{transform: 'translateY(46px) scale(.9)', opacity: 0, transformOrigin: role === 'user' ? '100% 100%' : '0 100%'}, {transform: 'none', opacity: 1, transformOrigin: role === 'user' ? '100% 100%' : '0 100%'}], {duration: 420, easing: 'cubic-bezier(.2,1.25,.35,1)', fill: 'backwards'}); return d; };
        document.querySelector('#typing').style.transition = 'none';
        const i = document.querySelector('#input'), mess = v => { i.style.height = ''; i.value = v; i.dispatchEvent(new Event('input', {bubbles: true})); return parseFloat(getComputedStyle(i).height); }, w = FRAGE.split(' ');
        window.HOEHEN = w.map((_, n) => mess(w.slice(0, n + 1).join(' '))); window.H0 = mess(''); })()`,
      bild: t => {
        const i = document.querySelector('#input'), worte = FRAGE.split(' '), n = Math.round(K.seg(t, .12, 1.2) * worte.length);
        if (t < 1.36) { const v = worte.slice(0, n).join(' '); if (i.value !== v) { i.style.height = ''; i.value = v; i.dispatchEvent(new Event('input', {bubbles: true})); } }
        const zaehl = n => { const q = document.querySelector('.quota .qt'); if (q) q.textContent = `${n} ${n === 1 ? 'Nachricht' : 'Nachrichten'} heute · unbegrenzt`; };                      // zählt mit wie die echte App
        K.einmal('sende', t >= 1.36, () => { zaehl(1); i.value = ''; i.dispatchEvent(new Event('input', {bubbles: true})); neu('user', FRAGE, 'b1'); });
        K.einmal('schnuppe', true, () => { const s = document.querySelector('#sparks .shoot'); s.style.left = '10%'; s.style.top = innerHeight * .22 + 'px'; s.classList.add('go'); });       // die Sternschnuppe des Premium-Himmels, während getippt wird
        K.einmal('tippt', t >= 1.72, () => document.querySelector('#typing').classList.remove('hidden'));
        K.einmal('antwort', t >= 2.25, () => { document.querySelector('#typing').classList.add('hidden'); const d = neu('model', ANTWORT, 'b2');
          const teile = [[]]; [...d.childNodes].forEach(k => { if (k.nodeName === 'BR') { teile[teile.length - 1].push(k); teile.push([]); } else if (k.nodeName !== 'BUTTON') teile[teile.length - 1].push(k); });
          teile.filter(z => z.length).forEach((z, j) => { const s = document.createElement('span'); s.className = 'zl'; z[0].before(s); s.append(...z); s.animate([{opacity: 0, filter: 'blur(5px)'}, {opacity: 1, filter: 'blur(0)'}], {duration: 260, delay: 110 + j * 105, fill: 'backwards'}); }); });
        K.einmal('ja', t >= 4.1, () => { zaehl(2); neu('user', 'Ja, gerne!', 'b3'); });
        const s5 = x => x * x * x * (x * (6 * x - 15) + 10); let h = H0;                                                                        // das Feld macht weich Platz, kurz bevor die nächste Zeile beginnt
        HOEHEN.forEach((z, k) => { const d = z - (k ? HOEHEN[k - 1] : H0), tk = .12 + (k + .5) / worte.length * 1.08; if (d > 1) h += d * s5(K.seg(t, tk - .23, tk)); });
        if (t >= 1.36) h = H0 + (h - H0) * (1 - s5(K.seg(t, 1.34, 1.62)));
        i.style.height = h.toFixed(2) + 'px'; i.scrollTop = 0;
        window.scrollTo(0, 0);
      }, heben: {eingabe: {sel: '#composer .field', live: [0, 1.34]}, frage: {sel: '#b1', live: [1.7, 2.6]}, antwort: {sel: '#b2', live: [3.0, 4.3]}}},
    kalender: {wer: 'guest', sek: 2.6, vor: `(async () => { ${neuHeute} await new Promise(r => setTimeout(r, 600)); todayPage('planung'); })()`,
      bild: t => {
        const z = [...document.querySelectorAll('.sheet .cell.lesson')]; z.forEach((e, i) => { const g = e.closest('.group'), s = g.previousElementSibling, x = K.seg(t, .1 + i * .2, .8 + i * .2), y = K.aus(x); g.id = 'termin' + i; [g, s].forEach(q => { if (q) { q.style.opacity = K.seg(x, 0, .35); q.style.transform = `translateY(${(1 - y) * 70}px)`; } }); });
        document.querySelectorAll('.calm-d span.c').forEach((e, i) => { const tag = +e.closest('.calm-d').textContent.match(/\d+/)[0]; if (tag >= 14 && tag <= 16) { const x = K.seg(t, .75 + (tag - 14) * .18, 1.35 + (tag - 14) * .18); e.style.transform = `scale(${K.feder(x)})`; e.style.opacity = x > 0 ? 1 : 0; } });
      }, heben: {termin1: {sel: '#termin1', live: [.6, 2.6]}, termin2: {sel: '#termin2', live: [.6, 2.6]}}},
    heute: {wer: 'guest', sek: 2.8, vor: `(async () => { window.shootStar = () => {}; ${neuHeute} })()`,
      bild: t => {
        const z = [...document.querySelectorAll('.hero2 .hs > *')]; z.forEach((e, i) => { e.id = 'kachel' + i; const x = K.seg(t, .12 + i * .1, .75 + i * .1); e.style.transform = `translateY(${(1 - K.aus(x)) * 40}px) scale(${.85 + .15 * K.aus(x)})`; e.style.opacity = K.seg(x, 0, .3); });
        window.scrollTo(0, 330 * K.ease(K.seg(t, 1.35, 2.5)));
      }, heben: {kachel0: {sel: '#kachel0', live: [.6, 1.8]}, kachel1: {sel: '#kachel1', live: [.6, 1.8]}, kachel2: {sel: '#kachel2', live: [.6, 1.8]}}},
    bericht: {wer: 'guest', sek: 2.6, vor: `(async () => { ${neuHeute} await new Promise(r => setTimeout(r, 700)); monthReport(); await new Promise(r => setTimeout(r, 900)); const c = document.querySelector('.mr-big').closest('.card'); c.id = 'bericht'; window.GROSS = document.querySelector('.mr-big').textContent; })()`,
      bild: t => {
        const q = K.aus(K.seg(t, .1, 1.25)), min = Math.round(400 * q), b = document.querySelector('.mr-big'); b.textContent = q >= 1 ? GROSS : 'ca. ' + (min >= 60 ? Math.floor(min / 60) + ' Std ' : '') + (min % 60) + ' Min';
        document.querySelectorAll('.mr-bars i').forEach((e, i) => { e.style.transformOrigin = '50% 100%'; e.style.transform = `scaleY(${Math.max(.02, K.feder(K.seg(t, .15 + i * .09, 1.05 + i * .11)))})`; });
      }, heben: {bericht: {sel: '#bericht', live: [1.2, 2.6]}}},
    sperre_oben: {html: () => sperre(`<div class="oben"></div><div class="datum">Dienstag, 12. Januar</div><div class="uhr">7:12</div>${knoepfe}`), sek: .04, frei: true, uhr: ''},
    sperre_abend: {html: () => sperre(`<div class="oben"></div><div class="datum">Freitag, 15. Januar</div><div class="uhr">20:30</div>${knoepfe}`), sek: .04, frei: true, uhr: ''},
    home: {html: p => sperre(`<style>#ios-unten{display:none}</style><div style="position:absolute;inset:0;background:radial-gradient(130% 60% at 50% 108%,#ffd2a6 0,rgba(255,190,150,.85) 30%,rgba(240,170,160,0) 100%),linear-gradient(#6f8bd0 0,#97a3d6 38%,#c4aecb 68%,#e9b9a6 100%)"></div><img id="icon" src="${p}/bilder/komet.svg" style="position:absolute;left:157px;top:350px;width:88px;height:88px;border-radius:20px;box-shadow:0 6px 18px rgba(0,0,0,.28)">`, '#6b4a35'), sek: .04, uhr: '20:30'},
    home_leer: {html: p => sperre(`<style>#ios-unten{display:none}</style><div style="position:absolute;inset:0;background:radial-gradient(130% 60% at 50% 108%,#ffd2a6 0,rgba(255,190,150,.85) 30%,rgba(240,170,160,0) 100%),linear-gradient(#6f8bd0 0,#97a3d6 38%,#c4aecb 68%,#e9b9a6 100%)"></div><img id="icon" hidden src="${p}/bilder/komet.svg" style="position:absolute;left:157px;top:350px;width:88px;height:88px;border-radius:20px;box-shadow:0 6px 18px rgba(0,0,0,.28)">`, '#6b4a35'), sek: .04, uhr: '20:30'},
    erinnerung: {html: p => sperre(`<div class="datum">Donnerstag, 14. Januar</div><div class="uhr">18:00</div>${knoepfe}
        <div id="banner" style="position:absolute;left:12px;right:12px;top:262px;padding:14px 15px 15px 13px;border-radius:26px;background:rgba(28,30,40,.74);backdrop-filter:blur(26px) saturate(1.7);border:.5px solid rgba(255,255,255,.2);display:flex;gap:12px;align-items:center">
        <img src="${p}/bilder/komet.svg" style="width:42px;height:42px;border-radius:10px;flex:none"><div style="flex:1"><div style="display:flex;justify-content:space-between;font-weight:650;font-size:16px;line-height:21px"><span>Assistent</span><span style="font-weight:450;font-size:14px;opacity:.62">jetzt</span></div><div style="font-size:15.5px;line-height:21px;font-weight:450;white-space:nowrap">⏰ Erinnerung: Zahnarzt morgen 15 Uhr</div></div></div>`,
        `radial-gradient(120% 46% at 50% 104%,#ffd9a0 0,#f7a56b 24%,rgba(214,104,98,.75) 52%,rgba(214,104,98,0) 100%),linear-gradient(#070b26 0,#141a4c 34%,#3c2f6e 58%,#8a4a78 76%,#d86f66 100%)`), sek: 1.9, uhr: '',
      bild: t => { const x = K.seg(t, .2, 1.0), b = document.querySelector('#banner'); b.style.transform = `translateY(${(1 - K.feder(x)) * -120}px) scale(${.86 + .14 * K.aus(x)})`; b.style.opacity = K.seg(x, 0, .22); },
      heben: {banner: {sel: '#banner', t: .6, weg: [.63, 99]}}},
  }};
