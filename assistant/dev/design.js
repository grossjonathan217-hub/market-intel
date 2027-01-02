// Stapel-Screenshots für dev/design.py: ein Browser, viele Aufnahmen.
// node dev/design.js auftrag.json  → gibt pro Aufnahme eine Zeile JSON aus.
const {chromium} = require('playwright'); const fs = require('fs'), path = require('path');
(async () => {
  const job = JSON.parse(fs.readFileSync(process.argv[2]));
  const ck = JSON.parse(fs.readFileSync(path.join(__dirname, '.cookies.json')));
  const b = await chromium.launch();
  for (const s of job.shots) {
    const c = await b.newContext({viewport: {width: +(process.env.SHOT_W || 390), height: 844}, hasTouch: true, isMobile: true, colorScheme: s.dark ? 'dark' : 'light'});
    await c.addCookies(Object.entries(ck[s.who || 'guest']).map(([name, value]) => ({name, value, url: 'http://127.0.0.1:8765'})));
    const p = await c.newPage(); const errs = [];
    p.on('pageerror', e => errs.push(e.message)); p.on('response', r => { if (r.status() >= 400) errs.push(`HTTP ${r.status()} ${r.url().replace('http://127.0.0.1:8765', '')}`); }); p.on('dialog', d => d.accept());
    await p.goto('http://127.0.0.1:8765/app/'); await p.waitForFunction(() => typeof show === 'function', null, {timeout: 15000}).catch(() => {}); await p.waitForTimeout(800);
    const res = await p.evaluate(async ({css, cls, js, stil, pruef: s_pruef, gliederung, knoepfe, symbole}) => {
      localStorage.setItem('ypa-onb-hide', '1');
      if (cls) document.body.classList.add(...cls.split(',').filter(Boolean));
      if (css) { const st = document.createElement('style'); st.id = 'dz'; st.textContent = css; document.body.appendChild(st); }
      const wait = (ms) => new Promise(r => setTimeout(r, ms));
      try { const AF = Object.getPrototypeOf(async function(){}).constructor; await new AF('wait', js)(wait); } catch (e) { return {err: 'FEHLER im Seiten-JS: ' + e.message}; }
      await wait(500);
      if (symbole) {  // Alle Symbole: Emoji statt Linien-Symbol, zu klein, zu dünn, zu blass (Text statt Bild)
        const vis = (e) => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight * 3 && cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity > 0.05; };
        const rgb = (c) => { const m = (c || '').match(/rgba?\(([\d.]+),? ([\d.]+),? ([\d.]+)(?:,? \/? ?([\d.]+))?/); return m ? [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]] : null; };
        const lum = (v) => { const f = (x) => { x /= 255; return x <= .03928 ? x / 12.92 : Math.pow((x + .055) / 1.055, 2.4); }; return .2126 * f(v[0]) + .7152 * f(v[1]) + .0722 * f(v[2]); };
        const bgOf = (e) => { for (let x = e; x; x = x.parentElement) { const v = rgb(getComputedStyle(x).backgroundColor); if (v && v[3] > .5) return v; } return [255, 255, 255, 1]; };
        const label = (e) => { const c = e.closest('button, a, .cell, .tbar, [onclick], li, .row') || e.parentElement; return ((c && (c.innerText || c.getAttribute('aria-label'))) || '').trim().replace(/\s+/g, ' ').slice(0, 28) || e.tagName.toLowerCase(); };
        const P = {}, add = (k, e) => { (P[k] = P[k] || new Set()).add(label(e)); };
        let n = 0;
        for (const b of document.querySelectorAll('.badge:not(.logo), .h6i, nav.tabs button, .ich-t > span:first-child, .p2-qi > span:first-child')) {
          if (!vis(b)) continue; n++;
          const sv = b.querySelector('svg'), t = (b.textContent || '').trim();
          if (!sv) { if (/\p{Extended_Pictographic}/u.test(t)) add('Emoji statt Linien-Symbol', b); continue; }
          const r = sv.getBoundingClientRect(), cs = getComputedStyle(sv);
          if (!r.width && !r.height) continue;  // ausgeblendet
          if (r.width < 14 || r.height < 14) add('zu klein (unter 14 px)', b);
          const sw = parseFloat(cs.strokeWidth) || 0, filled = cs.fill && cs.fill !== 'none';
          if (!filled && sw > 0 && sw < 1.6 && r.width < 30) add('Linie zu dünn (unter 1.6)', b);
          const col = rgb(cs.stroke !== 'none' && !filled ? cs.stroke : cs.color) || rgb(cs.color);
          if (col) { const a = lum(col), bb = lum(bgOf(sv)), k = (Math.max(a, bb) + .05) / (Math.min(a, bb) + .05); if (k < 2.6) add('zu blass (Kontrast ' + k.toFixed(1) + ')', b); }
        }
        return {symbole: [n + ' Symbole geprüft'].concat(Object.entries(P).map(([k, v]) => `✗ ${k}: ${[...v].slice(0, 12).join(' · ')}${v.size > 12 ? ' …' : ''}`))};
      }
      if (knoepfe) {  // Knöpfe nach Aussehen gruppieren + hellblaue Stellen finden (Text statt Bild)
        const vis = (e) => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && cs.opacity !== '0'; };
        const rgb = (c) => { const m = (c || '').match(/rgba?\(([\d.]+), ([\d.]+), ([\d.]+)(?:, ([\d.]+))?/); return m && (m[4] === undefined || +m[4] > 0.05) ? [+m[1], +m[2], +m[3]] : null; };
        const light = (c) => { const v = rgb(c); if (!v) return false; const [r, g, b] = v.map(x => x / 255), mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn;
          if (d < 0.25) return false; let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; h = (h * 60 + 360) % 360; return h >= 195 && h <= 222 && l >= 0.42; };
        const groups = {}, blue = {};
        for (const e of document.querySelectorAll('button, a.btn, a.cell, [role=button], .btn, .back, .bk, .linkbtn')) {
          if (!vis(e)) continue; const cs = getComputedStyle(e), r = e.getBoundingClientRect();
          const bg = cs.backgroundImage !== 'none' ? 'Verlauf' : cs.backgroundColor;
          const key = [e.classList[0] || e.tagName.toLowerCase(), bg, cs.color, cs.borderRadius, Math.round(r.height / 4) * 4 + 'px'].join(' | ');
          (groups[key] = groups[key] || {n: 0, ex: (e.innerText || e.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 30)}).n++; }
        for (const e of document.querySelectorAll('body *')) { if (!vis(e)) continue; const cs = getComputedStyle(e);
          for (const [k, v] of [['Schrift', cs.color], ['Hintergrund', cs.backgroundColor], ['Rand', cs.borderTopColor]]) if (light(v) && !(k === 'Rand' && cs.borderTopWidth === '0px')) {
            const sel = e.tagName.toLowerCase() + (e.classList[0] ? '.' + e.classList[0] : ''); const kk = k + ' ' + v + ' ← ' + sel; blue[kk] = (blue[kk] || 0) + 1; } }
        return {knoepfe: Object.entries(groups).sort((a, b) => b[1].n - a[1].n).map(([k, v]) => `${v.n}× ${k}  z. B. „${v.ex}“`).slice(0, 40),
                hellblau: Object.entries(blue).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${n}× ${k}`).slice(0, 30)};
      }
      if (gliederung) {  // Seite als kurze Gliederung (Abschnitte, Klapp-Balken, Zeilen) statt Bild
        const sh = [...document.querySelectorAll('.sheet-bg')].pop();
        const root = (sh && sh.querySelector('.sheet')) || document.querySelector('.view.active') || document.body;
        const txt = (e) => (e.innerText || '').split('\n').map(x => x.trim()).filter(Boolean).join(' · ').slice(0, 80);
        const seen = (e) => { const cs = getComputedStyle(e); return cs.display !== 'none' && cs.visibility !== 'hidden'; };
        const lines = [];
        const walk = (el, d) => {
          for (const c of el.children) {
            if (!seen(c) && c.tagName !== 'DETAILS') continue;
            if (c.matches('.sec')) { lines.push('  '.repeat(d) + '## ' + txt(c)); continue; }
            if (c.tagName === 'DETAILS') {
              const sm = c.querySelector(':scope > summary'), n = c.querySelectorAll('.cell, details, li').length;
              lines.push('  '.repeat(d) + (c.open ? '▾ ' : '▸ ') + (sm ? txt(sm) : '?') + (c.open ? '' : ` [zu · ${n}]`));
              if (c.open) for (const k of c.children) if (k !== sm) walk({children: [k]}, d + 1);
              continue;
            }
            if (c.matches('.cell, .btn, .tip, .warnbox, .card, h1, h2, h3, p.foot, button, a[href], [onclick]')) { const t = txt(c); if (t) lines.push('  '.repeat(d) + '- ' + t); continue; }
            walk(c, d);
          }
        };
        walk(root, 0);
        return {gliederung: lines.slice(0, 150)};
      }
      if (s_pruef) {  // typische Darstellungsfehler finden (Text statt Bild)
        scrollTo(0, 0); await wait(200);
        const P = [], W = innerWidth, name = (e) => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (e.classList[0] ? '.' + e.classList[0] : '') + ((e.innerText || '').trim() ? ' „' + e.innerText.trim().slice(0, 24).replace(/\s+/g, ' ') + '“' : '');
        const vis = (e) => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && r.bottom > 0 && r.top < innerHeight; };
        const sh = [...document.querySelectorAll('.sheet-bg')].pop(); const bt = document.body.getBoundingClientRect().top;
        if (Math.abs(bt) > 0.5) P.push({art: 'Streifen oben', info: `Seite beginnt ${Math.round(bt)} px zu tief (Rand-Zusammenfall: margin-top eines Kindes schiebt <body>)`, loesung: 'body{display:flow-root} oder padding statt margin-top'});
        const hb = getComputedStyle(document.documentElement).backgroundColor, bb = getComputedStyle(document.body).backgroundColor;
        if (hb === 'rgba(0, 0, 0, 0)' && bb !== 'rgba(0, 0, 0, 0)') P.push({art: 'Hintergrund', info: '<html> hat keinen Hintergrund – beim Ziehen/Überscrollen blitzt Schwarz/Weiß', loesung: 'html{background:var(--bg)}'});
        if (document.documentElement.scrollWidth > W + 1) {
          const wide = [...document.querySelectorAll('body *')].filter(e => vis(e) && e.getBoundingClientRect().right > W + 1).slice(0, 3).map(name);
          P.push({art: 'Zu breit', info: `Seite ${document.documentElement.scrollWidth}px statt ${W}px: ` + wide.join(', '), loesung: 'max-width:100%, min-width:0 oder overflow-wrap:anywhere'});
        }
        const cut = [...(sh || document.body).querySelectorAll('*')].filter(e => vis(e) && e.children.length === 0 && (e.innerText || '').trim() && e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflow.includes('hidden') && getComputedStyle(e).textOverflow !== 'ellipsis').slice(0, 3);
        if (cut.length) P.push({art: 'Text abgeschnitten', info: cut.map(name).join(', '), loesung: 'text-overflow:ellipsis oder Zeilenumbruch erlauben'});
        const small = [...(sh || document).querySelectorAll('button,a')].filter(e => vis(e) && !e.closest('#tabs') && !(e.parentElement && e.parentElement.closest('.cell,button,a,label')) && (() => { const r = e.getBoundingClientRect(); return r.width < 28 || r.height < 28; })());
        if (small.length) P.push({art: 'Kleine Tippfläche', info: `${small.length}× unter 28 px, z. B. ` + small.slice(0, 3).map(name).join(', '), loesung: 'mind. 44×44 px (padding vergrößern)'});
        const hdr = sh ? sh.querySelector('.bar') : document.querySelector('header');
        if (hdr) { const hb2 = hdr.getBoundingClientRect().bottom, first = [...(sh ? sh.querySelectorAll('[data-body] > *') : document.querySelectorAll('.view.active > *'))].find(e => vis(e));
          if (first && first.getBoundingClientRect().top < hb2 - 2 && !hdr.contains(first)) P.push({art: 'Unter der Leiste versteckt', info: name(first) + ` beginnt bei ${Math.round(first.getBoundingClientRect().top)}px, Leiste endet bei ${Math.round(hb2)}px`, loesung: 'Abstand oben am Inhalt vergrößern'}); }
        const lum = (c) => { const m = c.match(/[\d.]+/g); if (!m) return null; const k = c.startsWith('color(') ? 1 : 255; const [r, g, b] = m.slice(0, 3).map(v => { v /= k; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return {L: .2126 * r + .7152 * g + .0722 * b, a: m[3] === undefined ? 1 : +m[3]}; };
        const bgOf = (e) => { for (let x = e; x; x = x.parentElement) { const cs = getComputedStyle(x); if (cs.backgroundImage !== 'none') return null; const l = lum(cs.backgroundColor); if (l && l.a > .9) return l.L; } return null; };
        const low = [...(sh || document.body).querySelectorAll('*')].filter(e => vis(e) && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())).filter(e => { const f = lum(getComputedStyle(e).color), b = bgOf(e); if (!f || b === null || f.a < .9) return false; const r = (Math.max(f.L, b) + .05) / (Math.min(f.L, b) + .05); return r < 3; }).slice(0, 3);
        if (low.length) P.push({art: 'Schwacher Kontrast', info: low.map(name).join(', '), loesung: 'Schrift dunkler/heller (Verhältnis mind. 3:1)'});
        // Leiste beim Scrollen: bleibt sie oben und verdeckt sie den Inhalt (nicht durchsichtig)?
        if (hdr) { const sc = sh ? sh.querySelector('.sheet') : null; if (sc) sc.scrollTop = 320; else scrollTo(0, 320); await wait(250);
          const hr = hdr.getBoundingClientRect(), hc = getComputedStyle(hdr), a = lum(hc.backgroundColor), blur = (hc.backdropFilter || hc.webkitBackdropFilter || 'none') !== 'none';
          const moved = (sc ? sc.scrollTop : scrollY) > 50;
          if (moved && hr.top > 1 && hr.bottom > 5) P.push({art: 'Lücke über der Leiste', info: name(hdr) + ` beginnt beim Scrollen erst bei ${Math.round(hr.top)}px – darüber scheint Inhalt durch`, loesung: 'top:0, margin-top:0, Abstand als padding-top (env(safe-area-inset-top))'});
          if (moved && hr.bottom < 5) P.push({art: 'Leiste scrollt weg', info: name(hdr) + ' bleibt beim Scrollen nicht oben', loesung: 'position:sticky;top:0 (bzw. fixed)'});
          else if (moved && (!a || a.a < .8) && !(blur && a && a.a >= .08) && hc.backgroundImage === 'none') P.push({art: 'Leiste durchsichtig', info: name(hdr) + ` – Hintergrund ${hc.backgroundColor}${blur ? ' mit Unschärfe' : ''}: Inhalt scheint beim Scrollen durch`, loesung: 'Hintergrund fast deckend (Alpha ≥ .8) oder Alpha ≥ .5 + backdrop-filter:blur()'});
          if (sc) sc.scrollTop = 0; else scrollTo(0, 0); await wait(150); }
        // Überlappende Texte (zwei Textstellen liegen übereinander)
        const clipped = (e) => { const r = e.getBoundingClientRect(); for (let x = e.parentElement; x && x !== document.body; x = x.parentElement) { const cs = getComputedStyle(x); if (cs.overflow !== 'visible' || cs.display === 'none') { const q = x.getBoundingClientRect(); if (r.bottom <= q.top + 1 || r.top >= q.bottom - 1 || r.right <= q.left + 1 || r.left >= q.right - 1) return true; } } return false; };
        const tx = [...(sh || document.querySelector('.view.active') || document.body).querySelectorAll('*')].filter(e => vis(e) && !clipped(e) && getComputedStyle(e).transform === 'none' && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())).slice(0, 400).map(e => [e, e.getBoundingClientRect()]);
        const ov = [];
        for (let i = 0; i < tx.length && ov.length < 4; i++) for (let j = i + 1; j < tx.length && ov.length < 4; j++) { const [e1, r1] = tx[i], [e2, r2] = tx[j];
          if (e1.contains(e2) || e2.contains(e1)) continue;
          const rnd = (e) => getComputedStyle(e).borderRadius === '50%'; if (rnd(e1) && rnd(e2)) continue;  // gestapelte Profilbilder sind gewollt
          const w = Math.min(r1.right, r2.right) - Math.max(r1.left, r2.left), h = Math.min(r1.bottom, r2.bottom) - Math.max(r1.top, r2.top);
          if (w > 6 && h > 6) ov.push(name(e1) + ' ↔ ' + name(e2)); }
        // Kästen (Karten mit Hintergrund + runden Ecken) ohne Abstand oder übereinander
        const fixedUp = (e) => { for (let x = e; x && x !== document.body; x = x.parentElement) { const ps = getComputedStyle(x).position; if (ps === 'fixed' || ps === 'sticky') return true; } return false; };
        const card = (e) => { const cs = getComputedStyle(e), r = e.getBoundingClientRect(); if (r.height < 30 || r.width < 60 || parseFloat(cs.borderTopLeftRadius) < 8) return false;
          const bg = lum(cs.backgroundColor); return (bg && bg.a > .3) || cs.backgroundImage.includes('gradient'); };
        const cards = [...(sh || document.querySelector('.view.active') || document.body).querySelectorAll('*')].filter(e => vis(e) && card(e) && !fixedUp(e) && !e.closest(".wx-fx")).slice(0, 300).map(e => [e, e.getBoundingClientRect()]);
        const kb = [];
        for (let i = 0; i < cards.length && kb.length < 5; i++) for (let j = 0; j < cards.length && kb.length < 5; j++) { if (i === j) continue; const [e1, r1] = cards[i], [e2, r2] = cards[j];
          if (e1.contains(e2) || e2.contains(e1) || r2.top < r1.top) continue;
          const w = Math.min(r1.right, r2.right) - Math.max(r1.left, r2.left); if (w < 20) continue;
          const gap = r2.top - r1.bottom; if (gap >= 8) continue;
          if (gap < -2 && r2.bottom <= r1.bottom && r2.top >= r1.top && w >= Math.min(r1.width, r2.width) - 1) { kb.push('übereinander: ' + name(e1) + ' / ' + name(e2)); continue; }
          kb.push((gap < -1 ? `überlappen ${Math.round(-gap)}px: ` : `zu wenig Abstand (${Math.round(gap)}px): `) + name(e1) + ' ↕ ' + name(e2)); }
        // An/Aus als Text oder als zwei Knöpfe statt Schalter (wie in den iPhone-Einstellungen)
        const sw = [];
        for (const e of document.querySelectorAll('.val, .p2-st, .pill, small, .seg')) { if (!vis(e)) continue;
          const t = (e.innerText || '').trim().toLowerCase().replace(/\s+/g, ' ');
          if (e.classList.contains('seg') ? /^(an ?aus|ein ?aus|aus ?an)$/.test(t.replace(/\n/g, ' ')) : /^(an|aus|ein)$/.test(t)) { if (e.closest('.p2-qi') && !/^(an|aus)$/.test(t)) continue; const c = e.closest('.cell, button, .p2-qi') || e; sw.push(((c.innerText || '').trim().split('\n')[0] || t).slice(0, 30)); } }
        // Zahl in der Blase nicht mittig (kleine runde Kästen mit nur Zahl/kurzem Text)
        const zc = [];
        for (const e of document.querySelectorAll('body *')) { if (zc.length >= 8 || !vis(e) || e.children.length) continue;
          const t = (e.textContent || '').trim(); if (!/^[0-9+]{1,4}$|^(neu|pro)$/i.test(t)) continue;
          const r = e.getBoundingClientRect(), cs = getComputedStyle(e); if (r.width > 60 || r.height > 40 || r.height < 12) continue;
          const bga = lum(cs.backgroundColor); if (!((bga && bga.a > .3) || cs.backgroundImage !== 'none')) continue;
          const af = getComputedStyle(e, '::after').content; if (af && af !== 'none' && af !== 'normal') continue;  // Kapsel mit Pfeil: Zahl steht absichtlich links
          const rg = document.createRange(); rg.selectNodeContents(e); const tr = rg.getBoundingClientRect(); if (!tr.width) continue;
          const dx = (tr.left + tr.right) / 2 - (r.left + r.right) / 2;
          // senkrecht: echte Tinte der Ziffern messen (Canvas: Oberlänge/Unterlänge über der Grundlinie)
          const cv = (window._zcv = window._zcv || document.createElement('canvas').getContext('2d')); cv.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
          const m = cv.measureText(t), fA = m.fontBoundingBoxAscent, fD = m.fontBoundingBoxDescent;
          const base = tr.top + (tr.height - (fA + fD)) / 2 + fA, dy = (base - (m.actualBoundingBoxAscent - m.actualBoundingBoxDescent) / 2) - (r.top + r.bottom) / 2;
          if (Math.abs(dx) > 1 || Math.abs(dy) > 1) zc.push(`${name(e)} ${Math.abs(dx) > 1 ? (dx > 0 ? "rechts " : "links ") + Math.abs(dx).toFixed(1) + "px " : ""}${Math.abs(dy) > 1 ? (dy > 0 ? 'tief ' : 'hoch ') + Math.abs(dy).toFixed(1) + 'px' : ''}`); }
        // Leerer Platz: Raster mit freien Feldern, Reihen die rechts zu früh aufhören, ungleich breite Felder, große Lücken zwischen Blöcken
        const ep = [], top0 = sh || document.querySelector('.view.active') || document.body;
        const shown = (e) => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && !['absolute', 'fixed'].includes(cs.position); };
        for (const e of top0.querySelectorAll('*')) { if (ep.length >= 12 || !shown(e) || e.closest('svg,[aria-hidden=true]')) continue;
          const cs = getComputedStyle(e), r = e.getBoundingClientRect(); if (r.width < 200 || !/grid|flex/.test(cs.display)) continue;
          const kids = [...e.children].filter(shown); if (!kids.length) continue;
          const inR = r.right - parseFloat(cs.paddingRight), grid = cs.display.includes('grid'), cols = grid ? cs.gridTemplateColumns.split(' ').map(parseFloat).filter(x => x > 0) : [];
          if (grid && cols.length > 1) {
            if (Math.max(...cols) - Math.min(...cols) > 6 && Math.max(...cols) < 2 * Math.min(...cols)) ep.push(`${name(e)} Spalten ungleich breit (${cols.map(Math.round).join('/')})`);
            const rows = {}; kids.forEach(k => { const b = k.getBoundingClientRect(), y = Object.keys(rows).find(y => Math.abs(y - b.top) < 12) || b.top; (rows[y] = rows[y] || []).push(b); });
            const fr = Object.values(rows).filter(bs => Math.max(...bs.map(b => b.right)) < inR - 24).length; if (fr) ep.push(`${name(e)} ${fr} Reihe(n) nicht voll`);
          } else if (!grid && cs.flexDirection === 'row' && cs.flexWrap === 'nowrap' && !/center|end|right/.test(cs.justifyContent) && (e.matches('.cell,.card,button,.p2-abo') || cs.backgroundImage !== 'none')) {
            const gap = inR - Math.max(...kids.map(k => k.getBoundingClientRect().right)); if (gap > 24 && kids.length > 1) ep.push(`${name(e)} rechts ${Math.round(gap)}px leer`); } }
        const blk = [...((sh && sh.querySelector('[data-body]')) || top0).children].filter(shown);
        blk.slice(1).forEach((b, i) => { const g = b.getBoundingClientRect().top - blk[i].getBoundingClientRect().bottom; if (g > 44 && ep.length < 14) ep.push(`${Math.round(g)}px Lücke vor ${name(b)}`); });
        if (ep.length) P.push({art: 'Leerer Platz', info: ep.join(' · '), loesung: 'Felder auf volle Breite (grid-column:span N bzw. repeat(N,minmax(0,1fr)), .grow{flex:1}), Abstände kleiner'});
        if (zc.length) P.push({art: 'Zahl nicht mittig', info: zc.join(' · '), loesung: 'display:inline-grid;place-items:center; line-height:1; gleiche Höhe und min-width, padding nur seitlich; font-variant-numeric:tabular-nums'});
        if (sw.length) P.push({art: 'An/Aus ohne Schalter', info: sw.slice(0, 8).join(' · '), loesung: '<span class="tgl on"></span> (grau = aus, grün = an) statt Text „An/Aus“ oder zwei Knöpfe'});
        if (kb.length) P.push({art: 'Kästen ohne Abstand', info: kb.join(' · '), loesung: 'margin zwischen den Karten (mind. 10 px), keine negativen Ränder'});
        if (ov.length) P.push({art: 'Überlappung', info: ov.join(' · '), loesung: 'Höhe/Abstand prüfen (feste height, negative margin, position:absolute)'});
        return {pruef: P};
      }
      if (!stil) return {};
      const keys = ['font-family','font-size','font-weight','line-height','letter-spacing','color','background-color','background-image','margin','padding','border-radius','border','box-shadow','text-align','opacity','backdrop-filter'];
      const out = [...document.querySelectorAll(stil)].filter(e => e.offsetParent !== null || e === document.body).slice(0, 3).map(e => {
        const cs = getComputedStyle(e), r = e.getBoundingClientRect(), o = {};
        for (const k of keys) { let v = cs.getPropertyValue(k); if (k === 'font-family') v = v.split(',')[0];
          if (v && !v.startsWith('0px none') && !(k === 'text-align' && v === 'start') && !(k === 'opacity' && v === '1') && !['none','normal','0px','auto','rgba(0, 0, 0, 0)','0px none rgb(0, 0, 0)'].includes(v)) o[k] = v.length > 90 ? v.slice(0, 90) + '…' : v; }
        o.box = `${Math.round(r.x)},${Math.round(r.y)} ${Math.round(r.width)}×${Math.round(r.height)}`;
        o.text = (e.innerText || '').trim().slice(0, 40); return o; });
      return {stil: out};
    }, s);
    if (process.env.DZ_DEBUG) console.error('scrollY vor Bild', await p.evaluate(() => scrollY));
    if (s.out) await p.screenshot({path: s.out});
    console.log(JSON.stringify({label: s.label, out: s.out, errs: errs.concat(res.err ? [res.err] : []), stil: res.stil, pruef: res.pruef, gliederung: res.gliederung, knoepfe: res.knoepfe, hellblau: res.hellblau, symbole: res.symbole}));
    await c.close();
  }
  await b.close();
})();
