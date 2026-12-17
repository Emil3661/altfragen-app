// Bildschirme der Altfragen-App: Start, Themen, Thema mit Kern, Fragerunde, Sammlungen, Probeklausur, Einstellungen.
// Daten und Lernstand liegen im Browser (IndexedDB) und werden mit Drive abgeglichen, sobald eine Anmeldung gilt.
// Ohne Netz läuft alles weiter, der Abgleich holt nach.
(() => {
  const K = Kern;
  const M = Markdown;
  const D = Drive;
  const BEREICH = 'https://www.googleapis.com/auth/drive.file';
  const VERSION = '1.30';

  // ---------- Ablage im Browser (IndexedDB) ----------
  // Schlüssel-Wert-Speicher: konfig, fragen:<fach>, fortschritt:<fach>. Größer als localStorage erlaubt.
  const Ablage = (() => {
    let db = null;
    function oeffnen() {
      if (db) return Promise.resolve(db);
      return new Promise((fertig, fehler) => {
        const r = indexedDB.open('altfragen', 1);
        r.onupgradeneeded = () => r.result.createObjectStore('kv');
        r.onsuccess = () => { db = r.result; fertig(db); };
        r.onerror = () => fehler(r.error);
      });
    }
    async function holen(k) {
      const d = await oeffnen();
      return new Promise((fertig, fehler) => {
        const r = d.transaction('kv').objectStore('kv').get(k);
        r.onsuccess = () => fertig(r.result === undefined ? null : r.result);
        r.onerror = () => fehler(r.error);
      });
    }
    async function setzen(k, v) {
      const d = await oeffnen();
      return new Promise((fertig, fehler) => {
        const t = d.transaction('kv', 'readwrite');
        t.objectStore('kv').put(v, k);
        t.oncomplete = () => fertig();
        t.onerror = () => fehler(t.error);
      });
    }
    // Lesen und Schreiben in einer Transaktion: mischen(alt) liefert den neuen Wert.
    // So kann ein zweiter Tab der App zwischen Lesen und Schreiben nichts überschreiben.
    async function aendern(k, mischen) {
      const d = await oeffnen();
      return new Promise((fertig, fehler) => {
        const t = d.transaction('kv', 'readwrite');
        const s = t.objectStore('kv');
        let neu;
        const r = s.get(k);
        r.onsuccess = () => { neu = mischen(r.result === undefined ? null : r.result); s.put(neu, k); };
        t.oncomplete = () => fertig(neu);
        t.onerror = () => fehler(t.error);
      });
    }
    return { holen, setzen, aendern };
  })();
  if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});

  // ---------- Zustand ----------
  let konfig = null;
  const faecher = {};
  const sync = { laeuft: false, nochmal: false, zeit: null, fehler: '', hinweis: '', kurz: '', lesefehler: {}, offen: false, fehlversuche: 0, dauerhaft: false, huntFehler: '', planFehler: '' };
  // Einstellungen im Gerät (localStorage): Fragen je Runde aus ✗ und ☆, kompakte Auflösung nach richtiger Antwort
  let einstellungen = { rundeGroesse: 20, kompakt: false };
  let aktivFach = null;
  // Hunt: Lernplan aus plan.json auf Drive (nur lesen) und eigene Lernwünsche (im Gerät, abgeglichen mit Drive)
  let plan = null;
  let hunt = null;
  let runde = null;
  let abgleichUhr = null;
  const geraet = (() => {
    try {
      let g = localStorage.getItem('altfragen_geraet');
      if (!g) { g = Math.random().toString(36).slice(2, 10); localStorage.setItem('altfragen_geraet', g); }
      return g;
    } catch (e) { return 'g' + Math.random().toString(36).slice(2, 8); }
  })();
  const jetzt = () => new Date().toISOString();
  const heute = () => K.tagVon(Date.now());
  const fach = () => faecher[aktivFach];

  // ---------- Kleine Helfer für den Bildschirmaufbau ----------
  // el('button', {class: 'knopf', onclick: f, text: 'OK'}, kind, …) baut einen Knoten; Text immer über textContent.
  const app = document.getElementById('app');
  function el(tag, attrs = {}, ...kinder) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'text') n.textContent = v;
      else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
      else if (k === 'class') n.className = v;
      else n.setAttribute(k, v === true ? '' : v);
    }
    for (const kind of kinder.flat()) if (kind !== null && kind !== undefined && kind !== false) n.append(kind);
    return n;
  }
  const md = text => { const d = el('div', { class: 'md' }); d.append(M.zuDom(text)); return d; };
  const mdZeile = text => { const s = el('span'); s.append(M.inline(M.zeile(String(text || '')), document)); return s; };
  const knopf = (text, onclick, klasse = '') => el('button', { class: 'knopf ' + klasse, onclick, text });
  const WOCHENTAG = ['So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa'];
  function datum(tag) {
    const d = new Date(tag + 'T12:00:00Z');
    return `${WOCHENTAG[d.getUTCDay()]} ${tag.slice(8, 10)}.${tag.slice(5, 7)}.`;
  }
  function uhrzeit(iso) {
    // Berliner Zeit wie die Tage (K.tagVon), auch wenn das Gerät in einer anderen Zone steht
    return new Date(iso).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Berlin' });
  }

  // ---------- Navigation mit Zurück-Taste ----------
  // Jeder Bildschirm ist ein Eintrag im Browserverlauf; die Zurück-Geste des Handys führt so zum vorigen.
  // Der Stapel spiegelt den Browserverlauf: Eintrag n im Verlauf = Tiefe n im Stapel (state.n).
  const stapel = [];
  let nachZurueck = null;
  // Die Höhe beim Zurückkehren setzt die App selbst (Eintrag y im Stapel), nicht der Browser
  if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
  // Höhe des Bildschirms merken, den man gerade verlässt: ‹ und die Zurück-Geste führen auf dieselbe Höhe zurück.
  // Ein ungezeichneter Eintrag (verdeckt) hat keine eigene Höhe und beginnt oben
  const hoeheMerken = () => { const s = stapel[stapel.length - 1]; if (s && !s.verdeckt) s.y = window.scrollY; };
  // Bewegung: Ein neuer Bildschirm gleitet aus der Richtung herein, in die es geht (richtung 'vor', 'zurueck', beim
  // Start 'auf' = nur einblenden). frisch = Schlüssel der Aktion, die gerade etwas verändert hat ('antwort:<id>',
  // 'stern:<id>' …): Nur der nächste Aufbau zeigt dafür eine Animation, spätere Aufbauten desselben Bildschirms nicht
  let richtung = 'auf';
  let frisch = null;
  // bleiben = derselbe Bildschirm wird nur aktualisiert, die Scrollposition bleibt.
  // In einer offenen Probeklausur sichert jeder Aufbau Uhr und Stelle (probeSichern)
  function zeige(name, param = {}, ersetzen = false, bleiben = false) {
    if (ersetzen && stapel.length) stapel[stapel.length - 1] = { name, param };
    else { hoeheMerken(); stapel.push({ name, param }); history.pushState({ n: stapel.length }, ''); }
    probeSichern();
    probeMerken();
    zeichnen(bleiben);
  }
  function zurueck() {
    if (stapel.length > 1) history.back();
    else { richtung = 'zurueck'; zeige('start', {}, true); }
  }
  // Auf Tiefe `tiefe` zurück (1 = Start), den Browserverlauf mitnehmen, danach optional `danach` ausführen
  function zurueckAuf(tiefe, danach = null) {
    const n = stapel.length - tiefe;
    if (n <= 0) { if (danach) danach(); else { richtung = 'zurueck'; zeichnen(); } return; }
    nachZurueck = danach;
    history.go(-n);
  }
  window.addEventListener('popstate', e => {
    // Zurück aus einer offenen Probeklausur hält sie an; sie wartet auf der Seite Probeklausur
    const oben = stapel[stapel.length - 1];
    if (probeOffen() && oben && oben.name === 'frage') probeVerlassen();
    const n = (e.state && e.state.n) || 1;
    if (n < stapel.length) stapel.length = Math.max(1, n);
    const danach = nachZurueck;
    nachZurueck = null;
    // Hat der Browser die Zurück-Geste schon selbst animiert (hasUAVisualTransition), keine zweite Animation
    if (danach) danach(); else { richtung = e.hasUAVisualTransition ? 'still' : 'zurueck'; zeichnen(); }
  });
  // Neu aufbauen. Wechselt der Bildschirm, gleitet er wie bei iOS: vorwärts schiebt sich der neue von rechts über den
  // alten, der nach links ausweicht und dunkler wird, zurück umgekehrt. Das übernimmt der Browser (View Transitions,
  // startViewTransition baut im nächsten Bild auf und blendet zwischen beiden Ständen über). Ohne diese Schnittstelle
  // gleitet nur der neue Bildschirm kurz herein; beim Start, bei reduzierter Bewegung und mit bleiben gar nichts
  // umbauOffen: Der Browser hat den Wechsel angenommen, der alte Bildschirm steht aber noch bis zum nächsten Bild.
  // Die Tastatur wartet so lange (siehe Tastatur am Laptop)
  let umbauOffen = false;
  function zeichnen(bleiben = false) {
    const s = stapel[stapel.length - 1] || { name: 'start', param: {} };
    delete s.verdeckt;
    const y = window.scrollY;
    const r = richtung || 'vor';
    richtung = null;
    const aufbauen = () => {
      umbauOffen = false;
      // Reste eines Wischens wegräumen; data-bild erlaubt im Stil auf der Frage nur senkrechtes Scrollen
      wischAufraeumen();
      document.documentElement.dataset.bild = s.name;
      app.replaceChildren();
      const bild = BILDER[s.name] || BILDER.start;
      app.append(...[].concat(bild(s.param)).filter(Boolean));
      frisch = null;
      // Neuer Bildschirm oben, zurück auf der gemerkten Höhe
      window.scrollTo(0, bleiben ? y : (s.y || 0));
    };
    const ohne = bleiben || r === 'still' || r === 'auf' || bewegungAus();
    if (ohne || !document.startViewTransition) {
      aufbauen();
      if (!bleiben && r !== 'still') einblenden(r);
      return;
    }
    document.documentElement.dataset.richtung = r;
    umbauOffen = true;
    // Ändert sich mitten im Wechsel die Fenstergröße (Adressleiste, Scrollleiste), bricht der Browser nur die
    // Animation ab, der neue Bildschirm steht trotzdem; ready meldet das als Fehler, der hier nichts bedeutet
    document.startViewTransition(aufbauen).ready.catch(() => {});
  }
  const bewegungAus = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
  // Klasse rein-<richtung> neu setzen; das Lesen von offsetWidth zwingt den Browser, den Stand ohne Klasse
  // einmal zu berechnen, sonst liefe die Animation beim zweiten Mal nicht neu an. Tipps gehen dabei nie verloren
  function einblenden(r) {
    app.classList.remove('rein-vor', 'rein-zurueck', 'rein-auf');
    void app.offsetWidth;
    app.classList.add('rein-' + r);
  }
  // Kurzer Impuls wie in einer App: einer bei richtig, zwei bei falsch. Geräte ohne Vibration ignorieren das
  function summen(falsch) {
    try { if (navigator.vibrate) navigator.vibrate(falsch ? [14, 60, 14] : 8); } catch (e) { /* ohne Vibration */ }
  }

  // ---------- Laden beim Start ----------
  async function laden() {
    try {
      einstellungen = { ...einstellungen, ...JSON.parse(localStorage.getItem('altfragen_einstellungen') || '{}') };
    } catch (e) { /* Standardwerte */ }
    konfig = await Ablage.holen('konfig');
    if (konfig) {
      for (const fk of konfig.faecher) {
        const fr = await Ablage.holen('fragen:' + fk.id);
        if (!fr) continue;
        const f = (await Ablage.holen('fortschritt:' + fk.id)) || K.leererFortschritt(fk.id);
        faecher[fk.id] = { daten: fr.daten, ix: K.erschliessen(fr.daten), fortschritt: K.vervollstaendigen(f, fk.id), fragenZeit: fr.zeit };
      }
    }
    aktivFach = localStorage.getItem('altfragen_fach');
    if (!faecher[aktivFach]) aktivFach = Object.keys(faecher)[0] || null;
    hunt = (await Ablage.holen('hunt')) || K.leererHunt();
    const p = await Ablage.holen('plan');
    plan = p ? p.daten : null;
  }
  // Lernplan für Hunt: plan.json liegt auf Drive (konfig.plan), nicht auf der öffentlichen Seite. Neu geladen
  // wird nur, wenn Drive eine andere Änderungszeit meldet als die gespeicherte Fassung; die gilt auch offline.
  // Kommt ein neuer Plan, während Hunt offen ist, wird Hunt neu gezeichnet
  async function planAbgleichen(id) {
    const m = await D.metadaten(id);
    const da = await Ablage.holen('plan');
    if (da && da.zeit === m.modifiedTime) return;
    const daten = JSON.parse(await D.lesen(id));
    await Ablage.setzen('plan', { zeit: m.modifiedTime, daten });
    plan = daten;
    // Nicht neu zeichnen, während ein Lernwunsch getippt wird, sonst ist der Text weg; der Plan erscheint beim nächsten Öffnen
    const s = stapel[stapel.length - 1];
    const tippt = document.activeElement && document.activeElement.classList.contains('eingabe');
    if (s && s.name === 'hunt' && !tippt) zeichnen(true);
  }
  // Speichern mischt mit dem, was ein anderer Tab der App inzwischen gespeichert hat.
  // Danach noch einmal mit dem Speicher vereinigen, damit Antworten aus der Wartezeit bleiben.
  async function lokalSpeichern(id) {
    const fa = faecher[id];
    const gemischt = await Ablage.aendern('fortschritt:' + id, alt => K.zusammenfuehren(fa.fortschritt, alt || {}));
    fa.fortschritt = K.zusammenfuehren(gemischt, fa.fortschritt);
  }
  // Stand anderer Tabs übernehmen, etwa wenn die App wieder in den Vordergrund kommt
  async function lokalEinmischen() {
    for (const [id, fa] of Object.entries(faecher)) {
      const alt = await Ablage.holen('fortschritt:' + id);
      if (alt) fa.fortschritt = K.zusammenfuehren(fa.fortschritt, alt);
    }
  }

  // ---------- Abgleich mit Drive ----------
  // Je Fach: Fragen aktualisieren, Fortschritt von Drive holen und zusammenführen, Lernskript abgleichen,
  // dann beides hochladen. Antworten, die währenddessen dazukommen, werden am Ende erneut eingemischt.
  // Meldungen des laufenden Abgleichs sammeln sich in lauf und gehen erst am Ende in die Statuszeile,
  // damit eine bleibende Meldung währenddessen nicht verschwindet und wiederkommt
  let lauf = { fehler: '', hinweis: '', dauerhaft: false };
  // Zeit der letzten neuen Antwort, damit ein erfolgreicher Abgleich nur das als hochgeladen zählt, was vor ihm da war
  let letzteAenderung = '';
  // Fehler eines Abgleichs merken. Vorübergehende (Netz, Überlastung) bleiben still; dauerhafte (Datei fehlt,
  // keine Berechtigung, unlesbarer Inhalt) zeigt die Statuszeile klein und auf Deutsch
  const still = e => e.voruebergehend || e.code === 401;
  // Kurzer deutscher Text zu einem dauerhaften Fehler; e.drive = Antwort von Drive mit Statuscode
  function fehlerText(e) {
    if (e.drive) return `Drive meldet Fehler ${e.code}`;
    if (e.name === 'QuotaExceededError') return 'Speicher des Geräts voll';
    if (e instanceof SyntaxError) return 'Datei auf Drive nicht lesbar';
    return e.message;
  }
  function fehlerMerken(e, vorsatz = '') {
    if (still(e)) { if (!lauf.fehler) lauf.fehler = 'Drive nicht erreichbar'; return; }
    lauf.fehler = vorsatz + fehlerText(e);
    lauf.dauerhaft = true;
  }
  async function abgleich() {
    if (sync.laeuft) { sync.nochmal = true; return; }
    if (!D.gueltig()) { statusZeichnen(); return; }
    sync.laeuft = true;
    lauf = { fehler: '', hinweis: '', dauerhaft: false };
    const laufStart = jetzt();
    let neueDaten = false;
    try {
      const cfg = await D.suchen('config');
      if (!cfg.length) throw new Error('Keine App-Daten auf Drive gefunden');
      konfig = JSON.parse(await D.lesen(cfg[0].id));
      await Ablage.setzen('konfig', konfig);
      // Lernwünsche getrennt vom Lernstand: Ein Fehler hier hält den Abgleich der Fächer nicht auf und zeigt
      // sich nur in Hunt; die Wünsche bleiben im Gerät und gehen beim nächsten Abgleich mit
      if (konfig.hunt) {
        try { await huntAbgleichen(konfig.hunt); sync.huntFehler = ''; } catch (e) { sync.huntFehler = still(e) ? '' : fehlerText(e); }
      }
      // Lernplan ebenso getrennt: Ohne ihn zeigt Hunt die zuletzt geladene Fassung
      if (konfig.plan) {
        try { await planAbgleichen(konfig.plan); sync.planFehler = ''; } catch (e) { sync.planFehler = still(e) ? '' : fehlerText(e); }
      }
      for (const fk of konfig.faecher) {
        try {
          neueDaten = (await fachAbgleichen(fk)) || neueDaten;
        } catch (e) {
          fehlerMerken(e, `${fk.name}: `);
          if (e.code === 401) break;
        }
      }
      if (!faecher[aktivFach]) aktivFach = Object.keys(faecher)[0] || null;
      if (!lauf.fehler) {
        sync.zeit = jetzt();
        // Kam während des Laufs eine Antwort dazu, ist sie vielleicht noch nicht auf Drive: Merker auf ihre Zeit
        const spaeter = letzteAenderung && letzteAenderung >= laufStart;
        sync.offen = !!spaeter;
        offenSeit(null);
        if (spaeter) offenSeit(letzteAenderung);
      }
    } catch (e) {
      fehlerMerken(e);
    } finally {
      sync.fehler = lauf.fehler;
      sync.dauerhaft = lauf.dauerhaft;
      sync.hinweis = lauf.hinweis;
      sync.laeuft = false;
      // Vorübergehender Fehlschlag: still später noch einmal, nach 30 s, dann doppelt so lange, höchstens alle
      // zehn Minuten. Der Lernstand liegt derweil im Gerät; die Statuszeile meldet sich erst, wenn Antworten lange
      // liegen. Nicht bei dauerhaften Fehlern (die zeigt die Statuszeile, neu versucht wird bei der nächsten Antwort,
      // beim Öffnen der App oder mit „Erneut“) und nicht ohne Anmeldung (401, dann zeigt sie „Verbinden“)
      if (sync.fehler && !sync.dauerhaft && D.gueltig()) {
        sync.fehlversuche += 1;
        clearTimeout(abgleichUhr);
        abgleichUhr = setTimeout(abgleich, Math.min(600000, 30000 * 2 ** (sync.fehlversuche - 1)));
      } else if (!sync.fehler) sync.fehlversuche = 0;
      const s = stapel[stapel.length - 1];
      // Nur Übersichten neu zeichnen, an der Stelle, an der man steht; in Thema und Frage nur die Statuszeile
      if (neueDaten && (!s || ['start', 'themen'].includes(s.name))) zeichnen(true);
      else statusZeichnen();
      if (sync.nochmal) { sync.nochmal = false; setTimeout(abgleich, 300); }
    }
  }
  // Lernwünsche mit Drive: holen, mit dem Gerät vereinigen (in einer Transaktion), hochladen, wenn das Gerät
  // etwas hatte, was Drive fehlt. Eine leere Datei zählt als leerer Stand, Wünsche können dabei nicht verloren gehen
  async function huntAbgleichen(id) {
    const text = await D.lesen(id);
    const fern = K.wuenscheZusammenfuehren(text.trim() ? JSON.parse(text) : null, null);
    const gemischt = await Ablage.aendern('hunt', alt => K.wuenscheZusammenfuehren(alt, fern));
    hunt = gemischt;
    if (JSON.stringify(gemischt) !== JSON.stringify(fern)) await D.schreiben(id, JSON.stringify(gemischt), 'application/json');
  }
  // Lernwunsch notieren oder entfernen; beides landet sofort im Gerät und geht mit dem nächsten Abgleich nach Drive.
  // Entfernen schreibt einen Grabstein (geloescht), damit ein anderes Gerät den Wunsch nicht zurückholt
  async function wunschAendern(id, eintrag) {
    hunt = await Ablage.aendern('hunt', alt => K.wuenscheZusammenfuehren(alt, { wuensche: { [id]: eintrag } }));
    abgleichPlanen();
    zeige('hunt', {}, true, true);
  }
  function wunschNotieren(text) {
    const t = String(text || '').trim();
    if (t) wunschAendern(`${geraet}-${Date.now().toString(36)}`, { text: t, zeit: jetzt() });
  }
  function wunschLoeschen(w) {
    const z = jetzt();
    wunschAendern(w.id, { text: w.text, zeit: z, geloescht: z });
  }

  // Seit wann Antworten auf Drive fehlen, im Gerät gemerkt, damit es einen Neustart der App übersteht.
  // offenSeit() liest, offenSeit(zeit) setzt nur, wenn noch nichts gemerkt ist, offenSeit(null) löscht
  const OFFEN_MERKER = 'altfragen_offen_seit';
  function offenSeit(zeit) {
    try {
      if (zeit === undefined) return localStorage.getItem(OFFEN_MERKER);
      if (zeit === null) localStorage.removeItem(OFFEN_MERKER);
      else if (!localStorage.getItem(OFFEN_MERKER)) localStorage.setItem(OFFEN_MERKER, zeit);
    } catch (e) { /* ohne Speicher keine Warnung */ }
    return null;
  }
  // Wieder Netz: sofort abgleichen statt auf den nächsten geplanten Versuch zu warten
  window.addEventListener('online', () => { if (D.gueltig() && !sync.laeuft) abgleich(); });

  // Reihenfolge wie in FORMAT.md, Abschnitt Schutz: erst der Fortschritt, dann die .md, dann wieder der Fortschritt.
  async function fachAbgleichen(fk) {
    let neu = false;
    let fa = faecher[fk.id];
    const meta = await D.metadaten(fk.fragen);
    if (!fa || fa.fragenZeit !== meta.modifiedTime) {
      const daten = JSON.parse(await D.lesen(fk.fragen));
      if (!fa) {
        const f = (await Ablage.holen('fortschritt:' + fk.id)) || K.leererFortschritt(fk.id);
        fa = faecher[fk.id] = { fortschritt: K.vervollstaendigen(f, fk.id) };
      }
      // Dasselbe Objekt behalten, damit offene Bildschirme weiter auf den aktuellen Stand zeigen
      Object.assign(fa, { daten, ix: K.erschliessen(daten), fragenZeit: meta.modifiedTime });
      await Ablage.setzen('fragen:' + fk.id, { daten, zeit: meta.modifiedTime });
      neu = true;
    }
    // 1. Fortschritt von Drive. Leer oder unlesbar: anhalten, sonst könnte ein alter Stand gewinnen
    const fernText = await D.lesen(fk.fortschritt);
    if (!fernText.trim()) throw new Error('Fortschritt auf Drive ist leer, Abgleich ausgesetzt');
    const fern = JSON.parse(fernText);
    // Stand vorher, um am Ende zu sehen, ob der Abgleich Antworten oder Sterne verändert hat
    const lernstand = () => JSON.stringify([fa.fortschritt.versuche, fa.fortschritt.sterne, fa.fortschritt.proben]);
    const vorher = lernstand();
    // 2. Zusammenführen und hochladen, bevor die .md angefasst wird
    await hochladen(fk, K.zusammenfuehren(fa.fortschritt, fern));
    // 3. Lernskript abgleichen. Hat Docs zwischen Lesen und Schreiben gespeichert, von vorn (höchstens dreimal)
    if (fk.lernskript) {
      for (let versuch = 0; versuch < 3; versuch++) {
        const mm = await D.metadaten(fk.lernskript);
        const text = await D.lesen(fk.lernskript);
        const r = K.abgleichen(fa.fortschritt, text, mm.modifiedTime, fa.ix, jetzt());
        sync.lesefehler[fk.id] = r.fehler;
        if (r.abbruch) lauf.hinweis = `${fk.name}: ${r.abbruch}`;
        const f = r.fortschritt;
        if (r.mdNeu !== null) {
          const kurz = await D.metadaten(fk.lernskript);
          if (kurz.modifiedTime !== mm.modifiedTime) continue;
          try {
            await D.schreiben(fk.lernskript, r.mdNeu, 'text/markdown', false);
          } catch (e) {
            f.md = r.mdAlt;
            fehlerMerken(e, `${fk.name}: Lernskript nicht geschrieben, `);
          }
        }
        await hochladen(fk, f);
        break;
      }
    }
    return neu || lernstand() !== vorher;
  }
  // Fortschritt hochladen und in den Speicher übernehmen. Die Vereinigung mit dem aktuellen Speicher läuft
  // ohne Unterbrechung, deshalb bleiben Antworten erhalten, die während des Hochladens dazukamen.
  async function hochladen(fk, f) {
    await D.schreiben(fk.fortschritt, JSON.stringify(f), 'application/json');
    const fa = faecher[fk.id];
    fa.fortschritt = K.zusammenfuehren(f, fa.fortschritt);
    await lokalSpeichern(fk.id);
  }

  // Nach einer Antwort nicht sofort, sondern gebündelt abgleichen; beim Verlassen der App sofort.
  function abgleichPlanen() {
    sync.offen = true;
    letzteAenderung = jetzt();
    offenSeit(letzteAenderung);
    statusZeichnen();
    clearTimeout(abgleichUhr);
    abgleichUhr = setTimeout(abgleich, 20000);
  }
  document.addEventListener('visibilitychange', async () => {
    // App zu: eine laufende Probeklausur hält an, der Stand geht gleich mit nach Drive
    if (document.visibilityState === 'hidden' && probeOffen() && runde.probe.lauf) probePause();
    if (document.visibilityState === 'hidden' && sync.offen && D.gueltig()) { clearTimeout(abgleichUhr); abgleich(); }
    if (document.visibilityState === 'visible') {
      await lokalEinmischen();
      const s = stapel[stapel.length - 1];
      if (s && ['start', 'themen'].includes(s.name)) zeichnen(true);
      if (D.gueltig() && !sync.laeuft) abgleich();
    }
  });
  // Kommt die Anmeldung erst nach einer Fehlmeldung des Google-Fensters an, trotzdem abgleichen
  D.beiAnmeldung(() => { statusZeichnen(); abgleich(); });

  // Abgelaufene Anmeldung beim nächsten Tippen irgendwo in der App still erneuern, statt auf „Verbinden“ zu warten.
  // Google öffnet dabei kurz ein Fenster, das sich selbst schließt; Browser erlauben das nur direkt nach einer
  // Berührung. Nur mit gemerktem Konto, mit Netz und höchstens alle zehn Minuten, damit ein Fehlschlag nicht bei
  // jedem Tipp kommt. Nicht auf Knöpfen, die selbst anmelden (data-anmeldung), und nicht in den Einstellungen,
  // wo Abmelden liegt. true = Auffangphase: läuft vor dem eigentlichen Klick, der danach normal weiterwirkt.
  let stillVersucht = 0;
  document.addEventListener('click', e => {
    if (D.gueltig() || !D.kannStillErneuern() || !navigator.onLine || Date.now() - stillVersucht < 10 * 60000) return;
    if (e.target && e.target.closest && e.target.closest('[data-anmeldung]')) return;
    const s = stapel[stapel.length - 1];
    if (s && s.name === 'einstellungen') return;
    stillVersucht = Date.now();
    D.anmelden().then(() => abgleich()).catch(() => statusZeichnen());
  }, true);

  // Ausdrücklich verbinden: immer eine neue Anfrage an Google, auch wenn eine ältere liegen geblieben ist
  async function verbinden() {
    try {
      await D.vorbereiten(KONFIG.clientId, BEREICH);
      await D.anmelden(true);
      await abgleich();
    } catch (e) {
      sync.fehler = e.message;
      statusZeichnen();
    }
  }
  const verbindenKnopf = (text, klasse) => el('button', { class: klasse, onclick: verbinden, 'data-anmeldung': true, text });

  // Statuszeile unten. Ruhig: Ein laufender oder geplanter Abgleich ändert den Text nicht, er zeigt bis zum Ende
  // den letzten Stand. Vorübergehende Fehlschläge bleiben still und werden wiederholt; sichtbar werden sie erst,
  // wenn Antworten seit über einem Tag nur im Gerät liegen. Dauerhafte Fehler (Datei fehlt, unlesbar) zeigt sie
  // gleich, klein und auf Deutsch, weil sie sich nicht von selbst lösen. Sonst meldet sie nur fehlende Verbindung.
  // modus 'leise' (Fragen): nur diese Meldungen und Hinweise, sonst leer.
  const LANGE_MS = 24 * 3600 * 1000;
  function statusZeile(modus = '') {
    const z = el('div', { class: 'status', id: 'status', 'data-modus': modus || null });
    const seit = offenSeit();
    const lange = sync.fehler && seit && Date.now() - Date.parse(seit) > LANGE_MS;
    const erneut = () => el('button', { class: 'verweis', onclick: abgleich, text: 'Erneut' });
    if (!D.gueltig() && !sync.laeuft) z.append(el('span', { text: sync.offen ? 'Neue Antworten liegen nur auf dem Gerät. ' : 'Nicht mit Drive verbunden. ' }), verbindenKnopf('Verbinden', 'verweis'));
    else if (sync.fehler && sync.dauerhaft) z.append(el('span', { text: `Abgleich gestört (${sync.fehler}). ` }), erneut());
    else if (lange) z.append(el('span', { text: `Antworten seit ${datum(K.tagVon(Date.parse(seit)))} nur auf diesem Gerät, Drive nicht erreichbar. ` }), erneut());
    else if (modus !== 'leise') z.append(sync.zeit ? `Abgeglichen ${uhrzeit(sync.zeit)}` : 'Mit Drive verbunden');
    if (sync.hinweis) z.append(el('div', { class: 'rot', text: sync.hinweis }));
    if (sync.kurz) z.append(el('div', { class: 'rot', text: sync.kurz }));
    return z;
  }
  // Kurzer Hinweis für drei Sekunden in der Statuszeile, getrennt von Meldungen des Abgleichs
  let kurzUhr = null;
  function kurzHinweis(text) {
    sync.kurz = text;
    statusZeichnen();
    clearTimeout(kurzUhr);
    kurzUhr = setTimeout(() => { sync.kurz = ''; statusZeichnen(); }, 3000);
  }
  // Nur ersetzen, wenn sich der Inhalt ändert, damit nichts flackert
  function statusZeichnen() {
    const alt = document.getElementById('status');
    if (!alt) return;
    const neu = statusZeile(alt.dataset.modus || '');
    if (neu.innerHTML !== alt.innerHTML) alt.replaceWith(neu);
  }

  // ---------- Bildschirm: Anmeldung ----------
  function bildAnmelden() {
    return [
      el('h1', { text: 'Altfragen' }),
      el('p', { class: 'unter', text: 'Fragen und Lernstand liegen auf deinem Google Drive. Nach der Anmeldung läuft die App auch ohne Netz.' }),
      verbindenKnopf('Mit Google anmelden', 'knopf haupt'),
      sync.laeuft || sync.fehler ? statusZeile() : el('div', { id: 'status' }),
    ];
  }

  // ---------- Bildschirm: Start ----------
  function bildStart() {
    if (!aktivFach) return bildAnmelden();
    const fa = fach();
    const d = fa.daten;
    const f = fa.fortschritt;
    const h = heute();
    const tp = K.tempo(d, f, h);
    const weiter = K.naechstesThema(d, f);
    // Kopf: Name des Fachs, bei mehreren Fächern antippbar (führt zur Fächerliste), rechts das Zahnrad der Einstellungen
    const name = Object.keys(faecher).length > 1
      ? el('button', { class: 'fachwahl', onclick: () => zeige('faecher'), 'aria-label': `${d.name}, Fach wechseln` },
        el('span', { text: d.name }), el('span', { class: 'pfeil', text: '▾' }))
      : el('h1', { text: d.name });
    // Daneben klein „Hunt“: Lernplan über alle Fächer
    const teile = [el('div', { class: 'startkopf' }, name,
      el('button', { class: 'hunt-knopf', onclick: () => zeige('hunt'), text: 'Hunt' }),
      el('button', { class: 'zahnrad', onclick: () => zeige('einstellungen'), 'aria-label': 'Einstellungen', title: 'Einstellungen' }, zahnradBild()))];
    teile.push(el('p', { class: 'unter', text: `Klausur ${datum(d.klausur)} · noch ${tp.bisKlausur} Tage · ${d.klausurInfo}` }));
    teile.push(ringBlock(d, f));

    // Sammlungen als Zahlen: ✗ je falsch, ☆ markiert, antippen startet eine Runde
    teile.push(sammlungsZahlen(K.falschSammlung(d, f), K.markiertSammlung(d, f)));
    // Heute falsch: alle Fragen mit falscher Antwort an diesem Lerntag als eine Runde, nur wenn es welche gibt
    const hf = K.heuteFalsch(d, f, K.lerntag(jetzt()));
    if (hf.length) {
      teile.push(el('button', { class: 'knopf heute', onclick: () => rundeStarten('sammlung', hf.map(x => x.frage.id)), 'aria-label': `Heute falsch: ${hf.length}` },
        el('span', {}, el('span', { class: 'zahl-zeichen falsch', text: '✗' }), ' Heute falsch'),
        el('span', { class: 'heute-zahl', text: String(hf.length) })));
    }

    // Weiter im Plan
    const pk = el('section', { class: 'karte' }, el('h2', { text: 'Weiter im Plan' }));
    if (weiter) {
      const t = weiter.thema;
      const st = weiter.stand;
      pk.append(el('p', {}, el('strong', { text: `${t.rang} · ` }), t.titel, weiter.optional ? el('span', { class: 'unter', text: ' · nur bei Zeit' }) : null));
      pk.append(schritteZeile(st));
      const naechster = !st.meditricks || !st.kern ? 'Zum Thema' : (st.naechste ? `Weiter mit Frage ${st.naechste.nr}` : 'Zum Thema');
      pk.append(knopf(naechster, () => {
        if (st.meditricks && st.kern && st.naechste) themaRunde(t, 'weiter');
        else zeige('thema', { rang: t.rang });
      }, 'haupt'));
    } else {
      // Fächer ohne Probeklausur (etwa ein Testat) gehen direkt zu den Sammlungen
      pk.append(el('p', { text: (d.probeklausuren || []).length ? 'Erster Durchgang fertig. Probeklausur, dann Falsch und Markiert.' : 'Erster Durchgang fertig. Jetzt Falsch und Markiert.' }));
    }
    pk.append(el('p', { class: 'unter klein', text: tp.offen ? `Erster Durchgang bis ${datum(tp.ziel)}: ${tp.offen} Fragen offen, etwa ${tp.proTag} pro Tag` : `Erster Durchgang vollständig` }));
    teile.push(pk);

    // Themen als großes Feld, darunter Marathon (alle Altfragen am Stück, rechts gekreuzt von allen),
    // dann Probeklausur und Ranking nebeneinander
    teile.push(knopf('Themen', () => zeige('themen'), 'gross'));
    const ma = K.marathon(d, f);
    if (ma.gesamt) {
      teile.push(el('button', { class: 'knopf marathon', onclick: marathonStarten, 'aria-label': `Marathon, ${ma.erledigt} von ${ma.gesamt} gekreuzt` },
        el('span', { text: 'Marathon' }),
        el('span', { class: 'marathon-stand', text: (ma.runde > 1 ? `Runde ${ma.runde} · ` : '') + `${ma.erledigt}/${ma.gesamt}` })));
    }
    // Ist eine Probeklausur angehalten, steht das klein unter dem Namen
    const pausiert = (d.probeklausuren || []).length && K.probenOffen(f).length;
    teile.push(el('div', { class: 'raster' },
      el('button', { class: 'knopf', onclick: () => zeige('probe-wahl') }, 'Probeklausur', pausiert ? el('span', { class: 'knopf-unter', text: 'pausiert' }) : null),
      knopf('Ranking', () => zeige('ranking'))));
    teile.push(statusZeile());
    return teile;
  }
  // Zahnrad als SVG (Form aus den Material Icons, Apache 2.0). createElementNS, weil SVG einen eigenen
  // Namensraum braucht; die Farbe kommt über currentColor aus dem Stil des Knopfs
  function zahnradBild() {
    const NS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const p = document.createElementNS(NS, 'path');
    p.setAttribute('fill', 'currentColor');
    p.setAttribute('d', 'M19.14 12.94c.04-.3.06-.61.06-.94 0-.32-.02-.64-.07-.94l2.03-1.58c.18-.14.23-.41.12-.61l-1.92-3.32c-.12-.22-.37-.29-.59-.22l-2.39.96c-.5-.38-1.03-.7-1.62-.94l-.36-2.54c-.04-.24-.24-.41-.48-.41h-3.84c-.24 0-.43.17-.47.41l-.36 2.54c-.59.24-1.13.57-1.62.94l-2.39-.96c-.22-.08-.47 0-.59.22L2.74 8.87c-.12.21-.08.47.12.61l2.03 1.58c-.05.3-.09.63-.09.94s.02.64.07.94l-2.03 1.58c-.18.14-.23.41-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.03.7 1.62.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.47-.41l.36-2.54c.59-.24 1.13-.56 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32c.12-.22.07-.47-.12-.61l-2.01-1.58zM12 15.6c-1.98 0-3.6-1.62-3.6-3.6s1.62-3.6 3.6-3.6 3.6 1.62 3.6 3.6-1.62 3.6-3.6 3.6z');
    svg.append(p);
    return svg;
  }

  // ---------- Ringe wie die Aktivitätsringe bei Apple ----------
  // Außen gekreuzt, innen richtig, je als Anteil der Altfragen des Fachs (ohne M2-Fälle), daneben die Zahlen.
  // Je Ring eine blasse Spur und darüber ein Bogen: stroke-dasharray = Umfang, stroke-dashoffset = der Teil, der
  // fehlt; rotate(-90) lässt ihn oben beginnen. Hat sich ein Anteil seit dem letzten Zeichnen geändert (nach einer
  // Runde, nach einem Abgleich), läuft der Bogen vom alten Stand zum neuen (animate, die Web-Animations-Schnittstelle;
  // fill backwards hält während der Wartezeit den alten Stand). Beim ersten Zeichnen und bei reduzierter Bewegung
  // steht er gleich
  const ringZuletzt = {};
  const RINGE = [{ name: 'Gekreuzt', feld: 'gekreuzt', klasse: 'ring-kreuz', r: 43 }, { name: 'Richtig', feld: 'richtig', klasse: 'ring-richtig', r: 28 }];
  function ringBlock(d, f) {
    const z = K.ringe(d, f);
    const NS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 100 100');
    svg.setAttribute('aria-hidden', 'true');
    const kreis = (r, klasse) => {
      const c = document.createElementNS(NS, 'circle');
      for (const [k, v] of Object.entries({ cx: 50, cy: 50, r, class: klasse })) c.setAttribute(k, v);
      return c;
    };
    const alt = ringZuletzt[aktivFach];
    const neu = {};
    for (const ring of RINGE) {
      const anteil = z.gesamt ? Math.min(1, z[ring.feld] / z.gesamt) : 0;
      const vorher = alt ? alt[ring.feld] : anteil;
      neu[ring.feld] = anteil;
      svg.append(kreis(ring.r, `spur ${ring.klasse}`));
      if (!anteil && !vorher) continue;
      const umfang = 2 * Math.PI * ring.r;
      // Bei 0 ohne runde Enden, sonst bliebe ein Punkt stehen
      const bogen = kreis(ring.r, `bogen ${ring.klasse}` + (anteil ? '' : ' null'));
      bogen.setAttribute('stroke-dasharray', umfang);
      bogen.setAttribute('stroke-dashoffset', umfang * (1 - anteil));
      bogen.setAttribute('transform', 'rotate(-90 50 50)');
      if (vorher !== anteil && !bewegungAus() && bogen.animate) {
        bogen.animate([{ strokeDashoffset: umfang * (1 - vorher) }, { strokeDashoffset: umfang * (1 - anteil) }],
          { duration: 900, delay: 250, easing: 'cubic-bezier(.22, 1, .36, 1)', fill: 'backwards' });
      }
      svg.append(bogen);
    }
    ringZuletzt[aktivFach] = neu;
    const zahlen = el('div', { class: 'ring-zahlen' }, ...RINGE.map(ring => el('div', { class: 'ring-zeile' },
      el('span', { class: 'ring-name ' + ring.klasse, text: ring.name }),
      el('span', { class: 'ring-wert' }, String(z[ring.feld]), el('span', { class: 'ring-von', text: `/${z.gesamt}` })))));
    return el('div', { class: 'ringe', role: 'img', 'aria-label': `${z.gekreuzt} von ${z.gesamt} Altfragen gekreuzt, ${z.richtig} richtig` }, svg, zahlen);
  }

  // ---------- Bildschirm: Fächer ----------
  // Alle Fächer nach Klausurdatum, je Semester, vergangene zuletzt. Antippen wählt das Fach und führt zur Startseite
  function bildFaecher() {
    const h = heute();
    const teile = [kopf('Fächer')];
    const liste = Object.values(faecher).map(x => ({ name: x.daten.name, klausur: x.daten.klausur, fa: x }));
    for (const g of K.faecherGruppen(liste, h)) {
      teile.push(el('h3', { text: g.titel }));
      for (const x of g.faecher) {
        const id = x.fa.daten.fach;
        let beantwortet = 0;
        let gesamt = 0;
        for (const t of x.fa.daten.themen) {
          const st = K.themaStand(t, x.fa.fortschritt);
          beantwortet += st.beantwortet;
          gesamt += st.gesamt;
        }
        const tage = x.klausur ? K.tageZwischen(h, x.klausur) : null;
        const wann = !x.klausur ? '' : `${datum(x.klausur)} · ` + (tage > 0 ? `noch ${tage} Tage` : tage === 0 ? 'heute' : 'vorbei');
        const wert = el('span', { class: 'balken-wert' });
        wert.style.width = `${gesamt ? Math.round(100 * beantwortet / gesamt) : 0}%`;
        teile.push(el('button', {
          class: 'balken' + (id === aktivFach ? ' an' : ''),
          onclick: () => { aktivFach = id; localStorage.setItem('altfragen_fach', aktivFach); zurueck(); },
        },
        el('span', { class: 'balken-name' }, el('strong', { text: x.name })),
        el('span', { class: 'balken-zahl', text: `${wann} · ${beantwortet}/${gesamt} Fragen` }),
        el('span', { class: 'balken-spur' }, wert)));
      }
    }
    teile.push(statusZeile());
    return teile;
  }

  // ---------- Bildschirm: Hunt ----------
  // Oben die Lernwünsche (eigene zum Entfernen, die aus plan.json fest), darunter je Klausurfach die Wochenmarken
  // mit dem Lernstand der App, dann Nachholen, bis Februar, bis zum M2. Antippen eines Themas öffnet es im Fach
  function bildHunt() {
    const teile = [kopf('Hunt')];
    if (plan && plan.routine) teile.push(el('p', { class: 'unter', text: plan.routine }));

    const feld = el('input', { class: 'eingabe', type: 'text', placeholder: 'Lernwunsch notieren', enterkeyhint: 'done', 'aria-label': 'Lernwunsch' });
    feld.addEventListener('keydown', e => { if (e.key === 'Enter') wunschNotieren(feld.value); });
    const wuensche = el('section', { class: 'karte' }, el('h3', { text: 'Lernwünsche' }),
      el('div', { class: 'wunsch-zeile' }, feld, el('button', { class: 'knopf plus', 'aria-label': 'Notieren', onclick: () => wunschNotieren(feld.value), text: '+' })));
    const wl = el('ul', { class: 'hunt-liste' });
    for (const w of (plan && plan.wuensche) || []) wl.append(el('li', { class: 'wunsch' }, eintrag(w)));
    for (const w of K.wuenscheListe(hunt)) {
      wl.append(el('li', { class: 'wunsch' }, el('span', { text: w.text }),
        el('button', { class: 'weg', 'aria-label': `${w.text} entfernen`, onclick: () => wunschLoeschen(w), text: '×' })));
    }
    if (wl.childElementCount) wuensche.append(wl);
    if (sync.huntFehler) wuensche.append(el('p', { class: 'unter klein', text: `Nicht mit Drive abgeglichen (${sync.huntFehler}), die Wünsche bleiben im Gerät` }));
    teile.push(wuensche);

    if (sync.planFehler) teile.push(el('p', { class: 'unter klein', text: `Lernplan nicht von Drive geladen (${sync.planFehler})${plan ? ', es gilt der zuletzt geladene' : ''}` }));
    if (!plan) {
      teile.push(el('p', { class: 'unter', text: 'Lernplan noch nicht geladen, braucht einmal Netz und Verbindung mit Drive.' }));
      teile.push(statusZeile());
      return teile;
    }
    // Wochenmarken: ✓ = jede Frage des Themas einmal beantwortet, sonst beantwortet/gesamt
    const stand = Object.fromEntries(Object.entries(faecher).map(([id, fa]) => [id, { daten: fa.daten, fortschritt: fa.fortschritt }]));
    for (const g of K.huntWochen(plan, stand, heute())) {
      const k = el('section', { class: 'karte' }, el('h3', { text: `${g.name} · Klausur ${datum(g.klausur)}` }));
      for (const w of g.wochen) {
        k.append(el('p', { class: 'marke' + (w.ueberfaellig ? ' rot' : ''), text: `bis ${datum(w.bis)}` + (w.ueberfaellig ? ' · überfällig' : '') + (w.erledigt ? ' · erledigt' : '') }));
        // Fächer mit Blöcken: Wechselt der Block, kommt seine Überschrift und eine neue Liste darunter. Fächer ohne
        // Blöcke (t.block ist null) bekommen eine Liste ohne Überschrift
        let ul = null;
        let block = null;
        const neueListe = () => { ul = el('ul', { class: 'hunt-liste' }); k.append(ul); };
        for (const t of w.themen) {
          if (!ul || t.block !== block) {
            block = t.block;
            if (block) k.append(el('h4', { class: 'hunt-block', text: block }));
            neueListe();
          }
          ul.append(el('li', {}, el('button', {
            class: 'hunt-thema' + (t.fertig ? ' durch' : ''),
            onclick: () => { aktivFach = g.fach; localStorage.setItem('altfragen_fach', g.fach); zeige('thema', { rang: t.rang }); },
          }, el('span', { class: 'hunt-stand', text: t.fertig ? '✓' : `${t.beantwortet}/${t.gesamt}` }), el('span', { text: `${t.rang} · ${t.titel}` }))));
        }
        // Extras (Fälle, Probeklausur) unter das letzte Thema, bei einer Woche ohne Themen in eine eigene Liste
        if (w.extra.length && !ul) neueListe();
        for (const x of w.extra) ul.append(el('li', { class: 'hunt-extra' }, eintrag(x)));
      }
      if (g.hinweis) k.append(el('p', { class: 'unter klein', text: g.hinweis }));
      teile.push(k);
    }
    // Kurze Listen; bisFebruar trägt je Eintrag {wann, was}
    const liste = (titel, eintraege, hinweis = null) => {
      if (!eintraege || !eintraege.length) return null;
      const ul = el('ul', { class: 'hunt-liste punkte' }, ...eintraege.map(x => el('li', {}, x.wann ? el('span', {}, el('strong', { text: x.wann + ' ' }), mdZeile(x.was)) : eintrag(x))));
      return el('section', { class: 'karte' }, el('h3', { text: titel }), hinweis ? el('p', { class: 'unter klein', text: hinweis }) : null, ul);
    };
    teile.push(liste('Nachholen, nebenher', plan.nachholen, plan.nachholenHinweis));
    teile.push(liste('Bis Februar', plan.bisFebruar));
    teile.push(liste('Bis zum M2', plan.bisM2));
    teile.push(statusZeile());
    return teile;
  }
  // Ein Eintrag aus plan.json: Text mit **fett**, oder {text, link} mit kleinem Verweis (nur https-Adressen)
  function eintrag(x) {
    if (typeof x === 'string') return mdZeile(x);
    const link = x && /^https:\/\//.test(x.link || '') ? el('a', { class: 'verweis', href: x.link, target: '_blank', rel: 'noopener', text: ' öffnen' }) : null;
    return el('span', {}, mdZeile(x ? x.text : ''), link);
  }

  // M2-Punkte auf der AMBOSS-Skala 0–5: wert gefüllte, aufgefüllt auf mindestens drei Stellen mit gedämpften leeren.
  // Die Punkte sind die Zahl, keine Ziffer daneben
  const m2Punkte = wert => ['●'.repeat(wert), el('span', { class: 'm2-leer', text: '○'.repeat(Math.max(0, 3 - wert)) })];
  // Name eines Werts für Legende und Thema; ab 3 „sehr oft“, die Einschätzung „kein M2“ (Feld kein) geht vor
  const M2_NAMEN = ['selten', 'manchmal', 'oft', 'sehr oft'];
  const m2Name = m => (m.kein ? 'kein M2' : M2_NAMEN[Math.min(m.wert, 3)]);
  const m2Geschaetzt = m => m.quelle === 'Einschätzung';

  // M2-Marke eines Themas, ohne Angabe null. Wert 0 ganz grau, geschätzte Werte (kein AMBOSS-Kapitel) blasser.
  // Name und Grund stehen als title, im Thema als eigene Zeile
  function m2Marke(t) {
    if (!t.m2) return null;
    const m = t.m2;
    const klasse = 'm2-marke' + (m.wert ? '' : ' kein') + (m2Geschaetzt(m) ? ' geschaetzt' : '');
    return el('span', { class: klasse, title: [m2Name(m), m.warum].filter(Boolean).join(' · ') }, ...m2Punkte(m.wert));
  }

  // AMBOSS-Kapitel als kleiner Link in einem neuen Tab; ohne gültige ID (ältere Daten) nur der Name als Text.
  // noopener: Die neue Seite bekommt keinen Zugriff auf die App; noreferrer: AMBOSS erfährt nicht, woher der Aufruf kommt.
  // Stoff des M2 (Feld m2) weiß, der Rest grau; ohne das Feld (ältere Daten) Farbe des Texts drumherum
  function ambossLink(k) {
    const adresse = K.ambossAdresse(k.id);
    if (!adresse) return k.titel;
    const stufe = k.m2 === true ? ' im-m2' : k.m2 === false ? ' nicht-m2' : '';
    const titel = { ' im-m2': 'Stoff des M2', ' nicht-m2': 'nicht im M2-Katalog' }[stufe];
    return el('a', { class: 'amboss-link' + stufe, href: adresse, target: '_blank', rel: 'noopener noreferrer', title: titel, text: k.titel });
  }
  // Kapitel eines Themas mit gültiger AMBOSS-ID, höchster IMPPact zuerst wie in den Daten, danach Kapitel ohne
  // IMPPact (links, nur bei geschätztem Wert)
  const ambossKapitel = t => [...((t.m2 && t.m2.kapitel) || []), ...((t.m2 && t.m2.links) || [])].filter(k => K.ambossAdresse(k.id));

  // Zeile im Thema und im Blueprint-Klappfeld: Punkte und Name, dazu die AMBOSS-Kapitel (ab zwei je mit eigenen
  // Punkten) oder bei geschätzten Werten der Grund. Kapitelnamen mit ID sind Links zum Artikel; bei genau einem
  // Kapitel steht statt des Grunds (dort derselbe Name) der Link
  function m2Zeile(t) {
    const m = t.m2;
    const teile = [m2Marke(t), ` ${m2Name(m)}`];
    const kapitel = m.kapitel || [];
    if (kapitel.length > 1) {
      for (const k of kapitel) teile.push(' · ', ambossLink(k), ' ', el('span', { class: 'm2-marke' + (k.wert ? '' : ' kein') }, ...m2Punkte(k.wert)));
    } else if (kapitel.length === 1 && K.ambossAdresse(kapitel[0].id)) {
      teile.push(' · ', ambossLink(kapitel[0]));
    } else if (m.warum) {
      teile.push(` · ${m2Geschaetzt(m) ? 'geschätzt, ' : ''}${m.warum}`);
    }
    // Kapitel ohne IMPPact bei geschätztem Wert: nur Links, ohne Punkte. filter wirft Einträge ohne gültige ID raus
    for (const k of (m.links || []).filter(k => K.ambossAdresse(k.id))) teile.push(' · ', ambossLink(k));
    return el('p', { class: 'unter klein0 m2-zeile' }, ...teile);
  }

  // Legende unter Themenliste und Ranking, nur wenn Themen des Fachs Punkte haben; „blass“ und „kein M2“ nur, wenn
  // es solche Themen gibt
  function m2Legende(themen) {
    const marken = themen.filter(t => t.m2).map(t => t.m2);
    if (!marken.length) return null;
    const punkte = (w, klasse = '') => el('span', { class: 'm2-marke' + klasse }, ...m2Punkte(w));
    const teile = ['M2 nach AMBOSS: ', punkte(0, ' kein'), ' selten · ', punkte(1), ' manchmal · ', punkte(2), ' oft · ',
      punkte(3), ' bis ', punkte(5), ' sehr oft'];
    if (marken.some(m2Geschaetzt)) teile.push(' · ', punkte(1, ' geschaetzt'), ' geschätzt, kein AMBOSS-Kapitel');
    if (marken.some(m => m.kein)) teile.push(' · ', punkte(0, ' kein'), ' kein M2');
    // Farben der Kapitelnamen nur erklären, wenn die Daten die Kennzeichnung tragen
    if (marken.some(m => [...(m.kapitel || []), ...(m.links || [])].some(k => typeof k.m2 === 'boolean'))) {
      teile.push(el('br'), 'AMBOSS-Kapitel: ', el('span', { class: 'im-m2', text: 'weiß' }), ' im M2 (IMPP-Katalog), ',
        el('span', { class: 'nicht-m2', text: 'grau' }), ' nicht');
    }
    return el('p', { class: 'unter klein m2-legende' }, ...teile);
  }

  // Klappfeld M2: je Abschnitt ein fetter Titel, darunter die kräftig markierten Punkte, dann die blassen in Grau
  function m2Feld(abschnitte) {
    return el('div', {}, ...abschnitte.map(a => el('div', { class: 'm2-abschnitt' },
      a.titel ? el('strong', { text: a.titel }) : null,
      el('ul', {}, ...a.stark.map(p => el('li', {}, mdZeile(p))), ...a.blass.map(p => el('li', { class: 'm2-blass' }, mdZeile(p)))))));
  }

  // ---------- Bildschirm: Ranking ----------
  // Kleine Fassung der Ranking-Tabelle: Rang, Thema, erwartete Fragen, kumulierter Anteil, Trend, Haken.
  // Der Haken ist ein Schritt je Thema ("ranking") und wird wie Meditricks und Kern mit Drive abgeglichen.
  const TREND = { steigend: '↑', fallend: '↓', stabil: '→' };
  function bildRanking() {
    const fa = fach();
    const d = fa.daten;
    const zeilen = K.rankingZeilen(d, fa.fortschritt);
    // Zahl mit Komma und mindestens einer Nachkommastelle wie in der Ranking-Tabelle: 2 → „2,0“, 1.9 → „1,9“
    const komma = z => z.toLocaleString('de-DE', { minimumFractionDigits: 1, maximumFractionDigits: 2 });
    const teile = [kopf(d.name + ': Ranking')];
    const haken = zeilen.filter(z => z.abgehakt);
    const von = (zeilen.find(z => z.von) || {}).von;
    // Summe der erwarteten Fragen aller abgehakten Themen, auf eine Nachkommastelle gerundet
    const erw = Math.round(10 * haken.reduce((s, z) => s + (z.erwartet || 0), 0)) / 10;
    teile.push(el('p', { class: 'unter', text: `${haken.length} von ${zeilen.length} abgehakt` + (von ? ` · zusammen ${komma(erw)} von ${von} erwarteten Fragen` : '') }));
    const th = (text, klasse = '') => el('th', { class: klasse, text });
    const kopfzeile = el('tr', {}, th('#', 'nr'), th('Thema', 't'), th('erw.'), th('kum.'), th(''), th(''));
    const rumpf = el('tbody');
    let stufe;
    for (const z of zeilen) {
      // Zwischenzeile, sobald die Stufe wechselt (A, B, C); Fächer ohne Stufen haben keine
      if (z.stufe && z.stufe !== stufe) {
        stufe = z.stufe;
        rumpf.append(el('tr', { class: 'stufe' }, el('td', { colspan: 6, text: `Stufe ${stufe}` + (stufe === 'C' ? ' · nur bei Zeit' : '') })));
      }
      const umschalten = () => {
        K.schrittSetzen(fach().fortschritt, z.rang, 'ranking', z.abgehakt ? null : 'ja', jetzt());
        lokalSpeichern(aktivFach);
        abgleichPlanen();
        frisch = 'haken:' + z.rang;
        zeige('ranking', {}, true, true);
      };
      rumpf.append(el('tr', { class: z.abgehakt ? 'ab' : '' },
        el('td', { class: 'nr', text: String(z.rang) }),
        el('td', { class: 't' }, el('button', { class: 'thema-knopf', onclick: () => zeige('thema', { rang: z.rang }), text: z.titel }),
          m2Marke(fach().ix.themen.get(z.rang) || {})),
        el('td', { text: z.erwartet === null ? '–' : komma(z.erwartet) }),
        el('td', { text: z.kumuliert === null ? '–' : `${z.kumuliert} %` }),
        el('td', { class: 'trend', title: z.trend || '', text: TREND[z.trend] || '' }),
        el('td', { class: 'h' }, el('button', { class: 'haken' + (z.abgehakt ? ' an' : '') + (frisch === 'haken:' + z.rang ? ' frisch' : ''), onclick: umschalten, 'aria-pressed': z.abgehakt ? 'true' : 'false', 'aria-label': `${z.titel} abhaken` },
          el('span', { class: 'kasten', text: z.abgehakt ? '✓' : '' })))));
    }
    teile.push(el('div', { class: 'tabelle-rang' }, el('table', { class: 'rang' }, el('thead', {}, kopfzeile), rumpf)));
    teile.push(m2Legende(d.themen));
    teile.push(statusZeile());
    return teile;
  }

  // ---------- Bildschirm: Vorlesung gegen Altfragen ----------
  // Abgleich der Vorlesungsfolien des Semesters mit den Themen (Feld vorlesung der Fragendatei), nur zum Lesen: oben
  // das Urteil, dann die Themen, die keine Vorlesung behandelt, dann je Vorlesung ein Klappfeld mit Abdeckung, ihren
  // Themen und dem, was nur die Vorlesung bringt. Berührt weder Fortschritt noch Plan, Ringe oder Hunt.
  // Welche Klappfelder offen sind, steht im Eintrag des Stapels (param.offen): Nach einem Thema und zurück sind sie
  // wieder offen, und die gemerkte Höhe passt
  function bildVorlesung(param) {
    const fa = fach();
    const v = fa.daten.vorlesung;
    if (!v) return bildStart();
    const offen = new Set(param.offen || []);
    const thema = r => fa.ix.themen.get(r);
    // Daten, die nicht durch bauen.py liefen, sollen die Seite nicht abbrechen: Listen nur, wenn es Listen sind,
    // Einträge nur als Objekt bzw. Text, Ränge nur, wenn es das Thema im Fach gibt
    const reihe = x => (Array.isArray(x) ? x : []);
    const teile = [kopf(fa.daten.name + ': Vorlesung')];
    // Urteil: eine Zeile je Absatz, klein und grau; /\S/ = mindestens ein Zeichen, das kein Leerraum ist
    teile.push(el('div', { class: 'vl-urteil' }, ...String(v.urteil || '').split('\n').filter(z => /\S/.test(z))
      .map(z => el('p', { class: 'unter klein0', text: z }))));

    // Themen ohne Vorlesung als Tabelle wie im Ranking: Rang, Titel zum Antippen, M2-Punkte
    const nur = reihe(v.nurAltfragen).map(r => thema(r)).filter(Boolean);
    teile.push(el('h3', { class: 'abschnitt', text: `Nur in Altfragen · ${nur.length}` }));
    if (nur.length) {
      teile.push(el('div', { class: 'tabelle-rang' }, el('table', { class: 'rang' }, el('tbody', {}, ...nur.map(t => el('tr', {},
        el('td', { class: 'nr', text: String(t.rang) }),
        el('td', { class: 't' }, el('button', { class: 'thema-knopf', onclick: () => zeige('thema', { rang: t.rang }), text: t.titel }), m2Marke(t))))))));
    } else {
      teile.push(el('p', { class: 'unter klein0', text: 'Jedes Thema kommt in einer Vorlesung vor.' }));
    }

    // Je Vorlesung ein Klappfeld. Im Kopf Titel und rechts die Abdeckung (wie viel der Vorlesung die Altfragen abdecken;
    // steht vorn, damit sie rechts in der ersten Zeile sitzt), darunter die Ränge ihrer Themen als kleine Knöpfe.
    // preventDefault: Ein Tipp auf einen Rang öffnet nur das Thema und klappt das Feld nicht nebenbei auf oder zu
    const liste = reihe(v.vorlesungen).filter(x => x && typeof x === 'object');
    teile.push(el('h3', { class: 'abschnitt', text: `Vorlesungen · ${liste.length}` }),
      el('p', { class: 'unter klein0', text: 'Rechts: wie viel davon die Altfragen abdecken. Aufgeklappt: was nur die Vorlesung bringt.' }));
    liste.forEach((x, i) => {
      const raenge = reihe(x.themen).filter(r => thema(r));
      const neu = reihe(x.neu).filter(s => typeof s === 'string');
      // toggle meldet Auf- und Zuklappen; [...offen] macht aus der Menge eine Liste für den Eintrag im Stapel
      teile.push(el('details', {
        class: 'mehr kernfakt vl', open: offen.has(i),
        ontoggle: e => { if (e.currentTarget.open) offen.add(i); else offen.delete(i); param.offen = [...offen]; },
      },
      el('summary', {},
        el('span', { class: 'vl-abdeckung ' + x.abdeckung, text: x.abdeckung }),
        el('span', { class: 'vl-titel', text: String(x.titel || '') }),
        raenge.length ? el('span', { class: 'vl-themen' }, ...raenge.map(r => el('button', {
          class: 'vl-rang', title: thema(r).titel, 'aria-label': `Thema ${r}: ${thema(r).titel}`, text: String(r),
          onclick: e => { e.preventDefault(); zeige('thema', { rang: r }); },
        }))) : null),
      neu.length ? el('ul', { class: 'vl-neu' }, ...neu.map(s => el('li', {}, mdZeile(s))))
        : el('p', { class: 'unter klein0', text: 'Nichts, was die Altfragen nicht schon abdecken.' })));
    });
    teile.push(statusZeile());
    return teile;
  }

  // Zwei Knöpfe mit Zahl: ✗ = Fragen, die je falsch waren, ☆ = Fragen mit Stern. Antippen startet eine Runde mit den
  // ersten Einträgen der Sammlung, höchstens so vielen wie eingestellt; bei 0 bleibt der Knopf blass und tut nichts
  // Mit Thema t: die ganze Sammlung des Themas in dessen Reihenfolge (themaRunde)
  function sammlungsZahlen(falsch, markiert, t = null) {
    const zahl = (zeichen, klasse, liste, name, wie) => el('button', {
      class: 'knopf zahl' + (liste.length ? '' : ' aus'), 'aria-label': `${name}: ${liste.length}`, title: name,
      onclick: () => {
        if (!liste.length) return;
        if (t) themaRunde(t, wie);
        else rundeStarten('sammlung', liste.slice(0, einstellungen.rundeGroesse).map(x => x.frage.id));
      },
    }, el('span', { class: 'zahl-zeichen ' + klasse, text: zeichen }), ` ${liste.length}`);
    return el('div', { class: 'leiste' }, zahl('✗', 'falsch', falsch, 'Je falsch', 'falsch'), zahl('☆', 'markiert', markiert, 'Markiert', 'markiert'));
  }

  function schritteZeile(st) {
    const chip = (an, text) => el('span', { class: 'chip' + (an ? ' an' : '') , text: (an ? '✓ ' : '') + text });
    return el('div', { class: 'chips' },
      chip(!!st.meditricks, st.meditricks === 'keins' ? 'kein Meditricks' : 'Meditricks'),
      chip(!!st.kern, 'Kern'),
      chip(st.beantwortet === st.gesamt, `Fragen ${st.beantwortet}/${st.gesamt}`));
  }

  // ---------- Bildschirm: Themen ----------
  function bildThemen() {
    const fa = fach();
    const d = fa.daten;
    const teile = [kopf(d.name + ': Themen')];
    let block = undefined;
    let optional = false;
    for (const p of K.planListe(d)) {
      const t = p.thema;
      if (p.optional && !optional) { optional = true; teile.push(el('h3', { text: 'Stufe C, nur bei Zeit' })); }
      if (!p.optional && d.plan === 'block-stufe' && t.block !== block) {
        block = t.block;
        teile.push(el('h3', { text: K.blockTitel(d, block) }));
      }
      const st = K.themaStand(t, fa.fortschritt);
      const anteil = st.gesamt ? st.beantwortet / st.gesamt : 0;
      const info = [`${st.beantwortet}/${st.gesamt}`];
      if (st.beantwortet) info.push(`${Math.round(100 * st.richtig / st.beantwortet)} % richtig`);
      // Breite über das style-Objekt: Die CSP der Seite verbietet style-Attribute im Markup
      const wert = el('span', { class: 'balken-wert' });
      wert.style.width = `${Math.round(anteil * 100)}%`;
      teile.push(el('button', { class: 'balken' + (st.fertig ? ' fertig' : ''), onclick: () => zeige('thema', { rang: t.rang }) },
        el('span', { class: 'balken-name' }, el('strong', { text: `${t.rang} ` }), t.titel, t.stufe ? el('span', { class: 'unter', text: ` · ${t.stufe}` }) : null, m2Marke(t)),
        el('span', { class: 'balken-zahl', text: info.join(' · ') }),
        el('span', { class: 'balken-spur' }, wert)));
    }
    teile.push(m2Legende([...d.themen, ...(d.ohneAltfrage || [])]));
    teile.push(...ohneAltfrage(d));
    // Ganz unten und leise: Vorlesung gegen Altfragen, nur wenn die Fragendatei den Abgleich enthält
    if (d.vorlesung) teile.push(el('button', { class: 'vorlesung-knopf', onclick: () => zeige('vorlesung'), text: 'Vorlesung ›' }));
    teile.push(statusZeile());
    return teile;
  }

  // Kernfakten zu Blueprint-Themen ohne Altfrage, am Ende der Themenliste: je Gruppe eine Überschrift, je Thema ein
  // Klappfeld. Nur Lesestoff, ohne Fragen und ohne Lernstand. Fehlt das Feld (andere Fächer), bleibt die Liste leer
  function ohneAltfrage(d) {
    const liste = d.ohneAltfrage || [];
    if (!liste.length) return [];
    const teile = [el('h3', { class: 'abschnitt', text: `Ohne Altfrage · ${liste.length} Blueprint-Themen` }),
      el('p', { class: 'unter klein', text: 'Nur Kernfakten, nach M2 und IMPP geordnet. Erst wenn die Altfragen sitzen.' })];
    let gruppe;
    for (const t of liste) {
      if (t.gruppe && t.gruppe !== gruppe) { gruppe = t.gruppe; teile.push(el('div', { class: 'marke', text: gruppe })); }
      teile.push(kernfaktFeld(t, t.titel, 'mehr kernfakt'));
    }
    return teile;
  }

  // Klappfeld mit den Kernfakten eines Blueprint-Themas. Mit M2-Marke stehen die Punkte hinter dem Titel und
  // aufgeklappt zuerst die Zeile mit Kapiteln oder Grund
  function kernfaktFeld(t, titel, klasse) {
    return el('details', { class: klasse }, el('summary', {}, titel, m2Marke(t)), t.m2 ? m2Zeile(t) : null, md(t.kern));
  }

  function kopf(titel) {
    return el('div', { class: 'kopf' }, el('button', { class: 'zurueck', onclick: zurueck, 'aria-label': 'Zurück', text: '‹' }), el('h2', { text: titel }));
  }

  // ---------- Bildschirm: Thema ----------
  function bildThema({ rang }) {
    const fa = fach();
    const t = fa.ix.themen.get(rang);
    if (!t) return bildStart();
    const f = fa.fortschritt;
    const st = K.themaStand(t, f);
    // Den Fortschritt erst beim Tippen holen: Ein Abgleich im Hintergrund kann ihn inzwischen ersetzt haben
    const setze = (feld, wert) => { K.schrittSetzen(fach().fortschritt, rang, feld, wert, jetzt()); lokalSpeichern(aktivFach); abgleichPlanen(); frisch = 'schritt:' + feld; zeige('thema', { rang }, true, true); };
    // „Gesehen“ und „Gelesen“ tauchen nach dem Tippen sanft auf
    const erledigt = (feld, text) => el('p', { class: 'gruen' + (frisch === 'schritt:' + feld ? ' frisch' : ''), text });
    const teile = [kopf(`${t.rang} · ${t.titel}`)];
    teile.push(el('p', { class: 'unter', text: [t.stufe ? `Stufe ${t.stufe}` : null, t.meta].filter(Boolean).join(' · ') }));
    if (t.m2) teile.push(m2Zeile(t));
    teile.push(schritteZeile(st));

    // 1 Meditricks: passende Videos als Links, Videos nur am Rand des Themas eingeklappt darunter
    teile.push(el('section', { class: 'karte' }, el('h3', { text: '1 · Meditricks zum Thema, ganz' }),
      ...meditricksListe(t),
      st.meditricks
        ? el('div', { class: 'leiste' }, erledigt('meditricks', st.meditricks === 'keins' ? 'Gibt es nicht' : 'Gesehen'), knopf('Zurücksetzen', () => setze('meditricks', null), 'leise'))
        : el('div', { class: 'leiste' }, knopf('Gesehen', () => setze('meditricks', 'ja')), knopf('Gibt es nicht', () => setze('meditricks', 'keins')))));

    // 2 Kern
    const kern = kernKarte(t, '2 · Kern');
    kern.append(st.kern
      ? el('div', { class: 'leiste' }, erledigt('kern', 'Gelesen'), knopf('Zurücksetzen', () => setze('kern', null), 'leise'))
      : knopf('Kern gelesen', () => setze('kern', 'ja')));
    teile.push(kern);

    // 3 Fragen
    const fr = el('section', { class: 'karte' }, el('h3', { text: `3 · Fragen: ${st.beantwortet} von ${st.gesamt}` }));
    if (st.naechste) fr.append(knopf(st.beantwortet ? `Weiter mit Frage ${st.naechste.nr}` : 'Fragen starten', () => themaRunde(t, 'weiter'), 'haupt'));
    // Die Sammlungen der Startseite, auf dieses Thema beschränkt
    const falsch = sammlungImThema(fa, t, 'falsch');
    const markiert = sammlungImThema(fa, t, 'markiert');
    if (falsch.length || markiert.length) fr.append(sammlungsZahlen(falsch, markiert, t));
    if (st.beantwortet) fr.append(knopf('Alle von vorn', () => themaRunde(t, 'alle'), 'leise'));
    fr.append(el('p', { class: 'unter klein', text: 'Danach, wo es noch hakt: der passende Amboss-Abschnitt.' }));
    const ls = lernskriptId();
    if (ls) fr.append(el('a', { class: 'verweis klein', href: `https://docs.google.com/document/d/${encodeURIComponent(ls)}/edit?rtpof=true`, target: '_blank', rel: 'noopener', text: 'Lernskript in Google Docs öffnen' }));
    teile.push(fr);
    teile.push(statusZeile());
    return teile;
  }

  // Meditricks-Videos eines Themas aus den Fragendaten: sichere als Liste, Videos mit nur Randbezug in einem
  // Klappfeld. Jede Zeile öffnet das Video in einem neuen Tab, rechts ✓ (laut Meditricks gesehen) und die Minuten.
  // Ohne Video ein Satz, aber nur, wenn die Daten eine Zuordnung tragen (meditricksStand), sonst nichts
  function meditricksListe(t) {
    const videos = (t.meditricks || []).filter(v => K.meditricksAdresse(v.slug));
    const zeile = v => el('a', { class: 'mt-video', href: K.meditricksAdresse(v.slug), target: '_blank', rel: 'noopener noreferrer' },
      el('span', { class: 'mt-titel', text: v.titel + (v.alt ? ' · ältere Fassung' : '') }),
      el('span', { class: 'mt-info' }, v.gesehen ? el('span', { class: 'mt-ok', text: '✓ ' }) : null, v.min ? `${v.min} min` : ''));
    const sicher = videos.filter(v => !v.rand);
    const rand = videos.filter(v => v.rand);
    const teile = [];
    if (sicher.length) teile.push(el('div', { class: 'mt-liste' }, ...sicher.map(zeile)));
    if (rand.length) teile.push(el('details', { class: 'mehr' }, el('summary', { text: `${sicher.length ? 'Am Rand' : 'Nur am Rand'} (${rand.length})` }), el('div', { class: 'mt-liste' }, ...rand.map(zeile))));
    // Datum der Zuordnung, nur in der Form JJJJ-MM-TT
    const stand = /^\d{4}-\d{2}-\d{2}$/.test(fach().daten.meditricksStand || '') ? fach().daten.meditricksStand : null;
    if (!videos.length && stand) teile.push(el('p', { class: 'unter klein', text: 'Kein passendes Video bei Meditricks.' }));
    // Stand als Tag.Monat. aus JJJJ-MM-TT, nur wenn ein ✓ zu sehen ist
    if (videos.some(v => v.gesehen) && stand) teile.push(el('p', { class: 'unter klein0', text: `✓ gesehen laut Meditricks, Stand ${stand.slice(8, 10)}.${stand.slice(5, 7)}.` }));
    return teile;
  }

  // Kern eines Themas als Karte: Kerntext, Falle, Tabellen, Unterthemen, So wurde gefragt, M2, Blueprint.
  // Im Thema mit dem Knopf „Kern gelesen“ darunter, hinter „Kern ›“ an einer gelösten Frage ohne
  function kernKarte(t, titel) {
    const kern = el('section', { class: 'karte' }, el('h3', { text: titel }), md(t.kern));
    if (t.falle) kern.append(el('p', {}, el('strong', { text: 'Falle: ' }), mdZeile(t.falle)));
    if (t.tabellen) kern.append(md(t.tabellen));
    // Nur Unterthemen mit eigenem Text: Ein Titel ohne Text gliedert im Lernskript nur die Fragen
    // und ergäbe ein leeres Klappfeld. /\S/ = mindestens ein Zeichen, das kein Leerraum ist
    const mitText = (t.abschnitte || []).filter(a => /\S/.test(a.text || ''));
    for (const a of mitText) kern.append(el('details', { class: 'mehr' }, el('summary', { text: a.titel }), md(a.text)));
    if (t.gefragt && t.gefragt.length) kern.append(el('details', { class: 'mehr' }, el('summary', { text: 'So wurde gefragt' }), md(t.gefragt.map(g => (/^\s*[-*] /.test(g) ? g : '- ' + g)).join('\n'))));
    // Was das M2 zu diesem Thema zusätzlich prüft, nur bei Themen mit Klappfeld in der M2-Datei
    if (t.m2kern) kern.append(el('details', { class: 'mehr m2' }, el('summary', { text: 'M2' }), m2Feld(t.m2kern)));
    // Blueprint-Kernfakten, die zu diesem Thema gehören: freiwilliger Lesestoff, berührt weder Plan noch Lernstand
    for (const b of t.blueprint || []) kern.append(kernfaktFeld(b, `Aus dem Blueprint · ${b.titel}`, 'mehr'));
    return kern;
  }

  // ---------- Bildschirm: Kern zu einer Frage ----------
  // Über „Kern ›“ unter jeder gelösten Frage; ‹ und die Zurück-Geste führen zurück zur Frage
  function bildKern({ rang }) {
    const t = fach().ix.themen.get(rang);
    if (!t) return bildStart();
    return [kopf(`${t.rang} · ${t.titel}`), kernKarte(t, 'Kern'), statusZeile()];
  }
  const kernKnopf = t => el('button', { class: 'kern-knopf', onclick: () => zeige('kern', { rang: t.rang }), text: 'Kern ›' });
  // Unter jeder gelösten Frage: „Kern ›“, darunter klein die AMBOSS-Kapitel des Themas als Links. Die Zeile ist vom
  // Wischen ausgenommen (Klasse amboss, siehe pointerdown), und ein Tipp nach einer Bewegung öffnet keinen Link
  // („Schutz der AMBOSS-Links“ bei den Wischgesten). flatMap hängt die Listen je Kapitel aneinander: Trenner, dann Link
  function kernZeile(t) {
    const kapitel = ambossKapitel(t);
    return [kernKnopf(t), kapitel.length ? el('p', { class: 'amboss' }, el('span', { class: 'amboss-name', text: 'AMBOSS' }),
      ...kapitel.flatMap((k, i) => [i ? ' · ' : ' ', ambossLink(k)])) : null];
  }

  function lernskriptId() {
    const fk = konfig && konfig.faecher.find(x => x.id === aktivFach);
    return fk ? fk.lernskript : null;
  }

  // ---------- Fragerunden ----------
  // runde = {art, liste: [Frage-IDs], pos, versuch: {id: Versuch-ID}, wahl: {id: [Texte]}, mischen, probe}
  function themaRunde(t, wie) {
    const fa = fach();
    const qs = t.fragen.filter(q => q.typ !== 'fragment' || wie === 'alle' || wie === 'weiter');
    let liste = qs;
    let pos = 0;
    if (wie === 'weiter') {
      // Erste offene Frage, die zählt (K.zaehlt: keine Bruchstücke, keine M2-Fälle); findIndex gibt -1, wenn keine
      const i = qs.findIndex(q => K.zaehlt(q) && !K.beantwortet(q, fa.fortschritt.versuche[q.id]));
      pos = Math.max(0, i);
    }
    if (wie === 'falsch' || wie === 'markiert') {
      // Sammlung dieses Themas in Reihenfolge des Themas; Markiert auch mit Bruchstücken, die einen Stern haben
      const drin = new Set(sammlungImThema(fa, t, wie).map(x => x.frage.id));
      liste = t.fragen.filter(q => drin.has(q.id));
    }
    rundeStarten(wie === 'falsch' || wie === 'markiert' ? 'sammlung' : 'thema', liste.map(q => q.id), pos, t.rang);
  }
  function sammlungImThema(fa, t, welche) {
    const s = welche === 'falsch' ? K.falschSammlung(fa.daten, fa.fortschritt) : K.markiertSammlung(fa.daten, fa.fortschritt);
    return s.filter(x => x.thema.rang === t.rang);
  }

  // Marathon: die in dieser Runde noch nicht gekreuzten Fragen des Fachs in Marathon-Reihenfolge (K.marathon).
  // Die Stelle ergibt sich aus dem Lernstand, deshalb geht es nach jeder Pause bei der ersten offenen weiter.
  // Optionen wie im Thema in der Reihenfolge des Lernskripts, ab Runde 2 neu gemischt
  function marathonStarten() {
    const ma = K.marathon(fach().daten, fach().fortschritt);
    rundeStarten('marathon', ma.offen.map(x => x.frage.id), 0, null,
      { runde: ma.runde, erledigt: ma.erledigt, gesamt: ma.gesamt, ohneHerkunft: ma.ohneHerkunft });
  }

  // runde = {art, liste, pos, rang, versuch, auswahl, aufgedeckt, samen, gruende, mischen, probe, marathon, zumEnde}.
  // zumEnde: Runde aus dem Ende einer Runde heraus (falsche Fragen ansehen), „Fertig“ führt dorthin zurück.
  // gruende: je Frage-ID true, wenn „Alle Gründe“ aufgeklappt ist (nur im Speicher, nicht im Lernstand)
  function neueRunde(art, liste, pos = 0, rang = null, marathon = null) {
    const mischen = art === 'marathon' ? marathon.runde > 1 : art !== 'thema';
    return { art, liste, pos, rang, versuch: {}, auswahl: {}, aufgedeckt: {}, samen: {}, gruende: {}, mischen, probe: null, marathon, zumEnde: false };
  }
  function rundeStarten(art, liste, pos = 0, rang = null, marathon = null) {
    if (!liste.length) return;
    runde = neueRunde(art, liste, pos, rang, marathon);
    // Runde eines Themas, etwa von der Startseite aus: Das Thema kommt ungezeichnet in den Verlauf darunter,
    // damit ‹ und die Zurück-Geste des Handys aus den Fragen direkt dorthin führen. Nicht vom Ende des Themas aus
    const oben = stapel[stapel.length - 1];
    if (rang && !(oben && (oben.name === 'thema' || oben.name === 'runde-ende') && oben.param.rang === rang)) {
      hoeheMerken();
      stapel.push({ name: 'thema', param: { rang }, verdeckt: true });
      history.pushState({ n: stapel.length }, '');
    }
    zeige('frage');
  }

  // Startwert fürs Mischen je Frage einmal pro Runde festlegen, damit sich die Reihenfolge nach dem Antworten nicht
  // ändert. In der Probeklausur der Name wie bis 1.23, so sehen alte Durchgänge aus wie damals
  function optionenFuer(q) {
    if (!runde.mischen) return q.optionen;
    if (!(q.id in runde.samen)) runde.samen[q.id] = runde.probe ? durchgang().name : String(K.gueltige(fach().fortschritt.versuche[q.id]).length);
    return K.mischen(q.optionen, `${q.id}:${runde.samen[q.id]}`);
  }

  // ---------- Probeklausur: offener Durchgang ----------
  // runde.probe = {id, lauf, kopie, liste}: id des Durchgangs in fortschritt.proben; lauf = Date.now() seit dem
  // Fortsetzen, null = angehalten; kopie = rekonstruierter Durchgang (nur ansehen); liste = Nummern ausgeklappt.
  // Die Uhr läuft nur im Speicher dieses Geräts, im Durchgang steht rest beim letzten Sichern
  function durchgangVon(id) {
    const fa = fach();
    return fa.fortschritt.proben[id] || K.probenRekonstruieren(fa.daten, fa.fortschritt).find(d => d.id === id) || null;
  }
  const durchgang = () => (runde && runde.probe ? runde.probe.kopie || fach().fortschritt.proben[runde.probe.id] || null : null);
  // Offen = weder abgegeben noch abgebrochen, laufend oder angehalten
  const probeOffen = () => { const d = durchgang(); return !!(d && !d.abgegeben && !d.abgebrochen); };
  const probeRest = d => Math.max(0, d.rest - (runde.probe.lauf ? Date.now() - runde.probe.lauf : 0));
  const uhrText = ms => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`;
  function probeRunde(d, laufen) {
    const r = neueRunde('probe', [...d.fragen], Math.min(d.pos || 0, d.fragen.length - 1));
    r.mischen = true;
    r.probe = { id: d.id, lauf: laufen ? Date.now() : null, kopie: d.rekonstruiert ? d : null, liste: false };
    return r;
  }
  // Uhr und Stelle in den Durchgang schreiben und im Gerät speichern; mit anhalten steht die Uhr danach.
  // Nach Drive geht der Stand mit dem nächsten Abgleich, beim Verlassen der App sofort
  function probeSichern(anhalten = false) {
    if (!probeOffen()) return;
    K.probeAendern(fach().fortschritt, runde.probe.id, { rest: probeRest(durchgang()), pos: runde.pos }, jetzt());
    runde.probe.lauf = anhalten || !runde.probe.lauf ? null : Date.now();
    lokalSpeichern(aktivFach);
  }
  // Anhalten; neu gezeichnet wird nur, wenn die Frage gerade auf dem Bildschirm steht
  function probePause() {
    probeSichern(true);
    abgleichPlanen();
    const oben = stapel[stapel.length - 1];
    if (oben && oben.name === 'frage') zeige('frage', {}, true, true);
  }
  function probeWeiter() {
    runde.probe.lauf = Date.now();
    zeige('frage', {}, true, true);
  }
  function probeBeginnen(p) {
    const d = K.probeStarten(fach().fortschritt, p, jetzt(), geraet);
    lokalSpeichern(aktivFach);
    abgleichPlanen();
    runde = probeRunde(d, true);
    zeige('frage');
  }
  // Durchgang öffnen: offene laufen gleich weiter, abgegebene zeigen die Lösungen ab Frage pos
  function probeOeffnen(d, pos = null) {
    runde = probeRunde(d, !d.abgegeben);
    if (pos !== null) runde.pos = pos;
    zeige('frage');
  }

  // Welcher Durchgang auf diesem Gerät offen ist, damit er nach dem Schließen der App angehalten wieder erscheint
  const PROBE_MERKER = 'altfragen_probe';
  function probeMerken() {
    try {
      if (probeOffen()) localStorage.setItem(PROBE_MERKER, JSON.stringify({ fach: aktivFach, id: runde.probe.id }));
      else localStorage.removeItem(PROBE_MERKER);
    } catch (e) { /* ohne Speicher erscheint der Durchgang auf der Seite Probeklausur */ }
  }
  function probeWiederherstellen() {
    let g = null;
    try { g = JSON.parse(localStorage.getItem(PROBE_MERKER) || 'null'); } catch (e) { return false; }
    if (!g || !faecher[g.fach]) return false;
    const fa = faecher[g.fach];
    let id = g.id;
    // Bis 1.23 stand hier die ganze Runde mit Endzeit und Auswahl: als angehaltenen Durchgang übernehmen,
    // mit der Restzeit, die die alte Uhr noch hatte
    if (!id && g.runde && g.runde.probe && !g.runde.probe.abgegeben && Array.isArray(g.runde.liste)) {
      const alt = g.runde;
      const p = (fa.daten.probeklausuren || []).find(x => x.name === alt.probe.name);
      const voll = (p ? p.minuten : 0) * 60000;
      const z = jetzt();
      const d = K.probeStarten(fa.fortschritt, { name: alt.probe.name, fragen: alt.liste, minuten: p ? p.minuten : null }, z, geraet);
      d.rest = Math.max(0, Math.min(voll || Infinity, Number(alt.probe.ende) - Date.now()) || 0);
      d.pos = Number.isInteger(alt.pos) ? alt.pos : 0;
      for (const [qid, wahl] of Object.entries(alt.auswahl || {})) if (Array.isArray(wahl) && wahl.length) K.probeAntwort(fa.fortschritt, d.id, qid, wahl, z);
      id = d.id;
      lokalSpeichern(g.fach);
      abgleichPlanen();
    }
    const d = fa.fortschritt.proben[id];
    if (!d || d.abgegeben || d.abgebrochen) { try { localStorage.removeItem(PROBE_MERKER); } catch (e) { /* egal */ } return false; }
    aktivFach = g.fach;
    runde = probeRunde(d, false);
    return true;
  }

  function bildFrage() {
    if (!runde) return bildStart();
    const fa = fach();
    const id = runde.liste[runde.pos];
    const eintrag = fa.ix.fragen.get(id);
    if (!eintrag) return bildStart();
    const { frage: q, thema: t } = eintrag;
    const f = fa.fortschritt;
    const vid = runde.versuch[id];
    const v = vid ? (f.versuche[id] || []).find(x => x.id === vid && !x.geloescht) : null;
    const probe = !!runde.probe;
    const d = durchgang();
    // Abgebrochen, während die Frage offen war (etwa auf einem anderen Gerät): zurück zur Startseite
    if (probe && (!d || d.abgebrochen)) { runde = null; return bildStart(); }
    const offen = probe && !d.abgegeben;
    const teile = [];
    // Im Marathon zählt die Stelle über das ganze Fach: vorher gekreuzte plus Stelle in dieser Runde
    const stelle = runde.marathon ? ` · ${runde.marathon.erledigt + runde.pos + 1}/${runde.marathon.gesamt}` : ` · ${runde.pos + 1}/${runde.liste.length}`;
    const kopfText = probe ? `${d.name} · ${runde.pos + 1} von ${runde.liste.length}` : `${t.rang} · Frage ${q.nr}` + (runde.art === 'thema' ? ` von ${t.fragen.length}` : stelle);
    teile.push(el('div', { class: 'kopf' }, el('button', { class: 'zurueck', onclick: zurueck, 'aria-label': 'Runde verlassen', text: '‹' }),
      el('div', { class: 'kopf-text' }, el('div', { class: 'marke', text: kopfText }), probe ? null : el('div', { class: 'unter klein0', text: t.titel })),
      offen && !runde.probe.lauf ? null : sternKnopf(id)));
    if (probe) {
      teile.push(probeLeiste(d));
      // Angehalten: Frage verdeckt, bis die Uhr oder der Knopf sie freigibt
      if (offen && !runde.probe.lauf) {
        teile.push(el('div', { class: 'karte pause' }, el('p', { class: 'pause-zeichen', text: '⏸' }),
          el('p', { text: `Pausiert · ${uhrText(probeRest(d))} übrig` }), knopf('Weiter', probeWeiter, 'haupt'), knopf('Abbrechen', probeAbbrechen, 'leise')));
        teile.push(statusZeile('leise'));
        return teile;
      }
      if (runde.probe.liste) teile.push(nummern(d));
    }
    // Wie oft und in welchen Semestern gefragt, wie oft schon falsch beantwortet, sonst wie oft richtig; in der
    // offenen Probeklausur erst nach Abgabe. Ältere Fragendaten ohne "herkunft" zeigen nur die Zahl
    const nFalsch = K.falschZahl(q, f.versuche[id]);
    const nRichtig = K.ergebnisse(q, f.versuche[id]).filter(x => x.e === 'richtig').length;
    const verlauf = nFalsch || nRichtig;
    const gefragt = [q.mal > 1 ? `${q.mal}× gefragt` : null, q.herkunft || null].filter(Boolean).join(' · ');
    // Eigene Frage aus einem Bruchstück: kleines E vorn in derselben Zeile, schon vor dem Lösen sichtbar
    // Eigener Fall im Examensstil: nur das Kästchen „M2“, ohne Text
    const eigen = q.eigen ? el('span', { class: 'eigen' }, el('span', { class: 'eigen-e', text: 'E' }), ' eigene Frage aus Bruchstück')
      : q.m2fall ? el('span', { class: 'eigen' }, el('span', { class: 'eigen-e', text: 'M2' })) : null;
    if (!offen && (gefragt || verlauf || eigen)) {
      teile.push(el('div', { class: 'marke herkunft' }, eigen, eigen && (gefragt || verlauf) ? ' · ' : null,
        gefragt || null, gefragt && verlauf ? ' · ' : null,
        verlauf ? verlaufKnopf(id, nFalsch, nRichtig, probe) : null));
    }
    teile.push(el('p', { class: 'stamm' }, mdZeile(q.stamm)));
    if (q.aussagen) teile.push(el('ol', { class: 'aussagen' }, ...q.aussagen.map(a => el('li', {}, mdZeile(a)))));

    if (q.typ === 'fragment') {
      // In der offenen Probeklausur ohne Lösung und Kern, nur Fähnchen (Probeklausuren enthalten bisher keine)
      if (offen) { teile.push(flaggen(d, id), weiterLeiste(true)); return teile; }
      teile.push(el('div', { class: 'karte' }, el('p', { text: 'Lösung nicht überliefert' }), q.loesung && q.loesung.w ? el('p', { class: 'unter' }, mdZeile(q.loesung.w)) : null));
      teile.push(...kernZeile(t));
      teile.push(weiterLeiste(true));
      return teile;
    }
    if (q.typ === 'offen' || !q.optionen.length) {
      teile.push(...offeneFrage(q, v, id, t));
      return teile;
    }

    const opts = optionenFuer(q);
    const mehrere = q.optionen.filter(o => o.richtig).length > 1;
    // In der Probeklausur stehen die Antworten im Durchgang; nach der Abgabe Lösung auch bei übersprungenen Fragen
    const geloest = probe ? !offen : !!v;
    const auswahl = probe ? K.probeWahl(d, id) : runde.auswahl[id] || (runde.auswahl[id] = []);
    const gewaehlt = probe ? auswahl : (v ? v.wahl : auswahl);
    if (mehrere && !geloest) teile.push(el('p', { class: 'unter', text: 'Mehrere Antworten richtig' }));
    // Gerade beantwortet: Die Auflösung (grün, falsch, Begründungen) erscheint einmal mit Bewegung
    const neu = frisch === 'antwort:' + id;
    const liste = el('div', { class: 'wahl' + (neu ? ' frisch' : '') + (runde.gruende[id] ? ' gruende-offen' : '') });
    // Kompakte Auflösung (Einstellung): K.gruendeSichtbar nennt die Optionen, deren Grund gleich zu sehen ist, die
    // übrigen klappen ein; Vergleich über normal(). In der Probeklausur sind alle sichtbar
    const sichtbar = new Set(K.gruendeSichtbar(q, probe ? null : v, runde.art, einstellungen.kompakt === true).map(K.normal));
    let eingeklappt = 0;
    for (const o of opts) {
      let klasse = 'knopf option';
      const gw = gewaehlt.some(x => K.normal(x) === K.normal(o.t));
      if (geloest) {
        if (o.richtig) klasse += ' richtig';
        else if (gw) klasse += ' daneben';
        else klasse += ' blass';
      } else if (gw) klasse += ' gewaehlt' + (frisch === `wahl:${id}:${K.normal(o.t)}` ? ' frisch' : '');
      // Nach dem Lösen steht die Begründung direkt unter der Option; eingeklappte in einer Hülle, die „Alle Gründe“
      // weich aufzieht
      if (geloest && o.erg) klasse += ' mit-e';
      let grund = geloest ? grundZeile(q, o) : null;
      if (grund && !sichtbar.has(K.normal(o.t))) {
        grund = el('span', { class: 'grund-klapp' }, el('span', { class: 'grund-innen' }, grund));
        eingeklappt += 1;
      }
      liste.append(el('button', { class: klasse, disabled: geloest || null, onclick: () => tippen(q, o, mehrere) },
        el('span', { class: 'opt-text' }, mdZeile(o.t)), grund, geloest && o.erg ? ergMarke() : null));
    }
    teile.push(liste);
    if (eingeklappt) teile.push(gruendeKnopf(liste, id));
    if (offen) teile.push(flaggen(d, id));
    if (!geloest && mehrere && !probe) teile.push(knopf('Prüfen', () => antworten(q, auswahl), 'haupt pruefen' + (auswahl.length ? '' : ' aus')));
    if (geloest) {
      teile.push(...loesung(q, probe ? (auswahl.length ? { wahl: auswahl } : null) : v, neu));
      teile.push(...kernZeile(t));
    }
    teile.push(weiterLeiste(geloest || probe));
    teile.push(statusZeile('leise'));
    return teile;
  }

  // Leiste unter dem Kopf der Probeklausur: links die Uhr (antippen hält an und setzt fort), rechts der Knopf, der die
  // Nummern aller Fragen ausklappt. Nach der Abgabe statt der Uhr „Lösungen“, die Nummern dann grün und rot
  function probeLeiste(d) {
    const offen = !d.abgegeben;
    const beantwortet = d.fragen.filter(qid => K.probeWahl(d, qid).length).length;
    const uhr = offen
      ? el('button', { class: 'uhr' + (runde.probe.lauf ? '' : ' steht'), onclick: () => (runde.probe.lauf ? probePause() : probeWeiter()),
        'aria-label': runde.probe.lauf ? 'Uhr anhalten' : 'Weiter' }, el('span', { class: 'uhr-zeichen', text: runde.probe.lauf ? '⏸' : '▶' }), el('span', { class: 'uhr-zeit' }))
      : el('div', { class: 'uhr steht', text: 'Lösungen' });
    if (offen) probeUhrStellen(uhr);
    const auf = runde.probe.liste;
    const liste = offen && !runde.probe.lauf ? null : el('button', { class: 'liste-knopf' + (auf ? ' an' : ''), 'aria-expanded': auf ? 'true' : 'false',
      onclick: () => { runde.probe.liste = !auf; zeige('frage', {}, true, true); } }, `Fragen ${beantwortet}/${d.fragen.length} `, el('span', { class: 'pfeil', text: auf ? '▴' : '▾' }));
    return el('div', { class: 'probe-leiste' }, uhr, liste);
  }
  // Uhr der offenen Probeklausur: jede Sekunde neu stellen, alle 15 s Rest und Stelle sichern (nur im Gerät). Bei 0:00
  // wird abgegeben wie in der echten Klausur. Die Uhr hört auf, sobald sie nicht mehr auf dem Bildschirm steht
  function probeUhrStellen(u) {
    const stellen = () => {
      const d = durchgang();
      if (!d || d.abgegeben || d.abgebrochen) return;
      const rest = probeRest(d);
      u.lastChild.textContent = uhrText(rest);
      if (rest === 0 && runde.probe.lauf) setTimeout(probeAbgeben, 0);
    };
    stellen();
    clearInterval(probeUhrStellen.takt);
    let n = 0;
    probeUhrStellen.takt = setInterval(() => {
      if (!document.body.contains(u)) { clearInterval(probeUhrStellen.takt); return; }
      stellen();
      if (runde && runde.probe && runde.probe.lauf && ++n % 15 === 0) probeSichern();
    }, 1000);
  }
  // Nummern aller Fragen: beantwortet gefüllt, offen nur umrandet, Flagge als Ecke in ihrer Farbe; nach der Abgabe
  // richtig grün, falsch rot. Antippen springt zur Frage und klappt die Nummern wieder ein
  function nummern(d) {
    const r = d.abgegeben ? K.probeErgebnis(fach().ix, d) : null;
    const raster = el('div', { class: 'nummern' });
    d.fragen.forEach((qid, i) => {
      const fl = K.probeFlaggeVon(d, qid);
      const stand = r ? (r.je[qid] || 'leer') : (K.probeWahl(d, qid).length ? 'beantwortet' : 'leer');
      raster.append(el('button', {
        class: `nummer ${stand}` + (i === runde.pos ? ' jetzt' : ''), 'aria-label': `Frage ${i + 1}` + (fl ? `, Flagge ${FLAGGEN_NAMEN[fl]}` : ''),
        onclick: () => { if (i !== runde.pos) richtung = i < runde.pos ? 'zurueck' : 'vor'; runde.pos = i; runde.probe.liste = false; zeige('frage', {}, true); },
      }, String(i + 1), fl ? el('span', { class: 'nr-flagge f-' + fl }) : null));
    });
    return el('div', { class: 'karte nummern-karte' }, raster,
      el('p', { class: 'unter klein0', text: r ? 'grün richtig · rot falsch · grau ohne Antwort · Ecke = Flagge' : 'gefüllt beantwortet · leer offen · Ecke = Flagge' }));
  }
  // Vier Fähnchen unter der Frage: antippen setzt, die gesetzte noch einmal antippen nimmt sie weg
  const FLAGGEN_NAMEN = { rot: 'rot', orange: 'orange', gelb: 'gelb', gruen: 'grün' };
  function flaggen(d, qid) {
    const jetzt0 = K.probeFlaggeVon(d, qid);
    return el('div', { class: 'flaggen' }, ...K.FLAGGEN.map(farbe => el('button', {
      class: 'flagge f-' + farbe + (jetzt0 === farbe ? ' an' : '') + (frisch === `flagge:${qid}:${farbe}` ? ' frisch' : ''),
      'aria-pressed': jetzt0 === farbe ? 'true' : 'false', 'aria-label': `Flagge ${FLAGGEN_NAMEN[farbe]}`,
      onclick: () => {
        K.probeFlagge(fach().fortschritt, runde.probe.id, qid, jetzt0 === farbe ? null : farbe, jetzt());
        frisch = `flagge:${qid}:${farbe}`;
        abgleichPlanen();
        zeige('frage', {}, true, true);
      },
    }, flaggenBild())));
  }
  // Fähnchen als SVG, Farbe über currentColor aus dem Stil
  function flaggenBild() {
    const NS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const p = document.createElementNS(NS, 'path');
    p.setAttribute('fill', 'currentColor');
    p.setAttribute('d', 'M5 3h2v18H5zM8 4h11l-3 4.5 3 4.5H8z');
    svg.append(p);
    return svg;
  }

  // Stern oben rechts an jeder Frage, jederzeit an und aus. Tippen schaltet vom angezeigten Zustand um, auch wenn
  // ein Abgleich im Hintergrund den Fortschritt inzwischen ersetzt hat; den Fortschritt deshalb erst beim Tippen holen
  function sternKnopf(id) {
    const an = K.sternAn(fach().fortschritt, id);
    return el('button', {
      class: 'stern' + (an ? ' an' : '') + (frisch === 'stern:' + id ? ' frisch' : ''), 'aria-pressed': an ? 'true' : 'false', 'aria-label': an ? 'Stern entfernen' : 'Stern setzen',
      onclick: () => sternUmschalten(id, !an),
      text: an ? '★' : '☆',
    });
  }
  function sternUmschalten(id, wert) {
    K.sternSetzen(fach().fortschritt, id, wert, jetzt());
    frisch = 'stern:' + id;
    lokalSpeichern(aktivFach); abgleichPlanen(); zeige('frage', {}, true, true);
  }

  // Antippen einer Option. Mehrere richtig: an- und abwählen, gebucht wird mit „Prüfen“. In der offenen
  // Probeklausur landet die Wahl nur im Durchgang (ohne Lösung, mit eigener Zeit für den Abgleich), sonst wird gebucht
  function tippen(q, o, mehrere) {
    const id = q.id;
    const gleich = x => K.normal(x) === K.normal(o.t);
    if (runde.probe) {
      const alt = K.probeWahl(durchgang(), id);
      const an = alt.some(gleich);
      if (an && !mehrere) return;
      const wahl = !mehrere ? [o.t] : an ? alt.filter(x => !gleich(x)) : [...alt, o.t];
      K.probeAntwort(fach().fortschritt, runde.probe.id, id, wahl, jetzt());
      if (!an) frisch = `wahl:${id}:${K.normal(o.t)}`;
      abgleichPlanen();
      zeige('frage', {}, true, true);
      return;
    }
    const auswahl = runde.auswahl[id] || (runde.auswahl[id] = []);
    if (mehrere) {
      const i = auswahl.findIndex(gleich);
      if (i >= 0) auswahl.splice(i, 1); else { auswahl.push(o.t); frisch = `wahl:${id}:${K.normal(o.t)}`; }
      zeige('frage', {}, true, true);
      return;
    }
    antworten(q, [o.t]);
  }

  // Antwort buchen: ein Versuch mit Quelle app, danach Lösung zeigen und den Abgleich planen.
  function antworten(q, wahl, merkmale = {}) {
    if (!wahl.length && !(q.typ === 'offen' || !q.optionen.length)) return;
    const fa = fach();
    const v = K.versuchBuchen(fa.fortschritt, q.id, { wahl, ...merkmale }, jetzt(), geraet, 'app');
    runde.versuch[q.id] = v.id;
    lokalSpeichern(fa.daten.fach);
    abgleichPlanen();
    summen(K.ergebnis(q, v) === 'falsch');
    frisch = 'antwort:' + q.id;
    zeige('frage', {}, true, true);
  }

  // Frage ohne Optionen: selbst beantworten, Lösung aufdecken, dann Gewusst oder Falsch. In der Probeklausur gibt es
  // nichts zu kreuzen: offen nur Frage und Fähnchen, nach der Abgabe die Lösung
  function offeneFrage(q, v, id, t) {
    const probe = !!runde.probe;
    const teile = [el('p', { class: 'unter', text: 'Ohne Optionen überliefert: erst selbst beantworten.' })];
    if (probe && probeOffen()) {
      teile.push(flaggen(durchgang(), id), weiterLeiste(true));
      return teile;
    }
    if (!probe && !runde.aufgedeckt[id] && !v) {
      teile.push(knopf('Lösung zeigen', () => { runde.aufgedeckt[id] = true; frisch = 'loesung:' + id; zeige('frage', {}, true, true); }, 'haupt'));
      teile.push(weiterLeiste(false));
      return teile;
    }
    teile.push(el('div', { class: 'karte' + (frisch === 'loesung:' + id ? ' frisch' : '') }, el('p', {}, el('strong', { text: 'Lösung: ' }), mdZeile(q.loesung ? q.loesung.t : '')),
      q.loesung && q.loesung.w ? el('p', { class: 'unter' }, mdZeile(q.loesung.w)) : null));
    // Unsicher gibt es nicht mehr als Antwort: Dafür steht der Stern oben rechts
    if (probe) {
      teile.push(...kernZeile(t));
    } else if (!v) {
      teile.push(el('div', { class: 'leiste' },
        knopf('Gewusst', () => antworten(q, [], {}), 'gut-knopf'),
        knopf('Falsch', () => antworten(q, [], { falsch: true }), 'schlecht-knopf')));
    } else {
      const falsch = K.ergebnis(q, v) === 'falsch';
      const neu = frisch === 'antwort:' + id;
      teile.push(el('p', { class: 'urteil ' + (falsch ? 'schlecht' : 'gut') + (neu ? ' frisch' : ''), text: falsch ? 'Falsch' : 'Gewusst' }));
      teile.push(...zusatz(q, neu));
      teile.push(...kernZeile(t));
    }
    teile.push(weiterLeiste(probe || !!v));
    return teile;
  }

  // Begründung unter einer Option: ✓ trifft zu / ✗ trifft nicht zu, dahinter der Grund.
  // Ohne Grund nur bei negativ gestellten Fragen, weil dort grün (anzukreuzen) nicht „trifft zu“ heißt.
  function grundZeile(q, o) {
    const neg = q.typ === 'negativ';
    const trifft = neg ? !o.richtig : o.richtig;
    if (!o.w && !neg) return null;
    return el('span', { class: 'grund' },
      el('span', { class: 'zeichen ' + (trifft ? 'zu' : 'nicht'), text: trifft ? '✓ ' : '✗ ' }),
      o.w ? mdZeile(o.w) : (trifft ? 'trifft zu' : 'trifft nicht zu'));
  }
  // „Alle Gründe ▾“ unter den Optionen der kompakten Auflösung: klappt die übrigen Gründe weich auf und wieder zu, ohne
  // die Frage neu aufzubauen (Klasse gruende-offen an der Liste, Bewegung im Stil). Der Stand gilt je Frage für die
  // Runde, damit ein Neuaufbau (Stern) ihn nicht zurücksetzt
  function gruendeKnopf(liste, id) {
    const offen = () => !!runde.gruende[id];
    const k = el('button', { class: 'gruende-knopf', 'aria-expanded': String(offen()) }, 'Alle Gründe ', el('span', { class: 'pfeil', text: '▾' }));
    k.onclick = () => {
      runde.gruende[id] = !offen();
      liste.classList.toggle('gruende-offen', offen());
      k.setAttribute('aria-expanded', String(offen()));
    };
    return k;
  }
  // Kleines E unten rechts: Option nicht aus dem Protokoll, ergänzt. Erst nach dem Lösen, sonst verrät es Falsche
  const ergMarke = () => el('span', { class: 'erg-marke', title: 'ergänzt, nicht im Protokoll', 'aria-label': 'ergänzt', text: 'E' });

  // Lösung: Urteil und Extra-Fakten. Die Begründungen stehen schon an den Optionen; geraten markiert der Stern.
  // neu = gerade beantwortet: Urteil und alles darunter tauchen einmal sanft auf
  function loesung(q, v, neu = false) {
    const e = v ? K.ergebnis(q, v) : null;
    const urteil = !e ? 'Nicht beantwortet' : e === 'falsch' ? 'Falsch' : 'Richtig';
    const teile = [el('p', { class: 'urteil ' + (e && e !== 'falsch' ? 'gut' : 'schlecht') + (neu ? ' frisch' : ''), text: urteil })];
    teile.push(...zusatz(q, neu));
    return teile;
  }

  // Unter der Lösung: Wertung des Instituts deutlich und zuerst (darauf kann man in der Klausur anfechten),
  // dann Extra-Fakten, übrige Hinweise (Protokollabweichung, Varianten, Quellen) klein und ohne Kasten
  function zusatz(q, neu = false) {
    const teile = zusatzTeile(q);
    if (neu) for (const t of teile) t.classList.add('frisch');
    return teile;
  }
  function zusatzTeile(q) {
    const teile = [];
    for (const t of q.institut || []) teile.push(el('p', { class: 'institut' }, mdZeile(t)));
    if ((q.neu || []).length) {
      teile.push(el('div', { class: 'extra' }, el('strong', { text: 'Extra-Fakten' }), el('ul', {}, ...q.neu.map(n => el('li', {}, mdZeile(n))))));
    }
    for (const h of q.hinweis || []) teile.push(el('p', { class: 'hinweis' }, mdZeile(h)));
    // Was vom Bruchstück überliefert war, klein wie die übrigen Hinweise
    if (q.eigen) teile.push(el('p', { class: 'hinweis' }, 'Bruchstück, ', mdZeile(q.eigen)));
    return teile;
  }

  // „N× falsch“ (rot) oder, wenn nie falsch, „N× richtig“ (grün) im Fragekopf setzt die Frage zurück: Der erste Tipp
  // fragt („Zurücksetzen?“), ein zweiter frühestens nach 400 ms und binnen 4 s löscht alle Versuche der Frage, als wäre
  // sie nie gekreuzt. Die Pause verhindert, dass ein Doppeltipp für den Stern, der hier landet, gleich zurücksetzt.
  // In der Probeklausur nur Anzeige
  function verlaufKnopf(id, nFalsch, nRichtig, probe) {
    const text = nFalsch ? `${nFalsch}× falsch` : `${nRichtig}× richtig`;
    const farbe = nFalsch ? 'rot' : 'gut-text';
    if (probe) return el('span', { class: farbe, text });
    const k = el('button', { class: 'verlauf ' + farbe, text, 'aria-label': `${text}, Frage zurücksetzen` });
    let scharf = 0;
    let uhr = null;
    k.onclick = () => {
      if (scharf && performance.now() - scharf > 400) { clearTimeout(uhr); frageZuruecksetzen(id); return; }
      if (scharf) return;
      scharf = performance.now();
      k.textContent = 'Zurücksetzen?';
      k.classList.add('scharf');
      uhr = setTimeout(() => { scharf = 0; k.textContent = text; k.classList.remove('scharf'); }, 4000);
    };
    return k;
  }
  // Jeder gültige Versuch bekommt einen Grabstein (geloescht) wie beim Zurücknehmen einer Antwort, so holt der
  // Abgleich ihn von Drive oder einem anderen Gerät nicht zurück. ✗, Heute falsch, Ringe und Plan rechnen ohne ihn,
  // der Stern bleibt. Die Frage steht danach ungelöst da
  function frageZuruecksetzen(id) {
    const f = fach().fortschritt;
    const z = jetzt();
    for (const v of K.gueltige(f.versuche[id])) K.versuchZuruecknehmen(f, id, v.id, z);
    delete runde.versuch[id]; runde.auswahl[id] = []; delete runde.aufgedeckt[id];
    lokalSpeichern(aktivFach); abgleichPlanen(); zeige('frage', {}, true, true);
    kurzHinweis('Frage zurückgesetzt');
  }

  // Leiste unter der Frage: ‹ Zurück, Antwort zurücknehmen (nicht in der Probeklausur, dort gilt der Durchgang, wie er
  // abgegeben wurde), Weiter. An der letzten Frage der offenen Probeklausur „Abgeben“, sonst „Fertig“
  function weiterLeiste(weiterFrei) {
    const id = runde.liste[runde.pos];
    const vid = runde.versuch[id];
    const leiste = el('div', { class: 'leiste unten' });
    leiste.append(knopf('‹ Zurück', frageZurueck, 'leise' + (runde.pos > 0 ? '' : ' aus')));
    if (vid && !runde.probe) {
      leiste.append(knopf('Antwort zurücknehmen', () => {
        K.versuchZuruecknehmen(fach().fortschritt, id, vid, jetzt());
        delete runde.versuch[id]; runde.auswahl[id] = []; delete runde.aufgedeckt[id];
        lokalSpeichern(aktivFach); abgleichPlanen(); zeige('frage', {}, true, true);
      }, 'leise'));
    }
    const letzte = runde.pos >= runde.liste.length - 1;
    const abgeben = letzte && probeOffen();
    const text = abgeben ? 'Abgeben' : (letzte ? 'Fertig' : 'Weiter ›');
    leiste.append(knopf(text, () => {
      if (abgeben) { probeAbgeben(); return; }
      if (letzte) { rundeFertig(); return; }
      frageVor();
    }, 'weiter-knopf' + (weiterFrei ? ' haupt' : '') + (abgeben ? ' abgeben' : (letzte ? ' letzte' : ''))));
    return leiste;
  }
  // „Fertig“ an der letzten Frage. Ansichten (Lösungen eines Durchgangs, falsche Fragen vom Ende einer Runde) führen
  // zurück dorthin, eine Themenrunde zu ihrem Ende mit Kreis; liegt dieses Ende schon darunter (☆ von dort aus
  // gestartet), dorthin zurück statt ein zweites Mal. Alle übrigen Runden enden wie bisher
  function rundeFertig() {
    if (runde.probe || runde.zumEnde) { zurueck(); return; }
    const unten = stapel[stapel.length - 2];
    if (runde.rang && unten && unten.name === 'runde-ende' && unten.param.rang === runde.rang) { zurueck(); return; }
    frisch = runde.rang ? 'ende' : null;
    zeige('runde-ende', runde.rang ? { rang: runde.rang } : {}, true);
  }
  // Eine Frage weiter oder zurück; der neue Bildschirm gleitet aus der Richtung herein
  function frageVor() {
    if (runde.pos >= runde.liste.length - 1) return;
    runde.pos += 1;
    zeige('frage', {}, true);
  }
  function frageZurueck() {
    if (runde.pos <= 0) return;
    runde.pos -= 1;
    richtung = 'zurueck';
    zeige('frage', {}, true);
  }

  // ---------- Wischen und Doppeltipp in der Frage ----------
  // Nur mit dem Finger: nach links wischen = nächste Frage, nach rechts = vorige, zweimal kurz tippen = Stern.
  // Nur die Fragekarte (#app) bewegt sich, über CSS-Transform, ohne Bildschirmwechsel des Browsers:
  // - Ziehen: Die Karte folgt dem Finger, an erster und letzter Frage gedämpft wie ein Gummiband
  // - Loslassen nach 30 % der Breite oder mit Schwung: Eine Kopie der alten Karte (ohne Funktion, nicht antippbar)
  //   gleitet hinaus, die neue Frage hängt an ihrer Kante und gleitet gleichzeitig herein. Sonst federt die Karte zurück
  // - Tipps gehen nie verloren: Gesperrt wird nur der eine Klick, den ein Browser nach dem Loslassen eines Wischens
  //   noch schicken könnte, bis zum nächsten Fingerdruck, höchstens 350 ms. Abgebrochene Gesten federn zurück und
  //   sperren nichts
  // Kein Wischen vom Rand aus (RAND px, dort liegt die Zurück-Geste von Android), beim Scrollen (die erste Bewegung
  // geht eher senkrecht), auf Eingabefeldern, Tabellen, der Zeile mit den AMBOSS-Links und bei markiertem Text
  const RAND = 28;
  let wisch = null;
  let letzterTipp = null;
  let gleitet = false;
  let wischKopie = null;
  let wischUhr = null;
  let schlucken = 0;
  let schluckUhr = null;
  // Gesten nur auf einer sichtbaren Frage, nicht auf der verdeckten einer angehaltenen Probeklausur
  const aufFrage = () => { const s = stapel[stapel.length - 1]; return !!(runde && s && s.name === 'frage' && !(probeOffen() && !runde.probe.lauf)); };
  const bedienbar = z => !!(z && z.closest && z.closest('button:not(:disabled), a, summary, input, select, textarea, label'));
  // Gummiband wie bei iOS: je weiter gezogen, desto zäher, nie mehr als eine Bildschirmbreite
  const gummi = (dx, breite) => Math.sign(dx) * (1 - 1 / (Math.abs(dx) * 0.55 / breite + 1)) * breite;
  const kannWeiter = dx => (dx < 0 ? runde.pos < runde.liste.length - 1 : runde.pos > 0);

  document.addEventListener('pointerdown', e => {
    wisch = null;
    // Ein Klick, der noch zum letzten Wischen gehört, käme vor diesem Fingerdruck; ab hier zählt jeder Klick
    schlucken = 0;
    if (e.pointerType === 'mouse' || !e.isPrimary || !aufFrage()) return;
    // Gleitet noch eine Karte, steht sie sofort am Ziel; der neue Finger zählt normal, als Tipp oder als Wischen
    if (gleitet) wischAufraeumen();
    const sel = window.getSelection ? String(window.getSelection()) : '';
    const gesperrt = e.clientX < RAND || e.clientX > window.innerWidth - RAND
      || !!(e.target.closest && e.target.closest('.tabelle, input, select, textarea, .amboss')) || sel.length > 0;
    wisch = { id: e.pointerId, x: e.clientX, y: e.clientY, t: e.timeStamp, dx: 0, achse: null, gesperrt, ziel: e.target, spur: [] };
  });
  document.addEventListener('pointermove', e => {
    const w = wisch;
    if (!w || e.pointerId !== w.id || w.achse === 'y') return;
    const dx = e.clientX - w.x;
    const dy = e.clientY - w.y;
    // Richtung erst nach 10 px festlegen; seitlich nur, wenn deutlich mehr seitlich als senkrecht
    if (!w.achse) {
      if (Math.hypot(dx, dy) < 10) return;
      w.achse = !w.gesperrt && Math.abs(dx) > Math.abs(dy) * 1.2 ? 'x' : 'y';
      if (w.achse === 'y') return;
    }
    w.dx = dx;
    // Die letzten 100 ms merken, daraus beim Loslassen der Schwung
    w.spur.push({ x: e.clientX, t: e.timeStamp });
    while (w.spur.length > 2 && e.timeStamp - w.spur[0].t > 100) w.spur.shift();
    if (bewegungAus()) return;
    app.style.transition = 'none';
    app.style.transform = `translateX(${kannWeiter(dx) ? dx : gummi(dx, window.innerWidth)}px)`;
  });
  // Seitliches Wischen gehört ganz der App: Sonst macht Chrome aus einem schnellen Zug einen unsichtbaren Fling
  // (Schwung-Scrollen, das seitlich nirgends hinkann) und wertet den nächsten Tipp bis zu 2 s lang nur als dessen Stopp,
  // der Tipp ginge ins Leere. preventDefault geht nur bei passive: false; senkrechtes Scrollen bleibt unberührt
  document.addEventListener('touchmove', e => {
    if (wisch && wisch.achse === 'x' && e.cancelable) e.preventDefault();
  }, { passive: false });
  document.addEventListener('pointerup', e => {
    const w = wisch;
    if (!w || e.pointerId !== w.id) return;
    wisch = null;
    if (w.achse === 'x') { loslassen(w); return; }
    if (w.achse || e.timeStamp - w.t > 300 || !aufFrage()) { letzterTipp = null; return; }
    // Kurzer Tipp ohne Bewegung: mit dem vorigen zusammen ein Doppeltipp? Nie auf Knöpfen mit Funktion
    if (bedienbar(e.target) || bedienbar(w.ziel)) { letzterTipp = null; return; }
    const v = letzterTipp;
    if (v && e.timeStamp - v.t < 320 && Math.hypot(e.clientX - v.x, e.clientY - v.y) < 40) {
      letzterTipp = null;
      const id = runde.liste[runde.pos];
      const an = !K.sternAn(fach().fortschritt, id);
      sternBlitz(e.clientX, e.clientY, an);
      sternUmschalten(id, an);
      return;
    }
    letzterTipp = { t: e.timeStamp, x: e.clientX, y: e.clientY };
  });
  document.addEventListener('pointercancel', e => {
    if (!wisch || e.pointerId !== wisch.id) return;
    wisch = null;
    zurueckfedern();
  });
  // Den einen Klick schlucken, den ein Browser nach einem Wischen noch schicken könnte; die Sperre fällt beim ersten
  // Klick, beim nächsten Fingerdruck oder nach 350 ms. performance.now statt Zeitstempeln der Ereignisse, die je
  // Gerät anders zählen
  document.addEventListener('click', e => {
    if (schlucken && performance.now() - schlucken < 350) { e.stopPropagation(); e.preventDefault(); }
    schlucken = 0;
  }, true);

  // Schutz der AMBOSS-Links: Sie öffnen nur bei einem ruhigen Tipp. Hat sich der Finger oder die gedrückte Maus seit
  // dem Aufsetzen mehr als 10 px bewegt (Wischen, Scrollen), bleibt der Link zu, sonst öffnete ein Fehltipp beim
  // Wischen die AMBOSS-App. Alle Zeigerarten, auf jedem Bildschirm. buttons = 0 heißt nichts gedrückt (Maus schwebt).
  // detail 0 = Klick ohne Zeiger (Enter auf dem Link), der bleibt erlaubt
  let aufsetzen = null;
  document.addEventListener('pointerdown', e => {
    if (e.isPrimary) aufsetzen = { id: e.pointerId, x: e.clientX, y: e.clientY, bewegt: false };
  }, true);
  document.addEventListener('pointermove', e => {
    const a = aufsetzen;
    if (a && e.pointerId === a.id && e.buttons && Math.hypot(e.clientX - a.x, e.clientY - a.y) > 10) a.bewegt = true;
  }, true);
  document.addEventListener('click', e => {
    const link = e.target.closest && e.target.closest('.amboss-link');
    if (link && e.detail !== 0 && aufsetzen && aufsetzen.bewegt) { e.preventDefault(); e.stopPropagation(); }
  }, true);

  function loslassen(w) {
    schlucken = performance.now();
    clearTimeout(schluckUhr);
    schluckUhr = setTimeout(() => { schlucken = 0; }, 350);
    const a = w.spur[0];
    const b = w.spur[w.spur.length - 1];
    // Schwung in px je ms, negativ = nach links
    const v = a && b && b.t > a.t ? (b.x - a.x) / (b.t - a.t) : 0;
    const weit = Math.abs(w.dx) > window.innerWidth * 0.3 || (Math.abs(w.dx) > 40 && Math.abs(v) > 0.4 && Math.sign(v) === Math.sign(w.dx));
    if (weit && aufFrage() && kannWeiter(w.dx)) wischAbschliessen(w.dx < 0, Math.abs(w.dx), Math.abs(v));
    else zurueckfedern();
  }
  function zurueckfedern() {
    if (!app.style.transform) return;
    app.style.transition = 'transform 320ms cubic-bezier(.22, 1, .36, 1)';
    app.style.transform = '';
    clearTimeout(wischUhr);
    wischUhr = setTimeout(() => { app.style.transition = ''; }, 360);
  }
  // Nächste oder vorige Frage nach dem Wischen. Kopie und neue Karte gleiten gleich lang (160–300 ms nach dem
  // Schwung), die neue startet an der Kante der Kopie, so bleibt keine Lücke. Aufgeräumt wird über eine Uhr, nicht
  // über transitionend, das bei abgebrochenen Übergängen ausbleiben kann
  function wischAbschliessen(vor, weg, schwung) {
    const breite = window.innerWidth;
    const rest = Math.max(0, breite - weg);
    const s = vor ? -1 : 1;
    const dauer = bewegungAus() ? 0 : Math.round(Math.max(160, Math.min(300, rest / Math.max(schwung, 0.8))));
    // cloneNode kopiert nur den Aufbau, keine Ereignisbehandler; IDs raus, damit die Statuszeile eindeutig bleibt.
    // Die gemessene Lage enthält schon die Verschiebung durch den Finger (s * weg), die Kopie bekommt sie über
    // transform, ihre Grundlage ist deshalb die Karte in Ruhe
    const r = app.getBoundingClientRect();
    const links = r.left - s * weg;
    const kopie = dauer ? app.cloneNode(true) : null;
    runde.pos += vor ? 1 : -1;
    richtung = 'still';
    zeige('frage', {}, true);
    if (!kopie) return;
    kopie.removeAttribute('id');
    kopie.querySelectorAll('[id]').forEach(n => n.removeAttribute('id'));
    kopie.className = 'wisch-kopie';
    kopie.setAttribute('aria-hidden', 'true');
    kopie.inert = true;
    kopie.style.top = `${r.top}px`;
    kopie.style.left = `${links}px`;
    kopie.style.width = `${r.width}px`;
    kopie.style.transform = `translateX(${s * weg}px)`;
    document.body.append(kopie);
    wischKopie = kopie;
    app.style.transition = 'none';
    app.style.transform = `translateX(${-s * rest}px)`;
    // Lesen von offsetWidth zwingt den Browser, die Startlage zu berechnen, sonst gäbe es keinen Übergang
    void app.offsetWidth;
    const art = `transform ${dauer}ms cubic-bezier(.22, 1, .36, 1)`;
    kopie.style.transition = art;
    app.style.transition = art;
    kopie.style.transform = `translateX(${s * breite}px)`;
    app.style.transform = '';
    gleitet = true;
    clearTimeout(wischUhr);
    wischUhr = setTimeout(wischAufraeumen, dauer + 60);
  }
  // Kopie entfernen, Karte in Ruhe; auch beim Aufbau jedes Bildschirms, falls mitten im Gleiten gewechselt wird
  function wischAufraeumen() {
    clearTimeout(wischUhr);
    if (wischKopie) { wischKopie.remove(); wischKopie = null; }
    gleitet = false;
    app.style.transition = '';
    app.style.transform = '';
  }
  // Rückmeldung zum Doppeltipp an der Stelle des Fingers, denn der Stern oben ist bei langen Fragen weggescrollt.
  // Bei reduzierter Bewegung steht das Zeichen kurz still da
  function sternBlitz(x, y, an) {
    const s = el('div', { class: 'stern-blitz' + (an ? ' an' : ''), 'aria-hidden': 'true', text: an ? '★' : '☆' });
    s.style.left = `${x}px`;
    s.style.top = `${y}px`;
    document.body.append(s);
    setTimeout(() => s.remove(), 700);
  }

  // ---------- Tastatur am Laptop ----------
  // In jeder Fragerunde: 1–9 oder a–i wählen die Option an dieser Stelle wie ein Tipp darauf (Mehrfachauswahl an und
  // ab), Enter und Leertaste prüfen eine Mehrfachauswahl mit Wahl, sonst gehen sie wie → weiter; ← zurück, s Stern,
  // k Kern. Jede Taste löst denselben Knopf aus wie ein Tipp, deshalb gelten die Regeln der Probeklausur unverändert.
  // Nichts mit Strg, Alt oder Meta (Kürzel des Browsers), in Eingabefeldern oder auf der verdeckten Frage einer
  // angehaltenen Probeklausur (aufFrage). „Abgeben“ nur per Klick, damit ein gehaltenes → nicht abgibt; gehalten
  // wiederholen nur ← und →, und → bleibt an der letzten Frage stehen statt „Fertig“ auszulösen. Während des
  // Bildwechsels (umbauOffen) wirkt keine Taste, sonst träfe sie noch die alte Frage. Enter und Leertaste auf einem
  // mit Tab gewählten Knopf bleiben bei ihm. Dafür eine eigene Marke statt :focus-visible, denn Chrome zählt auch
  // einen angeklickten Knopf dazu, sobald eine Taste kommt: Enter nach einem Klick auf „2× falsch“ setzte sonst zurück
  const WAHL_TASTEN = ['123456789', 'abcdefghi'];
  let tabFokus = false;
  document.addEventListener('pointerdown', () => { tabFokus = false; }, true);
  document.addEventListener('keydown', e => {
    if (e.key === 'Tab') tabFokus = true;
    if (e.ctrlKey || e.altKey || e.metaKey || e.isComposing || !aufFrage()) return;
    const fokus = document.activeElement;
    if (fokus && fokus.closest && fokus.closest('input, select, textarea, [contenteditable]')) return;
    // Buchstaben ohne Unterschied zwischen groß und klein; Namen wie „Enter“ bleiben
    const taste = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    const pfeil = taste === 'ArrowLeft' || taste === 'ArrowRight';
    const bestaetigen = taste === 'Enter' || taste === ' ';
    const stelle = taste.length === 1 ? Math.max(WAHL_TASTEN[0].indexOf(taste), WAHL_TASTEN[1].indexOf(taste)) : -1;
    const eigene = pfeil || bestaetigen || stelle >= 0 || taste === 's' || taste === 'k';
    if (umbauOffen) { if (eigene) e.preventDefault(); return; }
    if (e.repeat && !pfeil) return;
    if (bestaetigen && tabFokus && fokus && fokus !== document.body && fokus.closest('button, a, summary')) return;
    const klick = wahl => { const k = app.querySelector(wahl); if (k && !k.disabled) { k.click(); return true; } return false; };
    let erledigt = true;
    if (stelle >= 0) {
      const k = app.querySelectorAll('.wahl .option')[stelle];
      if (k && !k.disabled) k.click(); else erledigt = false;
    } else if (bestaetigen && klick('.knopf.pruefen:not(.aus)')) {
      // Mehrfachauswahl mit gewählten Optionen geprüft
    } else if (bestaetigen || taste === 'ArrowRight') {
      erledigt = klick('.leiste.unten .weiter-knopf:not(.abgeben)' + (e.repeat ? ':not(.letzte)' : ''));
    } else if (taste === 'ArrowLeft') {
      frageZurueck();
    } else if (taste === 's') {
      erledigt = klick('.kopf .stern');
    } else if (taste === 'k') {
      erledigt = klick('.kern-knopf');
    } else {
      erledigt = false;
    }
    // Erledigte Tasten tun sonst nichts, die Leertaste scrollt dann etwa nicht
    if (erledigt) e.preventDefault();
  });

  // Offene Probeklausur verlassen (‹ oder Zurück-Geste): angehalten sichern, der Stand geht nach Drive. Sie erscheint danach nicht von selbst
  // wieder, sondern wartet als „pausiert“ auf der Seite Probeklausur
  function probeVerlassen() {
    probeSichern(true);
    abgleichPlanen();
    runde = null;
    probeMerken();
  }
  // Abbrechen auf der Pausenkarte, nach Rückfrage: ohne Wertung, ohne Eintrag im Verzeichnis, zurück zur Seite davor
  function probeAbbrechen() {
    if (!bestaetigen('Probeklausur abbrechen? Die Antworten werden nicht gewertet. Zum Bestätigen noch einmal tippen.')) return;
    probeSichern(true);
    K.probeAendern(fach().fortschritt, runde.probe.id, { abgebrochen: jetzt() }, jetzt());
    lokalSpeichern(aktivFach);
    abgleichPlanen();
    runde = null;
    probeMerken();
    zurueck();
  }
  // Rückfrage ohne Browserdialog: zweimal tippen innerhalb von drei Sekunden
  let bestaetigt = 0;
  function bestaetigen(text) {
    if (Date.now() - bestaetigt < 3000) return true;
    bestaetigt = Date.now();
    kurzHinweis(text);
    return false;
  }

  // Ende einer Runde. Mit probe: ein Durchgang der Probeklausur, mit rang: das Thema, sonst (Marathon, Sammlungen der
  // Startseite) Zahlen dieser Runde
  function bildRundeEnde(param = {}) {
    if (param.probe) return bildProbeEnde(param.probe);
    if (param.rang) return bildThemaEnde(param.rang);
    if (!runde) return bildStart();
    const fa = fach();
    // Richtig und falsch aus den Versuchen dieser Runde, dazu die Fragen der Runde, die jetzt einen Stern haben
    const zahl = { richtig: 0, falsch: 0 };
    for (const [id, vid] of Object.entries(runde.versuch)) {
      const e = fa.ix.fragen.get(id);
      const v = (fa.fortschritt.versuche[id] || []).find(x => x.id === vid && !x.geloescht);
      if (e && v) { const r = K.ergebnis(e.frage, v); if (r) zahl[r === 'falsch' ? 'falsch' : 'richtig'] += 1; }
    }
    const n = zahl.richtig + zahl.falsch;
    const sterne = runde.liste.filter(id => K.sternAn(fa.fortschritt, id)).length;
    const teile = [kopfOhneZurueck('Runde beendet')];
    teile.push(el('p', { text: `${n} beantwortet · ${zahl.richtig} richtig · ${zahl.falsch} falsch` + (sterne ? ` · ${sterne} mit Stern` : '') }));
    // Marathon: Stand über das ganze Fach. Übersprungene bleiben offen und lassen sich gleich nachholen.
    // Fragen ohne lesbare Herkunft standen am Ende, ihre Zahl steht hier
    let nochOffen = false;
    if (runde.marathon) {
      const ma = K.marathon(fa.daten, fa.fortschritt);
      const durch = ma.runde > runde.marathon.runde;
      nochOffen = !durch;
      teile.push(el('p', { class: 'unter', text: durch ? `Marathon: alle ${ma.gesamt} Fragen gekreuzt` : `Marathon: ${ma.erledigt} von ${ma.gesamt} gekreuzt, ${ma.offen.length} offen` }));
      if (runde.marathon.ohneHerkunft) teile.push(el('p', { class: 'unter klein', text: `${runde.marathon.ohneHerkunft} Fragen ohne lesbare Herkunft standen am Ende` }));
      if (!durch) teile.push(knopf('Offene kreuzen', () => { runde = null; zurueckAuf(1, marathonStarten); }, 'haupt'));
    }
    teile.push(knopf('Zur Startseite', () => { runde = null; zurueckAuf(1); }, nochOffen ? '' : 'haupt'));
    teile.push(statusZeile());
    return teile;
  }
  function kopfOhneZurueck(titel) {
    return el('h2', { text: titel });
  }

  // Ende einer Themenrunde: Kreis über alle Fragen des Themas nach ihrer letzten Antwort, ☆ N startet die markierten,
  // darunter je falsche Frage eine Zeile; antippen öffnet sie mit Lösung
  function bildThemaEnde(rang) {
    const fa = fach();
    const t = fa.ix.themen.get(rang);
    if (!t) return bildStart();
    const f = fa.fortschritt;
    const st = K.themaStand(t, f);
    const offen = st.gesamt - st.beantwortet;
    const teile = [kopf(`${t.rang} · ${t.titel}`)];
    teile.push(kreis(st.richtig, st.falsch, st.gesamt, frisch === 'ende'));
    teile.push(el('p', { class: 'kreis-zeile', text: [`${st.richtig} richtig`, `${st.falsch} falsch`, offen ? `${offen} offen` : null].filter(Boolean).join(' · ') }));
    const markiert = sammlungImThema(fa, t, 'markiert');
    if (markiert.length) teile.push(knopf(`☆ ${markiert.length}`, () => themaRunde(t, 'markiert'), 'stern-start'));
    // Falsch = letzte Antwort falsch; [x].slice(-1)[0] ist das letzte Element oder undefined
    const falsch = t.fragen.filter(q => { const l = K.ergebnisse(q, f.versuche[q.id]).slice(-1)[0]; return K.zaehlt(q) && l && l.e === 'falsch'; });
    if (falsch.length) {
      const ids = falsch.map(q => q.id);
      teile.push(el('h3', { class: 'falsch-titel', text: 'Falsch' }));
      teile.push(el('div', { class: 'falsch-liste' }, ...falsch.map((q, i) => falschZeile(q, q.nr, false, () => ansehen(ids, i)))));
    }
    teile.push(knopf('Zum Thema', () => {
      runde = null;
      const i = stapel.findIndex(s => s.name === 'thema' && s.param.rang === rang);
      if (i >= 0) zurueckAuf(i + 1); else zurueckAuf(1, () => zeige('thema', { rang }));
    }, 'haupt'));
    teile.push(knopf('Zur Startseite', () => { runde = null; zurueckAuf(1); }));
    teile.push(statusZeile());
    return teile;
  }

  // Ende eines Durchgangs der Probeklausur: Kreis über alle Fragen, bestanden ab 60 %, ☆ N startet die markierten,
  // darunter falsche und unbeantwortete; antippen öffnet die Lösungen an dieser Stelle
  function bildProbeEnde(id) {
    const fa = fach();
    const d = durchgangVon(id);
    if (!d || !d.abgegeben) return bildStart();
    const r = K.probeErgebnis(fa.ix, d);
    const soll = Math.ceil(r.gesamt * 0.6);
    const teile = [kopf(d.name)];
    teile.push(el('p', { class: 'unter', text: zeitpunkt(d.abgegeben) + (d.rekonstruiert ? ' · aus den gespeicherten Antworten' : '') }));
    teile.push(kreis(r.richtig, r.falsch, r.gesamt, frisch === 'ende'));
    teile.push(el('p', { class: 'urteil ' + (r.richtig >= soll ? 'gut' : 'schlecht'), text: `${r.richtig >= soll ? 'Bestanden' : 'Nicht bestanden'} · ab ${soll} richtig` }));
    teile.push(el('p', { class: 'kreis-zeile', text: `${r.richtig} richtig · ${r.falsch} falsch` + (r.offen ? ` · ${r.offen} ohne Antwort` : '') }));
    const sterne = d.fragen.filter(qid => fa.ix.fragen.has(qid) && K.sternAn(fa.fortschritt, qid));
    if (sterne.length) teile.push(knopf(`☆ ${sterne.length}`, () => { rundeStarten('sammlung', sterne); runde.zumEnde = true; }, 'stern-start'));
    const daneben = d.fragen.map((qid, i) => ({ qid, i })).filter(x => fa.ix.fragen.has(x.qid) && r.je[x.qid] !== 'richtig');
    if (daneben.length) {
      teile.push(el('h3', { class: 'falsch-titel', text: r.offen ? 'Falsch und ohne Antwort' : 'Falsch' }));
      teile.push(el('div', { class: 'falsch-liste' }, ...daneben.map(x => falschZeile(fa.ix.fragen.get(x.qid).frage, x.i + 1, !r.je[x.qid], () => probeOeffnen(d, x.i)))));
    }
    teile.push(knopf('Alle Fragen ansehen', () => probeOeffnen(d, 0), daneben.length ? 'leise' : 'haupt'));
    teile.push(statusZeile());
    return teile;
  }
  const zeitpunkt = iso => `${datum(K.tagVon(iso))} ${uhrzeit(iso)}`;

  // Kreis: grüner Bogen richtig, roter falsch, grauer Rest offen, in der Mitte richtig von gesamt. Die Bögen sind
  // Kreislinien mit Strichmuster (stroke-dasharray = Länge des Bogens, dann Lücke); neu = sie laufen einmal auf
  function kreis(richtig, falsch, gesamt, neu) {
    const NS = 'http://www.w3.org/2000/svg';
    const R = 52;
    const U = 2 * Math.PI * R;
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 120 120');
    svg.setAttribute('aria-hidden', 'true');
    const bogen = (klasse, anteil, ab) => {
      const c = document.createElementNS(NS, 'circle');
      for (const [k, w] of [['cx', 60], ['cy', 60], ['r', R], ['class', klasse], ['transform', 'rotate(-90 60 60)'],
        ['stroke-dasharray', `${U * anteil} ${U}`], ['stroke-dashoffset', -U * ab]]) c.setAttribute(k, w);
      return c;
    };
    const g = gesamt || 1;
    svg.append(bogen('kreis-rest', 1, 0));
    if (richtig) svg.append(bogen('kreis-gut', richtig / g, 0));
    if (falsch) svg.append(bogen('kreis-falsch', falsch / g, richtig / g));
    return el('div', { class: 'kreis' + (neu ? ' frisch' : ''), role: 'img', 'aria-label': `${richtig} von ${gesamt} richtig, ${falsch} falsch` },
      svg, el('div', { class: 'kreis-mitte' }, el('strong', { text: `${richtig}/${gesamt}` }), el('span', { text: 'richtig' })));
  }

  // Zeile je falscher Frage: Nummer, richtige Antwort, Grund in Stichworten (aus dem Lernskript). Zeichen wie an den
  // Optionen: ✓ trifft zu, ✗ trifft nicht zu (bei negativ gestellten Fragen ist die richtige Antwort die falsche
  // Aussage). leer = ohne Antwort, Nummer grau
  function falschZeile(q, nr, leer, oeffnen) {
    const richtige = (q.optionen || []).filter(o => o.richtig);
    const neg = q.typ === 'negativ';
    const antwort = richtige.length
      ? richtige.map(o => el('span', { class: 'fz-antwort' }, el('span', { class: 'zeichen ' + (neg ? 'nicht' : 'zu'), text: neg ? '✗ ' : '✓ ' }), mdZeile(o.t)))
      : [el('span', { class: 'fz-antwort' }, mdZeile(q.loesung ? q.loesung.t : 'Lösung nicht überliefert'))];
    const grund = richtige.length ? richtige.map(o => o.w).filter(Boolean).join(' · ') : (q.loesung && q.loesung.w) || '';
    return el('button', { class: 'falsch-zeile', onclick: oeffnen, 'aria-label': `Frage ${nr} öffnen` },
      el('span', { class: 'fz-nr' + (leer ? ' leer' : ''), text: String(nr) }),
      el('span', { class: 'fz-text' }, ...antwort, grund ? el('span', { class: 'fz-grund' }, mdZeile(grund)) : null),
      el('span', { class: 'fz-pfeil', text: '›' }));
  }
  // Falsche Fragen vom Ende einer Themenrunde ansehen, mit der letzten Antwort und Lösung; „Fertig“ führt zurück
  function ansehen(ids, pos) {
    const f = fach().fortschritt;
    runde = neueRunde('ansicht', ids, pos);
    runde.mischen = false;
    runde.zumEnde = true;
    for (const id of ids) { const v = K.letzterVersuch(f, id); if (v) runde.versuch[id] = v.id; }
    zeige('frage');
  }

  // ---------- Probeklausur ----------
  // Seite Probeklausur: pausierte Durchgänge zum Fortsetzen, neue starten (nicht, solange einer derselben
  // Probeklausur pausiert), darunter das Verzeichnis abgegebener Durchgänge mit Datum und Punkten
  function bildProbeWahl() {
    const fa = fach();
    const d = fa.daten;
    const teile = [kopf('Probeklausur')];
    teile.push(el('p', { class: 'unter', text: 'Wie die echte Klausur: Antworten ohne Lösung, Zeit läuft, ausgewertet wird am Ende. Uhr antippen hält an. Nach dem ersten Durchgang Probeklausur 1, in der letzten Woche Probeklausur 2.' }));
    const offen = K.probenOffen(fa.fortschritt);
    for (const x of offen) {
      teile.push(knopf(`${x.name} fortsetzen · ${uhrText(x.rest)} übrig`, () => probeOeffnen(x), 'haupt'));
    }
    for (const p of d.probeklausuren || []) {
      if (offen.some(x => x.name === p.name)) continue;
      teile.push(knopf(`${p.name} · ${p.fragen.length} Fragen · ${p.minuten} Minuten`, () => probeBeginnen(p)));
    }
    if (!(d.probeklausuren || []).length) teile.push(el('p', { text: 'Für dieses Fach gibt es keine Probeklausur.' }));
    const vz = K.probeVerzeichnis(d, fa.fortschritt);
    if (vz.length) {
      teile.push(el('h3', { text: 'Durchgänge' }));
      teile.push(el('div', { class: 'durchgaenge' }, ...vz.map(x => {
        const r = K.probeErgebnis(fa.ix, x);
        const gut = r.richtig >= Math.ceil(r.gesamt * 0.6);
        return el('button', { class: 'durchgang', onclick: () => zeige('runde-ende', { probe: x.id }) },
          el('span', { class: 'dg-zeit', text: zeitpunkt(x.abgegeben) }), el('span', { class: 'dg-name', text: x.name }),
          el('span', { class: 'dg-punkte ' + (gut ? 'gut-text' : 'rot'), text: `${r.richtig}/${r.gesamt}` }));
      })));
    }
    teile.push(statusZeile());
    return teile;
  }
  // Abgeben (letzte Frage oder Zeit um): Antworten werden Versuche mit Quelle probe, dann das Ende mit Kreis
  function probeAbgeben() {
    if (!probeOffen()) return;
    probeSichern(true);
    const fa = fach();
    const id = runde.probe.id;
    K.probeAbgeben(fa.fortschritt, id, fa.ix, jetzt(), geraet);
    lokalSpeichern(aktivFach);
    abgleichPlanen();
    runde.probe.liste = false;
    frisch = 'ende';
    zeige('runde-ende', { probe: id }, true);
  }

  // ---------- Einstellungen ----------
  // Einstellungen im Gerät speichern; ohne Speicher (privates Fenster) gelten sie bis zum Schließen
  function einstellungenSichern() {
    try { localStorage.setItem('altfragen_einstellungen', JSON.stringify(einstellungen)); } catch (e) { /* nur im Speicher */ }
  }
  function bildEinstellungen() {
    const teile = [kopf('Einstellungen')];
    const groesse = el('select', { class: 'eingabe', onchange: e => {
      einstellungen.rundeGroesse = Number(e.target.value);
      einstellungenSichern();
    } }, ...[10, 20, 30, 50].map(n => el('option', { value: n, selected: n === einstellungen.rundeGroesse || null, text: `${n} Fragen` })));
    teile.push(el('label', { class: 'feld' }, el('span', { text: 'Fragen je Runde aus ✗ und ☆' }), groesse));
    // Kompakte Auflösung als Schalter (Kästchen mit role switch, im Stil als Schiebeschalter), Standard aus
    const kompakt = el('input', { type: 'checkbox', role: 'switch', checked: einstellungen.kompakt === true || null, onchange: e => {
      einstellungen.kompakt = e.target.checked;
      einstellungenSichern();
    } });
    teile.push(el('label', { class: 'schalter' }, el('span', { class: 'schalter-text' },
      el('span', { text: 'Nach richtiger Antwort nur den Grund der Lösung' }),
      el('span', { class: 'unter klein0', text: 'Übrige hinter „Alle Gründe“. Bei falscher Antwort, in ✗, ☆ und Probeklausur alle.' })), kompakt));
    // Tastenhinweis nur mit Maus oder Trackpad (pointer: fine im Stil), am Handy nicht
    teile.push(el('p', { class: 'unter klein nur-laptop', text: 'Tasten: 1–5 oder A–E wählen, Enter weiter, ← zurück, S Stern, K Kern' }));
    teile.push(el('h3', { text: 'Drive' }));
    teile.push(el('p', { class: 'unter', text: D.gueltig() ? 'Verbunden. Der Zugang gilt eine Stunde oder bis die App geschlossen wird, danach erneuert ihn der nächste Tipp von selbst, Google blendet dafür kurz ein Fenster ein.' : 'Nicht verbunden.' }));
    teile.push(D.gueltig() ? knopf('Jetzt abgleichen', () => abgleich()) : verbindenKnopf('Verbinden', 'knopf'));
    for (const [id, fe] of Object.entries(sync.lesefehler)) {
      if (fe && fe.length) teile.push(el('p', { class: 'rot klein', text: `${faecher[id] ? faecher[id].daten.name : id}: im Lernskript nicht lesbar und übersprungen: ${fe.join(', ')}` }));
    }
    for (const fa of Object.values(faecher)) {
      teile.push(el('p', { class: 'unter klein', text: `${fa.daten.name}: Fragen vom ${new Date(fa.daten.stand).toLocaleDateString('de-DE')}, ${fa.ix.beantwortbar.length} beantwortbar` }));
    }
    teile.push(knopf('Lernstand als Datei sichern', sichern, 'leise'));
    if (D.gueltig()) teile.push(knopf('Abmelden', () => { D.abmelden(); zeige('einstellungen', {}, true); }, 'leise'));
    teile.push(el('p', { class: 'unter klein', text: `Version ${VERSION} · Gerät ${geraet}` }));
    teile.push(statusZeile());
    return teile;
  }
  function sichern() {
    const daten = Object.fromEntries(Object.entries(faecher).map(([id, fa]) => [id, fa.fortschritt]));
    const blob = new Blob([JSON.stringify(daten, null, 1)], { type: 'application/json' });
    const a = el('a', { href: URL.createObjectURL(blob), download: `altfragen-lernstand-${heute()}.json` });
    document.body.append(a);
    a.click();
    a.remove();
  }

  const BILDER = {
    start: bildStart, themen: bildThemen, thema: bildThema, frage: bildFrage, 'runde-ende': bildRundeEnde,
    'probe-wahl': bildProbeWahl, kern: bildKern, einstellungen: bildEinstellungen, faecher: bildFaecher, ranking: bildRanking, hunt: bildHunt,
    vorlesung: bildVorlesung,
  };

  // ---------- Start ----------
  laden().then(() => {
    stapel.push({ name: 'start', param: {} });
    history.replaceState({ n: 1 }, '');
    // Eine unterbrochene Probeklausur erscheint angehalten an der Stelle, wo sie war
    if (probeWiederherstellen()) zeige('frage');
    else zeichnen();
    // Google im Hintergrund laden; ist der Schlüssel dieses Tabs noch gültig, sofort abgleichen
    D.vorbereiten(KONFIG.clientId, BEREICH).then(() => { if (D.gueltig()) abgleich(); else statusZeichnen(); }).catch(() => statusZeichnen());
  });
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
})();
