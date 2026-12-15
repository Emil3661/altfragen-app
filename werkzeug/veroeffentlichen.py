"""Legt die Dateien der Altfragen-App auf Drive an und hält sie aktuell, Berechtigung drive.file.

Die App sieht nur Dateien, die ihr Projekt angelegt hat. Deshalb entstehen alle App-Dateien hier, nie über Drive for
Desktop. Erkannt werden sie an appProperties (altfragenApp = Rolle, fach = Kürzel), nicht am Namen.
Zugang: Liegt ~/.config/jarvis/altfragen_client.json (Desktop-Client des Projekts Altfragen), gilt dieses Projekt mit
eigenem Schlüssel altfragen_token.json, sonst das Projekt JARVIS aus dem Skill aufgaben.

Aufruf:
  python veroeffentlichen.py anmelden               einmalige Zustimmung im Browser für das Projekt Altfragen
  python veroeffentlichen.py fragen mibi innere     build/fragen-<fach>.json hochladen, ohne Fach alle aus faecher.py, Fortschritt leer anlegen falls neu, Konfiguration schreiben.
                                                    Bricht ab, wenn eine Frage-ID neuen Inhalt hätte (--erzwingen übergeht das)
  python veroeffentlichen.py lernskript <fach> <datei.md> <ordner-id>
                                                    Lernskript als neue App-Datei in den Ordner legen (einmalig je Fach)
  python veroeffentlichen.py plan [datei]           Lernplan für Hunt hochladen (Standard: PLAN_QUELLE), beim ersten Mal anlegen
                                                    und in die Konfiguration eintragen. Er liegt nur auf Drive, nicht auf der Seite
  python veroeffentlichen.py liste                  alle App-Dateien mit ID und Änderungszeit
  python veroeffentlichen.py hunt                   Lernwünsche aus der App mit ID
  python veroeffentlichen.py wunsch <id> "<text>"   Text eines Lernwunschs ersetzen (etwa auf ein Stichwort kürzen)

Erwartet: Client und Schlüssel in ~/.config/jarvis. Raus: Text auf der Konsole, bei Fehler Code 1.
"""

import base64
import hashlib
import http.server
import json
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BUILD = REPO / "build"
API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3"
# Ordner "01 Studium/Organisation" auf Drive; darin entsteht der App-Ordner
ORGANISATION = "1CyEGvc5L0Y5QJOWtN4rSdZIVZmqL6HQM"
ORDNER_NAME = "Altfragen-App"
# Lernplan für Hunt, lokal gepflegt und nie im öffentlichen Repo
PLAN_QUELLE = Path.home() / "altfragen_work" / "app_quellen" / "plan.json"

