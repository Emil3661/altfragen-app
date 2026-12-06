"""Prüfstand der Altfragen-App: klickt die App mit Playwright in Handy- und Laptopgröße durch, ohne Google.

Rein: web/, eine ältere Fassung als Git-Tag, die App-Dateien auf Drive (Fragen und Lernstand, nur gelesen, als Kopie)
und tests/pruefstand_drive.js statt drive.js. Raus: Bericht auf der Konsole, Bildschirmfotos in
build/_pruefstand/bilder, Rückgabewert 1 bei jedem Fehler.

Ablauf:
1. Ältere Fassung im Handy-Browser: zwei Antworten, die nur im Gerät liegen (Drive gesperrt)
2. Neue Fassung im selben Browser: Die Antworten müssen noch da sein und nach Drive gehen (Update ohne Verlust)
3. Handy, dann Laptop: in allen Fächern Marathon, je eine richtige und eine falsche Antwort, Stern, Fortsetzen,
   ✗-Runde, Heute falsch, alle Zahlen und Ringe der Startseite gegen die Lernlogik; am Handy Wischen Bild für Bild,
   Doppeltipp, Dauerwischen mit gedrosselter CPU und Zurücksetzen einer Frage; Abgleich, Neuladen. Der Laptop muss die Antworten des
   Handys sehen und das Handy danach die des Laptops. Konsolenfehler und HTTP-Fehler zählen als Fehler.

Nicht im CI (kein test_ im Namen): braucht Chrome, Playwright und die Drive-Dateien.
Aufruf: python tests/pruefstand.py [--alt v1.22] [--sichtbar] [--nur mibi innere]
"""
import argparse
import base64
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from PIL import Image
from playwright.sync_api import expect, sync_playwright

REPO = Path(__file__).resolve().parent.parent
ARBEIT = REPO / 'build' / '_pruefstand'
FERN = ARBEIT / 'fern'
BILDER = ARBEIT / 'bilder'
DRIVE_APP = Path('G:/Meine Ablage/01 Studium/Organisation/Altfragen-App')
PORT = 8765
ADRESSE = f'http://localhost:{PORT}/'
# Was der Server gerade ausliefert und ob „Drive“ Schreiben ablehnt (wie ein Ausfall)
ZUSTAND = {'web': REPO / 'web', 'sperre': False}
FEHLER = []
WARNUNGEN = []


def pruefe(bedingung, text):
    if not bedingung:
        FEHLER.append(text)
        print('  FEHLER', text)
    return bedingung


