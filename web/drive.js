// Anmeldung mit Google und Zugriff auf Drive, nur für Dateien, die das Cloud-Projekt der App angelegt hat (drive.file).
// Der Zugriffsschlüssel gilt eine Stunde und liegt nur im Arbeitsspeicher: Andere Seiten unter derselben Adresse
// (github.io) können localStorage mitlesen, den Arbeitsspeicher nicht. Nach dem Schließen der App fehlt er, der
// nächste Tipp holt einen neuen. Dafür wird nur das Konto gemerkt: Mit ihm als Hinweis öffnet Google ein kurzes
// Fenster ohne Kontoauswahl, das sich selbst schließt. Browser erlauben das nur nach einer Berührung.
const Drive = (() => {
  const API = 'https://www.googleapis.com/drive/v3';
  const UPLOAD = 'https://www.googleapis.com/upload/drive/v3';
  // Hier lag der Schlüssel in älteren Fassungen; wird beim Start gelöscht
  const MERKER_ALT = 'altfragen_zugang';
  const KONTO = 'altfragen_konto';
  // So lange wartet eine Anmeldung auf Google, danach gilt sie als abgebrochen
  const ANMELDUNG_MAX_MS = 2 * 60 * 1000;
  let client = null;
  let zugang = null;
  let wartend = null;
  let laufend = null;
  let nachAnmeldung = null;
  // Zählt Abmeldungen hoch. Eine Rückmeldung von Google oder eine Kontoabfrage aus der Zeit davor wird verworfen
  let epoche = 0;
  let anfrageEpoche = 0;

  try { localStorage.removeItem(MERKER_ALT); } catch (e) { /* ohne Speicher gibt es nichts zu löschen */ }

  const konto = () => { try { return localStorage.getItem(KONTO) || ''; } catch (e) { return ''; } };
  function zugangMerken(z) {
    zugang = z;
  }
  // Die Mailadresse des angemeldeten Kontos, als Hinweis für Google beim nächsten Erneuern
  async function kontoMerken() {
    const e = epoche;
    try {
      const a = await (await anfrage(`${API}/about?fields=user(emailAddress)`)).json();
      if (e === epoche && a.user && a.user.emailAddress) localStorage.setItem(KONTO, a.user.emailAddress);
    } catch (f) { /* ohne Konto fragt Google beim nächsten Mal nach dem Konto */ }
  }

  // Gilt der Schlüssel noch mindestens eine Minute?
  function frisch(z) {
    return !!(z && z.token && z.ablauf - Date.now() > 60 * 1000);
  }
  function gueltig() {
    return frisch(zugang);
  }

  // Google-Skript laden und den Token-Client anlegen. Ohne Netz bleibt die App benutzbar, nur ohne Abgleich.
  function vorbereiten(clientId, bereich) {
    if (client) return Promise.resolve();
    return new Promise((fertig, fehler) => {
      const start = () => {
        client = google.accounts.oauth2.initTokenClient({
          client_id: clientId,
          scope: bereich,
          // Ein Schlüssel wird immer übernommen, auch wenn Google das Fenster vorher als geschlossen gemeldet hat
          // (im installierten Modus kann GIS den Fensterzustand nicht immer lesen). Ausnahme: inzwischen abgemeldet
          callback: antwort => {
            const w = wartend;
            wartend = null;
            if (anfrageEpoche !== epoche) return;
            if (antwort.error || !antwort.access_token) { if (w) w.fehler(new Error(antwort.error || 'keine Anmeldung')); return; }
            zugangMerken({ token: antwort.access_token, ablauf: Date.now() + Number(antwort.expires_in || 3600) * 1000 });
            if (!konto()) kontoMerken();
            if (w) w.fertig();
            else if (nachAnmeldung) nachAnmeldung();
          },
          error_callback: f => {
            if (!wartend) return;
            const w = wartend;
            wartend = null;
            w.fehler(new Error(f && f.type === 'popup_closed' ? 'Fenster geschlossen' : (f && f.type) || 'Anmeldung gescheitert'));
          },
        });
        fertig();
      };
      if (window.google && google.accounts && google.accounts.oauth2) { start(); return; }
      const s = document.createElement('script');
      s.src = 'https://accounts.google.com/gsi/client';
      s.async = true;
      s.onload = start;
      s.onerror = () => fehler(new Error('Google nicht erreichbar'));
      document.head.appendChild(s);
    });
  }

  // Muss aus einem Tipp heraus aufgerufen werden. prompt '' = Zustimmung nur beim ersten Mal,
  // login_hint = gemerktes Konto, dann ohne Kontoauswahl.
  // Läuft schon eine Anmeldung, warten weitere Aufrufer auf dieselbe. neu = true (Tipp auf „Verbinden“) verwirft
  // eine laufende und fragt neu, damit ein liegen gebliebenes Google-Fenster nie den Weg versperrt.
  // Meldet sich Google nicht, gilt die Anmeldung nach zwei Minuten als gescheitert.
  function anmelden(neu = false) {
    if (!client) return Promise.reject(new Error('Google nicht geladen'));
    if (laufend && !neu) return laufend;
    if (wartend) { wartend.fehler(new Error('Anmeldung neu gestartet')); wartend = null; }
    anfrageEpoche = epoche;
    const diese = new Promise((fertig, fehler) => {
      // w = diese eine Anfrage; die Uhr gibt nur sie frei, nicht eine spätere
      const w = {};
      const uhr = setTimeout(() => {
        if (wartend === w) wartend = null;
        fehler(new Error('Google hat nicht geantwortet'));
      }, ANMELDUNG_MAX_MS);
      w.fertig = () => { clearTimeout(uhr); fertig(); };
      w.fehler = f => { clearTimeout(uhr); fehler(f); };
      wartend = w;
      const k = konto();
      client.requestAccessToken(k ? { prompt: '', login_hint: k } : { prompt: '' });
    });
    laufend = diese;
    diese.catch(() => {}).finally(() => { if (laufend === diese) laufend = null; });
    return diese;
  }
  // Still erneuern geht nur, wenn Google geladen ist und auf diesem Gerät schon einmal ein Konto angemeldet war
  function kannStillErneuern() {
    return !!client && !laufend && !!konto();
  }

  function abmelden() {
    epoche += 1;
    if (wartend) { wartend.fehler(new Error('abgemeldet')); wartend = null; }
    if (zugang && window.google) google.accounts.oauth2.revoke(zugang.token, () => {});
    zugangMerken(null);
    try { localStorage.removeItem(KONTO); } catch (e) { /* nichts zu tun */ }
  }
  function beiAnmeldung(f) {
    nachAnmeldung = f;
  }

  // Eine Anfrage an Drive. 401 = Schlüssel abgelaufen: verwerfen, damit die App neu fragt, aber nur, wenn
  // inzwischen kein neuerer angekommen ist.
  // Vorübergehende Fehler (Netz weg: fetch wirft TypeError „Failed to fetch“; Drive überlastet: 429, 5xx) still
  // wiederholen, nach 1,5 und 4 Sekunden. wiederholen = false für Schreiben, das vorher den Stand der Datei
  // geprüft hat (Lernskript): Eine späte Wiederholung könnte inzwischen in Docs gesetzte Haken überschreiben.
  // Bleibt der Fehler, trägt er e.voruebergehend = true, damit der Abgleich ihn still später erneut versucht.
  const PAUSEN = [1500, 4000];
  async function anfrage(url, optionen = {}, wiederholen = true) {
    for (let i = 0; ; i++) {
      try {
        return await einmal(url, optionen);
      } catch (e) {
        e.voruebergehend = e instanceof TypeError || e.code === 429 || (e.code >= 500 && e.code < 600);
        if (!e.voruebergehend || !wiederholen || i >= PAUSEN.length) throw e;
        await new Promise(weiter => setTimeout(weiter, PAUSEN[i]));
      }
    }
  }
  async function einmal(url, optionen) {
    if (!gueltig()) { const e = new Error('nicht angemeldet'); e.code = 401; throw e; }
    const benutzt = zugang.token;
    const antwort = await fetch(url, { ...optionen, headers: { ...(optionen.headers || {}), Authorization: 'Bearer ' + benutzt } });
    if (antwort.status === 401 && zugang && zugang.token === benutzt) zugangMerken(null);
    if (!antwort.ok) {
      let text = '';
      try { text = (await antwort.json()).error.message; } catch (e) { text = antwort.statusText; }
      const e = new Error(`Drive ${antwort.status}: ${text}`);
      e.code = antwort.status;
      e.drive = true;
      // Drive meldet zu viele Anfragen auch als 403 („Rate Limit Exceeded“): wie 429 behandeln
      if (antwort.status === 403 && /rate limit/i.test(text)) e.code = 429;
      throw e;
    }
    return antwort;
  }
  // Antworttext lesen; bricht die Verbindung dabei ab, ist das ebenfalls ein vorübergehender Fehler
  async function koerper(antwort, art) {
    try { return await antwort[art](); } catch (e) { e.voruebergehend = true; throw e; }
  }

  // Dateien dieser Anwendung mit einer bestimmten Rolle (appProperties.altfragenApp) finden.
  async function suchen(rolle) {
    const q = `appProperties has { key='altfragenApp' and value='${rolle}' } and trashed = false`;
    const url = `${API}/files?spaces=drive&pageSize=50&fields=files(id,name,modifiedTime)&q=${encodeURIComponent(q)}`;
    return (await koerper(await anfrage(url), 'json')).files || [];
  }

  async function metadaten(id) {
    return koerper(await anfrage(`${API}/files/${encodeURIComponent(id)}?fields=id,name,modifiedTime,md5Checksum,size`), 'json');
  }

  async function lesen(id) {
    return koerper(await anfrage(`${API}/files/${encodeURIComponent(id)}?alt=media`, { cache: 'no-store' }), 'text');
  }

  // Inhalt ersetzen, die Datei-ID bleibt. Raus: neue modifiedTime. wiederholen wie bei anfrage()
  async function schreiben(id, text, mime, wiederholen = true) {
    const url = `${UPLOAD}/files/${encodeURIComponent(id)}?uploadType=media&fields=id,modifiedTime`;
    return koerper(await anfrage(url, { method: 'PATCH', headers: { 'Content-Type': mime + '; charset=UTF-8' }, body: text }, wiederholen), 'json');
  }

  return { vorbereiten, anmelden, kannStillErneuern, abmelden, beiAnmeldung, gueltig, suchen, metadaten, lesen, schreiben };
})();