# Zugang JARVIS aus dem Skill aufgaben übernehmen: dieselbe Client-Datei, derselbe erneuerbare Schlüssel.
# Dazu faecher.py aus dem eigenen Ordner
VAULT = Path("G:/Meine Ablage/2nd Brain")
sys.path.insert(0, str(VAULT / ".claude/skills/aufgaben/skripte"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import aufgaben
import faecher
import kern

# Fächer und ihre Namen aus faecher.py, in derselben Reihenfolge wie dort (= Reihenfolge der Knöpfe in der App)
FAECHER = {fach: cfg["name"] for fach, cfg in faecher.FAECHER.items()}

# Eigenes Projekt Altfragen: Desktop-Client und Schlüssel liegen neben denen von JARVIS, nie im Repo.
# Bereich nur drive.file, das Projekt sieht also nur Dateien, die es selbst angelegt hat
ALTFRAGEN_CLIENT = Path.home() / ".config" / "jarvis" / "altfragen_client.json"
ALTFRAGEN_TOKEN = Path.home() / ".config" / "jarvis" / "altfragen_token.json"
ALTFRAGEN_BEREICH = "https://www.googleapis.com/auth/drive.file"


class Fehler(Exception):
    """Erwarteter Fehler mit Meldung für die Konsole."""


class Zugang:
    """Ein Drive-Zugang. Rein: Name für Meldungen und eine Funktion ohne Argumente, die einen gültigen
    Zugriffsschlüssel liefert. Der Schlüssel selbst wird nie ausgegeben."""

    def __init__(self, name: str, schluessel):
        self.name = name
        self.schluessel = schluessel


def altfragen_client() -> dict:
    """Desktop-Client des Projekts Altfragen. Raus: Abschnitt installed (client_id, client_secret, auth_uri,
    token_uri). Fehler, wenn die Datei fehlt oder ein Web-Client ist (der kennt die Rückleitung auf 127.0.0.1 nicht)."""
    if not ALTFRAGEN_CLIENT.exists():
        raise Fehler(f"{ALTFRAGEN_CLIENT} fehlt: Desktop-Client des Projekts Altfragen als JSON dort ablegen")
    daten = json.loads(ALTFRAGEN_CLIENT.read_text(encoding="utf-8"))
    if "installed" not in daten:
        raise Fehler(f"{ALTFRAGEN_CLIENT} ist kein Desktop-Client (Abschnitt installed fehlt)")
    return daten["installed"]


def altfragen_anmelden() -> None:
    """Holt die einmalige Zustimmung im Browser und speichert den dauerhaften Schlüssel in ALTFRAGEN_TOKEN.

    Ablauf wie aufgaben.anmelden: Google leitet an einen kurzlebigen Webserver auf 127.0.0.1 zurück, Port 0 lässt
    Windows einen freien wählen. PKCE (Prüfwert und dessen Hash) stellt sicher, dass nur dieser Aufruf den Code
    einlösen kann, der Merkwert (state), dass die Rückleitung zu diesem Aufruf gehört. Fehler bei fehlendem Client,
    abgelehnter Zustimmung oder Antwort ohne erneuerbaren Schlüssel; der alte Schlüssel bleibt dann stehen."""
    client = altfragen_client()
    pruefwert = secrets.token_urlsafe(64)
    hashwert = base64.urlsafe_b64encode(hashlib.sha256(pruefwert.encode()).digest()).rstrip(b"=").decode()
    merkwert = secrets.token_urlsafe(16)
    ergebnis: dict = {}

    # Nimmt genau die Rückleitung von Google entgegen und merkt sich deren Parameter
    class Rueckleitung(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            ergebnis.update(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query))
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Fertig, das Fenster kann zu.".encode())

        def log_message(self, *_):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Rueckleitung)
    server.timeout = 600
    ziel = f"http://127.0.0.1:{server.server_port}"
    adresse = client["auth_uri"] + "?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": ziel, "response_type": "code", "scope": ALTFRAGEN_BEREICH,
        "access_type": "offline", "prompt": "consent", "state": merkwert,
        "code_challenge": hashwert, "code_challenge_method": "S256",
    })
    print(f"Im Browser zustimmen (Projekt Altfragen):\n{adresse}", flush=True)
    webbrowser.open(adresse)
    server.handle_request()
    server.server_close()

    if ergebnis.get("state", [""])[0] != merkwert or "code" not in ergebnis:
        raise Fehler(f"Keine gültige Zustimmung erhalten: {ergebnis.get('error', 'keine Rückleitung')}")
    token = aufgaben.formular_senden(client["token_uri"], {
        "client_id": client["client_id"], "client_secret": client["client_secret"], "code": ergebnis["code"][0],
        "code_verifier": pruefwert, "grant_type": "authorization_code", "redirect_uri": ziel,
    })
    if "refresh_token" not in token:
        raise Fehler("Google hat keinen erneuerbaren Schlüssel geliefert, Anmeldung wiederholen")
    token["ablauf"] = time.time() + token["expires_in"]
    aufgaben.datei_ersetzen(ALTFRAGEN_TOKEN, json.dumps(token))
    print("Angemeldet, Projekt Altfragen.")


