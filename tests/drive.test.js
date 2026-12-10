// Prüft, dass web/drive.js den Google-Zugriffsschlüssel nur im Arbeitsspeicher hält: nie in localStorage,
// ein alter Eintrag aus früheren Fassungen wird beim Laden gelöscht, 401 verwirft ihn.
// Läuft ohne Browser: drive.js wird in einer eigenen Umgebung mit nachgebautem Google, fetch und localStorage geladen.
// Aufruf: node --test tests/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const QUELLE = fs.readFileSync(path.join(__dirname, '..', 'web', 'drive.js'), 'utf8');

// Baut eine Umgebung wie im Browser. antworten: Funktion url -> {status, json}, die fetch zurückgibt
function umgebung(vorher = {}, antworten = () => ({ status: 200, json: {} })) {
  const speicher = new Map(Object.entries(vorher));
  const localStorage = {
    getItem: k => (speicher.has(k) ? speicher.get(k) : null),
    setItem: (k, v) => speicher.set(k, String(v)),
    removeItem: k => speicher.delete(k),
  };
  const google = {
    accounts: {
      oauth2: {
        // Der Token-Client antwortet sofort mit einem Schlüssel, wie nach einem erfolgreichen Google-Fenster
        initTokenClient: cfg => ({ requestAccessToken: () => cfg.callback({ access_token: 'GEHEIM-123', expires_in: 3600 }) }),
        revoke: (_t, f) => f && f(),
      },
    },
  };
  const fetch = async url => {
    const a = antworten(url);
    return { ok: a.status >= 200 && a.status < 300, status: a.status, statusText: '', json: async () => a.json, text: async () => JSON.stringify(a.json) };
  };
  const ctx = { localStorage, google, fetch, setTimeout, clearTimeout, Date, Promise, JSON, Error, TypeError, Number, encodeURIComponent };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(QUELLE + '\nglobalThis.Drive = Drive;', ctx);
  return { Drive: ctx.Drive, speicher };
}

const warten = () => new Promise(f => setTimeout(f, 10));

test('alter Schlüssel aus localStorage wird beim Laden gelöscht und nicht benutzt', () => {
  const alt = JSON.stringify({ token: 'ALT', ablauf: Date.now() + 3600e3 });
  const { Drive, speicher } = umgebung({ altfragen_zugang: alt, altfragen_konto: 'a@b.de' });
  assert.strictEqual(speicher.has('altfragen_zugang'), false);
  assert.strictEqual(speicher.get('altfragen_konto'), 'a@b.de');
  assert.strictEqual(Drive.gueltig(), false);
});

test('nach der Anmeldung gilt der Schlüssel, steht aber nirgends in localStorage', async () => {
  const { Drive, speicher } = umgebung({}, url => (url.includes('/about') ? { status: 200, json: { user: { emailAddress: 'emil@example.org' } } } : { status: 200, json: {} }));
  await Drive.vorbereiten('client', 'bereich');
  await Drive.anmelden();
  await warten();
  assert.strictEqual(Drive.gueltig(), true);
  for (const [k, v] of speicher) assert.ok(!v.includes('GEHEIM-123'), `Schlüssel in localStorage unter ${k}`);
  // Das Konto wird gemerkt, damit das Erneuern ohne Kontoauswahl geht
  assert.strictEqual(speicher.get('altfragen_konto'), 'emil@example.org');
});

test('eine neue Umgebung (App geschlossen und neu geöffnet) hat keinen Schlüssel mehr', async () => {
  const erste = umgebung();
  await erste.Drive.vorbereiten('client', 'bereich');
  await erste.Drive.anmelden();
  const zweite = umgebung(Object.fromEntries(erste.speicher));
  assert.strictEqual(zweite.Drive.gueltig(), false);
});

test('401 von Drive verwirft den Schlüssel', async () => {
  const { Drive } = umgebung({}, url => (url.includes('/about') ? { status: 200, json: {} } : { status: 401, json: { error: { message: 'abgelaufen' } } }));
  await Drive.vorbereiten('client', 'bereich');
  await Drive.anmelden();
  await warten();
  await assert.rejects(Drive.lesen('datei'), e => e.code === 401);
  assert.strictEqual(Drive.gueltig(), false);
});

test('Abmelden löscht Schlüssel und Konto', async () => {
  const { Drive, speicher } = umgebung({ altfragen_konto: 'a@b.de' });
  await Drive.vorbereiten('client', 'bereich');
  await Drive.anmelden();
  Drive.abmelden();
  assert.strictEqual(Drive.gueltig(), false);
  assert.strictEqual(speicher.has('altfragen_konto'), false);
});
