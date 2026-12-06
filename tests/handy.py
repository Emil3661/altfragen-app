"""Prüfstand am echten Android-Handy über USB, für Änderungen an Gesten und Bewegung.

Rein: Handy mit USB-Debugging, entsperrt, Chrome. Das Skript richtet adb ein (Chrome-Fernsteuerung auf 9222, Handy
erreicht den Server auf 8766), öffnet die Testseite in einem Chrome-Tab und meldet sich bei der Drive-Attrappe an.
Eigene Herkunft localhost:8766 mit eigenem Lernstand, die echte App bleibt unberührt.
Raus: Bericht auf der Konsole, Rückgabewert 1 bei jedem Fehler.

Aufruf: python tests/handy.py auto    Wischzüge wie ein Finger und schnelle, je danach Tipp, Doppeltipp, langer Druck;
                                      blättert, bucht, markiert nichts, Behandler, Knoten, Speicher, Fenster stabil
        python tests/handy.py server  nur der Server, für einen Handtest auf der offenen Testseite
        python tests/handy.py lesen   Fehler, Tipps, Klicks und Kennzahlen der Testseite nach dem Handtest
"""
import json
import sys
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pruefstand as P  # noqa: E402

PORT = 8766
ADB = 'C:/Users/joong/AppData/Local/Microsoft/WinGet/Packages/Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe/platform-tools/adb.exe'
ADRESSE = f'http://localhost:{PORT}/'
P.FERN = P.ARBEIT / 'fern-handy'
FEHLER = []

# Fehler und Konsole der Seite sammeln, damit sie auch nach einem Handtest lesbar sind
SAMMLER_JS = """() => {
  if (window.__fehler) return;
  window.__fehler = [];
  addEventListener('error', e => window.__fehler.push('error ' + e.message));
  addEventListener('unhandledrejection', e => window.__fehler.push('promise ' + (e.reason && e.reason.message || e.reason)));
  const o = console.error.bind(console);
  console.error = (...a) => { window.__fehler.push('console ' + a.join(' ')); o(...a); };
  window.__klicks = 0; window.__tipps = 0;
  document.addEventListener('click', () => window.__klicks++, true);
  document.addEventListener('pointerup', e => { if (e.pointerType === 'touch') window.__tipps++; }, true);
}"""


def pruefe(b, text):
    if not b:
        FEHLER.append(text)
        print('  FEHLER', text)
    return b


def finger(cdp, x0, y0, x1, y1, schritte, pause):
    pt = lambda k: [{'x': x0 + (x1 - x0) * k / schritte, 'y': y0 + (y1 - y0) * k / schritte}]
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': pt(0)})
    for k in range(1, schritte + 1):
        time.sleep(pause)
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': pt(k)})
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})


def tipp(cdp, x, y):
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y}]})
    time.sleep(0.04)
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})


def kennzahlen(cdp, page):
    cdp.send('HeapProfiler.collectGarbage')
    m = {x['name']: x['value'] for x in cdp.send('Performance.getMetrics')['metrics']}
    f = page.evaluate('[innerWidth, innerHeight, visualViewport ? visualViewport.scale : 1]')
    return {'behandler': m['JSEventListeners'], 'knoten': m['Nodes'], 'speicher_mb': round(m['JSHeapUsedSize'] / 1e6, 1), 'fenster': f}


def testseite(browser):
    for ctx in browser.contexts:
        for pg in ctx.pages:
            if pg.url.startswith(ADRESSE):
                return ctx, pg
    return None, None


