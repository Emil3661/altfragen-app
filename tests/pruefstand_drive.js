// Attrappe von web/drive.js für den Prüfstand (tests/pruefstand.py), gleiche Schnittstelle ohne Google.
// Dateien liegen beim Prüfstand-Server unter _fern/<Datei-ID>: Lesen holt sie dort, Schreiben schickt sie per PUT
// zurück. So teilen sich mehrere Browser (Handy, Laptop) ein „Drive“ wie in echt. Angemeldet = Merker im Browser.
const Drive = (() => {
  const AN = 'pruef_angemeldet';
  let nachAnmeldung = null;
  const gueltig = () => localStorage.getItem(AN) === '1';
  function pruefen() {
    if (!gueltig()) { const e = new Error('nicht angemeldet'); e.code = 401; throw e; }
  }
  // Antwort des Servers wie bei drive.js in Fehler übersetzen: 5xx und Netzfehler gelten als vorübergehend
  async function anfrage(url, optionen = {}) {
    pruefen();
    let r;
    try { r = await fetch(url, { cache: 'no-store', ...optionen }); } catch (e) { e.voruebergehend = true; throw e; }
    if (!r.ok) {
      const e = new Error(`Drive ${r.status}: ${url}`);
      e.code = r.status;
      e.drive = true;
      e.voruebergehend = r.status >= 500;
      throw e;
    }
    return r;
  }
  return {
    vorbereiten: () => Promise.resolve(),
    anmelden: () => { localStorage.setItem(AN, '1'); return Promise.resolve(); },
    kannStillErneuern: () => false,
    abmelden: () => localStorage.removeItem(AN),
    beiAnmeldung: f => { nachAnmeldung = f; },
    gueltig,
    suchen: async rolle => (pruefen(), rolle === 'config' ? [{ id: 'altfragen-app.json', name: 'altfragen-app.json' }] : []),
    metadaten: async id => (await anfrage(`_fern/${encodeURIComponent(id)}?meta=1`)).json(),
    lesen: async id => (await anfrage(`_fern/${encodeURIComponent(id)}`)).text(),
    schreiben: async (id, text) => (await anfrage(`_fern/${encodeURIComponent(id)}`, { method: 'PUT', body: text })).json(),
  };
})();