def altfragen_schluessel() -> str:
    """Gültiger Zugriffsschlüssel des Projekts Altfragen, kurz vor Ablauf mit dem erneuerbaren Schlüssel erneuert.
    Fehler, wenn noch keine Anmeldung vorliegt oder Google die Erneuerung ablehnt."""
    if not ALTFRAGEN_TOKEN.exists():
        raise Fehler(f"{ALTFRAGEN_TOKEN} fehlt, zuerst 'veroeffentlichen.py anmelden'")
    token = json.loads(ALTFRAGEN_TOKEN.read_text(encoding="utf-8"))
    if time.time() < token.get("ablauf", 0) - 60:
        return token["access_token"]
    client = altfragen_client()
    try:
        neu = aufgaben.formular_senden(client["token_uri"], {
            "client_id": client["client_id"], "client_secret": client["client_secret"],
            "refresh_token": token["refresh_token"], "grant_type": "refresh_token",
        })
    except aufgaben.AufgabenFehler as e:
        raise Fehler(f"{e}; neu anmelden mit 'veroeffentlichen.py anmelden'") from e
    token["access_token"] = neu["access_token"]
    token["ablauf"] = time.time() + neu["expires_in"]
    aufgaben.datei_ersetzen(ALTFRAGEN_TOKEN, json.dumps(token))
    return token["access_token"]


# Die beiden Zugänge. lambda: verschiebt den Aufruf, bis wirklich ein Schlüssel gebraucht wird
JARVIS = Zugang("JARVIS", lambda: aufgaben.zugriffsschluessel())
ALTFRAGEN = Zugang("Altfragen", lambda: altfragen_schluessel())


def aktiver_zugang() -> Zugang:
    """Zugang für alle Befehle: Projekt Altfragen, sobald dessen Client-Datei liegt, sonst JARVIS."""
    return ALTFRAGEN if ALTFRAGEN_CLIENT.exists() else JARVIS


def anfrage(methode: str, url: str, daten: bytes | None = None, art: str | None = None,
            zugang: Zugang | None = None, roh: bool = False) -> dict | bytes:
    """Eine Anfrage an Drive. Rein: Methode, Adresse, Inhalt, Inhaltsart, Zugang (Standard: aktiver_zugang()),
    roh = Antwort immer als Bytes. Raus: JSON-Antworten als dict, sonst Bytes. Fehler mit Drive-Meldung bei HTTP-Fehlern;
    Netzfehler (URLError, Zeitüberschreitung nach 120 s) gehen unverändert an den Aufrufer."""
    kopf = {"Authorization": "Bearer " + (zugang or aktiver_zugang()).schluessel()}
    if art:
        kopf["Content-Type"] = art
    try:
        anf = urllib.request.Request(url, data=daten, method=methode, headers=kopf)
        with urllib.request.urlopen(anf, timeout=120) as antwort:
            inhalt = antwort.read()
            if not roh and "json" in antwort.headers.get("Content-Type", ""):
                return json.loads(inhalt) if inhalt else {}
            return inhalt
    except urllib.error.HTTPError as e:
        raise Fehler(f"Drive {e.code}: {e.read().decode('utf-8', 'replace')[:400]}") from e


def finden(rolle: str, fach: str | None = None, zugang: Zugang | None = None) -> list[dict]:
    """App-Dateien mit dieser Rolle (und diesem Fach), die nicht im Papierkorb liegen, sichtbar für den Zugang."""
    q = f"appProperties has {{ key='altfragenApp' and value='{rolle}' }} and trashed = false"
    if fach:
        q += f" and appProperties has {{ key='fach' and value='{fach}' }}"
    felder = "files(id,name,mimeType,createdTime,modifiedTime,md5Checksum,parents,appProperties)"
    url = f"{API}/files?spaces=drive&pageSize=100&fields={felder}&q={urllib.parse.quote(q)}"
    return anfrage("GET", url, zugang=zugang).get("files", [])


