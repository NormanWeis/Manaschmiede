"""Tests für die Effektsprache (Version 96, Stufe 2): Modus-Wahl, Wirkungen bis Zugende, Zählungen.

Modale Zauber (Regel 700.2): Der Computer wählt die Modi beim Wirken nach Nutzen und sagt sie an. „until end of turn“
(Regel 514.2): Verstärkung vor dem Angriff, -N/-N als Entfernung, Ende beim Aufräumen. Zählungen („for each“,
„where X is the number of“) werden beim Auflösen in Zahlen umgeschrieben.

Aufruf:  python tests/test_effekte.py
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
ck = Check("Effekte")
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



def run(g, code):
    n0 = len(g["log"])
    M.ot_bot_run(g, code)
    drive(g, code)
    return [l[2] for l in g["log"][n0:]]


def setup(lands, seat_lands=1):
    code, g = table()
    for b in lands:
        new(g, seat_lands, b, "bf")
    g["active"], g["phase"] = 1, "main1"
    g["seats"][1]["bot_land"] = g["tn"]  # Landkarten auf der Hand nicht ausspielen
    g["seats"][1]["bot_atk"] = g["tn"]   # nicht angreifen
    return code, g



Z = lambda g, k: g["seats"][1]["z"][k]
H = lambda g, k: g["seats"][0]["z"][k]

# Zählungen
code, g = setup(["Forest"] * 4)
for n in ("Test Bear", "Test Elf"):
    new(g, 1, n, "bf")
new(g, 0, "Test Ogre", "bf")
ck(M.ot_fx_count(g, 1, "creature you control") == 2 and M.ot_fx_count(g, 1, "creatures you control") == 2, "Zählung: Kreaturen des Computers")
ck(M.ot_fx_count(g, 1, "land you control") == 4 and M.ot_fx_count(g, 1, "creature on the battlefield") == 3, "Zählung: Länder, alle Kreaturen")
ck(M.ot_fx_count(g, 1, "Elf you control") == 1 and M.ot_fx_count(g, 1, "opponent") == 1, "Zählung: Kreaturtyp und Gegner")
ck(M.ot_fx_count(g, 1, "creature that died this turn") is None, "unbekannte Zählung bleibt unbekannt")
c0 = {"n": "X", "id": "0", "t": "Sorcery", "m": ""}
ck(M.ot_fx_counting(g, 1, c0, "Draw a card for each creature you control.") == "Draw 2 cards.", "„for each“ wird zur Zahl",
   M.ot_fx_counting(g, 1, c0, "Draw a card for each creature you control."))
ck(M.ot_fx_counting(g, 1, c0, "Create X 1/1 green Insect creature tokens, where X is the number of lands you control.")
   == "Create 4 1/1 green Insect creature tokens.", "„where X is the number of“ setzt X ein")

# Modus-Wahl (Regel 700.2)
ck(M.ot_fx_modal(g, 1, c0, "Draw a card.") is None, "kein modaler Text")
md = M.ot_fx_modal(g, 1, c0, "Choose three. You may choose the same mode more than once.\n• Draw a card.\n• Counter target spell.")
ck(md and md[1] == [0, 0, 0], "derselbe Modus dreimal, wenn erlaubt (700.2d)", md)
ck(M.ot_fx_modal(g, 1, c0, "Choose one —\n• Counter target spell.\n• Return target permanent to its owner's hand.") == ("", []),
   "kein bekannter Modus: nicht wirken")

# Charm: zerstört die Verzauberung des Gegners
code, g = setup(["Forest"] * 2)
e = new(g, 0, "Test Study", "bf")
c = new(g, 1, "Test Charm", "hand")
L = run(g, code)
ck(e["id"] in H(g, "gy"), "Charm: Modus „Destroy target enchantment“ zerstört die Verzauberung", L)
ck(any("wählt für Test Charm: Destroy target enchantment." in l and "700.2a" in l for l in L), "Moduswahl wird beim Wirken angesagt", L)
# ohne Ziele: Karte ziehen
code, g = setup(["Forest"] * 2)
c = new(g, 1, "Test Charm", "hand")
L = run(g, code)
ck(any("wählt für Test Charm: Draw a card." in l for l in L) and len(Z(g, "hand")) == 1, "Charm ohne Ziel: zieht eine Karte", L)

# Order: zwei Modi, Zerstören und Ziehen
code, g = setup(["Plains", "Plains", "Swamp", "Swamp"])
o = new(g, 0, "Test Dragon", "bf")
new(g, 1, "Test Order", "hand")
L = run(g, code)
ck(o["id"] in H(g, "gy") and len(Z(g, "hand")) == 1, "Order: Drache zerstört und eine Karte gezogen", L)
ck(any("Draw a card. / Destroy target creature." in l for l in L), "Modi in Kartenreihenfolge", L)

# Commander-Bedingung: beide Modi nur mit eigenem Commander im Spiel
code, g = setup(["Plains"] * 3)
new(g, 1, "Test Will", "hand")
L = run(g, code)
ck(len(Z(g, "hand")) == 2 and g["seats"][1]["life"] == 40, "ohne Commander: nur ein Modus (zwei Karten)", L)
code, g = setup(["Plains"] * 3)
k = new(g, 1, "Test Knight", "bf"); k["cmd"] = True
new(g, 1, "Test Will", "hand")
L = run(g, code)
ck(len(Z(g, "hand")) == 2 and g["seats"][1]["life"] == 45, "mit Commander: beide Modi", L)

# Bis Zugende: Giant Growth vor dem Angriff, danach greift der Bär als 5/5 an
code, g = setup(["Forest"])
g["seats"][1].pop("bot_atk")
b = new(g, 1, "Test Bear", "bf")
new(g, 1, "Test Pump", "hand")
L = run(g, code)
ck(any("Test Bear bekommt +3/+3 bis Zugende." in l for l in L), "Pump: Bär bekommt +3/+3 bis Zugende", L)
ck(g["seats"][0]["life"] == 35, "der verstärkte Bär macht 5 Schaden", g["seats"][0]["life"])
ck("eot" not in b, "nach dem Zugende ist die Verstärkung weg (Regel 514.2)")
# keine angriffsbereite Kreatur: nicht wirken
code, g = setup(["Forest"])
b = new(g, 1, "Test Bear", "bf"); b["tap"] = True
c = new(g, 1, "Test Pump", "hand")
run(g, code)
ck(c["id"] in Z(g, "hand"), "Pump ohne angriffsbereite Kreatur bleibt auf der Hand")

# Overrun: alle eigenen Kreaturen, danach Angriff
code, g = setup(["Forest"] * 4)
g["seats"][1].pop("bot_atk")
a1, a2 = new(g, 1, "Test Bear", "bf"), new(g, 1, "Test Ogre", "bf")
new(g, 1, "Test Overrun", "hand")
n0 = len(g["log"])
M.ot_bot_run(g, code)
drive(g, code)
L = [l[2] for l in g["log"][n0:]]
ck(any("Test Ogre erhält Trample bis Zugende." in l for l in L), "Overrun: Trample für alle", L)
ck(g["seats"][0]["life"] == 31, "Bär 4 + Oger 5 Schaden", g["seats"][0]["life"])
# -N/-N als Entfernung
code, g = setup(["Swamp"] * 2)
o = new(g, 0, "Test Bear", "bf")
new(g, 1, "Test Wither", "hand")
L = run(g, code)
ck(o["id"] in H(g, "gy"), "Wither: Bär (2/2) stirbt durch -3/-3", L)
code, g = setup(["Swamp"] * 2)
o = new(g, 0, "Test Giant", "bf")
c = new(g, 1, "Test Wither", "hand")
run(g, code)
ck(c["id"] in Z(g, "hand") and o["id"] in H(g, "bf"), "Wither gegen den großen Riesen: nicht gewirkt")

# Zählung im Spiel
code, g = setup(["Forest"] * 3)
for n in ("Test Bear", "Test Elf", "Test Giant"):
    new(g, 1, n, "bf")
new(g, 1, "Test Harvest", "hand")
L = run(g, code)
ck("Test Harvest: Computer zieht 3 Karten." in L, "Harvest: drei Kreaturen, drei Karten", L)
code, g = setup(["Forest"] * 5)
new(g, 1, "Test Swarm", "hand")
L = run(g, code)
ck(sum(1 for x in Z(g, "bf") if "Insect" in g["cards"][x]["n"]) == 5, "Swarm: fünf Länder, fünf Insekten", L)

# Seite: Anzeige „bis Zugende“ ohne Backslash, übersetzt
import base64, json, re, zlib
i = M.PAGE.index("if(c.eot){")
ck("\\" not in M.PAGE[i:i + 300], "Client-Anzeige ohne Backslash")
src = open(os.path.join(ROOT, "server", "commander_db.py"), encoding="utf-8").read()
EN = json.loads(zlib.decompress(base64.b64decode(re.search(r'I18N_Z = "([^"]*)"', src).group(1))))
rx = [re.compile(p) for p, _ in EN["r"]]
for t in ("Test Pump: Test Bear bekommt +3/+3 bis Zugende.", "+3/+3 bis Zugende", "Trample bis Zugende", "Computer wählt für Test Charm: Draw a card. (Regel 700.2a)."):
    ck(t in EN["t"] or any(r.match(t) for r in rx), "übersetzt: " + t)

sys.exit(1 if ck.done() else 0)