def auto(p):
    browser = p.chromium.connect_over_cdp('http://localhost:9222')
    ctx, page = testseite(browser)
    if not page:
        ctx = browser.contexts[0]
        page = ctx.new_page()
    cdp = ctx.new_cdp_session(page)
    cdp.send('Storage.clearDataForOrigin', {'origin': ADRESSE.rstrip('/'), 'storageTypes': 'all'})
    page.goto(ADRESSE)
    if page.evaluate('document.visibilityState') != 'visible':
        print('Seite nicht sichtbar: Handy entsperren, Chrome im Vordergrund')
        return 1
    page.click('text=Mit Google anmelden')
    page.wait_for_selector('.startkopf', timeout=30000)
    page.evaluate(SAMMLER_JS)
    print('Version', page.evaluate("fetch('app.js').then(r => r.text()).then(t => t.match(/VERSION = '([^']+)'/)[1])"))
    page.click('.fachwahl')
    page.locator('button.balken', has_text='MiBi Teil 1').first.click()
    page.wait_for_selector('.startkopf')
    page.click('button.marathon')
    marke = page.locator('#app .kopf .marke')
    marke.wait_for()
    w, h = page.evaluate('[innerWidth, innerHeight]')
    m, y = w / 2, min(320, h / 2)
    cdp.send('Performance.enable')
    vorher = kennzahlen(cdp, page)
    print('vorher', vorher)
    start = marke.inner_text()
    zuege = 0
    # Wie ein Finger: 16 kleine Schritte in rund 130 ms, dann schnelle mit 4 Schritten; nach jedem Paar dieselbe Frage
    for k in range(30):
        schnell = k >= 20
        s, pa = (4, 0.004) if schnell else (16, 0.008)
        finger(cdp, m + 100, y, m - 100, y, s, pa)
        time.sleep(0.35)
        pruefe(marke.inner_text() != start, f'Zug {zuege + 1} nach links hat nicht weitergeblättert')
        finger(cdp, m - 100, y, m + 100, y, s, pa)
        zuege += 2
        time.sleep(0.15 if k % 5 == 4 else 0.4)
        if k % 5 == 4:
            # Tipp 150 ms nach dem Zug auf die erste Option: muss buchen, dann zurücknehmen
            opt = page.locator('#app .wahl .option')
            if opt.count() and not page.locator('#app .urteil').count():
                b = opt.first.bounding_box()
                tipp(cdp, b['x'] + 40, b['y'] + b['height'] / 2)
                try:
                    page.wait_for_selector('#app .urteil, #app button:text-is("Prüfen"):not(.aus)', timeout=3000)
                except Exception:
                    pruefe(False, f'Tipp nach Zug {zuege} ging ins Leere')
                time.sleep(0.4)
                if page.locator('text=Antwort zurücknehmen').count():
                    page.locator('text=Antwort zurücknehmen').click()
                    time.sleep(0.4)
            # Doppeltipp auf den Fragetext: Stern um und zurück
            st = page.locator('#app .stern')
            alt = st.get_attribute('aria-pressed')
            b = page.locator('#app .stamm').bounding_box()
            for soll in ('false' if alt == 'true' else 'true', alt):
                tipp(cdp, b['x'] + 20, b['y'] + 8)
                time.sleep(0.08)
                tipp(cdp, b['x'] + 20, b['y'] + 8)
                time.sleep(0.6)
                pruefe(st.get_attribute('aria-pressed') == soll, f'Doppeltipp nach Zug {zuege}: Stern {st.get_attribute("aria-pressed")} statt {soll}')
                markiert = page.evaluate('String(getSelection())')
                pruefe(not markiert, f'Doppeltipp nach Zug {zuege} markiert Text: „{markiert}“')
            # Einzelner Tipp und langer Druck auf den Fragetext markieren auch nichts
            tipp(cdp, b['x'] + 60, b['y'] + 8)
            time.sleep(0.5)
            cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': b['x'] + 60, 'y': b['y'] + 8}]})
            time.sleep(0.9)
            cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
            time.sleep(0.5)
            markiert = page.evaluate('String(getSelection())')
            pruefe(not markiert, f'Tipp oder langer Druck nach Zug {zuege} markiert Text: „{markiert}“')
        pruefe(marke.inner_text() == start, f'nach Zug {zuege}: „{marke.inner_text()}“ statt „{start}“')
        start = marke.inner_text()
    time.sleep(1)
    nachher = kennzahlen(cdp, page)
    print('nachher', nachher, f'({zuege} Wischzüge)')
    z = page.evaluate("[document.querySelectorAll('.wisch-kopie').length, document.getElementById('app').style.transform]")
    pruefe(z == [0, ''], f'Reste nach dem Wischen: {z}')
    pruefe(nachher['behandler'] <= vorher['behandler'] + 5, f'Behandler {vorher["behandler"]} → {nachher["behandler"]}')
    pruefe(nachher['knoten'] <= vorher['knoten'] + 200, f'Knoten {vorher["knoten"]} → {nachher["knoten"]}')
    pruefe(nachher['speicher_mb'] <= vorher['speicher_mb'] + 3, f'Speicher {vorher["speicher_mb"]} → {nachher["speicher_mb"]} MB')
    pruefe(nachher['fenster'] == vorher['fenster'], f'Fenster {vorher["fenster"]} → {nachher["fenster"]}')
    f = page.evaluate('window.__fehler')
    pruefe(not f, f'Fehler auf der Seite: {f}')
    print(f'{len(FEHLER)} Fehler')
    page.evaluate('window.__fehler.length = 0; window.__klicks = 0; window.__tipps = 0')
    (P.ARBEIT / 'handy_vorher.json').write_text(json.dumps(kennzahlen(cdp, page)))
    return 1 if FEHLER else 0