def mehrteilig(meta: dict, inhalt: bytes, mime: str) -> tuple[bytes, str]:
    """Metadaten und Inhalt als ein Körper (multipart/related) für eine einzige Anfrage. Raus: Körper, Inhaltsart."""
    grenze = uuid.uuid4().hex
    koerper = (
        f"--{grenze}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
        f"--{grenze}\r\nContent-Type: {mime}\r\n\r\n"
    ).encode() + inhalt + f"\r\n--{grenze}--\r\n".encode()
    return koerper, f"multipart/related; boundary={grenze}"


def anlegen(name: str, inhalt: bytes, mime: str, eltern: list[str], eigenschaften: dict,
            zugang: Zugang | None = None) -> dict:
    """Neue Datei mit Metadaten und Inhalt in einem Schritt (multipart). Raus: id, name, modifiedTime, md5Checksum."""
    meta = {"name": name, "mimeType": mime, "parents": eltern, "appProperties": eigenschaften}
    url = f"{UPLOAD}/files?uploadType=multipart&fields=id,name,modifiedTime,md5Checksum"
    return anfrage("POST", url, *mehrteilig(meta, inhalt, mime), zugang=zugang)


def ersetzen(datei_id: str, inhalt: bytes, mime: str, zugang: Zugang | None = None) -> dict:
    """Inhalt einer bestehenden Datei ersetzen; die ID bleibt, die App behält den Zugriff."""
    url = f"{UPLOAD}/files/{datei_id}?uploadType=media&fields=id,name,modifiedTime,md5Checksum"
    return anfrage("PATCH", url, inhalt, mime, zugang=zugang)


def einzeln(liste: list[dict], was: str) -> dict | None:
    """Höchstens eine Datei je Rolle und Fach; mehrere sind ein Fehler, den jemand von Hand lösen muss."""
    if len(liste) > 1:
        raise Fehler(f"{was}: {len(liste)} Dateien gefunden, erwartet eine: " + ", ".join(d["id"] for d in liste))
    return liste[0] if liste else None


def app_ordner() -> str:
    """ID des App-Ordners, beim ersten Mal anlegen. Im Projekt Altfragen legt ihn nur umzug.py an: Fehlt er dort, ist
    der Umzug noch nicht gelaufen, und Fragen von hier stünden ohne Lernstand und ohne ID-Prüfung neben den alten.
    Deshalb dann Fehler, bevor etwas geschrieben wird."""
    da = einzeln(finden("ordner"), "Ordner")
    if da:
        return da["id"]
    if aktiver_zugang() is ALTFRAGEN:
        raise Fehler("Projekt Altfragen hat noch keinen App-Ordner, zuerst 'python werkzeug/umzug.py --ausfuehren'")
    meta = {"name": ORDNER_NAME, "mimeType": "application/vnd.google-apps.folder", "parents": [ORGANISATION],
            "appProperties": {"altfragenApp": "ordner"}}
    neu = anfrage("POST", f"{API}/files?fields=id", json.dumps(meta).encode("utf-8"), "application/json")
    print("Ordner angelegt:", neu["id"])
    return neu["id"]


def kennung(frage: dict) -> tuple:
    """Was eine Frage ausmacht: Stamm und Menge der Optionstexte, ohne Leerraum-Unterschiede."""
    def rein(t):
        return " ".join(str(t or "").split())
    return rein(frage.get("stamm")), frozenset(rein(o["t"]) for o in frage.get("optionen") or [])


