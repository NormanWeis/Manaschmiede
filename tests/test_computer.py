"""Tests für den Computer-Gegner und getappt ins Spiel kommende Länder (Version 79).

Läuft ohne Webserver: lädt server/commander_db.py als Modul mit der erfundenen Testdatenbank und baut gezielte
Spielsituationen direkt im Tisch-Zustand auf (z. B. „Computer hat einen frisch gespielten Manaelf“).
Aufruf:  python tests/test_computer.py      Ende mit Rückgabewert 0, wenn alles stimmt.
"""
import os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from ot_lib import Check

TMP = tempfile.mkdtemp(prefix="cdbcomp-")
subprocess.run([sys.executable, os.path.join(ROOT, "tests", "make_test_db.py"), os.path.join(TMP, "cards.db")], check=True,
               stdout=subprocess.DEVNULL)
os.environ["CDB_DATA_DIR"] = TMP
os.environ.pop("CDB_SERVER", None)
sys.path.insert(0, os.path.join(ROOT, "server"))
import commander_db as M  # noqa: E402

HUMAN = "ab" * 10
MECH = None


def mech_id():
    con = M.db()
    r = con.execute("SELECT id FROM precons WHERE name LIKE 'Test Mechanics%'").fetchone()
    con.close()
    return str(r[0])


def act(code, op, **a):
    return M.ot_act(code, HUMAN, op, a, 0, M.db)


def table():
    """Mensch (Platz 0) gegen Computer (Platz 1), beide mit dem Deck „Test Mechanics“; Partie läuft, Mensch am Zug."""
    code = M.ot_create(HUMAN, "Mensch", 2, 40, 0)["code"]
    act(code, "deck", kind="precon", id=MECH)
    act(code, "ready")
    act(code, "addbot", id=MECH)
    act(code, "start")
    g = M.OT[code]
    while g["status"] == "mull":
        r = act(code, "keep")
        if g["seats"][0]["bottom"]:
            act(code, "bottom", id=g["seats"][0]["z"]["hand"][0])
    g["active"], g["phase"], g["prompts"], g["stack"] = 0, "main1", [], []
    return code, g


def setup(g, seat, hand=(), bf=(), fresh=()):
    """Hand und Spielfeld eines Platzes neu belegen (Karten aus der Bibliothek). fresh = in diesem Zug ins Spiel gekommen."""
    z = g["seats"][seat]["z"]
    for k in ("hand", "bf", "gy"):
        for cid in list(z[k]):
            c = g["cards"][cid]
            c.update(tap=False, cnt=0)
            z[k].remove(cid)
            if c.get("tok"):
                del g["cards"][cid]
            else:
                z["lib"].append(cid)
    tn = g.get("tn", 0)
    for zone, names in (("hand", hand), ("bf", bf), ("bf", fresh)):
        for n in names:
            cid = next(x for x in z["lib"] if g["cards"][x]["n"] == n)
            z["lib"].remove(cid)
            z[zone].append(cid)
            if zone == "bf":
                g["cards"][cid]["etb"] = tn if names is fresh else tn - 1
    return [g["cards"][x] for x in z["bf"]]


def card(g, seat, name, zone="bf"):
    return next((g["cards"][x] for x in g["seats"][seat]["z"][zone] if g["cards"][x]["n"] == name), None)


def bot_turn(g, code):
    """Computer ist am Zug (Hauptphase 1); Fragen an den Menschen werden mit „Weiter“ bzw. ohne Block beantwortet."""
    g["tn"] = g.get("tn", 0) + 1
    for x in g["seats"][1]["z"]["bf"]:
        g["cards"][x]["tap"] = False
    g["active"], g["phase"] = 1, "main1"
    M.ot_bot_run(g, code)
    drive(g, code)


def drive(g, code, rounds=40):
    for _ in range(rounds):
        todo = [p for p in g["prompts"] if p["state"] == "open"
                and ((p["kind"] == "react" and p["from"] != 0 and not p["answers"].get("0")) or (p.get("to") == 0))]
        if not todo:
            return
        p = todo[0]
        if p["kind"] == "react":
            act(code, "reply", pid=p["id"], r="pass")
        else:
            act(code, "answer", pid=p["id"])


