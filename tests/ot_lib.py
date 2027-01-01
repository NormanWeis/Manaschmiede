"""Hilfen für die Server-Tests: Testserver starten, Online-Tisch ansprechen, Prüfungen zählen.

Der Testserver läuft in einem eigenen Datenordner, ohne Anmeldung und ohne Internet-Updates, mit einer kleinen
erfundenen Kartendatenbank (tests/make_test_db.py). Mit CDB_TEST_DB=/pfad/zu/cards.db wird stattdessen eine Kopie
der echten Datenbank benutzt.
Mit CDB_TEST_URL=http://… wird stattdessen ein schon laufender Server benutzt (er darf keine Anmeldung verlangen).
"""
import atexit, json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROG = os.path.join(ROOT, "server", "commander_db.py")
BASE = os.environ.get("CDB_TEST_URL", "")
_proc = None
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _make_db(tmp):
    src = os.environ.get("CDB_TEST_DB")
    if src:
        for ext in ("", "-wal", "-shm"):
            if os.path.exists(src + ext):
                shutil.copy(src + ext, os.path.join(tmp, "cards.db" + ext))
    else:
        subprocess.run([sys.executable, os.path.join(ROOT, "tests", "make_test_db.py"), os.path.join(tmp, "cards.db")],
                       check=True, stdout=subprocess.DEVNULL)


def _aufraeumen(proc, tmp):
    """Server beenden, abwarten und erst dann den Datenordner löschen: Windows gibt offene Dateien sonst nicht frei.
    Ist er vorher schon von selbst ausgestiegen, bleiben Protokoll und Endstatus in CDB_TEST_LOGS erhalten (Version 534)."""
    ende, ziel = proc.poll(), os.environ.get("CDB_TEST_LOGS")
    if ziel:
        os.makedirs(ziel, exist_ok=True)
        with open(os.path.join(tmp, "server.log"), encoding="utf-8", errors="replace") as f:
            text = f.read()
        if ende is not None or "Traceback" in text or "Fatal" in text:
            with open(os.path.join(ziel, f"server-{os.getpid()}.log"), "w", encoding="utf-8") as f:
                f.write(f"Endstatus vor dem Beenden: {ende}\n{text}")
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(5)
    for _ in range(20):
        shutil.rmtree(tmp, ignore_errors=True)
        if not os.path.exists(tmp):
            return
        time.sleep(0.25)


def start_server():
    """Startet den Testserver einmal je Lauf (oder nutzt CDB_TEST_URL) und gibt die Adresse zurück."""
    global BASE, _proc
    if BASE:
        return BASE
    tmp = tempfile.mkdtemp(prefix="cdbtest-")
    _make_db(tmp)
    for port in ((20000 + (os.getpid() // 4 + k_ * 997) % 20000) for k_ in range(50)):  # je Prozess ein eigener Port: parallel laufende Tests treffen sich nicht
        s = socket.socket()
        try:
            s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR), 1)
            s.bind(("127.0.0.1", port)); break
        except OSError:
            continue
        finally:
            s.close()
    env = dict(os.environ, CDB_DATA_DIR=tmp, PYTHONFAULTHANDLER="1", NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
    env.pop("CDB_SERVER", None)
    log = open(os.path.join(tmp, "server.log"), "w")
    zb_ = [os.path.join(ROOT, "tests", "zwischenbilder.py")] if os.environ.get("CDB_TEST_BILDER") else []  # Version 529
    _proc = subprocess.Popen([sys.executable, *zb_, PROG, "serve", "--port", str(port), "--no-browser", "--no-update"],
                             env=env, stdout=log, stderr=subprocess.STDOUT)
    atexit.register(_aufraeumen, _proc, tmp)
    BASE = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if json.loads(_opener.open(BASE + "/api/version", timeout=2).read()).get("version"):
                return BASE
        except Exception:
            time.sleep(0.5)
    sys.exit("Testserver startet nicht, siehe " + os.path.join(tmp, "server.log"))


def P(path, **kw):
    """POST an den Server, Antwort als dict."""
    data = urllib.parse.urlencode({k: v if isinstance(v, str) else json.dumps(v) if isinstance(v, (dict, list)) else str(v)
                                   for k, v in kw.items()}).encode()
    return json.loads(_opener.open(urllib.request.Request(BASE + path, data=data), timeout=60).read())


def G(path):
    return json.loads(_opener.open(BASE + path, timeout=60).read())


def act(code, client, op, **args):
    return P("/api/ot_act", code=code, client=client, op=op, args=json.dumps(args))


def view(code, client, full=False):
    return P("/api/ot_get", code=code, client=client, since=0, wait=0, full=1 if full else 0)


def precon(q):
    """Erstes Precon, dessen Name q enthält (Groß-/Kleinschreibung egal)."""
    l = G("/api/precons?q=" + urllib.parse.quote(q))
    l = [x for x in l if q.lower() in x["name"].lower()] or l
    if not l:
        sys.exit(f"Kein Precon zu „{q}“ in der Datenbank.")
    return l[0]["id"]


def client_id(tag):
    """Gültige Client-Kennung (20 Hex-Zeichen) für einen Testspieler."""
    return (tag.encode().hex() + "a" * 20)[:20]


class Check:
    def __init__(self, name):
        self.name, self.ok, self.fail = name, 0, []

    def __call__(self, cond, msg, info=""):
        if cond:
            self.ok += 1
        else:
            self.fail.append(msg)
            print(f"FAIL {self.name}: {msg}" + (f" [{info}]" if info else ""))
        return cond

    def done(self):
        print(f"{self.name}: {self.ok} ok, {len(self.fail)} Fehler")
        return len(self.fail)