def ids_pruefen(alt: dict, neu: dict) -> list[str]:
    """Frage-IDs, die es in beiden Fassungen gibt, aber mit anderem Inhalt. Der Lernstand hängt an der ID,
    eine verschobene ID würde Antworten einer anderen Frage zuordnen."""
    # {id: Frage} je Fassung, über alle Themen
    alte = {q["id"]: q for t in alt.get("themen", []) for q in t["fragen"]}
    neue = {q["id"]: q for t in neu.get("themen", []) for q in t["fragen"]}
    return sorted(i for i in alte.keys() & neue.keys() if kennung(alte[i]) != kennung(neue[i]))


def lernstand_zu(fach: str, ids: list[str]) -> list[str]:
    """Die IDs aus ids, zu denen der Fortschritt auf Drive einen nicht gelöschten Versuch oder einen Stern hat.

    Im Projekt Altfragen zählt auch der Fortschritt, den JARVIS noch sieht: Bis zum letzten Nachziehen (umzug.py)
    schreiben Geräte mit der alten Fassung dorthin. Ist der alte nicht lesbar, Fehler statt einer Lücke im Schutz."""
    if not ids:
        return []
    belegt = set()
    for zugang in [aktiver_zugang()] + ([JARVIS] if aktiver_zugang() is ALTFRAGEN else []):
        fo = einzeln(finden("fortschritt", fach, zugang=zugang), f"Fortschritt {fach} ({zugang.name})")
        if not fo:
            continue
        roh = anfrage("GET", f"{API}/files/{fo['id']}?alt=media", zugang=zugang)
        f = roh if isinstance(roh, dict) else (json.loads(roh) if roh.strip() else {})
        versuche = f.get("versuche") or {}
        sterne = f.get("sterne") or {}
        belegt |= {i for i in ids if any(not v.get("geloescht") for v in versuche.get(i, []))
                   or (sterne.get(i) or {}).get("wert") is True}
    return [i for i in ids if i in belegt]


def fragen_veroeffentlichen(faecher: list[str], erzwingen: bool = False) -> None:
    """Fragen hochladen, leeren Fortschritt nur anlegen, wenn es noch keinen gibt, dann die Konfiguration.
    Hat eine bestehende Frage-ID neuen Inhalt, bricht es ab, außer mit --erzwingen."""
    # Erst alle Fragendateien prüfen, damit kein Fach hochgeladen wird, wenn ein anderes fehlt
    fehlend = [f for f in faecher if not (BUILD / f"fragen-{f}.json").exists()]
    if fehlend:
        raise Fehler("Fragendatei fehlt, zuerst bauen.py: " + ", ".join(fehlend))
    ordner = app_ordner()
    for fach in faecher:
        quelle = BUILD / f"fragen-{fach}.json"
        inhalt = quelle.read_bytes()
        neu = json.loads(inhalt)
        da = einzeln(finden("fragen", fach), f"Fragen {fach}")
        if da and da.get("md5Checksum") != hashlib.md5(inhalt).hexdigest():
            # Drive liefert JSON-Dateien schon als dict, andere Inhalte als Bytes
            roh = anfrage("GET", f"{API}/files/{da['id']}?alt=media")
            alt = roh if isinstance(roh, dict) else json.loads(roh)
            anders = ids_pruefen(alt, neu)
            if anders and not erzwingen:
                raise Fehler(f"{fach}: {len(anders)} Frage-IDs mit anderem Inhalt, der Lernstand würde verrutschen: "
                             + ", ".join(anders[:20]) + (" …" if len(anders) > 20 else ""))
            # Auch mit --erzwingen nur Fragen, zu denen Emil noch nichts hat: Versuche und Stern hängen an der ID
            # und an den alten Optionstexten. Vorher jedes Gerät mit der App abgleichen
            belegt = lernstand_zu(fach, anders)
            if belegt:
                raise Fehler(f"{fach}: geänderte Fragen mit Lernstand (Versuch oder Stern), nicht hochgeladen: "
                             + ", ".join(belegt))
        if da and da.get("md5Checksum") == hashlib.md5(inhalt).hexdigest():
            print(f"{fach}: Fragen unverändert")
        elif da:
            ersetzen(da["id"], inhalt, "application/json")
            print(f"{fach}: Fragen ersetzt ({len(inhalt) // 1024} KB)")
        else:
            anlegen(f"fragen-{fach}.json", inhalt, "application/json", [ordner], {"altfragenApp": "fragen", "fach": fach})
            print(f"{fach}: Fragen angelegt ({len(inhalt) // 1024} KB)")
        if not finden("fortschritt", fach):
            leer = {"format": 1, "fach": fach, "versuche": {}, "schritte": {}, "sterne": {},
                    "md": {"zeit": None, "basis": {}, "ueberschrieben": {}}}
            anlegen(f"fortschritt-{fach}.json", json.dumps(leer).encode("utf-8"), "application/json", [ordner],
                    {"altfragenApp": "fortschritt", "fach": fach})
            print(f"{fach}: Fortschritt leer angelegt")
    konfig_schreiben(ordner)