def logs(g, n=40):
    return [x[2] for x in g["log"][-n:]]


MECH = mech_id()
ck = Check("Computer")

# ------------------------------------------------------------------ getappt ins Spiel kommende Länder (alle Spieler)
code, g = table()
setup(g, 0, hand=["Test Moor", "Test Checkland", "Test Shockland", "Plains"])
act(code, "play", id=card(g, 0, "Test Moor", "hand")["id"])
ck(card(g, 0, "Test Moor")["tap"], "Tapland kommt beim Menschen getappt ins Spiel")
ck(any("Test Moor kommt getappt ins Spiel." == t for t in logs(g)), "Protokoll meldet das getappte Land")
act(code, "play", id=card(g, 0, "Test Checkland", "hand")["id"])
ck(card(g, 0, "Test Checkland")["tap"], "Checkland ohne Plains/Island: getappt")
act(code, "play", id=card(g, 0, "Plains", "hand")["id"])
ck(not card(g, 0, "Plains")["tap"], "Standardland ungetappt")
act(code, "move", id=card(g, 0, "Test Checkland")["id"], to="hand")
act(code, "play", id=card(g, 0, "Test Checkland", "hand")["id"])
ck(not card(g, 0, "Test Checkland")["tap"], "Checkland mit Plains: ungetappt")
act(code, "play", id=card(g, 0, "Test Shockland", "hand")["id"])
ck(not card(g, 0, "Test Shockland")["tap"] and any("Schockland" in t for t in logs(g)), "Schockland beim Menschen: ungetappt mit Hinweis")

# ------------------------------------------------------------------ Einsatzverzögerung beim Bezahlen
code, g = table()
setup(g, 1, bf=["Swamp"], fresh=["Test Elf"])
ck(M.ot_bot_pay(g, 1, "{1}{G}") is None, "Computer bezahlt nicht mit einem Manaelf, der gerade erst kam")
card(g, 1, "Test Elf")["etb"] = g["tn"] - 1
ck(M.ot_bot_pay(g, 1, "{1}{G}") is not None, "ab dem nächsten Zug darf der Manaelf bezahlen")

# ------------------------------------------------------------------ Computer spielt ein Tapland und kann damit nicht sofort zahlen
code, g = table()
setup(g, 1, hand=["Test Moor", "Test Bear"], bf=["Forest"])
setup(g, 0)
bot_turn(g, code)
ck(card(g, 1, "Test Moor") and card(g, 1, "Test Moor")["tap"], "Computer: Tapland liegt getappt")
ck(card(g, 1, "Test Bear", "hand") is not None, "Computer wirkt den Bären nicht mit dem getappten Land")

# ------------------------------------------------------------------ Bedrohlich und Blocks
code, g = table()
setup(g, 1, bf=["Test Knight"])
setup(g, 0, bf=["Test Brute", "Test Ogre"])
brute, ogre = card(g, 0, "Test Brute"), card(g, 0, "Test Ogre")
pairs = M.ot_bot_blocks(g, 1, {"atk": [{"id": brute["id"], "p": 4, "n": brute["n"], "cmd": False}]})
ck(pairs == {}, "Computer blockt eine Kreatur mit Bedrohlich nicht mit nur einem Blocker", pairs)
pairs = M.ot_bot_blocks(g, 1, {"atk": [{"id": ogre["id"], "p": 3, "n": ogre["n"], "cmd": False}]})
ck(ogre["id"] in pairs, "eine normale Kreatur blockt er weiterhin", pairs)

# ------------------------------------------------------------------ Stärke „*“
code, g = table()
setup(g, 1, bf=["Test Golem", "Test Ring", "Test Stone"])
ck(M.ot_bot_pt(g, card(g, 1, "Test Golem")) == (3, 3), "*/* zählt die Artefakte", M.ot_bot_pt(g, card(g, 1, "Test Golem")))

