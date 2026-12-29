"""Tests für bisher ungetestete Kartenarten am Online-Tisch (Räume, Schlachten, Schlüsselwort-Auslöser).

Gefunden mit gezielten Einzeltests aller Fähigkeiten, die in den Testduellen nie vorkamen:
- Der Computer bezahlte bei Räumen beide Türen zusammen; er wirkt jetzt nur die erste Tür (Regel 709.3).
- Beim Betreten meldete er auch Auslöser der Rückseite doppelseitiger Karten (z. B. Schlachten).
- Schlüsselwort-Auslöser, die nur im Erinnerungstext stehen (Job select, Backup, Evolve …), meldete er gar nicht;
  Wirken-Auslöser wie Replicate sind beim Betreten vorbei und werden nicht gemeldet.
- Die Kostenhilfe der Seite las „{U} // {4}{U}“ als Durcheinander; sie plant jetzt die erste Hälfte.

Aufruf:  python tests/test_kartenarten.py
"""
import os, subprocess, sys, tempfile, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from ot_lib import Check

TMP = tempfile.mkdtemp(prefix="cdbkarten-")
subprocess.run([sys.executable, os.path.join(ROOT, "tests", "make_test_db.py"), os.path.join(TMP, "cards.db")], check=True,
               stdout=subprocess.DEVNULL)
os.environ["CDB_DATA_DIR"] = TMP
os.environ.pop("CDB_SERVER", None)
sys.path.insert(0, os.path.join(ROOT, "server"))
import commander_db as M  # noqa: E402

HUMAN = "ab" * 10
ck = Check("Kartenarten")
con = M.db()
MECH = str(con.execute("SELECT id FROM precons WHERE name LIKE 'Test Mechanics%'").fetchone()[0])
INFO = {r[0]: r for r in con.execute("SELECT name, type_line, mana_cost FROM cards")}
con.close()


def act(code, op, **a):
    return M.ot_act(code, HUMAN, op, a, 0, M.db)


def table():
    code = M.ot_create(HUMAN, "Mensch", 2, 40, 0)["code"]
    act(code, "deck", kind="precon", id=MECH)
    act(code, "ready")
    act(code, "addbot", id=MECH)
    act(code, "start")
    g = M.OT[code]
    while g["status"] == "mull":
        act(code, "keep")
        if g["seats"][0].get("bottom"):
            act(code, "bottom", id=g["seats"][0]["z"]["hand"][0])
    for s in g["seats"]:
        s["life"] = 40
        for k in ("hand", "bf", "gy", "ex", "st"):
            for cid in list(s["z"].get(k, [])):
                s["z"][k].remove(cid)
                s["z"]["lib"].append(cid)
    g["prompts"], g["stack"], g["tn"] = [], [], 5
    return code, g


def new(g, seat, name, zone):
    n, t, m = INFO[name]
    cid = M.ot_newcard(g, seat, {"name": n, "type": t, "mana": m}, etb=g["tn"] - 1)
    g["seats"][seat]["z"][zone].append(cid)
    return g["cards"][cid]


def drive(g, code):
    for _ in range(60):
        todo = [p for p in g["prompts"] if p["state"] == "open"
                and ((p["kind"] == "react" and p["from"] != 0 and not p["answers"].get("0")) or p.get("to") == 0)]
        if not todo:
            return
        p = todo[0]
        act(code, "reply", pid=p["id"], r="pass") if p["kind"] == "react" else act(code, "answer", pid=p["id"])


def bot_plays(name, lands):
    code, g = table()
    for b in lands:
        new(g, 1, b, "bf")
    c = new(g, 1, name, "hand")
    n0 = len(g["log"])
    g["active"], g["phase"] = 1, "main1"
    M.ot_bot_run(g, code)
    drive(g, code)
    return g, c, [l[2] for l in g["log"][n0:]]


# Raum: nur die erste Tür ({U}) bezahlen, ihr Auslöser „When you unlock this door“ wird gemeldet, die zweite Tür nicht
g, c, L = bot_plays("Test Pool // Test Locker", ["Island"] * 6)
ck(c["id"] in g["seats"][1]["z"]["bf"], "Computer wirkt den Raum", L)
ck(any(l.startswith("Computer spielt Test Pool // Test Locker (bezahlt mit Island).") for l in L), "nur die erste Tür bezahlt ({U})", L)
ck(any(l.startswith("Test Pool // Test Locker: Computer zieht") for l in L), "Auslöser der gewirkten Tür ausgeführt (seit Version 399)", L)
ck(not any("Whenever you attack" in l for l in L), "verschlossene zweite Tür wird nicht gemeldet", L)

# Schlacht: Betreten-Auslöser der Vorderseite ausgeführt, Rückseite nicht gemeldet
g, c, L = bot_plays("Test Invasion // Test Reaper", ["Swamp", "Mountain"])
ck(c["id"] in g["seats"][1]["z"]["bf"] and g["seats"][1]["life"] == 42, "Schlacht: „you gain 2 life“ der Vorderseite ausgeführt",
   (g["seats"][1]["life"], L))
ck(not any("+1/+1 counter on this creature" in l for l in L), "Auslöser der Rückseite wird beim Betreten nicht gemeldet", L)

# Schlüsselwort-Auslöser nur im Erinnerungstext
g, c, L = bot_plays("Test Hero Gear", ["Island"] * 2)
ck(any("Hero 1/1 und legt die Ausrüstung daran an (Job select)" in l for l in L) and g["cards"].get(c.get("att"), {}).get("n") == "Hero 1/1"
   and not any("Bitte selbst ausführen – Test Hero Gear" in l for l in L), "Job select wird ausgeführt (Version 325, vorher nur gemeldet)", L)
g, c, L = bot_plays("Test Hatchling", ["Forest"] * 2)
ck(c["id"] in g["seats"][1]["z"]["bf"] and not any("Replicate" in l for l in L), "Replicate (Wirken-Auslöser) wird beim Betreten nicht gemeldet", L)

# Mensch: Raum ausspielen und bezahlen
code, g = table()
g["active"], g["phase"] = 0, "main1"
isl = new(g, 0, "Island", "bf")
c = new(g, 0, "Test Pool // Test Locker", "hand")
r = act(code, "play", id=c["id"], pay=[isl["id"]])
drive(g, code)
ck(not r.get("error") and c["id"] in g["seats"][0]["z"]["bf"] and isl["tap"], "Mensch spielt den Raum mit einer Insel", r)

# Seite: Kostenhilfe plant nur die erste Hälfte, Manawert zählt beide Hälften
html = M.PAGE
ck("[(c.m||'').split(' // ')[0],0];const p=otPips(kd_[0]);" in html and "otKTok((m||'').split(' // ')[0])" in html, "Kostenhilfe: erste Hälfte")
ck("(m||'').split(' // ').join('').split('}')" in html, "Manawert geteilter Karten: beide Hälften")
ck("Kostenhilfe für die erste Hälfte" in html, "Hinweis für die andere Hälfte oder Fuse")

sys.exit(1 if ck.done() else 0)