def konfig_inhalt(fragen: dict, fortschritt: dict, hunt_id: str, plan_id: str | None,
                  weitere: dict | None = None) -> bytes:
    """Inhalt von altfragen-app.json. Rein: Datei-IDs je Fach für Fragen und Fortschritt, IDs von Hunt und Plan,
    weitere = {Fach: Name} für Fächer, die nicht (mehr) in faecher.py stehen, aber gelistet bleiben sollen.
    Raus: JSON als Bytes. Fächer in der Reihenfolge von faecher.py, weitere danach; ein Fach ohne Fragendatei fehlt.

    Lernskripte in Google Docs gleicht die App nicht mehr ab, gelernt wird nur in der App: "lernskript" ist immer
    null. Die App überspringt dann den Abgleich mit der .md, der Lernstand bleibt im Fortschritt."""
    namen = {**FAECHER, **{f: n for f, n in (weitere or {}).items() if f not in FAECHER}}
    eintraege = [{"id": fach, "name": name, "fragen": fragen[fach], "fortschritt": fortschritt.get(fach),
                  "lernskript": None} for fach, name in namen.items() if fach in fragen]
    inhalt = {"format": 1, "faecher": eintraege, "hunt": hunt_id}
    if plan_id:
        inhalt["plan"] = plan_id
    return json.dumps(inhalt, ensure_ascii=False, indent=1).encode("utf-8")


def konfig_schreiben(ordner: str, plan_id: str | None = None) -> None:
    """altfragen-app.json auf Drive schreiben: welche Fächer es gibt und welche Datei-IDs dazugehören."""
    fragen, fortschritt = {}, {}
    for fach in FAECHER:
        fr = einzeln(finden("fragen", fach), f"Fragen {fach}")
        if not fr:
            continue
        fragen[fach] = fr["id"]
        fo = einzeln(finden("fortschritt", fach), f"Fortschritt {fach}")
        if fo:
            fortschritt[fach] = fo["id"]
    hunt = hunt_datei(ordner)
    # Den Lernplan nur eintragen, wenn es ihn schon gibt; angelegt wird er mit dem Befehl plan. plan_id kommt
    # direkt nach dem Anlegen mit, weil die Drive-Suche eine frische Datei manchmal noch nicht findet
    if not plan_id:
        plan = einzeln(finden("plan"), "Plan")
        plan_id = plan["id"] if plan else None
    inhalt = konfig_inhalt(fragen, fortschritt, hunt["id"], plan_id)
    da = einzeln(finden("config"), "Konfiguration")
    if da:
        ersetzen(da["id"], inhalt, "application/json")
    else:
        anlegen("altfragen-app.json", inhalt, "application/json", [ordner], {"altfragenApp": "config"})
    print(f"Konfiguration: {len(fragen)} Fächer, Hunt {hunt['id']}, Plan {plan_id or 'fehlt'}, "
          "ohne Lernskript-Abgleich")