# ------------------------------------------------------------------ nach dem Angriff Hauptphase 2
code, g = table()
setup(g, 1, bf=["Test Bear", "Swamp"])
setup(g, 0)
bot_turn(g, code)
L = logs(g, 60)
ck(any(t.startswith("Computer greift Mensch an") for t in L), "Computer greift an")
ck(any(t == "Computer: Hauptphase 2." for t in L), "nach dem Kampf wechselt er in Hauptphase 2", L[-8:])

# ------------------------------------------------------------------ Auslöser: Token, Leben, Schatz, Versorgung, Hinweise
code, g = table()
setup(g, 1, hand=["Test Herald"], bf=["Swamp", "Swamp", "Swamp"])
setup(g, 0)
bot_turn(g, code)
toks = [g["cards"][x] for x in g["seats"][1]["z"]["bf"] if g["cards"][x].get("tok")]
ck(len(toks) == 2 and all(t["n"] == "Zombie 2/2" for t in toks), "Test Herald erzeugt zwei Zombie-Token 2/2", [t["n"] for t in toks])
ck(M.ot_bot_pt(g, toks[0]) == (2, 2) if toks else False, "Token haben Stärke/Widerstand für die Entscheidungen")

code, g = table()
setup(g, 1, hand=["Test Merchant"], bf=["Swamp"] * 5)
setup(g, 0)
bot_turn(g, code)
ck(g["seats"][0]["life"] == 38 and g["seats"][1]["life"] == 42, "Test Merchant: Hingabe an Schwarz 2 entzogen",
   (g["seats"][0]["life"], g["seats"][1]["life"]))

code, g = table()
setup(g, 1, hand=["Test Innkeeper"], bf=["Forest", "Forest"])
setup(g, 0)
bot_turn(g, code)
ck(any(g["cards"][x]["n"] == "Treasure" and g["cards"][x]["tok"] for x in g["seats"][1]["z"]["bf"]), "Test Innkeeper erzeugt einen Schatz")

code, g = table()
setup(g, 1, hand=["Test Seer", "Test Beacon"], bf=["Island", "Island", "Island", "Plains", "Plains", "Plains"])
setup(g, 0)
bot_turn(g, code)
L = logs(g, 80)
ck(any(t.startswith("Computer: Bitte selbst ausführen – Test Seer: look at the top three cards") for t in L),
   "unbekannter Auslöser beim Betreten wird zum Selbst-Ausführen gemeldet")
ck(any(t.startswith("Computer: Bitte selbst ausführen – Test Beacon: Whenever another creature") for t in L),
   "dauerhafter Auslöser wird beim Betreten einmal gemeldet")

code, g = table()
setup(g, 1, bf=["Test Arena"])
setup(g, 0)
card(g, 1, "Test Arena")["up"] = True
hand0, life0 = len(g["seats"][1]["z"]["hand"]), g["seats"][1]["life"]
g["active"], g["phase"] = 0, "main2"
act(code, "pass")
drive(g, code)
L = logs(g, 60)
ck(any(t == "Test Arena: Computer zieht 1 Karte." for t in L) and any(t.startswith("Test Arena: Computer verliert 1 Leben") for t in L),
   "Versorgungs-Auslöser: zieht und verliert Leben", L[-10:])
ck(g["seats"][1]["life"] == life0 - 1, "Leben des Computers um 1 gesunken", g["seats"][1]["life"])

# ------------------------------------------------------------------ unbekannte Muster werden nicht halb ausgeführt
c_ = {"n": "Probe", "o": 1, "id": "x"}
ck(M.ot_bot_fx_plan(g, 1, c_, "If you control a Swamp, draw a card") is None, "Bedingungen werden nicht ausgeführt")
ck(M.ot_bot_fx_plan(g, 1, c_, "draw a card, then shuffle your hand into your library") is None, "unbekannter Teil: ganz melden")
ck(M.ot_bot_fx_plan(g, 1, c_, "you draw a card and you lose 1 life") is not None, "zusammengesetzter Satz wird erkannt")
ck(M.ot_bot_fx_plan(g, 1, c_, "you draw a card and lose 1 life.") is not None, "„and lose“ ohne zweites „you“ (Phyrexian Arena)")

sys.exit(1 if ck.done() else 0)