def lesen(p):
    browser = p.chromium.connect_over_cdp('http://localhost:9222')
    ctx, page = testseite(browser)
    if not page:
        print('Testseite nicht offen')
        return 1
    cdp = ctx.new_cdp_session(page)
    cdp.send('Performance.enable')
    vorher = json.loads((P.ARBEIT / 'handy_vorher.json').read_text())
    print('vorher ', vorher)
    print('nachher', kennzahlen(cdp, page))
    print('Fehler', page.evaluate('window.__fehler'), 'Tipps', page.evaluate('window.__tipps'), 'Klicks', page.evaluate('window.__klicks'))
    print('Reste', page.evaluate("[document.querySelectorAll('.wisch-kopie').length, document.getElementById('app').style.transform]"))
    return 0


def main():
    art = sys.argv[1] if len(sys.argv) > 1 else 'auto'
    if art == 'lesen':
        with sync_playwright() as p:
            return lesen(p)
    if art == 'server':
        # Nur der Server für den Handtest, mit der Drive-Attrappe des automatischen Laufs
        P.Server(('localhost', PORT), P.Handler).serve_forever()
        return 0
    P.daten_vorbereiten()
    server = P.Server(('localhost', PORT), P.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # Testseite im Chrome-Tab nach vorn holen, sonst liegt die installierte App darüber und der Tab bleibt unsichtbar
    import subprocess
    import urllib.request
    # Chrome am Handy fernsteuerbar machen, Server für das Handy erreichbar
    subprocess.run([ADB, 'forward', 'tcp:9222', 'localabstract:chrome_devtools_remote'], check=True)
    subprocess.run([ADB, 'reverse', f'tcp:{PORT}', f'tcp:{PORT}'], check=True)
    # Hinter der Sperre zeichnet Chrome nicht, dann wartet jeder Klick ins Leere
    fenster = subprocess.run([ADB, 'shell', 'dumpsys', 'window'], capture_output=True, text=True).stdout
    if 'isKeyguardShowing=true' in fenster:
        print('Handy gesperrt: entsperren, Bildschirm anlassen')
        server.shutdown()
        return 1
    # Alte Testtabs schließen, sonst steuert der Test womöglich einen im Hintergrund
    for t in json.load(urllib.request.urlopen('http://localhost:9222/json/list')):
        if t['type'] == 'page' and t['url'].startswith(ADRESSE):
            urllib.request.urlopen(f'http://localhost:9222/json/close/{t["id"]}').read()
    subprocess.run([ADB, 'shell', 'am', 'start', '-a', 'android.intent.action.VIEW', '-d', ADRESSE, 'com.android.chrome'], check=True)
    time.sleep(4)
    with sync_playwright() as p:
        ergebnis = auto(p)
    server.shutdown()
    return ergebnis


if __name__ == '__main__':
    sys.exit(main())