def hunt_datei(ordner: str) -> dict:
    """hunt.json mit den Lernwünschen aus der App finden, beim ersten Mal leer anlegen. Raus: Datei mit id."""
    da = einzeln(finden("hunt"), "Hunt")
    if da:
        return da
    leer = json.dumps({"format": 1, "wuensche": {}}).encode("utf-8")
    print("Hunt: Datei für Lernwünsche angelegt")
    return anlegen("hunt.json", leer, "application/json", [ordner], {"altfragenApp": "hunt"})


def hunt_lesen() -> tuple[dict, dict]:
    """hunt.json von Drive. Raus: Datei (mit id) und Inhalt; eine leere Datei gilt als leerer Stand."""
    da = einzeln(finden("hunt"), "Hunt")
    if not da:
        raise Fehler("hunt.json fehlt, erst 'veroeffentlichen.py hunt --anlegen'")
    roh = anfrage("GET", f"{API}/files/{da['id']}?alt=media")
    # Drive liefert JSON schon als dict; eine leere Datei kommt als Bytes
    return da, roh if isinstance(roh, dict) else (json.loads(roh) if roh.strip() else {})


def hunt_zeigen() -> None:
    """Lernwünsche, die Emil in der App notiert hat, zuerst notierte zuerst, mit ID; entfernte fehlen."""
    _, stand = hunt_lesen()
    offen = kern.wuensche_liste(stand)
    for w in offen:
        print(f"{w['id']}  {(w['zeit'] or '')[:16]}  {w['text']}")
    if not offen:
        print("keine Lernwünsche")


def wunsch_aendern(wid: str, text: str) -> None:
    """Text eines Lernwunschs auf Drive ersetzen (kern.wunsch_aendern). Schreibt die App im selben Moment ihren
    älteren Stand, wäre die Änderung weg: deshalb nach 3 s nachlesen und höchstens dreimal schreiben. Neue
    Wünsche der App bleiben dabei, weil jedes Schreiben vom frisch gelesenen Stand ausgeht."""
    for versuch in range(4):
        da, stand = hunt_lesen()
        jetzt = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        try:
            neu = kern.wunsch_aendern(stand, wid, text, jetzt)
        except ValueError as e:
            raise Fehler(str(e)) from e
        # Steht der Text schon so da: beim ersten Lesen unverändert, danach geschrieben und bestätigt
        if neu == stand:
            print("unverändert" if versuch == 0 else f"{wid}: {neu['wuensche'][wid]['text']}")
            return
        if versuch == 3:
            break
        ersetzen(da["id"], json.dumps(neu, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), "application/json")
        time.sleep(3)
    raise Fehler(f"{wid}: die App hat die Änderung dreimal überschrieben, später nochmal")


def plan_lesen(pfad: Path) -> bytes:
    """plan.json lesen und prüfen. Rein: lokale Datei. Raus: Inhalt als Bytes, unverändert.
    Fehler, wenn die Datei fehlt oder kein JSON-Objekt mit format und einer Liste wochen ist, damit Hunt nie einen
    kaputten Plan lädt."""
    if not pfad.is_file():
        raise Fehler(f"{pfad} fehlt")
    inhalt = pfad.read_bytes()
    try:
        daten = json.loads(inhalt)
    except ValueError as e:
        raise Fehler(f"{pfad} ist kein gültiges JSON: {e}") from e
    if not isinstance(daten, dict) or "format" not in daten or not isinstance(daten.get("wochen"), list):
        raise Fehler(f"{pfad} ist kein Lernplan (format oder Liste wochen fehlt)")
    return inhalt