def zeit(datei):
    return datetime.fromtimestamp(datei.stat().st_mtime, timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


# ---------- Server: Seite aus ZUSTAND['web'], drive.js als Attrappe, _fern/ als gemeinsames „Drive“ ----------
class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def translate_path(self, path):
        p = unquote(urlparse(path).path)
        if p == '/drive.js':
            return str(REPO / 'tests' / 'pruefstand_drive.js')
        return str(Path(ZUSTAND['web']) / (p.lstrip('/') or 'index.html'))

    def antwort(self, inhalt, art='application/json'):
        self.send_response(200)
        self.send_header('Content-Type', art)
        self.send_header('Content-Length', str(len(inhalt)))
        self.end_headers()
        self.wfile.write(inhalt)

    def do_GET(self):
        u = urlparse(self.path)
        if not u.path.startswith('/_fern/'):
            return super().do_GET()
        datei = FERN / unquote(u.path[len('/_fern/'):])
        if not datei.is_file():
            return self.send_error(404)
        if 'meta' in parse_qs(u.query):
            return self.antwort(json.dumps({'id': datei.name, 'modifiedTime': zeit(datei)}).encode())
        self.antwort(datei.read_bytes())

    def do_PUT(self):
        u = urlparse(self.path)
        if not u.path.startswith('/_fern/'):
            return self.send_error(405)
        laenge = int(self.headers.get('Content-Length', 0))
        inhalt = self.rfile.read(laenge)
        if ZUSTAND['sperre']:
            return self.send_error(503)
        datei = FERN / unquote(u.path[len('/_fern/'):])
        datei.write_bytes(inhalt)
        self.antwort(json.dumps({'id': datei.name, 'modifiedTime': zeit(datei)}).encode())


class Server(ThreadingHTTPServer):
    # Schließt der Browser eine Verbindung mitten in der Antwort (Tab zu, Service Worker bricht ab), ist das kein Fehler
    def handle_error(self, request, adresse):
        if not isinstance(sys.exc_info()[1], (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            super().handle_error(request, adresse)


def daten_vorbereiten():
    """Kopie der Drive-Dateien als „Drive“ des Prüfstands, Konfiguration mit Dateinamen statt Datei-IDs."""
    shutil.rmtree(FERN, ignore_errors=True)
    FERN.mkdir(parents=True)
    BILDER.mkdir(parents=True, exist_ok=True)
    cfg = json.loads((DRIVE_APP / 'altfragen-app.json').read_text('utf-8'))
    faecher = []
    for f in cfg['faecher']:
        for art in ('fragen', 'fortschritt'):
            shutil.copy(DRIVE_APP / f'{art}-{f["id"]}.json', FERN / f'{art}-{f["id"]}.json')
        faecher.append({'id': f['id'], 'name': f['name'], 'fragen': f'fragen-{f["id"]}.json',
                        'fortschritt': f'fortschritt-{f["id"]}.json', 'lernskript': None})
    shutil.copy(DRIVE_APP / 'hunt.json', FERN / 'hunt.json')
    (FERN / 'altfragen-app.json').write_text(json.dumps({'format': 1, 'faecher': faecher, 'hunt': 'hunt.json'},
                                                        ensure_ascii=False), 'utf-8')
    return faecher


def alte_fassung(tag):
    ziel = ARBEIT / 'alt'
    shutil.rmtree(ziel, ignore_errors=True)
    roh = subprocess.run(['git', '-C', str(REPO), 'archive', tag, 'web'], capture_output=True, check=True).stdout
    tarfile.open(fileobj=io.BytesIO(roh)).extractall(ziel, filter='data')
    return ziel / 'web'


def fern_versuche(fach):
    """Versuch-IDs im „Drive“, mit ! für zurückgenommene."""
    f = json.loads((FERN / f'fortschritt-{fach}.json').read_text('utf-8') or '{}')
    return {v['id'] + ('!' if v.get('geloescht') else '') for vs in f.get('versuche', {}).values() for v in vs}


# ---------- Browser ----------
# Stand eines Fachs aus dem Speicher der App (IndexedDB), ausgewertet mit der Lernlogik der Seite (Kern)
STAND_JS = """async fach => {
  const db = await new Promise((ok, err) => { const r = indexedDB.open('altfragen', 1); r.onsuccess = () => ok(r.result); r.onerror = () => err(r.error); });
  const hol = k => new Promise((ok, err) => { const r = db.transaction('kv').objectStore('kv').get(k); r.onsuccess = () => ok(r.result); r.onerror = () => err(r.error); });
  const fr = await hol('fragen:' + fach);
  const fo = await hol('fortschritt:' + fach);
  db.close();
  if (!fr) return null;
  const d = fr.daten;
  const f = Kern.vervollstaendigen(fo || Kern.leererFortschritt(fach), fach);
  const aus = { name: d.name, falsch: Kern.falschSammlung(d, f).map(x => x.frage.id), markiert: Kern.markiertSammlung(d, f).map(x => x.frage.id),
    tempoOffen: Kern.tempo(d, f, Kern.tagVon(Date.now())).offen,
    versuche: Object.values(f.versuche).flat().map(v => v.id + (v.geloescht ? '!' : '')) };
  if (Kern.marathon) {
    const m = Kern.marathon(d, f);
    Object.assign(aus, { erledigt: m.erledigt, gesamt: m.gesamt, runde: m.runde, ohneHerkunft: m.ohneHerkunft, offenZahl: m.offen.length,
      offen: m.offen.slice(0, 3).map(x => ({ id: x.frage.id, rang: x.thema.rang, nr: x.frage.nr, typ: x.frage.typ, optionen: x.frage.optionen.map(o => !!o.richtig) })) });
  }
  if (Kern.ringe) {
    aus.ringe = Kern.ringe(d, f);
    aus.heute = Kern.heuteFalsch(d, f, Kern.lerntag(new Date().toISOString())).map(x => x.frage.id);
    aus.sterne = Object.keys(f.sterne).filter(id => Kern.sternAn(f, id));
  }
  return aus;
}"""


class Geraet:
    def __init__(self, p, name, profil, art, sichtbar):
        self.name = name
        if art == 'handy':
            g = dict(p.devices['Pixel 7'])
            g.pop('default_browser_type', None)
        else:
            g = {'viewport': {'width': 1366, 'height': 800}}
        self.ctx = p.chromium.launch_persistent_context(str(profil), channel='chrome', headless=not sichtbar, **g)
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        self.page.set_default_timeout(20000)
        self.erlaubt = []
        self.page.on('console', self.konsole)
        self.page.on('pageerror', lambda e: pruefe(False, f'{self.name}: Skriptfehler {e}'))
        self.page.on('response', self.http)

    def konsole(self, m):
        if any(re.search(x, m.text) for x in self.erlaubt):
            return
        if m.type == 'error':
            pruefe(False, f'{self.name}: Konsole {m.text}')
        elif m.type == 'warning':
            WARNUNGEN.append(f'{self.name}: {m.text}')

    def http(self, r):
        if r.status >= 400 and not (ZUSTAND['sperre'] and r.status == 503):
            pruefe(False, f'{self.name}: HTTP {r.status} {r.url}')

    def stand(self, fach):
        return self.page.evaluate(STAND_JS, fach)

    def start(self):
        self.page.wait_for_selector('.startkopf')

    def breite_ok(self, wo):
        b = self.page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        pruefe(b[0] <= b[1], f'{self.name}: {wo} breiter als der Bildschirm ({b[0]} > {b[1]})')

    def foto(self, name):
        self.page.screenshot(path=str(BILDER / f'{self.name}-{name}.png'), full_page=True)

    def fach(self, name):
        self.page.click('.fachwahl')
        self.page.locator('button.balken').filter(
            has=self.page.locator('strong', has_text=re.compile('^' + re.escape(name) + '$'))).first.click()
        self.start()
        pruefe(self.page.locator('.fachwahl span').first.inner_text() == name, f'{self.name}: Fach {name} nicht gewählt')

    def schliessen(self):
        self.ctx.close()


def anmelden(g):
    g.page.goto(ADRESSE)
    g.page.click('text=Mit Google anmelden')
    g.start()


def kopf_pruefen(g, q, stelle, gesamt, wo):
    # Der neue Bildschirm steht erst nach dem Übergang im DOM (View Transitions): auf ihn warten, höchstens 3 s
    soll = f'{q["rang"]} · Frage {q["nr"]} · {stelle}/{gesamt}'
    try:
        expect(g.page.locator('.kopf .marke')).to_have_text(soll, timeout=3000)
    except AssertionError:
        pruefe(False, f'{g.name} {wo}: Kopf „{g.page.locator(".kopf .marke").inner_text()}“, erwartet „{soll}“')


def beantworten(g, q, richtig, wo):
    """Antwort nach den Daten: richtig oder absichtlich falsch. Runde 1 zeigt die Optionen in Datenreihenfolge."""
    p = g.page
    opts = q['optionen']
    if q['typ'] == 'offen' or not opts:
        p.click('button:text-is("Lösung zeigen")')
        p.click('button:text-is("Gewusst")' if richtig else 'button:text-is("Falsch")')
        soll = 'Gewusst' if richtig else 'Falsch'
    else:
        knoepfe = p.locator('.wahl .option')
        pruefe(knoepfe.count() == len(opts), f'{g.name} {wo}: {knoepfe.count()} Optionen statt {len(opts)}')
        ja = [i for i, r in enumerate(opts) if r]
        nein = [i for i, r in enumerate(opts) if not r]
        if len(ja) > 1:
            for i in (ja if richtig else (nein[:1] or ja[:1])):
                knoepfe.nth(i).click()
            p.click('button:text-is("Prüfen")')
        else:
            knoepfe.nth(ja[0] if richtig else nein[0]).click()
        soll = 'Richtig' if richtig else 'Falsch'
    p.wait_for_selector('.urteil')
    ist = p.locator('.urteil').inner_text()
    pruefe(ist == soll, f'{g.name} {wo}: Urteil „{ist}“, erwartet „{soll}“')


def zahlen_pruefen(g, fach, wo):
    """Marathon, ✗, ☆ und offene Fragen der Startseite gegen die Lernlogik auf dem gespeicherten Stand."""
    time.sleep(0.4)
    s = g.stand(fach)
    p = g.page
    soll = (f'Runde {s["runde"]} · ' if s['runde'] > 1 else '') + f'{s["erledigt"]}/{s["gesamt"]}'
    ist = p.locator('.marathon-stand').inner_text()
    pruefe(ist == soll, f'{g.name} {wo}: Marathon „{ist}“, erwartet „{soll}“')
    pruefe(p.locator('button.zahl[title="Je falsch"]').get_attribute('aria-label') == f'Je falsch: {len(s["falsch"])}', f'{g.name} {wo}: ✗ falsch')
    pruefe(p.locator('button.zahl[title="Markiert"]').get_attribute('aria-label') == f'Markiert: {len(s["markiert"])}', f'{g.name} {wo}: ☆ falsch')
    unter = p.locator('.karte p.klein').inner_text()
    pruefe(f'{s["tempoOffen"]} Fragen offen' in unter or (not s['tempoOffen'] and 'vollständig' in unter),
           f'{g.name} {wo}: „{unter}“ passt nicht zu {s["tempoOffen"]} offen')
    pruefe(p.locator('.karte h2', has_text='Weiter im Plan').count() == 1, f'{g.name} {wo}: Weiter im Plan fehlt')
    r = s['ringe']
    ring = f'{r["gekreuzt"]} von {r["gesamt"]} Altfragen gekreuzt, {r["richtig"]} richtig'
    ist = p.locator('.ringe').get_attribute('aria-label')
    pruefe(ist == ring, f'{g.name} {wo}: Ringe „{ist}“, erwartet „{ring}“')
    # Heute falsch nur, wenn es heute falsche gibt, mit ihrer Zahl
    knopf = p.locator('button.heute')
    if s['heute']:
        pruefe(knopf.count() == 1 and knopf.get_attribute('aria-label') == f'Heute falsch: {len(s["heute"])}',
               f'{g.name} {wo}: Heute falsch fehlt oder zählt falsch ({len(s["heute"])})')
    else:
        pruefe(knopf.count() == 0, f'{g.name} {wo}: Heute falsch ohne falsche Antworten')
    return s


def marathon_fach(g, fach, name):
    """Ein Fach: Marathon von der ersten offenen Frage, richtig mit Stern, dann falsch, verlassen, fortsetzen, ✗."""
    p = g.page
    wo = f'{name}'
    g.fach(name)
    s0 = zahlen_pruefen(g, fach, wo)
    p.click('button.marathon')
    kopf_pruefen(g, s0['offen'][0], s0['erledigt'] + 1, s0['gesamt'], wo + ' erste')
    g.breite_ok(f'{name} Frage')
    beantworten(g, s0['offen'][0], True, wo + ' erste')
    # Bewegung nur einmal je Aktion: Auflösung beim Antworten, nach dem Stern nur noch der Stern
    if p.locator('.wahl .option').count():
        pruefe(p.locator('.wahl.frisch').count() == 1, f'{g.name} {wo}: Auflösung ohne Bewegung')
    pruefe(p.locator('.urteil.frisch').count() == 1, f'{g.name} {wo}: Urteil ohne Bewegung')
    p.click('.stern')
    pruefe(p.locator('.stern.an').count() == 1, f'{g.name} {wo}: Stern nicht gesetzt')
    pruefe(p.locator('.stern.frisch').count() == 1 and p.locator('.wahl.frisch, .urteil.frisch').count() == 0,
           f'{g.name} {wo}: Bewegung nach dem Stern falsch')
    p.click('button:text-is("Weiter ›")')
    # Übergang wie bei iOS: Richtung vor, nach ‹ zurück (View Transitions, sonst Klasse rein-* an #app)
    richtung = lambda: p.evaluate("document.documentElement.dataset.richtung || document.getElementById('app').className")
    pruefe('vor' in richtung(), f'{g.name} {wo}: Weiter ohne Übergang nach vorn')
    kopf_pruefen(g, s0['offen'][1], s0['erledigt'] + 2, s0['gesamt'], wo + ' zweite')
    beantworten(g, s0['offen'][1], False, wo + ' zweite')
    p.click('.kopf .zurueck')
    g.start()
    pruefe('zurueck' in richtung(), f'{g.name} {wo}: ‹ ohne Übergang zurück')
    # Die Ringe laufen vom Stand vor der Runde zum neuen
    lauf = p.evaluate("[...document.querySelectorAll('.ringe .bogen')].some(b => b.getAnimations().length > 0)")
    pruefe(lauf, f'{g.name} {wo}: Ringe ohne Bewegung nach der Runde')
    s1 = zahlen_pruefen(g, fach, wo + ' danach')
    pruefe(s1['erledigt'] == s0['erledigt'] + 2, f'{g.name} {wo}: gekreuzt {s0["erledigt"]} → {s1["erledigt"]}')
    pruefe(s0['offen'][1]['id'] in s1['falsch'], f'{g.name} {wo}: falsche Antwort fehlt in ✗')
    pruefe(s0['offen'][0]['id'] in s1['markiert'], f'{g.name} {wo}: Stern fehlt in ☆')
    pruefe(s1['offen'][0]['id'] == s0['offen'][2]['id'], f'{g.name} {wo}: Fortsetzen nicht bei der dritten')
    # Fortsetzen an der Stelle
    p.click('button.marathon')
    kopf_pruefen(g, s1['offen'][0], s1['erledigt'] + 1, s1['gesamt'], wo + ' fortsetzen')
    p.click('.kopf .zurueck')
    g.start()
    # ✗-Runde startet mit einer Frage
    p.click('button.zahl[title="Je falsch"]')
    p.wait_for_selector('.kopf .marke')
    p.click('.kopf .zurueck')
    g.start()
    # Heute falsch: die falsche Antwort von eben ist dabei, die Runde umfasst alle, eine Antwort zählt wie im Thema
    # und nimmt keine Frage heraus
    pruefe(s0['offen'][1]['id'] in s1['heute'], f'{g.name} {wo}: falsche Antwort fehlt in Heute falsch')
    p.click('button.heute')
    expect(p.locator('.kopf .marke')).to_contain_text(f' · 1/{len(s1["heute"])}', timeout=3000)
    irgendwie_beantworten(g)
    p.click('.kopf .zurueck')
    g.start()
    s2 = zahlen_pruefen(g, fach, wo + ' nach Heute falsch')
    pruefe(len(s2['versuche']) == len(s1['versuche']) + 1, f'{g.name} {wo}: Antwort in Heute falsch nicht gebucht')
    pruefe(set(s1['heute']) <= set(s2['heute']), f'{g.name} {wo}: Heute falsch hat Fragen verloren')
    return s2


def wischen(g, x0, y0, x1, y1, schritte=8, pause=0.012):
    """Wischgeste mit dem Finger über die Chrome-Schnittstelle (CDP), wie echte Touch-Ereignisse."""
    punkt = lambda k: [{'x': x0 + (x1 - x0) * k / schritte, 'y': y0 + (y1 - y0) * k / schritte}]
    g.cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': punkt(0)})
    for k in range(1, schritte + 1):
        time.sleep(pause)
        g.cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': punkt(k)})
    g.cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})


# Meldet jeden abgebrochenen Bildschirmwechsel als Konsolenfehler; die App selbst übergeht den Abbruch still
WACHE_JS = """() => {
  if (!document.startViewTransition || document.startViewTransition.wache) return;
  const o = document.startViewTransition.bind(document);
  document.startViewTransition = cb => {
    const t = o(cb);
    const r = document.documentElement.dataset.richtung;
    t.ready.catch(e => console.error('Bildschirmwechsel ' + r + ' abgebrochen: ' + e.message));
    return t;
  };
  document.startViewTransition.wache = true;
}"""


def dunkle_spalten(png):
    """Anteil der Spalten, die im Inhaltsbereich ganz dunkel sind: freie oder schwarze Flächen im Bild."""
    b = Image.open(io.BytesIO(png)).convert('L')
    a = b.crop((0, 60, b.width, min(b.height, 520)))
    return sum(1 for x in range(a.width) if a.crop((x, 0, x + 1, a.height)).getextrema()[1] < 30) / a.width


def aufnehmen(g, aktion):
    """Jedes Bild, das der Browser während aktion zeichnet (Bildschirmaufzeichnung über CDP), als dunkle Spalten."""
    bilder = []

    def bild(e):
        bilder.append(base64.b64decode(e['data']))
        g.cdp.send('Page.screencastFrameAck', {'sessionId': e['sessionId']})
    g.cdp.on('Page.screencastFrame', bild)
    g.cdp.send('Page.startScreencast', {'format': 'png', 'everyNthFrame': 1})
    g.page.wait_for_timeout(300)
    aktion()
    g.page.wait_for_timeout(900)
    g.cdp.send('Page.stopScreencast')
    g.cdp.remove_listener('Page.screencastFrame', bild)
    return [dunkle_spalten(x) for x in bilder]


def wischen_pruefen(g, fach, name):
    """Handy, im Marathon: nach links nächste, nach rechts vorige Frage, an der ersten nur Gummiband; vom Rand aus,
    langsam und kurz oder beim Scrollen nichts; Doppeltipp auf den Fragetext schaltet den Stern; kein Versuch dabei,
    ein Tipp auf eine Option beantwortet weiterhin."""
    p = g.page
    g.cdp = g.ctx.new_cdp_session(p)
    g.fach(name)
    p.evaluate(WACHE_JS)
    s = g.stand(fach)
    p.click('button.marathon')
    marke = p.locator('#app .kopf .marke')
    stelle = lambda k: f' · {s["erledigt"] + k}/{s["gesamt"]}'
    expect(marke).to_contain_text(stelle(1), timeout=3000)
    b = p.viewport_size['width']
    m, y = b / 2, 300
    verschoben = lambda: p.evaluate("document.getElementById('app').style.transform")

    def bleibt(wo):
        time.sleep(0.6)
        pruefe(stelle(1) in marke.inner_text(), f'{g.name}: {wo} hat die Frage gewechselt')
        pruefe(verschoben() == '', f'{g.name}: nach {wo} nicht zurückgefedert')

    wischen(g, m - 100, y, m + 150, y)
    bleibt('Wischen vor die erste Frage')
    wischen(g, m + 120, y, m - 120, y)
    expect(marke).to_contain_text(stelle(2), timeout=3000)
    wischen(g, m - 120, y, m + 120, y)
    expect(marke).to_contain_text(stelle(1), timeout=3000)
    # Kein schwarzes Zwischenbild: Der Streifen, den das Ziehen freilegt, ist höchstens so breit wie der Weg des
    # Fingers, nach dem Loslassen deckt ihn sofort die neue Seite. Ein Übergang läuft in beide Richtungen
    for wo, x0, x1, soll in (('nach links', m + 75, m - 75, 2), ('nach rechts', m - 75, m + 75, 1)):
        werte = aufnehmen(g, lambda: wischen(g, x0, y, x1, y))
        expect(marke).to_contain_text(stelle(soll), timeout=3000)
        grenze = werte[0] + 150 / b + 0.05
        pruefe(max(werte) <= grenze, f'{g.name}: Wischen {wo} mit dunklem Zwischenbild ({max(werte):.2f} > {grenze:.2f})')
        pruefe(len(werte) >= 12, f'{g.name}: Wischen {wo} ohne Übergang ({len(werte)} Bilder)')
        k = werte.index(max(werte))
        danach = werte[min(k + 2, len(werte) - 1)]
        pruefe(danach <= werte[0] + 0.05, f'{g.name}: Wischen {wo}, Streifen nach dem Loslassen nicht gleich bedeckt ({danach:.2f})')
    wischen(g, b - 6, y, b - 260, y)
    bleibt('Wischen vom rechten Rand')
    wischen(g, m, y, m - 70, y, schritte=7, pause=0.05)
    bleibt('kurzes langsames Ziehen')
    # Doppeltipp auf den Fragetext: Stern um, noch einmal: zurück
    box = p.locator('#app .stamm').bounding_box()
    tx, ty = box['x'] + box['width'] / 2, box['y'] + min(10, box['height'] / 2)
    vorher = p.locator('#app .stern').get_attribute('aria-pressed')
    for soll in ('false' if vorher == 'true' else 'true', vorher):
        p.touchscreen.tap(tx, ty)
        p.touchscreen.tap(tx, ty)
        try:
            expect(p.locator('#app .stern')).to_have_attribute('aria-pressed', soll, timeout=2000)
        except AssertionError:
            pruefe(False, f'{g.name}: Doppeltipp hat den Stern nicht auf {soll} gestellt')
        time.sleep(0.5)
    # Senkrecht mit etwas Seitenbewegung: scrollt, wechselt nicht
    wischen(g, m + 30, 800, m - 15, 250)
    bleibt('senkrechtes Ziehen')
    p.evaluate('window.scrollTo(0, 0)')
    # Abgebrochene Geste (etwa vom System übernommen): Karte federt zurück, nichts bleibt gesperrt
    g.cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': m, 'y': y}]})
    for k in range(1, 7):
        g.cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': m - 12 * k, 'y': y}]})
    g.cdp.send('Input.dispatchTouchEvent', {'type': 'touchCancel', 'touchPoints': []})
    bleibt('abgebrochene Geste')
    pruefe(len(g.stand(fach)['versuche']) == len(s['versuche']), f'{g.name}: Wischen oder Doppeltipp hat einen Versuch gebucht')
    # Tipp gleich nach dem Wischen, während die neue Karte noch gleitet: muss die Antwort buchen
    wischen(g, m + 75, y, m - 75, y)
    expect(marke).to_contain_text(stelle(2), timeout=3000)
    if p.locator('#app .wahl .option').count():
        p.locator('#app .wahl .option').first.tap()
        try:
            p.wait_for_selector('#app .urteil', timeout=3000)
        except Exception:
            pruefe(False, f'{g.name}: Tipp direkt nach dem Wischen ging ins Leere')
        # Doppeltipp auch auf gelösten Optionen (deaktivierte Knöpfe)
        time.sleep(0.5)
        p.locator('#app .wahl .option').last.scroll_into_view_if_needed()
        box = p.locator('#app .wahl .option').last.bounding_box()
        vorher = p.locator('#app .stern').get_attribute('aria-pressed')
        p.touchscreen.tap(box['x'] + 30, box['y'] + 15)
        p.touchscreen.tap(box['x'] + 30, box['y'] + 15)
        try:
            expect(p.locator('#app .stern')).to_have_attribute('aria-pressed', 'false' if vorher == 'true' else 'true', timeout=2000)
        except AssertionError:
            pruefe(False, f'{g.name}: Doppeltipp auf gelöster Option ohne Wirkung')
    p.click('.kopf .zurueck')
    g.start()


def kennzahlen(g):
    """Ereignisbehandler, Knoten und Speicher nach Speicherbereinigung, dazu Fenstergröße und Zoom."""
    g.cdp.send('HeapProfiler.collectGarbage')
    m = {x['name']: x['value'] for x in g.cdp.send('Performance.getMetrics')['metrics']}
    fenster = g.page.evaluate('[window.innerWidth, window.visualViewport ? window.visualViewport.scale : 1]')
    return {'behandler': m['JSEventListeners'], 'knoten': m['Nodes'], 'speicher': m['JSHeapUsedSize'], 'fenster': fenster}


def wischen_dauer(g, fach, name):
    """Android-Emulation mit vierfach gedrosselter CPU: 40 Wischzüge paarweise hin und zurück, dann 20 schnelle
    ohne Pause, dazwischen Doppeltipps. Danach keine Kopie übrig, Karte in Ruhe, Fenster unverändert, Behandler,
    Knoten und Speicher nicht gewachsen, ein Tipp bucht weiter die Antwort."""
    p = g.page
    g.fach(name)
    p.click('button.marathon')
    marke = p.locator('#app .kopf .marke')
    expect(marke).to_contain_text(' · ', timeout=3000)
    g.cdp.send('Performance.enable')
    g.cdp.send('Emulation.setCPUThrottlingRate', {'rate': 4})
    m, y = p.viewport_size['width'] / 2, 300
    start = marke.inner_text()
    vorher = kennzahlen(g)
    for k in range(20):
        wischen(g, m + 90, y, m - 90, y, schritte=5, pause=0.01)
        p.wait_for_timeout(450)
        wischen(g, m - 90, y, m + 90, y, schritte=5, pause=0.01)
        p.wait_for_timeout(450)
        if k % 5 == 4:
            box = p.locator('#app .stamm').bounding_box()
            p.touchscreen.tap(box['x'] + 20, box['y'] + 8)
            p.touchscreen.tap(box['x'] + 20, box['y'] + 8)
            p.wait_for_timeout(400)
    pruefe(marke.inner_text() == start, f'{g.name}: nach 40 Wischzügen hin und zurück „{marke.inner_text()}“ statt „{start}“')
    nachher = kennzahlen(g)
    pruefe(nachher['behandler'] <= vorher['behandler'] + 5, f'{g.name}: Ereignisbehandler {vorher["behandler"]} → {nachher["behandler"]}')
    pruefe(nachher['knoten'] <= vorher['knoten'] + 200, f'{g.name}: Knoten {vorher["knoten"]} → {nachher["knoten"]}')
    pruefe(nachher['speicher'] <= vorher['speicher'] + 3e6, f'{g.name}: Speicher {vorher["speicher"] / 1e6:.1f} → {nachher["speicher"] / 1e6:.1f} MB')
    for k in range(20):
        wischen(g, m + (90 if k % 2 == 0 else -90), y, m - (90 if k % 2 == 0 else -90), y, schritte=3, pause=0.005)
    p.wait_for_timeout(800)
    zustand = p.evaluate("[document.querySelectorAll('.wisch-kopie').length, document.getElementById('app').style.transform, window.innerWidth, window.visualViewport ? window.visualViewport.scale : 1]")
    pruefe(zustand[0] == 0, f'{g.name}: {zustand[0]} Kopien der Karte übrig')
    pruefe(zustand[1] == '', f'{g.name}: Karte nach dem Wischen verschoben ({zustand[1]})')
    pruefe(zustand[2:] == vorher['fenster'], f'{g.name}: Fenster nach dem Wischen {zustand[2:]} statt {vorher["fenster"]}')
    # Tipp 150 ms nach einem schnellen Zug: Chrome darf ihn nicht als Stopp eines Flings schlucken, die App nicht als
    # Klick des Wischens
    for k in range(4):
        if p.locator('#app .wahl .option').count() and not p.locator('#app .urteil').count():
            break
        wischen(g, m + 90, y, m - 90, y, schritte=3, pause=0.005)
        p.wait_for_timeout(500)
    wischen(g, m + 90, y, m - 90, y, schritte=3, pause=0.005)
    wischen(g, m - 90, y, m + 90, y, schritte=3, pause=0.005)
    p.wait_for_timeout(150)
    if p.locator('#app .wahl .option').count() and not p.locator('#app .urteil').count():
        p.locator('#app .wahl .option').first.tap()
        try:
            p.wait_for_selector('#app .urteil, #app button:text-is("Prüfen"):not(.aus)', timeout=4000)
        except Exception:
            pruefe(False, f'{g.name}: Tipp nach dem Dauerwischen ging ins Leere')
    else:
        pruefe(False, f'{g.name}: nach dem Dauerwischen keine offene Frage mit Optionen zum Tippen')
    g.cdp.send('Emulation.setCPUThrottlingRate', {'rate': 1})
    p.click('.kopf .zurueck')
    g.start()


def zuruecksetzen_pruefen(g, fach, name):
    """Handy, ✗-Runde: „N× falsch“ im Kopf zweimal antippen setzt die Frage zurück. Ein schneller Doppeltipp darauf
    fragt nur, erst ein zweiter Tipp nach der Pause löscht. Danach fehlt sie in ✗, ihre Versuche sind Grabsteine.
    Neu beantwortet lässt sie sich über „1× falsch“ oder „1× richtig“ wieder zurücksetzen. Text ist nicht markierbar."""
    p = g.page
    g.fach(name)
    vorher = g.stand(fach)
    knopf = p.locator('button.zahl[title="Je falsch"]')
    if not vorher['falsch'] or knopf.is_disabled():
        pruefe(False, f'{g.name}: keine falsche Frage zum Zurücksetzen in {name}')
        return
    knopf.click()
    chip = p.locator('#app .verlauf')
    expect(chip).to_contain_text('× falsch', timeout=3000)
    chip.tap()
    chip.tap()
    p.wait_for_timeout(300)
    pruefe(chip.inner_text() == 'Zurücksetzen?', f'{g.name}: Doppeltipp auf „× falsch“ ohne Rückfrage ({chip.inner_text()})')
    pruefe(g.stand(fach)['falsch'] == vorher['falsch'], f'{g.name}: schneller Doppeltipp hat schon zurückgesetzt')
    p.wait_for_timeout(300)
    chip.tap()
    expect(p.locator('#app .verlauf')).to_have_count(0, timeout=3000)
    nachher = g.stand(fach)
    weg = set(vorher['falsch']) - set(nachher['falsch'])
    pruefe(len(weg) == 1 and len(nachher['falsch']) == len(vorher['falsch']) - 1, f'{g.name}: Zurücksetzen nahm {len(weg)} Fragen aus ✗')
    tot = [v for v in nachher['versuche'] if v.endswith('!')]
    pruefe(len(tot) > len([v for v in vorher['versuche'] if v.endswith('!')]), f'{g.name}: Zurücksetzen ohne Grabstein')
    pruefe(not p.locator('#app .urteil').count(), f'{g.name}: Frage nach dem Zurücksetzen nicht ungelöst')
    # Jede gekreuzte Frage, auch eine richtige: beantworten, dann über „N× falsch“ oder „N× richtig“ zurücksetzen
    irgendwie_beantworten(g)
    expect(chip).to_have_text(re.compile(r'^1× (falsch|richtig)$'), timeout=3000)
    chip.tap()
    p.wait_for_timeout(500)
    chip.tap()
    expect(p.locator('#app .verlauf')).to_have_count(0, timeout=3000)
    pruefe(len([v for v in g.stand(fach)['versuche'] if not v.endswith('!')]) == len([v for v in nachher['versuche'] if not v.endswith('!')]),
           f'{g.name}: neue Antwort nach dem Zurücksetzen nicht gelöscht')
    # Kein Markieren von Text, auch nicht im Fragetext
    pruefe(p.evaluate("getComputedStyle(document.querySelector('#app .stamm')).userSelect") == 'none', f'{g.name}: Fragetext markierbar')
    p.click('.kopf .zurueck')
    g.start()


def irgendwie_beantworten(g):
    """Erste Option (bei mehreren richtigen danach Prüfen), offene Frage als gewusst."""
    p = g.page
    if p.locator('.wahl .option').count():
        p.locator('.wahl .option').first.click()
        if p.locator('button:text-is("Prüfen")').count():
            p.click('button:text-is("Prüfen")')
    else:
        p.click('button:text-is("Lösung zeigen")')
        p.click('button:text-is("Gewusst")')
    p.wait_for_selector('.urteil')


def marathon_bis_ende(g, fach, name, beantworten_alle):
    """Marathon bis zur letzten offenen Frage. Ohne Antworten: Abschluss nennt die offenen, „Offene kreuzen“ setzt
    bei der ersten fort. Mit Antworten: alle gekreuzt, die Startseite zeigt Runde 2 bei 0."""
    p = g.page
    g.fach(name)
    s = g.stand(fach)
    p.click('button.marathon')
    for k in range(s['offenZahl']):
        # Erst weiter, wenn die Frage an Stelle k da ist; sonst träfe ein Tipp noch den alten Bildschirm
        expect(p.locator('.kopf .marke')).to_contain_text(f' · {s["erledigt"] + k + 1}/', timeout=3000)
        if beantworten_alle:
            irgendwie_beantworten(g)
        p.click('button:text-is("Fertig")' if k == s['offenZahl'] - 1 else 'button:text-is("Weiter ›")')
    p.wait_for_selector('text=Runde beendet')
    text = p.locator('#app').inner_text()
    if beantworten_alle:
        pruefe(f'Marathon: alle {s["gesamt"]} Fragen gekreuzt' in text, f'{g.name}: Abschluss nach allen Fragen fehlt')
        p.click('button:text-is("Zur Startseite")')
        g.start()
        s2 = zahlen_pruefen(g, fach, 'Runde 2')
        pruefe(s2['runde'] == 2 and s2['erledigt'] == 0, f'{g.name}: nach allen Fragen Runde {s2["runde"]}, {s2["erledigt"]} gekreuzt')
        # Runde 2 beginnt wieder mit der jüngsten Klausur
        p.click('button.marathon')
        kopf_pruefen(g, s2['offen'][0], 1, s2['gesamt'], 'Runde 2')
        p.click('.kopf .zurueck')
    else:
        pruefe(f'{s["offenZahl"]} offen' in text, f'{g.name}: Abschluss nennt die offenen nicht')
        p.click('button:text-is("Offene kreuzen")')
        kopf_pruefen(g, s['offen'][0], s['erledigt'] + 1, s['gesamt'], 'Offene kreuzen')
        p.click('.kopf .zurueck')
    g.start()


def rundgang(g):
    """Übrige Bildschirme einmal öffnen, damit dort kein Fehler steckt."""
    p = g.page
    p.click('button:text-is("Themen")')
    p.wait_for_selector('.balken')
    g.breite_ok('Themen')
    p.locator('.balken').first.click()
    p.wait_for_selector('text=1 · Meditricks zum Thema, ganz')
    g.foto('thema')
    p.click('.kopf .zurueck')
    p.click('.kopf .zurueck')
    for knopf, warte in (('Ranking', 'table.rang'), ('Probeklausur', 'text=Wie die echte Klausur'), ('Hunt', 'text=Lernwünsche')):
        g.start()
        p.click(f'button:text-is("{knopf}")')
        p.wait_for_selector(warte)
        g.breite_ok(knopf)
        p.click('.kopf .zurueck')
    g.start()
    p.click('.zahnrad')
    p.wait_for_selector('text=Version')
    version = p.locator('text=/^Version /').inner_text()
    p.click('.kopf .zurueck')
    g.start()
    return version


def abgleichen(g, faecher, wo):
    """Jetzt abgleichen und warten, bis jede Antwort des Geräts im „Drive“ steht."""
    p = g.page
    p.click('.zahnrad')
    p.click('button:text-is("Jetzt abgleichen")')
    ende = time.time() + 60
    fehlend = {}
    while time.time() < ende:
        fehlend = {f['id']: g.stand(f['id'])['versuche'] for f in faecher}
        fehlend = {k: set(v) - fern_versuche(k) for k, v in fehlend.items()}
        if not any(fehlend.values()):
            break
        time.sleep(1)
    pruefe(not any(fehlend.values()), f'{g.name} {wo}: nicht auf Drive: { {k: len(v) for k, v in fehlend.items() if v} }')
    p.click('.kopf .zurueck')
    g.start()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--alt', default='v1.22', help='Git-Tag der Fassung, die Emil gerade benutzt')
    ap.add_argument('--sichtbar', action='store_true')
    ap.add_argument('--nur', nargs='*', help='nur diese Fächer durchkreuzen (IDs), für schnelle Läufe')
    arg = ap.parse_args()

    faecher = daten_vorbereiten()
    kreuzen = [f for f in faecher if not arg.nur or f['id'] in arg.nur]
    alt = alte_fassung(arg.alt)
    for profil in ('handy', 'laptop'):
        shutil.rmtree(ARBEIT / f'profil-{profil}', ignore_errors=True)
    server = Server(('localhost', PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            # 1. Ältere Fassung: zwei Antworten in Innere, Drive lehnt ab, sie liegen nur im Gerät
            print(f'1. {arg.alt}: Antworten nur im Gerät')
            ZUSTAND['web'] = alt
            g = Geraet(p, 'handy', ARBEIT / 'profil-handy', 'handy', arg.sichtbar)
            anmelden(g)
            ZUSTAND['sperre'] = True
            g.erlaubt = [r'status of 503']
            g.fach('Innere Teil 1')
            g.page.click('.karte button.haupt')
            g.page.locator('section.karte', has_text='3 · Fragen').locator('button.haupt').click()
            for _ in range(2):
                if g.page.locator('.wahl .option').count():
                    g.page.locator('.wahl .option').first.click()
                    if g.page.locator('button:text-is("Prüfen")').count():
                        g.page.click('button:text-is("Prüfen")')
                else:
                    g.page.click('button:text-is("Lösung zeigen")')
                    g.page.click('button:text-is("Gewusst")')
                g.page.wait_for_selector('.urteil')
                g.page.click('button:text-is("Weiter ›")')
            time.sleep(1)
            nur_lokal = set(g.stand('innere')['versuche'])
            pruefe(len(nur_lokal) == 2, f'alte Fassung: {len(nur_lokal)} Versuche statt 2')
            pruefe(not (nur_lokal & fern_versuche('innere')), 'alte Fassung: Antworten trotz Sperre auf Drive')
            g.schliessen()
            ZUSTAND['sperre'] = False

            # 2. Neue Fassung im selben Browser
            print('2. neue Fassung: Lernstand übernommen und abgeglichen')
            ZUSTAND['web'] = REPO / 'web'
            g = Geraet(p, 'handy', ARBEIT / 'profil-handy', 'handy', arg.sichtbar)
            g.page.goto(ADRESSE)
            g.start()
            pruefe(nur_lokal <= set(g.stand('innere')['versuche']), 'Update: Antworten aus dem Gerät verloren')
            ende = time.time() + 30
            while time.time() < ende and not nur_lokal <= fern_versuche('innere'):
                time.sleep(1)
            pruefe(nur_lokal <= fern_versuche('innere'), 'Update: Antworten aus dem Gerät nicht nach Drive')
            g.page.reload()
            g.start()
            g.page.click('.zahnrad')
            version = g.page.locator('text=/^Version /').inner_text()
            print('   ', version)
            g.page.click('.kopf .zurueck')
            g.start()

            # 3. Handy, dann Laptop: alle Fächer
            staende = {}
            for name, art in (('handy', 'handy'), ('laptop', 'laptop')):
                print(f'3. {name}: alle Fächer')
                if name == 'laptop':
                    g.schliessen()
                    g = Geraet(p, 'laptop', ARBEIT / 'profil-laptop', 'laptop', arg.sichtbar)
                    anmelden(g)
                    # Der Laptop sieht nach der Anmeldung alles, was das Handy beantwortet hat
                    for f in faecher:
                        pruefe(staende[f['id']] <= set(g.stand(f['id'])['versuche']), f'laptop: Antworten des Handys fehlen in {f["name"]}')
                g.foto('start')
                g.breite_ok('Start')
                for f in kreuzen:
                    marathon_fach(g, f['id'], f['name'])
                    print(f'   {f["name"]} ok' if not FEHLER else f'   {f["name"]} ({len(FEHLER)} Fehler bisher)')
                if art == 'handy':
                    wischen_pruefen(g, kreuzen[0]['id'], kreuzen[0]['name'])
                    print('   Wischen ok' if not FEHLER else f'   Wischen ({len(FEHLER)} Fehler bisher)')
                    wischen_dauer(g, kreuzen[-1]['id'], kreuzen[-1]['name'])
                    print('   Dauerwischen ok' if not FEHLER else f'   Dauerwischen ({len(FEHLER)} Fehler bisher)')
                    zuruecksetzen_pruefen(g, kreuzen[0]['id'], kreuzen[0]['name'])
                    print('   Zurücksetzen ok' if not FEHLER else f'   Zurücksetzen ({len(FEHLER)} Fehler bisher)')
                g.fach('MiBi Teil 1')
                g.page.click('button.marathon')
                g.foto('frage')
                g.page.click('.kopf .zurueck')
                g.start()
                if 'mibi' in [f['id'] for f in kreuzen]:
                    marathon_bis_ende(g, 'mibi', 'MiBi Teil 1', beantworten_alle=(name == 'laptop'))
                rundgang(g)
                abgleichen(g, faecher, 'Abgleich')
                vorher = {f['id']: set(g.stand(f['id'])['versuche']) for f in faecher}
                g.page.reload()
                g.start()
                for f in faecher:
                    pruefe(vorher[f['id']] == set(g.stand(f['id'])['versuche']), f'{name}: nach Neuladen anders in {f["name"]}')
                zahlen_pruefen(g, 'mibi', 'nach Neuladen')
                staende = vorher

            # Das Handy holt die Antworten des Laptops
            g.schliessen()
            g = Geraet(p, 'handy', ARBEIT / 'profil-handy', 'handy', arg.sichtbar)
            g.page.goto(ADRESSE)
            g.start()
            ende = time.time() + 40
            while time.time() < ende and not all(staende[f['id']] <= set(g.stand(f['id'])['versuche']) for f in faecher):
                time.sleep(1)
            for f in faecher:
                pruefe(staende[f['id']] <= set(g.stand(f['id'])['versuche']), f'handy: Antworten des Laptops fehlen in {f["name"]}')
            g.schliessen()
    finally:
        server.shutdown()

    print(f'\n{len(FEHLER)} Fehler, {len(WARNUNGEN)} Warnungen')
    for w in sorted(set(WARNUNGEN))[:20]:
        print('  Warnung', w)
    return 1 if FEHLER else 0


if __name__ == '__main__':
    sys.exit(main())
