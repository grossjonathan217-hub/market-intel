// Spot „Preis“: echte App, Konto „Mia“ (Premium). Beobachten = watch_webpage; Text der Mitteilung wie in app/agent.py.
import {film, chat, sperrbild, zuhause, HIMMEL} from '../../tools/app_szenen.mjs';
export default film(import.meta.url, {zeit: '2027-01-12T15:30:00+01:00', status: {n: ['15:30', true], leer: ['', true], home: ['10:24', false]}, szenen: Z => ({
  chat: chat(Z.chat, {um: '2027-01-12T15:30:00+01:00', texte: ['Mach ich! 👀\n\nIch schaue ab jetzt regelmäßig nach. Sobald der Preis **unter 80 €** fällt, melde ich mich.']}),
  sperre: sperrbild(Z.sperre, {von: '2027-01-15T10:24:00+01:00', himmel: [HIMMEL.abend], banner: [{id: 'banner', top: 262, text: '🔔 <b>Es ist so weit!</b> Preis unter 80 €<br>Der Kopfhörer kostet jetzt nur noch 79 €.'}]}),
  home: zuhause(HIMMEL.tag), home_leer: zuhause(HIMMEL.tag, true)})});