def plan_veroeffentlichen(pfad: Path) -> None:
    """plan.json prüfen (plan_lesen) und hochladen. Rein: lokale Datei. Raus: Datei auf Drive, Konfiguration mit
    ihrer ID. Die Konfiguration wird jedes Mal neu geschrieben, so heilt ein zweiter Aufruf einen abgebrochenen ersten."""
    inhalt = plan_lesen(pfad)
    da = einzeln(finden("plan"), "Plan")
    if da:
        ersetzen(da["id"], inhalt, "application/json")
        print(f"Plan ersetzt {da['id']}, {len(inhalt)} Bytes")
        plan_id = da["id"]
    else:
        neu = anlegen("plan.json", inhalt, "application/json", [app_ordner()], {"altfragenApp": "plan"})
        print(f"Plan angelegt {neu['id']}, {len(inhalt)} Bytes")
        plan_id = neu["id"]
    konfig_schreiben(app_ordner(), plan_id)


def lernskript_anlegen(fach: str, pfad: str, ordner_id: str) -> None:
    """Lernskript als App-Datei anlegen, Inhalt byte-gleich zur lokalen Datei. Nur einmal je Fach."""
    if finden("lernskript", fach):
        raise Fehler(f"{fach}: Lernskript gibt es schon als App-Datei")
    # App-Ordner vor dem Anlegen holen, damit ein fehlender (Projekt Altfragen vor dem Umzug) nichts halb anlegt
    app = app_ordner()
    datei = Path(pfad)
    inhalt = datei.read_bytes()
    neu = anlegen(datei.name, inhalt, "text/markdown", [ordner_id], {"altfragenApp": "lernskript", "fach": fach})
    if neu.get("md5Checksum") != hashlib.md5(inhalt).hexdigest():
        raise Fehler(f"{fach}: Prüfsumme weicht ab, Datei {neu['id']} prüfen")
    print(f"{fach}: Lernskript angelegt {neu['id']}, {len(inhalt)} Bytes, Prüfsumme gleich")
    konfig_schreiben(app)


def liste() -> None:
    for rolle in ("ordner", "config", "hunt", "plan", "fragen", "fortschritt", "lernskript"):
        for d in finden(rolle):
            fach = (d.get("appProperties") or {}).get("fach", "")
            print(f"{rolle:12} {fach:7} {d['id']}  {d['modifiedTime']}  {d['name']}")


def main() -> None:
    # Umgeleitet (aus dem Chat) schreibt Windows sonst cp1252 und bricht bei Zeichen wie β oder → ab
    sys.stdout.reconfigure(encoding="utf-8")
    befehl = sys.argv[1:2]
    try:
        if befehl == ["anmelden"] and len(sys.argv) == 2:
            altfragen_anmelden()
        elif befehl == ["fragen"]:
            erzwingen = "--erzwingen" in sys.argv
            faecher = [a for a in sys.argv[2:] if a != "--erzwingen"] or list(FAECHER)
            unbekannt = [f for f in faecher if f not in FAECHER]
            if unbekannt:
                raise Fehler("unbekanntes Fach: " + ", ".join(unbekannt))
            fragen_veroeffentlichen(faecher, erzwingen)
        elif befehl == ["lernskript"] and len(sys.argv) == 5:
            lernskript_anlegen(sys.argv[2], sys.argv[3], sys.argv[4])
        elif befehl == ["liste"]:
            liste()
        elif befehl == ["plan"] and len(sys.argv) <= 3:
            plan_veroeffentlichen(Path(sys.argv[2]) if len(sys.argv) == 3 else PLAN_QUELLE)
        elif befehl == ["hunt"]:
            # --anlegen: hunt.json anlegen, falls sie fehlt, und in die Konfiguration eintragen
            if "--anlegen" in sys.argv:
                konfig_schreiben(app_ordner())
            hunt_zeigen()
        elif befehl == ["wunsch"] and len(sys.argv) == 4:
            wunsch_aendern(sys.argv[2], sys.argv[3])
        else:
            print(__doc__)
            sys.exit(1)
    except (Fehler, aufgaben.AufgabenFehler) as e:
        print("Fehler:", e, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
