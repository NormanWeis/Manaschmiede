"""Tests für die Effektsprache (Version 96, Stufe 2): Modus-Wahl, Wirkungen bis Zugende, Zählungen.

Modale Zauber (Regel 700.2): Der Computer wählt die Modi beim Wirken nach Nutzen und sagt sie an. „until end of turn“
(Regel 514.2): Verstärkung vor dem Angriff, -N/-N als Entfernung, Ende beim Aufräumen. Zählungen („for each“,
„where X is the number of“) werden beim Auflösen in Zahlen umgeschrieben.

Aufruf:  python tests/test_effekte.py
"""
import re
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
    if len(M.OT) > 250:  # Version 147: alte Testtische schließen, der Server erlaubt höchstens 300 offene Tische
        for k_ in list(M.OT)[:200]:
            M.OT.pop(k_, None)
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
ck(M.ot_fx_modal(g, 1, c0, "Choose one —\n• Counter target spell.\n• Exile target player's graveyard.") == ("", []),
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

# ---- Version 97: Friedhof, Bibliothek, Zurückschicken, Opfern, Surveil, Proliferate
code, g = setup(["Swamp"])
d = new(g, 1, "Test Dragon", "gy"); new(g, 1, "Test Bear", "gy")
new(g, 1, "Test Raise", "hand")
L = run(g, code)
ck(len(Z(g, "hand")) == 1 and any("aus dem Friedhof auf die Hand" in l for l in L), "Raise: eine Kreatur zurück auf die Hand", L)
code, g = setup(["Swamp"] * 4)
d = new(g, 1, "Test Herald", "gy")
new(g, 1, "Test Zombify", "hand")
L = run(g, code)
ck(d["id"] in Z(g, "bf") and sum(1 for x in Z(g, "bf") if "Zombie" in g["cards"][x]["n"] and x != d["id"]) == 2,
   "Zombify: Herold kommt zurück, sein Auslöser beim Betreten erzeugt zwei Zombies", L)
code, g = setup(["Swamp"] * 4)
c = new(g, 1, "Test Zombify", "hand")
run(g, code)
ck(c["id"] in Z(g, "hand"), "Zombify ohne Kreatur im Friedhof bleibt auf der Hand")

code, g = setup(["Forest"] * 2)
new(g, 1, "Forest", "bf"); [new(g, 1, n, "lib") for n in ("Island", "Forest")]
new(g, 1, "Test Ramp", "hand")
L = run(g, code)
ck(any("aus der Bibliothek getappt aufs Spielfeld" in l and "Forest" not in l for l in L), "Ramp: seltenere Grundlandart getappt aufs Spielfeld", L)
ck(any("mischt die Bibliothek" in l for l in L), "danach gemischt", L)
code, g = setup(["Forest"] * 3)
[new(g, 1, n, "lib") for n in ("Island", "Plains")]
new(g, 1, "Test Cultivate", "hand")
L = run(g, code)
ck(sum("aus der Bibliothek getappt aufs Spielfeld" in l for l in L) == 1 and sum("aus der Bibliothek auf die Hand" in l for l in L) == 1,
   "Cultivate: eins aufs Spielfeld, eins auf die Hand", L)

code, g = setup(["Island"])
o = new(g, 0, "Test Dragon", "bf")
new(g, 1, "Test Unsummon", "hand")
L = run(g, code)
ck(o["id"] in H(g, "hand"), "Unsummon: Drache zurück auf die Hand des Besitzers", L)

code, g = setup(["Swamp"] * 2)
new(g, 0, "Test Bear", "bf")
new(g, 1, "Test Edict", "hand")
L = run(g, code)
ck(any("Mensch opfert eine Kreatur eigener Wahl (Regel 701.21a)" in l for l in L), "Edikt: der Mensch wählt selbst", L)
code, g = setup([])
w1, w2 = new(g, 0, "Test Dragon", "bf"), new(g, 0, "Test Bear", "bf")
c = new(g, 1, "Test Edict", "gy")
g["seats"][0]["bot"] = True
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, c, "Each opponent sacrifices a creature.")
g["seats"][0]["bot"] = False
ck(w2["id"] in H(g, "gy") and w1["id"] in H(g, "bf"), "Edikt gegen einen Computer: er opfert seine schwächste Kreatur")
code, g = setup(["Swamp"] * 2)
c = new(g, 1, "Test Edict", "hand")
run(g, code)
ck(c["id"] in Z(g, "hand"), "Edikt ohne gegnerische Kreatur bleibt auf der Hand")

code, g = setup(["Island"] * 2)
new(g, 1, "Test Surveil", "hand")
L = run(g, code)
ck(any("überwacht 2" in l for l in L), "Surveil ausgeführt", L)
code, g = setup(["Forest"] * 2)
b = new(g, 1, "Test Bear", "bf"); b["cnt"] = 1
new(g, 1, "Test Bloom", "hand")
L = run(g, code)
ck(b["cnt"] == 2, "Proliferate: Bär bekommt eine weitere Marke", L)

code, g = setup(["Swamp"] * 3)
o = new(g, 0, "Test Dragon", "bf")
new(g, 1, "Test Slay", "hand")
L = run(g, code)
ck(o["id"] in H(g, "gy"), "„creature or planeswalker“ und „can't be countered“ verstanden", L)

# ---- Version 98: Zusatzkosten, freies Wirken, Bedingungen
code, g = setup(["Swamp"] * 2)
tk = new(g, 1, "Test Bear", "bf")
new(g, 1, "Test Offering", "hand")
L = run(g, code)
ck(tk["id"] in Z(g, "gy") and any("opfert Test Bear (Zusatzkosten)" in l for l in L) and any("zieht 3 Karten" in l for l in L),
   "Opfer als Zusatzkosten beim Wirken, dann drei Karten", L)
code, g = setup(["Swamp"] * 2)
c = new(g, 1, "Test Offering", "hand")
run(g, code)
ck(c["id"] in Z(g, "hand"), "ohne Kreatur zum Opfern bleibt die Karte auf der Hand")
code, g = setup(["Mountain"] * 2)
dd = new(g, 1, "Island", "hand")
new(g, 1, "Test Tribute", "hand")
L = run(g, code)
ck(any("wirft Island ab (Zusatzkosten)" in l for l in L) and any("zieht 2 Karten" in l for l in L), "Abwerfen als Zusatzkosten", L)
code, g = setup(["Swamp"] * 2)
new(g, 1, "Test Toll", "hand")
L = run(g, code)
ck(g["seats"][1]["life"] == 37 and any("zahlt 3 Leben (Zusatzkosten)" in l for l in L), "„discard a card or pay 3 life“: bei 40 Leben zahlt er Leben", L)
ck(M.ot_zus_check(g, 1, {"id": "x", "n": "Test Toll"}, {"life": 5}, "As an additional cost to cast this spell, discard a card or pay 3 life.\nDraw two cards.")
   .get("error"), "Tisch lehnt falsche Lebenszahl ab")

code, g = setup(["Island"])
k = new(g, 1, "Test Knight", "bf"); k["cmd"] = True
new(g, 1, "Test Lieutenant", "hand")
L = run(g, code)
ck(any("wirkt Test Lieutenant ohne Manakosten (eigener Commander im Spiel)" in l for l in L) and any("zieht 2 Karten" in l for l in L),
   "Lieutenant: mit eigenem Commander ohne Manakosten", L)
code, g = setup(["Island"])
c = new(g, 1, "Test Lieutenant", "hand")
run(g, code)
ck(c["id"] in Z(g, "hand"), "ohne Commander: zu teuer, bleibt auf der Hand")
ck(M.ot_zus_check(g, 1, c, {"free": True}, "If you control a commander, you may cast this spell without paying its mana cost.").get("error"),
   "Tisch lehnt freies Wirken ohne Commander ab")

code, g = setup(["Island"] * 3)
c = new(g, 1, "Test Echoes", "gy")
L = run(g, code)
ck(any("Test Echoes: Computer zieht 2 Karten." in l for l in L) and c["id"] in Z(g, "ex"), "aus dem Friedhof gewirkt: zwei Karten statt einer", L)
code, g = setup(["Island"] * 2)
new(g, 1, "Test Echoes", "hand")
L = run(g, code)
ck(any("Test Echoes: Computer zieht 1 Karte." in l for l in L), "aus der Hand gewirkt: eine Karte", L)

code, g = setup(["Swamp"] * 2)
new(g, 1, "Test Blood", "hand")
L = run(g, code)
ck(g["seats"][1]["life"] == 38 and any("zieht 2 Karten und verliert 2 Leben" in l for l in L), "Sign in Blood", L)
code, g = setup(["Island"])
new(g, 1, "Test Brainstorm", "hand")
L = run(g, code)
ck(any("legt 2 Karten von der Hand oben auf die Bibliothek" in l for l in L), "Brainstorm: zwei Karten zurück", L)
code, g = setup(["Forest"] * 2)
g["seats"][1]["bot_land"] = None
new(g, 1, "Forest", "hand")
g["seats"][1]["bot_land"] = g["tn"]
new(g, 1, "Test Explore", "hand")
L = run(g, code)
ck(any("legt Forest von der Hand aufs Spielfeld" in l for l in L), "Landkarte von der Hand aufs Spielfeld", L)

# Abenteuerkarte: als Kreatur gewirkt kommt sie aufs Spielfeld, nicht in den Friedhof
code, g = setup(["Forest"] * 3)
c = new(g, 1, "Test Stalk // Test Steps", "hand")
L = run(g, code)
ck(c["id"] in Z(g, "bf"), "Abenteuer: Kreatur (Vorderseite) kommt aufs Spielfeld", L)

# ---- Version 99: Storm, Rebound, Cascade
code, g = setup(["Mountain"] * 2)
g["spells"] = {"tn": g["tn"], "n": 2}  # zwei Zauber vorher in diesem Zug
new(g, 1, "Test Grapeshot", "hand")
L = run(g, code)
ck(any("Storm: 2 Kopien von Test Grapeshot (Regel 702.40a)." in l for l in L) and g["seats"][0]["life"] == 37,
   "Storm: Original und zwei Kopien, je 1 Schaden", (g["seats"][0]["life"], L))
ck(g["spells"]["n"] == 3, "Zauberzähler zählt den Storm-Zauber mit", g["spells"])
code, g = setup(["Mountain"] * 2)
new(g, 1, "Test Grapeshot", "hand")
L = run(g, code)
ck(not any("Storm:" in l for l in L) and g["seats"][0]["life"] == 39, "Storm ohne frühere Zauber: nur das Original", L)

code, g = setup(["Island"] * 3)
c = new(g, 1, "Test Rebound", "hand")
L = run(g, code)
ck(c["id"] in Z(g, "ex") and any("Rebound: Test Rebound kommt beim Auflösen ins Exil" in l for l in L), "Rebound: aus der Hand gewirkt, danach im Exil", L)
h0 = len(Z(g, "hand"))
for _ in range(6):
    if g["active"] == 1 and g["tn"] > 5:
        break
    act(code, "pass")  # der Mensch beendet seinen Zug, der Computer spielt seinen eigenen von selbst
L2 = [l[2] for l in g["log"]]
ck(any("wirkt Test Rebound aus dem Exil ohne Manakosten (Rebound, Regel 702.88a)" in l for l in L2) and c["id"] in Z(g, "gy"),
   "Rebound: im nächsten eigenen Zug ohne Manakosten gewirkt, danach im Friedhof", [l for l in L2 if "Rebound" in l or "Runde" in l][-6:])

code, g = setup(["Forest"] * 4)
bear = new(g, 1, "Test Bear", "lib")
fo = new(g, 1, "Forest", "lib")
new(g, 1, "Test Cascader", "hand")
L = run(g, code)
ck(any("Cascade – Computer legt 2 Karten ins Exil und wirkt Test Bear ohne Manakosten (Regel 702.85a)" in l for l in L)
   and bear["id"] in Z(g, "bf") and Z(g, "lib")[0] == fo["id"], "Cascade: Land unter die Bibliothek, Test Bear ohne Manakosten", L)
code, g = setup(["Forest"] * 4, seat_lands=0)
new(g, 0, "Test Cascader", "hand")
g["active"] = 0
L0 = len(g["log"])
cc = [x for x in H(g, "hand") if g["cards"][x]["n"] == "Test Cascader"][0]
r = act(code, "play", id=cc, pay=[x for x in H(g, "bf")])
ck(any("Cascade (1×)" in l[2] and "Bitte selbst ausführen" in l[2] for l in g["log"][L0:]), "Cascade beim Menschen: nur Hinweis", r)

# ---- Version 100: Karten aus dem Exil spielen
ck(M.ot_imp_rewrite("Exile the top two cards of your library. Until the end of your next turn, you may play those cards.") == "Impulse two next.",
   "Kurzform: bis zum Ende des nächsten Zuges")
ck(M.ot_imp_rewrite("Exile the top card of your library. You may play that card this turn.") == "Impulse one eot.", "Kurzform: nur dieser Zug")
ck(M.ot_imp_rewrite("Exile the top three cards of your library. You may play cards exiled this way until the end of your next turn.")
   == "Impulse three next.", "Kurzform: „cards exiled this way“")
code, g = setup(["Mountain"] * 4)
g["seats"][1]["bot_land"] = None
ogre = new(g, 1, "Test Ogre", "lib")
mtn = new(g, 1, "Mountain", "lib")
new(g, 1, "Test Impulse", "hand")
L = run(g, code)
ck(any("Test Impulse: Computer legt 2 Karten aus der Bibliothek ins Exil: Mountain, Test Ogre (spielbar bis zum Ende des nächsten eigenen Zuges)." in l
       for l in L), "Impulse: zwei Karten ins Exil, mit Dauer im Protokoll", L)
ck(mtn["id"] in Z(g, "bf") and any("Computer spielt Mountain aus dem Exil." in l for l in L), "Land aus dem Exil gespielt", L)
ck(ogre["id"] in Z(g, "bf") and any(l.startswith("Computer spielt Test Ogre aus dem Exil") for l in L), "Kreatur aus dem Exil gewirkt", L)

code, g = setup(["Mountain"])
x = new(g, 1, "Test Ogre", "ex")
x["imp"] = {"o": 1, "tn": g["tn"], "until": "eot"}
ck(M.ot_imp_ok(g, 1, x), "spielbar im selben Zug")
g["tn"] += 2
ck(not M.ot_imp_ok(g, 1, x), "„this turn“: im nächsten Zug nicht mehr spielbar")
ck(not M.ot_imp_ok(g, 0, x), "nur der Spieler der Wirkung darf die Karte spielen")

code, g = setup(["Mountain"])
x = new(g, 1, "Test Ogre", "ex")
x["imp"] = {"o": 1, "tn": g["tn"], "until": "next"}
run(g, code)  # Computer beendet seinen Zug (zu wenig Mana für Test Ogre)
ck(g["active"] == 0 and not M.ot_imp_ok(g, 1, x), "im Zug des Gegners nicht spielbar")
act(code, "pass")
ck(x.get("imp", {}).get("final") is not None or x["id"] in Z(g, "bf"), "nächster eigener Zug ist als letzter vermerkt", x.get("imp"))
for _ in range(10):  # der Computer kann auf Antworten warten (Stapel): run() beantwortet sie
    if g["active"] == 0 and g["tn"] > x.get("imp", {}).get("final", 99):
        break
    if g["active"] == 0:
        act(code, "pass")
    else:
        run(g, code)
ck(x["id"] in Z(g, "ex") and not M.ot_imp_ok(g, 1, x), "nach dem nächsten eigenen Zug nicht mehr spielbar", (g["tn"], x.get("imp")))

code, g = setup(["Mountain"])
g["seats"][1]["bot_land"] = None
hl = new(g, 1, "Forest", "hand")
xl = new(g, 1, "Mountain", "ex")
xl["imp"] = {"o": 1, "tn": g["tn"], "until": "eot"}
L = run(g, code)
ck(xl["id"] in Z(g, "bf") and hl["id"] in Z(g, "hand"), "Land aus dem Exil (verfällt) vor dem Land auf der Hand", L)

# ---- Version 101: Kampf/Biss, Karten aussuchen, Mill für alle, „target player draws“
code, g = setup(["Forest"])
og = new(g, 1, "Test Ogre", "bf")
br = new(g, 0, "Test Bear", "bf")
new(g, 1, "Test Bite", "hand")
L = run(g, code)
ck(br["id"] in H(g, "gy") and og["id"] in Z(g, "bf") and any("Test Bite: Test Ogre (3) fügt Test Bear 3 Schaden zu." in l for l in L),
   "Biss: eigene Kreatur tötet die gegnerische", L)
code, g = setup(["Forest"] * 2)
br = new(g, 1, "Test Bear", "bf")
og = new(g, 0, "Test Ogre", "bf")
fi = new(g, 1, "Test Fight", "hand")
run(g, code)
ck(fi["id"] in Z(g, "hand") and og["id"] in H(g, "bf"), "Kampf: 2/2 gegen 3/3 lohnt nicht, bleibt auf der Hand")
code, g = setup(["Forest"] * 2)
og = new(g, 1, "Test Ogre", "bf")
br = new(g, 0, "Test Bear", "bf")
new(g, 1, "Test Fight", "hand")
L = run(g, code)
ck(br["id"] in H(g, "gy") and og["id"] in Z(g, "bf") and any("Test Fight: Test Ogre (3) kämpft gegen Test Bear (Regel 701.14)." in l for l in L),
   "Kampf: 3/3 gegen 2/2, die eigene überlebt", L)

code, g = setup(["Forest"] * 2)
for n in ("Island", "Island", "Test Ogre", "Forest"):
    new(g, 1, n, "lib")
ids = Z(g, "lib")[-4:]
new(g, 1, "Test Dig", "hand")
L = run(g, code)
ck(any("Test Dig: Computer sieht sich die obersten 4 Karten der Bibliothek an, nimmt 1 auf die Hand und legt 3 unter die Bibliothek." in l for l in L)
   and ids[2] in Z(g, "hand") and set(Z(g, "lib")[:3]) == {ids[0], ids[1], ids[3]}, "Karte aussuchen: Kreatur auf die Hand, Rest unter die Bibliothek", L)
code, g = setup(["Island"] * 2)
new(g, 1, "Test Ransack", "hand")
gy0 = len(Z(g, "gy"))
L = run(g, code)
ck(any("Test Ransack: Computer sieht sich die obersten 3 Karten der Bibliothek an, nimmt 1 auf die Hand und legt 2 in den Friedhof." in l for l in L)
   and len(Z(g, "gy")) == gy0 + 3, "Eine auf die Hand, der Rest in den Friedhof", L)
code, g = setup(["Island"] * 3)
new(g, 1, "Test Divination", "hand")
h0 = len(Z(g, "hand"))
L = run(g, code)
ck(any("Test Divination: Computer zieht 2 Karten." in l for l in L), "„Target player draws“: der Computer zieht selbst", L)
code, g = setup(["Island"] * 2)
new(g, 1, "Test Tide", "hand")
L = run(g, code)
ck(any("Test Tide: Computer legt 3 Karten aus der Bibliothek in den Friedhof." in l for l in L)
   and any(l.startswith("Test Tide: Mensch legt 3 Karten aus der Bibliothek in den Friedhof (noch") for l in L), "Mill für jeden Spieler", L)
ck(M.ot_kind_ok("creature", "Creature — Bear") and M.ot_kind_ok("instant or sorcery", "Sorcery") and M.ot_kind_ok("Elf", "Creature — Elf Druid")
   and not M.ot_kind_ok("land", "Creature — Bear") and M.ot_kind_ok("permanent", "Land") and not M.ot_kind_ok("nonland", "Basic Land — Forest"),
   "Kartenarten beim Aussuchen")

def plan_run(g, c, txt):
    with M.OT_LOCK:
        st_ = M.ot_bot_fx_plan(g, 1, c, txt)
        for f in st_ or []:
            f()
    return st_
S_ = lambda n, m="": {"n": n, "id": "0", "t": "Sorcery", "m": m}


def mk_(g, seat, name, typ, mana, text, zone, pt=""):
    """Testkarte mit eigenem Kartentext (ohne Eintrag in der Test-Datenbank)."""
    g.setdefault("botx", {})[name] = {"type": typ, "text": text, "mana": mana, "pt": pt, "loy": ""}
    cid = M.ot_newcard(g, seat, {"name": name, "type": typ, "mana": mana}, etb=g["tn"] - 1)
    g["seats"][seat]["z"][zone].append(cid)
    return g["cards"][cid]


def cast_(k_, c_, src_="hand"):
    with M.OT_LOCK:
        M.ot_move(g, k_, c_, src_, "st")
        M.ot_cast_triggers(g, k_, c_)
        M.ot_ev_flush(g)
        M.ot_resolve(g, c_["id"])
        M.ot_ev_flush(g)


def counter_(text, lands=("Island",) * 4, foe="{4}{G}", foe_t="Creature — Beast", mana="{1}{U}{U}", pre=None):
    """Der Mensch wirkt einen Zauber, der Computer hält einen Gegenzauber mit diesem Text -> (Tisch, Zauber, Gegenzauber, neue Logzeilen)."""
    code, g = setup(list(lands))
    g["active"] = 0
    w_ = mk_(g, 0, "Test Ziel", foe_t, foe, "", "hand", "5/5")
    c_ = mk_(g, 1, "Test Konter", "Instant", mana, text, "hand")
    if pre:
        pre(g)
    n0_ = len(g["log"])
    act(code, "play", id=w_["id"], pay=[])
    drive(g, code)
    return g, w_, c_, [l_[2] for l_ in g["log"][n0_:]]


nv_ = "Whenever you cast your first spell with {X} in its mana cost each turn, put X +1/+1 counters on Nev."
code, g = setup([])
n_ = mk_(g, 1, "Nev, the Test Dean", "Legendary Creature — Merfolk", "{2}{G}", nv_, "bf", "2/2")
x_ = mk_(g, 1, "Test X-Zauber", "Sorcery", "{X}{G}", "Draw a card.", "hand")
x_["xv"] = 4
with M.OT_LOCK:
    M.ot_cast_triggers(g, 1, x_)
    M.ot_cast_triggers(g, 1, x_)
ck(n_["cnt"] == 4, "Nev: X Marken beim ersten Zauber mit {X}, beim zweiten keine", n_["cnt"])
ck(M.ot_bot_triggers(g, n_)[1] == [], "Nev wird nicht mehr zum Selbst-Ausführen gemeldet", M.ot_bot_triggers(g, n_))
k_ = mk_(g, 1, "Test Clamp", "Artifact — Equipment", "{1}", "Equipped creature gets +1/-1.\nWhenever equipped creature dies, draw two cards.\nEquip {1}", "bf")
ck(M.ot_bot_triggers(g, k_)[1] == [], "Skullclamp: kein falscher Hinweis", M.ot_bot_triggers(g, k_))
s_ = mk_(g, 1, "Test Netzwerk", "Enchantment", "{2}{U}{U}", "Whenever one or more artifact creatures you control deal combat damage to a player, draw a card.", "bf")
a_ = mk_(g, 1, "Test Thopter", "Artifact Creature — Thopter", "", "Flying", "bf", "1/1")
ck(M.ot_bot_triggers(g, s_)[1] == [] and M.ot_dmgtyp_fits(g, a_["id"], "artifact creatures") and not M.ot_dmgtyp_fits(g, n_["id"], "artifact creatures"),
   "Thopter Spy Network: nur Artefaktkreaturen lösen aus", M.ot_bot_triggers(g, s_))


def ev_(g, code, f):
    with M.OT_LOCK:
        f()
        M.ot_ev_flush(g)


def tisch429(name, typ, text, oben=None, mz="{2}{R}"):
    code, g = setup(["Forest"])
    s = g["seats"][1]
    g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
    s["z"]["hand"] = []
    for x in list(s["z"]["bf"]):
        M.ot_move(g, 1, g["cards"][x], "bf", "ex")
    c = mk_(g, 1, name, typ, mz, text, "bf", "2/2")
    c["etb"] = -5
    if oben:
        y = mk_(g, 1, oben[0], oben[1], "{1}{G}", "", "lib", "2/2")
        s["z"]["lib"].remove(y["id"])
        s["z"]["lib"].insert(0, y["id"])
    M.ot_ev_flush(g)
    g["evq"] = []
    return code, g, s, c


def zug429(code, g, s, ph):
    if ph == "upkeep":
        g["phase"], g["_botrun"] = "upkeep", True
        M.ot_ev_phase(g, "upkeep")
        M.ot_act(code, s["client"], "botfx", {"kind": "upkeep"}, s["uid"], None)
    else:
        g["phase"] = ph
        M.ot_ev_phase(g, ph)
        M.ot_phase_triggers(g, 1, M.OT_ENDSTEP if ph == "end" else M.OT_BEGCOMBAT)
    M.ot_ev_flush(g)


def satz433(text, gy=(), mit=(), feind=(), lib=(), pt="2/2", wort=""):
    """Computer (Platz 1) führt einen Satz aus -> (Tisch, Karte, Protokoll, Lebensgewinn, eigene, fremde)"""
    code, g, s, c = tisch429("Bote 433", "Creature — Elf", wort)
    for k in (0, 1):
        g["seats"][k]["z"]["gy"] = []
    for x in list(g["seats"][0]["z"]["bf"]):
        M.ot_move(g, 0, g["cards"][x], "bf", "ex")
    for n_, (k, nm_, t_, m_) in enumerate(gy):
        mk_(g, k, nm_, t_, m_, "", "gy", "2/2")
    ei_ = [mk_(g, 1, f"Freund 433 {i_}", "Creature — Bear", "{1}{G}", "", "bf", p_) for i_, p_ in enumerate(mit)]
    fe_ = [mk_(g, 0, f"Feind 433 {i_}", "Creature — Orc", "{1}{B}", "", "bf", p_) for i_, p_ in enumerate(feind)]
    for y in ei_ + fe_:
        y["etb"] = -5
    for nm_, t_ in lib:
        y = mk_(g, 1, nm_, t_, "{1}{G}", "", "lib", "2/2")
        s["z"]["lib"].remove(y["id"])
        s["z"]["lib"].append(y["id"])
    if pt != "2/2":
        c["cnt"] = int(pt.split("/")[1]) - 2
    M.ot_ev_flush(g)
    g["evq"], l_, n_ = [], s["life"], len(g["log"])
    cx_ = {"player": 0, "it": c, "self": c}
    M.ot_bot_effect(g, 1, c, M.ot_ev_text(g, 1, c, text, dict(cx_)), cx_)
    return g, c, [y[2] for y in g["log"][n_:]], s["life"] - l_, ei_, fe_


MA433 = [("Baum 433", "Land"), ("Tier 433", "Creature — Bear"), ("Spruch 433", "Sorcery")]
hand_ = lambda g: sorted(g["cards"][i_]["n"] for i_ in g["seats"][1]["z"]["hand"])


def karte436(name, typ, satz, mit=(), feind=(), lib=(), gy=(), **ctx):
    """Computer (Platz 1) mit der Karte name; der Satz läuft ab -> (Tisch, Platz, Karte, Protokoll)"""
    code, g, s, c = tisch429(name, typ, "")
    for k in (0, 1):
        for zn in ("hand", "gy"):
            g["seats"][k]["z"][zn].clear()
    for x_ in list(g["seats"][0]["z"]["bf"]):
        M.ot_move(g, 0, g["cards"][x_], "bf", "ex")
    for k, liste in ((1, mit), (0, feind)):
        for n_, t_, p_ in liste:
            mk_(g, k, n_, t_, "{2}{G}", "", "bf", *([p_] if p_ else []))["etb"] = -5
    for n_, t_ in lib:
        y_ = mk_(g, 1, n_, t_, "{1}{G}", "", "lib", "2/2")
        s["z"]["lib"].remove(y_["id"]), s["z"]["lib"].append(y_["id"])
    for k, n_, t_ in gy:
        mk_(g, k, n_, t_, "{1}{G}", "", "gy", "2/2")
    M.ot_ev_flush(g)
    g["evq"], n_ = [], len(g["log"])
    cx_ = {"player": 0, "it": c, "self": c, "defp": 0, "evo": 0, **ctx}
    M.ot_bot_effect(g, 1, c, satz, cx_)
    M.ot_ev_flush(g)
    return g, s, c, [y[2] for y in g["log"][n_:]]
B436 = [("Bär 436", "Creature — Bear", "2/2"), ("Wolf 436", "Creature — Wolf", "3/3")]
zahl_ = lambda g, k, w: sum(w in g["cards"][i_]["n"] for i_ in g["seats"][k]["z"]["bf"])


# ---- Version 459: Consuming Tide, Transmute Artifact, Mnemonic Deluge und weitere Zauber
with M.OT_LOCK:
    def tisch459(name_, typ_="Sorcery", kost_="{1}"):
        """Leerer Tisch, Computer am Zug, mit dem Zauber auf der Hand -> (g, s, h, Zauber)."""
        code, g = setup(["Forest"])
        s, h = g["seats"][1], g["seats"][0]
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for q_ in (s, h):
            for z_ in ("hand", "bf", "gy", "ex", "cz"):
                q_["z"][z_][:] = []
            q_["life"] = 30
            q_["bot_todo"], q_["bot_todoq"] = None, []
        s["bot_land"] = g["tn"]
        return g, s, h, mk_(g, 1, name_, typ_, kost_, "", "hand")

    def aus459(g, j, y, key, a):
        M.OT_SP_LAUF.append(y["id"])
        try:
            M.OT_TF[key](g, j, y, {}, a)
        finally:
            M.OT_SP_LAUF.remove(y["id"])

    def wirk459(g, y, j=1):
        """Wirkung ausführen wie nach dem Auflösen (Karte liegt im Friedhof)."""
        if y["id"] in g["seats"][j]["z"]["hand"]:
            M.ot_move(g, j, y, "hand", "gy")
        aus459(g, j, y, M.OT_SPR_KARTE[y["n"]][0], None)
        M.ot_ev_flush(g)

    def kr459(g, k, n, pt, m="{3}{G}", t="Creature — Bear", zone="bf", text=""):
        x = mk_(g, k, n, t, m, text, zone, pt)
        x["etb"] = -5
        return x
    lohnt459 = lambda g, y: bool(M.OT_SPR_KARTE[y["n"]][1](g, 1, y))
    lg459 = lambda g: " | ".join(e[2] for e in g["log"][-5:])
    weg459 = lambda s, x: x["id"] in str([s.get("bot_todo"), s.get("bot_todoq")])

    g, s, h, y = tisch459("Consuming Tide")
    a_, b_, e_ = kr459(g, 0, "Riese", "8/8", "{6}{G}"), kr459(g, 0, "Elf", "4/4"), kr459(g, 1, "Bär", "2/2")
    f_ = kr459(g, 0, "Ork", "5/5")
    ck(lohnt459(g, y), "Consuming Tide lohnt gegen drei Kreaturen")
    wirk459(g, y)
    ck(weg459(s, b_) and weg459(s, f_) and not weg459(s, a_) and e_["id"] in s["z"]["bf"], "Consuming Tide: jeder behält eine Karte", lg459(g))

    g, s, h, y = tisch459("Flood of Tears")
    for i_ in range(4):
        kr459(g, 1, f"Bär{i_}", "2/2")
    d_ = kr459(g, 1, "Drache", "9/9", "{9}{R}", zone="hand")
    wirk459(g, y)
    ck(s["z"]["bf"] == [d_["id"]] and len(s["z"]["hand"]) == 4, "Flood of Tears: alles zurück, danach die teuerste Karte", lg459(g))

    g, s, h, y = tisch459("Contraband Livestock", "Instant")
    a_ = kr459(g, 0, "Riese", "8/8", "{6}{G}")
    wirk459(g, y)
    ck(weg459(s, a_) and any(g["cards"][x]["tok"] for x in h["z"]["bf"]), "Contraband Livestock: Exil und Vieh für den Beherrscher", lg459(g))

    g, s, h, y = tisch459("Titan's Presence", "Instant", "{3}")
    a_, b_ = kr459(g, 0, "Riese", "8/8", "{6}{G}"), kr459(g, 0, "Ork", "5/5")
    ck(not lohnt459(g, y), "Titan's Presence: ohne farblose Kreatur auf der Hand nicht")
    kr459(g, 1, "Eldrazi", "6/6", "{6}", "Creature — Eldrazi", "hand")
    ck(lohnt459(g, y), "Titan's Presence: mit farbloser Kreatur")
    wirk459(g, y)
    ck(weg459(s, b_) and not weg459(s, a_), "Titan's Presence: nur Stärke höchstens 6", lg459(g))

    g, s, h, y = tisch459("Nibelheim Aflame")
    x_, a_, b_ = kr459(g, 1, "Riese", "6/6"), kr459(g, 0, "Ork", "5/5"), kr459(g, 0, "Elf", "4/4")
    ck(lohnt459(g, y), "Nibelheim Aflame lohnt")
    wirk459(g, y)
    ck(x_["id"] in s["z"]["bf"] and "6 Schaden" in lg459(g) and (weg459(s, a_) or a_["id"] in h["z"]["gy"]) and (weg459(s, b_) or b_["id"] in h["z"]["gy"]), "Nibelheim Aflame: jede andere Kreatur stirbt", (lg459(g), s.get("bot_todo")))

    g, s, h, y = tisch459("Selective Obliteration")
    a_, b_, e_ = kr459(g, 0, "Grüner", "5/5"), kr459(g, 0, "Roter", "6/6", "{4}{R}"), kr459(g, 0, "Golem", "5/5", "{5}", "Artifact Creature — Golem")
    ck(M.ot_colors(g, e_) == [] or not M.ot_colors(g, e_), "Golem ist farblos")
    wirk459(g, y)
    p_ = [p for p in g["prompts"] if p["state"] == "open" and p["to"] == 0]
    ck(len(p_) == 1 and "farbw" in g, "Selective Obliteration: der Mensch wählt eine Farbe", (len(p_), lg459(g)))
    aus459(g, 1, y, "spausradierer", "0_G")
    ck(weg459(s, b_) and not weg459(s, a_) and not weg459(s, e_) and "farbw" not in g, "Selective Obliteration: Rot geht, Grün und Farblos bleiben", lg459(g))

    g, s, h, y = tisch459("Tail Swipe", "Instant", "{G}")
    x_, a_ = kr459(g, 1, "Riese", "6/6"), kr459(g, 0, "Ork", "5/5")
    ck(lohnt459(g, y), "Tail Swipe lohnt")
    wirk459(g, y)
    ck((weg459(s, a_) or a_["id"] in h["z"]["gy"]) and x_["id"] in s["z"]["bf"] and M.ot_bot_pt(g, x_)[0] == 7, "Tail Swipe: Kampf mit +1/+1", (lg459(g), M.ot_bot_pt(g, x_)))

    g, s, h, y = tisch459("Submerge", "Instant")
    a_ = kr459(g, 0, "Riese", "8/8", "{6}{G}")
    wirk459(g, y)
    ck(h["z"]["lib"][-1] == a_["id"], "Submerge: oben auf die Bibliothek", lg459(g))

    g, s, h, y = tisch459("Transmute Artifact", "Sorcery", "{U}{U}")
    s["z"]["lib"][:] = []
    o_, t_ = kr459(g, 1, "Altes Relikt", "", "{4}", "Artifact"), kr459(g, 1, "Großes Relikt", "", "{4}", "Artifact", "lib", "{T}: Draw two cards.")
    M.ot_sp_wandel, alt_ = (lambda g, j: (o_, t_)), M.ot_sp_wandel
    wirk459(g, y)
    M.ot_sp_wandel = alt_
    ck(o_["id"] in s["z"]["gy"] and t_["id"] in s["z"]["bf"], "Transmute Artifact: Opfer und Suche", lg459(g))
    g, s, h, y = tisch459("Transmute Artifact", "Sorcery", "{U}{U}")
    s["z"]["lib"][:] = []
    o_, t_ = kr459(g, 1, "Altes Relikt", "", "{1}", "Artifact"), kr459(g, 1, "Großes Relikt", "", "{4}", "Artifact", "lib")
    M.ot_sp_wandel = lambda g, j: (o_, t_)
    wirk459(g, y)
    M.ot_sp_wandel = alt_
    ck(t_["id"] in s["z"]["gy"], "Transmute Artifact: ohne Aufpreis in den Friedhof", lg459(g))

    g, s, h, y = tisch459("Mnemonic Deluge")
    kr459(g, 0, "Divination", "", "{2}{U}", "Sorcery", "gy", "Draw two cards.")
    ck(lohnt459(g, y), "Mnemonic Deluge lohnt mit fremdem Zauber")
    n_ = len(s["z"]["hand"])
    wirk459(g, y)
    ck(len(s["z"]["hand"]) == n_ - 1 + 6 and len(h["z"]["ex"]) == 1 and y["id"] in s["z"]["ex"], "Mnemonic Deluge: drei Kopien, Karten im Exil", (len(s["z"]["hand"]), lg459(g)))

    g, s, h, y = tisch459("Molten Psyche")
    for i_ in range(3):
        kr459(g, 1, f"Stein{i_}", "", "{2}", "Artifact")
    for i_ in range(4):
        kr459(g, 0, f"Karte{i_}", "", "{2}", "Artifact", "hand")
    ck(lohnt459(g, y), "Molten Psyche lohnt mit Metalcraft")
    wirk459(g, y)
    ck(len(h["z"]["hand"]) == 4 and h["life"] == 26, "Molten Psyche: neue Hand und Schaden", (len(h["z"]["hand"]), h["life"], lg459(g)))

    g, s, h, y = tisch459("Accumulate Wisdom", "Instant — Lesson")
    o_ = list(s["z"]["lib"][-3:])
    wirk459(g, y)
    ck(len(s["z"]["hand"]) == 1 and s["z"]["hand"][0] in o_ and set(s["z"]["lib"][:2]) == set(o_) - set(s["z"]["hand"]), "Accumulate Wisdom: eine von drei, Rest nach unten", lg459(g))
    for i_ in range(3):
        kr459(g, 1, f"Lektion{i_}", "", "{1}", "Sorcery — Lesson", "gy")
    wirk459(g, y)
    ck(len(s["z"]["hand"]) == 4, "Accumulate Wisdom: mit drei Lektionen alle drei", len(s["z"]["hand"]))

    g, s, h, y = tisch459("Chain of Smog")
    for i_ in range(3):
        kr459(g, 0, f"Karte{i_}", "", "{2}", "Artifact", "hand")
    wirk459(g, y)
    ck(any(p["state"] == "open" and p["to"] == 0 for p in g["prompts"]), "Chain of Smog: der Mensch wird gefragt", (lg459(g), len(h["z"]["hand"])))

    g, s, h, y = tisch459("Prisoner's Dilemma")
    wirk459(g, y)
    ck("dilemma" in g and h["life"] == 30, "Prisoner's Dilemma: wartet auf die Wahl")
    aus459(g, 1, y, "spgefangener", "0_1")
    M.ot_ev_flush(g)
    ck(h["life"] == 22, "Prisoner's Dilemma: alle verraten, 8 Schaden", (h["life"], lg459(g)))

    g, s, h, y = tisch459("Savage Order")
    s["z"]["lib"][:] = []
    x_, d_ = kr459(g, 1, "Ork", "4/2", "{2}{R}"), kr459(g, 1, "Echse", "9/9", "{7}{G}", "Creature — Dinosaur", "lib")
    wirk459(g, y)
    ck(x_["id"] in s["z"]["gy"] and d_["id"] in s["z"]["bf"] and M.ot_bot_has(g, d_, "Indestructible"), "Savage Order: Opfer, Dinosaurier unzerstörbar", lg459(g))

    g, s, h, y = tisch459("Slip On the Ring", "Instant")
    x_ = kr459(g, 1, "Bote", "2/2", "{2}{U}", text="When this creature enters, draw a card.")
    x_["cnt"] = 2
    ck(lohnt459(g, y), "Slip On the Ring lohnt bei einem Auslöser")
    wirk459(g, y)
    r_ = M.ot_bot_next(g, 1)
    ck(x_["id"] in s["z"]["bf"] and not x_.get("cnt") and r_ and r_[0] == "botfx" and x_["id"] in r_[1]["ids"] and "Der Ring führt" in lg459(g), "Slip On the Ring: neues Objekt, Auslöser, Ring", (x_.get("cnt"), r_, lg459(g)))

    g, s, h, y = tisch459("Cache Grab", "Instant")
    wirk459(g, y)
    ck("legt 4" in lg459(g) or len(s["z"]["gy"]) >= 4, "Cache Grab: vier Karten in den Friedhof", (len(s["z"]["gy"]), lg459(g)))
    for n_, f_ in (("Reach the Horizon", lambda s: len(s["z"]["bf"]) in (1, 2)), ("Aang's Journey", lambda s: len(s["z"]["hand"]) == 1 and s["life"] == 32), ("Waterbending Lesson", lambda s: len(s["z"]["hand"]) == 2), ("Splinter's Technique", lambda s: len(s["z"]["hand"]) == 1)):
        g, s, h, y = tisch459(n_)
        ck(lohnt459(g, y), n_ + " lohnt", len(s["z"]["lib"]))
        wirk459(g, y)
        ck(f_(s), n_, (len(s["z"]["bf"]), len(s["z"]["hand"]), s["life"], lg459(g)))
    for n_, t_ in (("Flash Photography", "Creature — Bear"), ("March of Progress", "Artifact Creature — Golem")):
        g, s, h, y = tisch459(n_)
        x_ = kr459(g, 1, "Koloss", "7/7", "{7}", t_)
        ck(lohnt459(g, y), n_ + " lohnt")
        wirk459(g, y)
        ck(sum(1 for z_ in s["z"]["bf"] if g["cards"][z_]["n"].startswith("Koloss")) == 2, n_ + ": Kopie", lg459(g))
    g, s, h, y = tisch459("Tail Swipe", "Instant", "{G}")
    x_ = kr459(g, 1, "Riese", "6/6")
    M.ot_kw_bisnaechster(g, 1, y, [x_], ["Indestructible"])
    x_.pop("eot")
    g["active"], g["tn"] = 0, g["tn"] + 1
    M.ot_bisnaechster(g)
    ck(M.ot_bot_has(g, x_, "Indestructible"), "bis zum nächsten eigenen Zug: gilt im gegnerischen Zug", lg459(g))
    x_.pop("eot")
    g["active"], g["tn"] = 1, g["tn"] + 1
    M.ot_bisnaechster(g)
    ck(not M.ot_bot_has(g, x_, "Indestructible"), "bis zum nächsten eigenen Zug: danach vorbei")
    g, s, h, y = tisch459("Reach the Horizon")
    s["z"]["lib"][:] = []
    for n_ in ("Forest", "Forest", "Island"):
        kr459(g, 1, n_, "", "", "Basic Land — " + n_, "lib")
    wirk459(g, y)
    ck(sorted(g["cards"][x]["n"] for x in s["z"]["bf"]) == ["Forest", "Island"], "Reach the Horizon: verschiedene Namen", lg459(g))
    g, s, h, y = tisch459("Transmute Artifact", "Sorcery", "{U}{U}")
    s["z"]["lib"][:] = []
    kr459(g, 1, "Sky Diamond", "", "{2}", "Artifact", text="{T}: Add {U}.")
    kr459(g, 1, "Mind Stone", "", "{2}", "Artifact", "lib", "{T}: Add {C}.")
    ck(not lohnt459(g, y), "Transmute Artifact: gleichwertiger Tausch lohnt nicht")
_q459 = open(M.__file__, encoding="utf-8").read()
_n459 = re.findall(r'(?m)^@ot_tf[(]"([a-z0-9_]+)"[)]', _q459) + [n_ for n_ in re.findall(r"(?m)^def (ot_[a-z0-9_]+)[(]", _q459) if not re.match("ot_(trs|evc|evr)_", n_)]
_d459 = sorted(n_ for n_, z_ in __import__("collections").Counter(_n459).items() if z_ > 1 and n_ not in ("nichts", "ot_tf_nichts", "ot_draw", "ot_nocast", "ot_regen"))  # die letzten drei sind gewollte Erweiterungen
ck(not _d459, "keine doppelten Bausteine und Funktionen", _d459)
with M.OT_LOCK:
    g, s, h, y = tisch459("Search for Glory")
    s["z"]["lib"][:] = []
    kr459(g, 1, "Sagenheld", "3/3", "{2}{W}", "Legendary Creature — Human", "lib")
    wirk459(g, y)
    ck(len(s["z"]["hand"]) == 1 and "sucht Sagenheld" in lg459(g), "Search for Glory sucht wieder", lg459(g))
    g, s, h, y = tisch459("Zauber")
    v_, x_ = kr459(g, 1, "Mimic Vat", "", "{3}", "Artifact"), kr459(g, 0, "Riese", "6/6", zone="gy")
    M.OT_TF["mimik"](g, 1, v_, {"it": x_}, None)
    ck(x_["id"] in h["z"]["ex"] and "ins Exil geprägt" in lg459(g), "Mimic Vat prägt gestorbene Kreaturen wieder", lg459(g))


# ---- Version 458: weitere Antworten auf Entfernung und Angriffe
with M.OT_LOCK:
    def antw458(name_, kost_, text_, land_, fremd_, ziel_=True, laender_=4):
        """Der Mensch wirkt einen Zauber, der Computer antwortet mit name_ -> (g, s, h, Drache, Karte)."""
        code, g = setup(["Forest"])
        s, h = g["seats"][1], g["seats"][0]
        g["active"], g["phase"], g["react"], g["prompts"], g["stack"] = 0, "main1", True, [], []
        for q_ in (s, h):
            for z_ in ("hand", "bf", "gy", "ex"):
                q_["z"][z_][:] = []
            q_["life"] = 40
        s["z"]["cz"][:] = []
        s["bot_land"] = g["tn"]
        for i_ in range(laender_):
            mk_(g, 1, land_, "Basic Land — " + land_, "", "", "bf")["etb"] = -5
        d_ = mk_(g, 1, "Drache", "Creature — Dragon", "{5}", "Flying", "bf", "6/6")
        r_ = mk_(g, 1, "Riese", "Creature — Giant", "{6}", "", "bf", "7/7")
        d_["etb"] = r_["etb"] = -5
        y = mk_(g, 1, name_, "Instant", kost_, text_, "hand")
        f_ = mk_(g, 0, "Fremdzauber", "Sorcery", "{4}", fremd_, "hand")
        M.ot_act(code, h["client"], "play", {"id": f_["id"], "pay": [], "ziele": [d_["id"]] if ziel_ else []}, h.get("uid"), None)
        for _ in range(12):
            if y["id"] in s["z"]["hand"] or y["id"] in s["z"]["gy"]:
                break
            M.ot_resolve(g, g["stack"][-1])
            for z_ in range(4):
                if y.get("botspell") and y["id"] not in g["stack"]:
                    r2_ = M.ot_bot_next(g, 1)
                    if r2_:
                        M.ot_act(code, s["client"], r2_[0], r2_[1], s.get("uid"), None)
        return g, s, h, d_, r_, y
    lg458 = lambda g: " | ".join(e[2] for e in g["log"][-14:])
    hat458 = lambda g, y, w: M.ot_bot_has(g, y, w)
    RM_ = "Tiered (Choose one additional cost.)\n• Cure — {0} — Target permanent gains hexproof and indestructible until end of turn.\n• Curaga — {3}{W} — Permanents you control gain hexproof and indestructible until end of turn. You gain 6 life."
    g, s, h, d_, r_, y = antw458("Restoration Magic", "{W}", RM_, "Plains", "Destroy target creature.")
    ck(hat458(g, d_, "Hexproof") and not hat458(g, r_, "Hexproof") and sum(1 for x in M.ot_tfk(g, 1) if x["tap"]) == 1, "Restoration Magic: kleine Stufe für eine Karte", lg458(g))
    g, s, h, d_, r_, y = antw458("Restoration Magic", "{W}", RM_, "Plains", "Destroy all creatures.", False, 5)
    ck(hat458(g, d_, "Indestructible") and hat458(g, r_, "Indestructible") and s["life"] == 46, "Restoration Magic: große Stufe gegen Massenvernichtung", (s["life"], lg458(g)))
    g, s, h, d_, r_, y = antw458("Restoration Magic", "{W}", RM_, "Plains", "Destroy all creatures.", False, 4)
    ck(y["id"] in s["z"]["hand"], "Restoration Magic: große Stufe ohne genug Mana nicht")
    g, s, h, d_, r_, y = antw458("Your Temple Is Under Attack", "{2}{W}", "Choose one —\n• Creatures you control gain indestructible until end of turn.\n• You and target opponent each draw two cards.", "Plains", "Destroy all creatures.", False)
    ck(hat458(g, d_, "Indestructible"), "Your Temple Is Under Attack: gegen Massenvernichtung", lg458(g))
    g, s, h, d_, r_, y = antw458("Your Temple Is Under Attack", "{2}{W}", "Choose one —\n• Creatures you control gain indestructible until end of turn.\n• You and target opponent each draw two cards.", "Plains", "Exile all creatures.", False)
    ck(y["id"] in s["z"]["hand"], "Your Temple Is Under Attack: hilft nicht gegen Exil")
    g, s, h, d_, r_, y = antw458("Surge of Salvation", "{W}", "You and permanents you control gain hexproof until end of turn. Prevent all damage that black and/or red sources would deal to creatures you control this turn.", "Plains", "Exile target creature.")
    ck(hat458(g, d_, "Hexproof") and hat458(g, r_, "Hexproof"), "Surge of Salvation: alle fluchsicher", lg458(g))
    g, s, h, d_, r_, y = antw458("Teferi's Time Twist", "{1}{U}", "Exile target permanent you control. Return that card to the battlefield under its owner's control at the beginning of the next end step.", "Island", "Destroy target creature.")
    ck(d_["id"] in s["z"]["ex"], "Teferi's Time Twist: Karte weicht ins Exil aus", lg458(g))
    M.ot_end_step(g)
    ck(d_["id"] in s["z"]["bf"] and d_["cnt"] == 1, "Teferi's Time Twist: Rückkehr mit Marke")
    g, s, h, d_, r_, y = antw458("Legolas's Quick Reflexes", "{G}", "Split second\nUntap target creature. Until end of turn, it gains reach, hexproof.", "Forest", "Destroy target creature.")
    ck(hat458(g, d_, "Hexproof") and hat458(g, d_, "Reach"), "Legolas's Quick Reflexes: fluchsicher", lg458(g))
    g, s, h, d_, r_, y = antw458("Strength of Will", "{1}{G}", "Until end of turn, target creature you control gains indestructible.", "Forest", "Destroy target creature.")
    ck(hat458(g, d_, "Indestructible"), "Strength of Will: unzerstörbar", lg458(g))
    M.ot_ev(g, "dmg", o=0, c=dict(r_), pt=(4, 4), n=4, to=1, tgt=dict(d_), combat=False)
    ck(d_["cnt"] == 4, "Strength of Will: Schaden wird zu Marken", d_["cnt"])
    GW_ = "Exile each creature you control. Return those cards to the battlefield under their owner's control at the beginning of the next end step."
    g, s, h, d_, r_, y = antw458("Ghostway", "{2}{W}", GW_, "Plains", "Destroy all creatures.", False)
    ck(d_["id"] in s["z"]["ex"] and r_["id"] in s["z"]["ex"], "Ghostway: alle Kreaturen weichen aus", lg458(g))
    w_ = M.random.randint
    M.random.randint = lambda a, b: 15 if (a, b) == (1, 20) else w_(a, b)
    g, s, h, d_, r_, y = antw458("Lae'zel's Acrobatics", "{3}{W}", "Exile all nontoken creatures you control, then roll a d20.", "Plains", "Exile all creatures.", False)
    M.random.randint = w_
    ck(d_["id"] in s["z"]["ex"] and "würfelt eine 15" in lg458(g), "Lae'zel's Acrobatics: Wurf und Exil", lg458(g))
    M.ot_end_step(g)
    ck(d_["id"] in s["z"]["bf"] and r_["id"] in s["z"]["bf"], "Lae'zel's Acrobatics: Rückkehr im Endsegment")

    def angr458(name_, kost_, land_, kraft_, leben_, art_="Creature — Bear"):
        """Der Mensch greift mit Kreaturen der Stärken kraft_ an; der Computer darf antworten und nimmt den Schaden."""
        code, g = setup(["Forest"])
        s, h = g["seats"][1], g["seats"][0]
        g["active"], g["phase"], g["prompts"], g["stack"] = 0, "combat", [], []
        for q_ in (s, h):
            for z_ in ("hand", "bf", "gy", "ex", "cz"):
                q_["z"][z_][:] = []
        s["life"], h["life"], s["bot_land"] = leben_, 40, g["tn"]
        for i_ in range(4):
            mk_(g, 1, land_[i_ % len(land_)], "Basic Land — " + land_[i_ % len(land_)], "", "", "bf")["etb"] = -5
        y = mk_(g, 1, name_, "Instant", kost_, "", "hand")
        ys = [mk_(g, 0, f"Angreifer {p}", art_, "{4}", "", "bf", f"{p}/9") for p in kraft_]
        for x in ys:
            x["etb"] = -5
        p_ = {"id": "x458", "kind": "attack", "from": 0, "to": 1, "state": "open", "atk": [{"id": x["id"], "n": x["n"], "p": p, "cmd": False} for x, p in zip(ys, kraft_)]}
        r_ = M.ot_bot_attack_react(g, 1, p_)
        if r_:
            M.OT_TF[M.OT_SPR_KARTE[name_][0]](g, 1, y, {}, None)
            M.ot_combat(g, p_, {}, None)
            M.ot_ev_flush(g)
        return g, s, h, ys, r_
    g, s, h, ys, r_ = angr458("Deflecting Palm", "{R}{W}", ["Mountain", "Plains"], [8, 2], 40)
    ck(bool(r_) and s["life"] == 38 and h["life"] == 32, "Deflecting Palm: der stärkste Angreifer trifft den eigenen Beherrscher", (bool(r_), s["life"], h["life"], g["log"][-6:]))
    g, s, h, ys, r_ = angr458("Deflecting Palm", "{R}{W}", ["Mountain", "Plains"], [3, 2], 40)
    ck(not r_, "Deflecting Palm: nicht für kleine Angriffe")
    g, s, h, ys, r_ = angr458("Comeuppance", "{3}{W}", ["Plains"], [9, 9], 12)
    ck(bool(r_) and s["life"] == 12, "Comeuppance: kein Schaden", (bool(r_), s["life"]))
    ck(any(x["id"] in str([s.get("bot_todo"), s.get("bot_todoq"), g["prompts"]]) or x.get("dmg") == 9 or x["id"] in h["z"]["gy"] for x in ys), "Comeuppance: der Schaden trifft die Angreifer", (s.get("bot_todo"), g["log"][-4:]))
    g, s, h, ys, r_ = angr458("Angel's Grace", "{W}", ["Plains"], [9, 9], 12)
    M.ot_check_end(g, {})
    ck(bool(r_) and s["life"] == 1 and not s["conceded"], "Angel's Grace: bleibt bei 1 Leben", (bool(r_), s["life"], s["conceded"]))
    s["life"] = -3
    M.ot_check_end(g, {})
    ck(not s["conceded"], "Angel's Grace: verliert in diesem Zug nicht")
    s["gnade"]["tn"] -= 1
    M.ot_check_end(g, {})
    ck(s["conceded"], "Angel's Grace: gilt nur in diesem Zug")
    TT_ = "Exile target permanent you control. Return that card to the battlefield under its owner's control at the beginning of the next end step. If it entered under your control, put a +1/+1 counter on it."
    code, g = setup(["Forest"])
    s, h = g["seats"][1], g["seats"][0]
    g["active"], g["phase"], g["prompts"], g["stack"] = 0, "combat", [], []
    for q_ in (s, h):
        for z_ in ("hand", "bf", "gy", "ex", "cz"):
            q_["z"][z_][:] = []
    for i_ in range(4):
        mk_(g, 1, "Island", "Basic Land — Island", "", "", "bf")["etb"] = -5
    mk_(g, 1, "Drache", "Creature — Dragon", "{5}", "Flying", "bf", "6/6")["etb"] = -5
    y = mk_(g, 1, "Teferi's Time Twist", "Instant", "{1}{U}", TT_, "hand")
    x = mk_(g, 0, "Angreifer", "Creature — Bear", "{4}", "", "bf", "2/2")
    x["etb"] = -5
    r_ = M.ot_bot_attack_react(g, 1, {"id": "y458", "kind": "attack", "from": 0, "to": 1, "state": "open", "atk": [{"id": x["id"], "n": x["n"], "p": 2, "cmd": False}]})
    ck(not r_, "Teferi's Time Twist wird nicht grundlos in einem Angriff gewirkt", r_)


# ---- Version 457: Paradigma, Yawgmoth's Will, Full Throttle, Wheel of Misfortune …
with M.OT_LOCK:
    def tisch457():
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"], s["life"] = None, 40
        g["evph"] = {}
        return g
    def z457(g, key, name, k=1, a=""):
        c = mk_(g, k, name, "Sorcery", "{2}{B}", "", "gy")
        M.OT_SP_LAUF.append(c["id"])
        try:
            M.OT_TF[key](g, k, c, {}, a or None)
        finally:
            M.OT_SP_LAUF.remove(c["id"])
        return c
    lohnt457 = lambda g, n: bool(M.OT_SPR_KARTE[n][1](g, 1, {"n": n, "id": "0", "t": "Sorcery", "m": ""}))
    ges457 = lambda g: " | ".join(e[2] for e in g["log"])
    kr457 = lambda g, k, n, pt="3/3", **kw: (lambda y: (y.update(etb=-5, **kw), y)[1])(mk_(g, k, n, "Creature — Bear", "{2}{G}", "", "bf", pt))

    g = tisch457()
    b1_, b2_ = kr457(g, 1, "Bär A", tap=True, atkd=g["tn"]), kr457(g, 1, "Bär B", tap=True)
    z457(g, "spvollgas", "Full Throttle")
    g["phase"], g["seats"][1]["bot_atk"] = "main2", g["tn"]
    g["seats"][1]["bot_bc"] = g["tn"]
    ck(g["seats"][1]["xcombat"]["n"] == 2, "Full Throttle: zwei Kampfphasen mehr", g["seats"][1]["xcombat"])
    M.ot_bot_next(g, 1)
    ck(not b1_["tap"] and b2_["tap"], "Full Throttle: nur Angreifer enttappen", (b1_["tap"], b2_["tap"]))

    g = tisch457()
    for k in (0, 1):
        for i_ in range(12):
            mk_(g, k, "Swamp", "Basic Land — Swamp", "", "", "lib")
        for i_ in range(2):
            mk_(g, k, f"Handkarte {i_}", "Creature — Bear", "{G}", "", "hand", "1/1")
    sp_ = M.ot_sp_ungluecksrad_zahl
    M.ot_sp_ungluecksrad_zahl = lambda g, k, z: 3
    z457(g, "spunglueck", "Wheel of Misfortune")
    M.ot_sp_ungluecksrad_zahl = sp_
    p_ = next((p for p in g["prompts"] if p.get("do") and p["to"] == 0), None)
    ck(bool(p_) and "wählt 3" not in ges457(g) and "aufgedeckt" not in ges457(g) and len(g["seats"][1]["z"]["hand"]) == 2, "Wheel of Misfortune: wartet auf die geheime Zahl", ges457(g))
    M.ot_ev_wahl(g, p_, 1)
    ck(g["seats"][1]["life"] == 37 and g["seats"][0]["life"] == 40 and len(g["seats"][1]["z"]["hand"]) == 7 and len(g["seats"][0]["z"]["hand"]) == 2, "Wheel of Misfortune: höchste Zahl nimmt Schaden, niedrigste behält die Hand",
       (g["seats"][1]["life"], g["seats"][0]["life"], len(g["seats"][1]["z"]["hand"]), len(g["seats"][0]["z"]["hand"])))
    ck("hat eine Zahl gewählt" in ges457(g) and "Geheime Zahl" not in ges457(g), "Wheel of Misfortune: die Zahl steht nicht vorab im Protokoll")

    g = tisch457()
    r_ = kr457(g, 0, "Riese", "6/6", tap=True)
    z457(g, "sprampruhm", "Seize the Spotlight", a="0")
    ck(r_["o"] == 1 and not r_["tap"] and M.ot_bot_has(g, r_, "Haste"), "Seize the Spotlight: Ruhm leiht die beste Kreatur", (r_["o"], r_["tap"]))
    z457(g, "spreichtum", "Seize the Spotlight", a="0")
    ck(any("Treasure" in y["n"] for y in M.ot_tfk(g, 1)), "Seize the Spotlight: Reichtum gibt einen Schatz")

    g = tisch457()
    for n_ in "ABC":
        kr457(g, 0, "Mensch " + n_), kr457(g, 1, "Rechner " + n_)
    z457(g, "spzweikampf", "Single Combat")
    p_ = next((p for p in g["prompts"] if p["kind"] == "wipe"), {})
    ck(len(M.ot_tfk(g, 1)) == 1 and p_.get("pick") == 2, "Single Combat: jeder behält eine Karte", (len(M.ot_tfk(g, 1)), p_.get("pick")))
    kz_, zz_ = {"n": "X", "id": "0", "t": "Creature — Bear", "m": "{G}"}, {"n": "Y", "id": "0", "t": "Sorcery", "m": "{G}"}
    ck(M.ot_verbot(g, 0, kz_) == "Single Combat" and not M.ot_verbot(g, 0, zz_), "Single Combat: keine Kreaturenzauber")
    g["krsperre"]["zug"] = g["tn"] + 2
    g["tn"] += 2
    ck(M.ot_verbot(g, 1, kz_) == "Single Combat", "Single Combat: gilt noch im nächsten eigenen Zug")
    g["tn"] += 1
    ck(not M.ot_verbot(g, 1, kz_), "Single Combat: danach nicht mehr")

    g = tisch457()
    r_, a_, b_ = kr457(g, 0, "Riese", "6/6"), kr457(g, 1, "Bär A", "2/2"), kr457(g, 1, "Bär B", "3/3")
    vz_ = mk_(g, 0, "Rhystic Study", "Enchantment", "{2}{U}", "", "bf")
    z457(g, "spkollektiv", "Collective Effort")
    ck({r_["id"], vz_["id"]} == {t["target"] for t in [g["seats"][1]["bot_todo"]] + g["seats"][1].get("bot_todoq", [])} and a_["tap"] and not b_["tap"], "Collective Effort: mehrere Modi gegen getappte Kreaturen", g["seats"][1].get("bot_todo"))

    g = tisch457()
    a_ = kr457(g, 1, "Bär A", "4/4")
    mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "lib")
    z457(g, "spschattenriss", "Shadow Rift")
    ck(M.ot_bot_has(g, a_, "Shadow") and len(g["seats"][1]["z"]["hand"]) == 1, "Shadow Rift: Shadow und eine Karte")

    g = tisch457()
    for i_ in range(6):
        mk_(g, 1, "Island", "Basic Land — Island", "", "", "bf")
        mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "lib")
        mk_(g, 1, "Swamp", "Basic Land — Swamp", "", "", "gy")
    c_ = z457(g, "spgeisterwasser", "Spirit Water Revival")
    ck(len(g["seats"][1]["z"]["hand"]) == 7 and g["seats"][1]["nomax"] and c_["id"] in g["seats"][1]["z"]["ex"] and not g["seats"][1]["z"]["gy"], "Spirit Water Revival: sieben Karten mit Waterbend", len(g["seats"][1]["z"]["hand"]))

    g = tisch457()
    a_, b_ = kr457(g, 1, "Bär A"), kr457(g, 1, "Bär B")
    c_ = z457(g, "spkeimen", "Germination Practicum")
    ck(a_["cnt"] == 2 and c_["id"] in g["seats"][1]["z"]["ex"] and g["seats"][1]["parad"] == [c_["id"]], "Paradigm: Zauber geht ins Exil")
    g["tn"] += 2
    g["evph"] = {}
    M.ot_ev_phase(g, "main1")
    ck(a_["cnt"] == 4 and c_["id"] in g["seats"][1]["z"]["ex"], "Paradigm: Kopie in der ersten Hauptphase", (a_["cnt"], ges457(g)[-200:]))
    M.ot_ev_phase(g, "main1")
    ck(a_["cnt"] == 4, "Paradigm: nur einmal je Zug")
    z457(g, "specho", "Echocasting Symposium")
    ck(sum(1 for y in M.ot_tfk(g, 1) if y["tok"]) == 1, "Echocasting Symposium: Kopie als Spielstein")
    d_ = mk_(g, 1, "Titan", "Creature — Giant", "{6}", "", "gy", "8/8")
    z457(g, "spseminar", "Restoration Seminar")
    ck(d_["id"] in g["seats"][1]["z"]["bf"], "Restoration Seminar: beste Karte kommt zurück")

    g = tisch457()
    for n_, t_, m_ in (("Bär unten", "Creature — Bear", "{1}{G}"), ("Riese", "Creature — Giant", "{4}{G}"), ("Forest", "Basic Land — Forest", ""), ("Bär oben", "Creature — Bear", "{1}{G}")):
        mk_(g, 1, n_, t_, m_, "", "lib", "2/2")
    z457(g, "spstegreif", "Improvisation Capstone")
    ck(sorted(y["n"] for y in M.ot_tfk(g, 1)) == ["Bär oben", "Riese"], "Improvisation Capstone: bis Gesamtwert 4 und alles wirken", [y["n"] for y in M.ot_tfk(g, 1)])
    g = tisch457()
    g["seats"][1]["z"]["lib"][:] = []
    for n_, t_, m_ in (("Riese", "Creature — Giant", "{4}{G}"), ("Bär", "Creature — Bear", "{1}{G}"), ("Forest", "Basic Land — Forest", ""), ("Stein", "Artifact", "{2}")):
        mk_(g, 1, n_, t_, m_, "", "lib", "2/2")
    z457(g, "spaugurium", "Aminatou's Augury")
    ck(sorted(y["n"] for y in M.ot_tfk(g, 1)) == ["Forest", "Riese", "Stein"], "Aminatou's Augury: Land und je Kartentyp ein Zauber", [y["n"] for y in M.ot_tfk(g, 1)])

    g = tisch457()
    for i_ in range(7):
        mk_(g, 1, "Swamp", "Basic Land — Swamp", "", "", "bf")["etb"] = -5
    a_, l_ = mk_(g, 1, "Bär", "Creature — Bear", "{1}{B}", "", "gy", "2/2"), mk_(g, 1, "Swamp", "Basic Land — Swamp", "", "", "gy")
    ck(not lohnt457(g, "Yawgmoth's Will"), "Yawgmoth's Will: nicht für eine Karte")
    mk_(g, 1, "Wolf", "Creature — Wolf", "{1}{B}", "", "gy", "2/2")
    ck(lohnt457(g, "Yawgmoth's Will") and not M.ot_gruft_karten(g, 1), "Yawgmoth's Will: für zwei Karten")
    c_ = z457(g, "spwille", "Yawgmoth's Will")
    ck(c_["id"] in g["seats"][1]["z"]["ex"] and len(M.ot_gruft_karten(g, 1)) == 2 and len(M.ot_gruft_karten(g, 1, True)) == 1, "Yawgmoth's Will: Friedhof ist spielbar", [y["n"] for y in M.ot_gruft_karten(g, 1)])
    b_ = kr457(g, 1, "Opfer")
    M.ot_move(g, 1, b_, "bf", "gy")
    ck(b_["id"] in g["seats"][1]["z"]["ex"], "Yawgmoth's Will: Karten gehen ins Exil statt in den Friedhof")
    g["tn"] += 1
    ck(not M.ot_gruft_karten(g, 1), "Yawgmoth's Will: nur in diesem Zug")


# ---- Version 456: Schleifen abkürzen, unterbrechen, Unentschieden
with M.OT_LOCK:
    def tisch456(wirt=0, bot=True):
        """Dreadsire und Intruder Alarm beim Menschen (Platz 0) -> (code, g, tun, Dreadsire)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"], g["react"] = 0, "main1", [], [], True
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        dr = mk_(g, 0, "Ulamog's Dreadsire", "Creature — Eldrazi", "{10}", "Vigilance\n{T}: Create a 10/10 colorless Eldrazi creature token.", "bf", "10/10")
        al = mk_(g, 0, "Intruder Alarm", "Enchantment", "{2}{U}", "Creatures don't untap during their controllers' untap steps.\nWhenever a creature enters, untap all creatures.", "bf")
        dr["etb"] = al["etb"] = -5
        g["seats"][1]["bot"] = bot
        M.OT_LOOP.pop(code, None)
        def tun(op, wer=0, **a):
            return M.ot_act_schritt(code, g["seats"][wer]["client"], op, a, g["seats"][wer]["uid"], None)
        return code, g, tun, dr, al
    def runde456(tun, dr):
        tun("tap", id=dr["id"])
        tun("token", name="Eldrazi 10/10", type="Token Creature — Eldrazi", n=1)
        return tun("tap", id=dr["id"])
    tok456 = lambda g: [x for x in M.ot_tfk(g, 0) if x["tok"]]
    code, g, tun, dr, al = tisch456()
    v_ = runde456(tun, dr)
    ck(v_["loop"] and not v_["loop"]["auto"] and any(x["p"] == 3 and x["erg"] == [["tok", 0, "Eldrazi 10/10", 1]] for x in v_["loop"]["cand"]), "Schleife: nach einer Runde von Hand wählbar", v_["loop"])
    v_ = runde456(tun, dr)
    ck(v_["loop"]["auto"] == 3 and next(x for x in v_["loop"]["cand"] if x["p"] == 3)["max"] == 200, "Schleife: nach zwei gleichen Runden erkannt", v_["loop"])
    ck("error" in tun("schleife", p=3, n=201) and "error" in tun("schleife", p=3, n=0) and "error" in tun("schleife", p=2, n=5), "Schleife: ungültige Angaben abgelehnt")
    ries_ = mk_(g, 1, "Riese", "Creature — Giant", "{5}", "", "bf", "5/5")
    ries_.update(etb=-5, tap=True)
    runde456(tun, dr); runde456(tun, dr)
    v_ = tun("schleife", p=3, n=20)
    ck(len(tok456(g)) == 24 and not dr["tap"] and not g["stack"], "Schleife: 20 Durchläufe in einem Schritt, der Computer lässt sie zu", (len(tok456(g)), v_.get("error"), g["log"][-4:]))
    ck(not ries_["tap"] and all(x["etb"] == g["tn"] for x in tok456(g)), "Schleife: Intruder Alarm enttappt auch Gegner, neue Kreaturen sind einsatzverzögert")
    ck(v_["loop"] is None, "Schleife: danach kein altes Angebot")
    # Zwei Menschen: unterbrechen nach Durchlauf 3, danach Rest
    code, g, tun, dr, al = tisch456(bot=False)
    runde456(tun, dr); runde456(tun, dr)
    tun("schleife", p=3, n=20)
    p_ = next(p for p in g["prompts"] if p["kind"] == "react" and p["state"] == "open")
    ck(len(tok456(g)) == 2 and g["cards"][p_["stack"]]["abil"]["loop"] == 20, "Schleife: Mitspieler wird erst gefragt")
    ck("error" in tun("reply", wer=1, pid=p_["id"], r="pass", stop=20), "Schleife: Unterbrechen nur vor dem letzten Durchlauf")
    tun("reply", wer=1, pid=p_["id"], r="pass", stop=3)
    p2_ = next(p for p in g["prompts"] if p["kind"] == "react" and p["state"] == "open")
    ck(len(tok456(g)) == 5 and g["cards"][p2_["stack"]]["abil"]["loop"] == 17, "Schleife: nach Durchlauf 3 unterbrochen, 17 bleiben angekündigt", len(tok456(g)))
    M.ot_move(g, 0, al, "bf", "gy")
    tun("reply", wer=1, pid=p2_["id"], r="pass")
    ck(len(tok456(g)) == 5 and "findet nicht statt" in "".join(e[2] for e in g["log"][-3:]), "Schleife: ohne Intruder Alarm kein Rest", g["log"][-3:])
    # Leben, Marken und Ziehen
    code, g, tun, dr, al = tisch456()
    for i_ in range(12):
        mk_(g, 0, "Forest", "Basic Land — Forest", "", "", "lib")
    lib0_ = len(g["seats"][0]["z"]["lib"])
    g["seats"][0]["life"] = 40
    for _ in range(2):
        tun("tap", id=dr["id"]); tun("draw", n=1); tun("life", d=-2); tun("cnt", id=dr["id"], d=1); v_ = tun("tap", id=dr["id"])
    c5_ = next((x for x in v_["loop"]["cand"] if x["p"] == 5), {})
    ck(v_["loop"]["auto"] == 5 and c5_["max"] == min(17, lib0_ - 2), "Schleife: höchstens bis Leben 1 und solange Karten da sind", (c5_, lib0_))
    tun("schleife", p=5, n=4)
    ck(g["seats"][0]["life"] == 28 and dr["cnt"] == 6 and len(g["seats"][0]["z"]["hand"]) == 6, "Schleife: Leben, Marken und Karten viermal", (g["seats"][0]["life"], dr["cnt"], len(g["seats"][0]["z"]["hand"])))
    # keine falschen Treffer
    code, g, tun, dr, al = tisch456()
    for _ in range(4):
        v_ = tun("life", d=1)
    ck(v_["loop"] is None, "Schleife: nur Leben ändern ist keine")
    for _ in range(4):
        v_ = tun("tap", id=dr["id"])
    ck(not (v_["loop"] or {}).get("auto"), "Schleife: Tappen und Enttappen ohne Wirkung ist keine", v_["loop"])
    # Unentschieden
    code, g, tun, dr, al = tisch456()
    tun("remis")
    ck(g["status"] == "play" and not g.get("remis") and "lehnt das Unentschieden ab" in g["log"][-1][2], "Unentschieden: der Computer lehnt ein bloßes Angebot ab", g["log"][-1])
    M.ot_remis_frage(g, None, "pflicht")
    ck(g["remis"]["ja"] == [1], "Unentschieden: Pflichtschleife, der Computer stimmt zu")
    tun("remis_ok", ja=0)
    ck(g["status"] == "play" and not g.get("remis"), "Unentschieden: wer die Schleife beenden kann, spielt weiter")
    M.ot_remis_frage(g, None, "pflicht")
    sp_ = M.ot_record
    erg_ = []
    M.ot_record = lambda save, code: erg_.append(save)
    v_ = tun("remis_ok", ja=1)
    M.ot_record = sp_
    ck(v_["status"] == "done" and v_["gleich"] and v_["winner"] == -1 and erg_ and erg_[0]["note"] == "unentschieden", "Unentschieden: alle stimmen zu, die Partie endet", (v_["status"], erg_))
    # Abbruch einer zu langen Auslöserkette: der Tisch schlägt das Unentschieden selbst vor, einmal je Zug
    code, g, tun, dr, al = tisch456()
    g["evq"] = [{"k": "nichts456"} for _ in range(1501)]
    M.ot_ev_flush(g)
    ck((g.get("remis") or {}).get("grund") == "pflicht" and g["status"] == "play", "Unentschieden: nach abgebrochener Auslöserkette vorgeschlagen", g["log"][-2:])
    tun("remis_ok", ja=0)
    g["evq"] = [{"k": "nichts456"} for _ in range(1501)]
    M.ot_ev_flush(g)
    ck(not g.get("remis"), "Unentschieden: im selben Zug nicht noch einmal gefragt")


# ---- Version 455: Saw in Half, High Tide, Chain of Vapor
with M.OT_LOCK:
    def dau455(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def sp455(name_, typ_, text_, vor=None, xv=None, prue=True):
        code, g, s, h, cs = dau455()
        s["z"]["cz"][:] = []
        for k_ in (0, 1):
            for i_ in range(40):
                mk_(g, k_, ("Forest", "Swamp", "Plains")[i_ % 3], "Basic Land — " + ("Forest", "Swamp", "Plains")[i_ % 3], "", "", "lib")
        y = mk_(g, 1, name_, typ_, "{3}{B}", text_, "hand")
        if xv:
            y["xv"] = xv
        if vor:
            vor(g, s, h)
        ok_ = M.ot_bot_fx_ok(g, 1, y, text_)
        M.ot_move(g, 1, y, "hand", "gy")
        M.ot_bot_effect(g, 1, y, text_)
        return g, s, h, y, ok_
    def gross455(g, s, h):
        for i_ in range(3):
            mk_(g, 0, f"Riese {i_}", "Creature — Giant", "{5}", "", "bf", f"{5 + i_}/{5 + i_}")["etb"] = -5
        mk_(g, 1, "Maus", "Creature — Mouse", "{1}", "", "bf", "1/1")["etb"] = -5
    def kr455(k, n_, m_, pt_, z_="bf", typ_="Creature — Elf", txt_=""):
        return lambda g, s, h: mk_(g, k, n_, typ_, m_, txt_, z_, pt_) and None
    def alle455(*fs):
        return lambda g, s, h: [f_(g, s, h) for f_ in fs] and None
    ETB_ = "When this creature enters, draw a card."
    g, s, h, y, ok_ = sp455("Saw in Half", "Instant", "Destroy target creature.", kr455(1, "Bote", "{4}", "5/3", "bf", "Creature — Elf", ETB_))
    ck(ok_ and len([x for x in M.ot_tfk(g, 1) if x["tok"]]) == 2 and M.ot_bot_pt(g, M.ot_tfk(g, 1)[-1]) == (3, 2) and len(s["z"]["gy"]) == 2, "Saw in Half: zwei halbe Kopien, aufgerundet", [(x["n"], M.ot_bot_pt(g, x)) for x in M.ot_tfk(g, 1)])
    g, s, h, y, ok_ = sp455("Doppelgang", "Sorcery", "For each of X target permanents, create X tokens.", alle455(kr455(1, "Riese", "{6}", "7/7"), kr455(0, "Drache", "{6}", "6/6")), 2)
    ck(ok_ and len([x for x in M.ot_tfk(g, 1) if x["tok"]]) == 4, "Doppelgang mit X=2: vier Kopien", [x["n"] for x in M.ot_tfk(g, 1)])
    g, s, h, y, ok_ = sp455("Bribery", "Sorcery", "Search target opponent's library for a creature card.", kr455(0, "Drache", "{7}", "9/9", "lib"))
    ck(ok_ and [(x["n"], x["own"]) for x in M.ot_tfk(g, 1)] == [("Drache", 0)] and not any(x["n"] == "Drache" for x in M.ot_tfk(g, 0, "lib")), "Bribery holt die Kreatur des Gegners")
    g, s, h, y, ok_ = sp455("Praetor's Grasp", "Sorcery", "Search target opponent's library for a card.", alle455(kr455(0, "Golem", "{5}", "8/8", "lib", "Artifact Creature — Golem")))
    ck(ok_ and M.ot_imp_ok(g, 1, M.ot_tfk(g, 1, "ex")[0]), "Praetor's Grasp: Karte im Exil spielbar", [x["n"] for x in M.ot_tfk(g, 1, "ex")])
    def inseln455(n_, art="Island", kosten="{7}{U}"):
        def f(g, s, h):
            for i_ in range(n_):
                mk_(g, 1, art, "Basic Land — " + art, "", "{T}: Add {%s}." % ("U" if art == "Island" else "B"), "bf")["etb"] = -5
            mk_(g, 1, "Wal", "Creature — Whale", kosten, "", "hand", "9/9")
        return f
    c_ = lambda g: next(x for x in g["cards"].values() if x["n"] == "Wal")
    code, g, s, h, cs = dau455()
    s["z"]["cz"][:] = []
    inseln455(5)(g, s, h)
    y = mk_(g, 1, "High Tide", "Instant", "{U}", "Until end of turn, whenever a player taps an Island for mana, that player adds an additional {U}.", "hand")
    ck(M.ot_bot_fx_ok(g, 1, y, "Until end of turn, whenever a player taps an Island for mana, that player adds an additional {U}."), "High Tide lohnt für den Wal")
    M.ot_tfk(g, 1)[0]["tap"] = True
    M.ot_move(g, 1, y, "hand", "gy")
    M.ot_bot_effect(g, 1, y, "Until end of turn, whenever a player taps an Island for mana, that player adds an additional {U}.")
    ck((s.get("pool") or {}).get("U") == 8 and M.ot_bot_pay(g, 1, "{7}{U}", pool=True) is not None, "High Tide: vier Inseln geben acht blaues Mana", s.get("pool"))
    g, s, h, y, ok_ = sp455("Beseech the Mirror", "Sorcery", "Search your library for a card.", kr455(1, "Drache", "{7}", "9/9", "lib"))
    ck(len(s["z"]["hand"]) == 1 and "Land" not in g["cards"][s["z"]["hand"][0]]["t"], "Beseech the Mirror holt eine Karte")
    g, s, h, y, ok_ = sp455("Chain of Vapor", "Instant", "Return target nonland permanent to its owner's hand.", alle455(kr455(0, "Drache", "{7}", "9/9"), kr455(1, "Riese", "{6}", "7/7"), lambda g, s, h: mk_(g, 0, "Forest", "Basic Land — Forest", "", "", "bf") and None))
    ck(ok_ and s["bot_todo"]["act"] == "hand" and any("Riese zurück auf die Hand" in str(p_) for p_ in g["prompts"]), "Chain of Vapor: der Mensch darf kopieren", str(g["prompts"])[:300])
    g, s, h, y, ok_ = sp455("Ram Through", "Instant", "Target creature you control deals damage.", alle455(kr455(1, "Riese", "{6}", "7/7", "bf", "Creature — Giant", "Trample"), kr455(0, "Elf", "{4}", "4/4", "bf", "Creature — Elf", "Flying")))
    ck(ok_ and h["life"] == g["life0"] - 3, "Ram Through: überschüssiger Schaden trifft den Spieler", h["life"])
    g, s, h, y, ok_ = sp455("Run Away Together", "Instant", "Choose two target creatures controlled by different players.", alle455(kr455(0, "Drache", "{7}", "9/9"), kr455(1, "Bote", "{2}", "1/1", "bf", "Creature — Elf", ETB_)))
    ck(ok_ and [g["cards"][x]["n"] for x in s["z"]["hand"]] == ["Bote"] and s["bot_todo"]["act"] == "hand", "Run Away Together: beide auf die Hand")
    g, s, h, y, ok_ = sp455("Open the Way", "Sorcery", "Reveal cards from the top of your library until you reveal X land cards.", None, 2)
    ck(ok_ and [x["tap"] for x in M.ot_tfk(g, 1)] == [True, True], "Open the Way: zwei Länder getappt")
    g, s, h, y, ok_ = sp455("Summer Bloom", "Sorcery", "You may play up to three additional lands this turn.", lambda g, s, h: [mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "hand") for _ in range(4)] and None)
    ck(ok_ and s["xland"]["n"] == 3, "Summer Bloom: drei zusätzliche Länder", s.get("xland"))
    g, s, h, y, ok_ = sp455("The Last Agni Kai", "Instant", "Target creature you control fights target creature an opponent controls.", alle455(kr455(1, "Riese", "{6}", "7/7"), kr455(0, "Elf", "{4}", "4/4", "bf", "Creature — Elf", "Flying")))
    ck(ok_ and (s.get("pool") or {}).get("R") == 3 and M.ot_sp_rest(g, M.ot_tfk(g, 1)[0]) == 3, "The Last Agni Kai: Kampf und drei rotes Mana", (s.get("pool"), [x.get("dmg") for x in M.ot_tfk(g, 1)]))
    g, s, h, y, ok_ = sp455("Gift of the Viper", "Instant", "Put a +1/+1 counter, a reach counter, and a deathtouch counter on target creature.", kr455(1, "Elf", "{2}", "2/2"))
    ck(M.ot_bot_has(g, M.ot_tfk(g, 1)[0], "Deathtouch") and M.ot_bot_pt(g, M.ot_tfk(g, 1)[0]) == (3, 3), "Gift of the Viper: Marken")


# ---- Version 454: Silence, Veil of Summer, Summoner's Pact
with M.OT_LOCK:
    def dau454(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def sp454(name_, typ_, text_, vor=None, xv=None, prue=True):
        code, g, s, h, cs = dau454()
        s["z"]["cz"][:] = []
        for k_ in (0, 1):
            for i_ in range(40):
                mk_(g, k_, ("Forest", "Swamp", "Plains")[i_ % 3], "Basic Land — " + ("Forest", "Swamp", "Plains")[i_ % 3], "", "", "lib")
        y = mk_(g, 1, name_, typ_, "{3}{B}", text_, "hand")
        if xv:
            y["xv"] = xv
        if vor:
            vor(g, s, h)
        ok_ = M.ot_bot_fx_ok(g, 1, y, text_)
        M.ot_move(g, 1, y, "hand", "gy")
        M.ot_bot_effect(g, 1, y, text_)
        return g, s, h, y, ok_
    def gross454(g, s, h):
        for i_ in range(3):
            mk_(g, 0, f"Riese {i_}", "Creature — Giant", "{5}", "", "bf", f"{5 + i_}/{5 + i_}")["etb"] = -5
        mk_(g, 1, "Maus", "Creature — Mouse", "{1}", "", "bf", "1/1")["etb"] = -5
    def kr454(k, n_, m_, pt_, z_="bf", typ_="Creature — Elf", txt_=""):
        return lambda g, s, h: mk_(g, k, n_, typ_, m_, txt_, z_, pt_) and None
    def alle454(*fs):
        return lambda g, s, h: [f_(g, s, h) for f_ in fs] and None
    def rett454(name_, kost_, text_, land_, fremd_, fk_="{2}", ziel_=True, held_="Creature — Dragon"):
        """Der Mensch wirkt einen Zauber auf den Drachen des Computers -> Zustand nach Antwort und Auflösung."""
        code, g, s, h, cs = dau454()
        s["z"]["cz"][:] = []
        g["active"], s["bot_land"] = 0, g["tn"]
        for i_ in range(4):
            mk_(g, 1, land_, "Basic Land — " + land_, "", "", "bf")["etb"] = -5
        d_ = mk_(g, 1, "Drache", held_, "{5}", "Flying", "bf", "6/6")
        d_["etb"] = -5
        if not ziel_:
            mk_(g, 1, "Riese", "Creature — Giant", "{6}", "", "bf", "7/7")["etb"] = -5
        y = mk_(g, 1, name_, "Instant", kost_, text_, "hand")
        f_ = mk_(g, 0, "Fremdzauber", "Instant", fk_, fremd_, "hand")
        r_ = M.ot_act(code, h["client"], "play", {"id": f_["id"], "pay": [], "ziele": [d_["id"]] if ziel_ else []}, h.get("uid"), None)
        for _ in range(12):
            if y["id"] in s["z"]["hand"] or not g["stack"]:
                break
            M.ot_resolve(g, g["stack"][-1])
            for z_ in range(4):
                if (g["cards"][y["id"]].get("botspell") or {}) and not y["id"] in g["stack"]:
                    r2_ = M.ot_bot_next(g, 1)
                    if r2_:
                        M.ot_act(code, s["client"], r2_[0], r2_[1], s.get("uid"), None)
        return code, g, s, h, d_, y, f_, r_
    VE_ = "Draw a card if an opponent has cast a blue or black spell this turn. Spells you control can't be countered this turn. You and permanents you control gain hexproof from blue and from black until end of turn."
    code, g, s, h, d_, y, f_, r_ = rett454("Veil of Summer", "{G}", VE_, "Forest", "Destroy target creature.", "{1}{B}")
    ck(d_["id"] in s["z"]["bf"] and y["id"] in s["z"]["gy"] and len(s["z"]["hand"]) == 1 and any("Fremdzauber von Mensch hat kein zulässiges Ziel mehr" in l_[2] for l_ in g["log"]), "Veil of Summer schützt vor Schwarz und zieht eine Karte", [l_[2] for l_ in g["log"][-6:]])
    code, g, s, h, d_, y, f_, r_ = rett454("Veil of Summer", "{G}", VE_, "Forest", "Destroy target creature.", "{1}{W}")
    ck(y["id"] in s["z"]["hand"], "Veil of Summer hilft nicht gegen Weiß")
    def still454(offen):
        def f(g, s, h):
            for k_, n_ in ((0, 3), (1, 8)):
                for i_ in range(n_):
                    x_ = mk_(g, k_, "Plains", "Basic Land — Plains", "", "{T}: Add {W}.", "bf")
                    x_["etb"], x_["tap"] = -5, k_ == 0 and not offen
            for i_ in range(3):
                mk_(g, 0, "Karte", "Instant", "{1}{U}", "", "hand")
            mk_(g, 1, "Engel", "Creature — Angel", "{5}{W}", "Flying", "hand", "6/6")
        return f
    g, s, h, y, ok_ = sp454("Silence", "Instant", "Your opponents can't cast spells this turn.", still454(True))
    ck(ok_ and M.ot_nocast(g, 0) and not M.ot_nocast(g, 1), "Silence: der Gegner kann nicht mehr antworten")
    code_ = next(k_ for k_, v_ in M.OT.items() if v_ is g)
    r_ = M.ot_act(code_, h["client"], "play", {"id": h["z"]["hand"][0], "pay": []}, h.get("uid"), None)
    ck("keine Zauber wirken" in str((r_ or {}).get("error")), "Silence gilt auch für Menschen", str(r_)[:200])
    g, s, h, y, ok_ = sp454("Silence", "Instant", "Your opponents can't cast spells this turn.", still454(False))
    ck(not ok_, "Silence bleibt auf der Hand, wenn der Gegner kein Mana offen hat")
    g, s, h, y, ok_ = sp454("Summoner's Pact", "Instant", "Search your library for a green creature card, reveal it, put it into your hand, then shuffle.\nAt the beginning of your next upkeep, pay {2}{G}{G}. If you don't, you lose the game.", lambda g, s, h: [mk_(g, 1, "Forest", "Basic Land — Forest", "", "{T}: Add {G}.", "bf") for _ in range(6)] and mk_(g, 1, "Hydra", "Creature — Hydra", "{4}{G}{G}", "Trample", "lib", "9/9") and None)
    ck(ok_ and [g["cards"][x]["n"] for x in s["z"]["hand"]] == ["Hydra"] and g.get("pakt"), "Summoner's Pact holt die Hydra, die Rechnung folgt", g.get("pakt"))


# ---- Version 453: weitere Zauber (Nexus of Fate, Wild Magic Surge, Creative Technique)
with M.OT_LOCK:
    def dau453(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def sp453(name_, typ_, text_, vor=None, xv=None, prue=True):
        code, g, s, h, cs = dau453()
        s["z"]["cz"][:] = []
        for k_ in (0, 1):
            for i_ in range(40):
                mk_(g, k_, ("Forest", "Swamp", "Plains")[i_ % 3], "Basic Land — " + ("Forest", "Swamp", "Plains")[i_ % 3], "", "", "lib")
        y = mk_(g, 1, name_, typ_, "{3}{B}", text_, "hand")
        if xv:
            y["xv"] = xv
        if vor:
            vor(g, s, h)
        ok_ = M.ot_bot_fx_ok(g, 1, y, text_)
        M.ot_move(g, 1, y, "hand", "gy")
        M.ot_bot_effect(g, 1, y, text_)
        return g, s, h, y, ok_
    def gross453(g, s, h):
        for i_ in range(3):
            mk_(g, 0, f"Riese {i_}", "Creature — Giant", "{5}", "", "bf", f"{5 + i_}/{5 + i_}")["etb"] = -5
        mk_(g, 1, "Maus", "Creature — Mouse", "{1}", "", "bf", "1/1")["etb"] = -5
    def kr453(k, n_, m_, pt_, z_="bf", typ_="Creature — Elf", txt_=""):
        return lambda g, s, h: mk_(g, k, n_, typ_, m_, txt_, z_, pt_) and None
    def alle453(*fs):
        return lambda g, s, h: [f_(g, s, h) for f_ in fs] and None
    g, s, h, y, ok_ = sp453("Nexus of Fate", "Instant", "Take an extra turn after this one.\nIf Nexus of Fate would be put into a graveyard from anywhere, reveal Nexus of Fate and shuffle it into its owner's library instead.")
    ck(ok_ and g.get("xturns") == [1], "Nexus of Fate: ein Extrazug", g.get("xturns"))
    g, s, h, y, ok_ = sp453("Time Stretch", "Sorcery", "Target player takes two extra turns after this one.")
    ck(ok_ and g.get("xturns") == [1, 1], "Time Stretch: zwei Extrazüge", g.get("xturns"))
    g, s, h, y, ok_ = sp453("Beacon of Immortality", "Instant", "Double target player's life total. Shuffle Beacon of Immortality into its owner's library.")
    ck(s["life"] == 2 * g["life0"] and y["id"] in s["z"]["lib"], "Beacon of Immortality verdoppelt das Leben und geht in die Bibliothek", s["life"])
    g, s, h, y, ok_ = sp453("Wild Magic Surge", "Instant", "Destroy target permanent an opponent controls.", alle453(kr453(0, "Drache", "{7}", "9/9"), kr453(0, "Neuer", "{2}", "2/2", "lib")))
    ck(ok_ and s["bot_todo"]["act"] == "destroy" and sum(1 for x in M.ot_tfk(g, 0) if "Creature" in x["t"]) == 2, "Wild Magic Surge: Ersatz mit gemeinsamem Typ", [x["n"] for x in M.ot_tfk(g, 0)])
    def laender453(g, s, h):
        for k_, n_ in ((0, 9), (1, 7)):
            for i_ in range(n_):
                mk_(g, k_, "Wald", "Basic Land — Forest", "", "", "bf")
        mk_(g, 0, "Riese", "Creature — Giant", "{6}", "", "bf", "6/6")
    g, s, h, y, ok_ = sp453("Planetary Annihilation", "Sorcery", "Each player chooses six lands.", laender453)
    ck(ok_ and len([x for x in M.ot_tfk(g, 1) if "Land" in x["t"]]) == 6, "Planetary Annihilation: sechs Länder bleiben", len(M.ot_tfk(g, 1)))
    g, s, h, y, ok_ = sp453("Flow State", "Sorcery", "Look at the top three cards.", alle453(kr453(1, "A", "{1}", "", "gy", "Instant"), kr453(1, "B", "{1}", "", "gy", "Sorcery")))
    ck(len(s["z"]["hand"]) == 2, "Flow State mit Spontanzauber und Hexerei im Friedhof: zwei Karten", len(s["z"]["hand"]))
    g, s, h, y, ok_ = sp453("Nissa's Pilgrimage", "Sorcery", "Search your library for up to two basic Forest cards.", alle453(*[kr453(1, "Forest", "", "", "lib", "Basic Land — Forest")] * 4))
    ck(ok_ and [x["tap"] for x in M.ot_tfk(g, 1)] == [True] and len(s["z"]["hand"]) == 1, "Nissa's Pilgrimage: ein Wald ins Spiel, einer auf die Hand")
    g, s, h, y, ok_ = sp453("Contest of Claws", "Sorcery", "Target creature you control deals damage.", alle453(kr453(1, "Bär", "{3}", "6/6"), kr453(0, "Opfer", "{4}", "4/4", "bf", "Creature — Elf", "Flying")))
    ck(ok_ and any("Discover 2" in l_[2] for l_ in g["log"]), "Contest of Claws: Überschuss wird entdeckt", [l_[2] for l_ in g["log"][-4:]])
    g, s, h, y, ok_ = sp453("Bottle-Cap Blast", "Instant", "Bottle-Cap Blast deals 5 damage to any target.", kr453(0, "Opfer", "{4}", "5/3", "bf", "Creature — Elf", "Flying"))
    ck(ok_ and sum(x.get("n") == "Treasure" and x["tap"] for x in M.ot_tfk(g, 1)) == 2, "Bottle-Cap Blast: 2 getappte Schätze", [(x["n"], x["tap"]) for x in M.ot_tfk(g, 1)])
    g, s, h, y, ok_ = sp453("Reckless Endeavor", "Sorcery", "Roll two d12.")
    ck(ok_ and 1 <= len(M.ot_tfk(g, 1)) <= 12, "Reckless Endeavor: Schätze")
    g, s, h, y, ok_ = sp453("V.A.T.S.", "Instant", "Choose any number of target creatures with equal toughness.", alle453(kr453(0, "A", "{3}", "4/3"), kr453(0, "B", "{3}", "5/3"), kr453(0, "C", "{3}", "4/4")))
    ck(ok_ and len(s["bot_todo"]["rest"]) == 1, "V.A.T.S.: gleiche Widerstandskraft", s.get("bot_todo"))
    g, s, h, y, ok_ = sp453("Highway Robbery", "Sorcery", "You may discard a card or sacrifice a land.", laender453)
    ck(ok_ and len(s["z"]["hand"]) == 2 and len(M.ot_tfk(g, 1)) == 6, "Highway Robbery: ein Land gegen zwei Karten")
    g, s, h, y, ok_ = sp453("Rite of Flame", "Sorcery", "Add {R}{R}, then add {R} for each card named Rite of Flame in each graveyard.", kr453(0, "Rite of Flame", "{R}", "", "gy", "Sorcery"))
    ck((s.get("pool") or {}).get("R") == 3, "Rite of Flame zählt die Friedhöfe", s.get("pool"))
    ck(M.ot_bot_fx_ok(g, 1, mk_(g, 1, "Worldly Tutor", "Instant", "{G}", "Search your library for a creature card, reveal it, then shuffle and put the card on top.", "hand"), "Search your library for a creature card, reveal it, then shuffle and put the card on top."), "Worldly Tutor wird verstanden")
    NE_ = "Take an extra turn after this one.\nIf Nexus of Fate would be put into a graveyard from anywhere, reveal Nexus of Fate and shuffle it into its owner's library instead."
    code, g, s, h, cs = dau453()
    s["z"]["cz"][:] = []
    s["bot_land"] = g["tn"]
    for i_ in range(8):
        mk_(g, 1, "Island", "Basic Land — Island", "", "{T}: Add {U}.", "bf")["etb"] = -5
    for i_ in range(30):
        mk_(g, 1, "Island", "Basic Land — Island", "", "", "lib")
    y = mk_(g, 1, "Nexus of Fate", "Instant", "{5}{U}{U}", NE_, "hand")
    for _ in range(8):
        r_ = M.ot_bot_next(g, 1)
        if y["id"] in s["z"]["lib"] and g.get("xturns") or not r_:
            break
        M.ot_act(code, s["client"], r_[0], r_[1], s.get("uid"), None)
        while g["stack"]:
            M.ot_resolve(g, g["stack"][-1])
    ck(y["id"] in s["z"]["lib"] and any("Zusatzzug" in l_[2] for l_ in g["log"]), "Nexus of Fate: in die Bibliothek gemischt und trotzdem ein Extrazug", [l_[2] for l_ in g["log"][-6:]])


# ---- Version 452: Opferkosten, Verlockungen, Jahreszeiten
with M.OT_LOCK:
    def dau452(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def sp452(name_, typ_, text_, vor=None, xv=None, prue=True):
        code, g, s, h, cs = dau452()
        s["z"]["cz"][:] = []
        for k_ in (0, 1):
            for i_ in range(40):
                mk_(g, k_, ("Forest", "Swamp", "Plains")[i_ % 3], "Basic Land — " + ("Forest", "Swamp", "Plains")[i_ % 3], "", "", "lib")
        y = mk_(g, 1, name_, typ_, "{3}{B}", text_, "hand")
        if xv:
            y["xv"] = xv
        if vor:
            vor(g, s, h)
        ok_ = M.ot_bot_fx_ok(g, 1, y, text_)
        M.ot_move(g, 1, y, "hand", "gy")
        M.ot_bot_effect(g, 1, y, text_)
        return g, s, h, y, ok_
    def gross452(g, s, h):
        for i_ in range(3):
            mk_(g, 0, f"Riese {i_}", "Creature — Giant", "{5}", "", "bf", f"{5 + i_}/{5 + i_}")["etb"] = -5
        mk_(g, 1, "Maus", "Creature — Mouse", "{1}", "", "bf", "1/1")["etb"] = -5
    def kr452(k, n_, m_, pt_, z_="bf", typ_="Creature — Elf", txt_=""):
        return lambda g, s, h: mk_(g, k, n_, typ_, m_, txt_, z_, pt_) and None
    def alle452(*fs):
        return lambda g, s, h: [f_(g, s, h) for f_ in fs] and None
    MV_ = lambda n: {"mv": n, "t": "Legendary Creature — Elf", "n": "Opfer"}
    g, s, h, y, ok_ = sp452("Neoform", "Sorcery", "Search your library.", alle452(kr452(1, "Vier", "{4}", "9/9", "lib"), kr452(1, "Fünf", "{5}", "12/12", "lib"), kr452(1, "Drei", "{3}", "1/1")))
    ck(ok_ and M.OT_ZUS_KARTE["Neoform"](g, 1, y)["n"] == "Drei", "Neoform: Opfer mit passendem Manawert")
    y["zopf"] = MV_(3)
    M.ot_tfe(g, 1, y, "Ausl spneoform.")
    b_ = [x for x in M.ot_tfk(g, 1) if x["n"] == "Vier"]
    ck(b_ and b_[0]["cnt"] == 1 and not any(x["n"] == "Fünf" for x in M.ot_tfk(g, 1)), "Neoform holt genau Manawert plus 1 mit Marke")
    y["zopf"] = MV_(3)
    M.ot_tfe(g, 1, y, "Ausl speldritch.")
    ck(any(x["n"] == "Fünf" for x in M.ot_tfk(g, 1)), "Eldritch Evolution bis Manawert plus 2")
    n_ = len(s["z"]["hand"])
    M.ot_tfe(g, 1, y, "Ausl spboese.")
    ck(len(s["z"]["hand"]) == n_ + 3, "Nasty End mit legendärem Opfer: drei Karten")
    v_ = h["life"]
    y["zabw"] = "Instant"
    M.ot_tfe(g, 1, y, "Ausl spgreifen.")
    ck(h["life"] == v_ - 2, "Grab the Prize: 2 Schaden")
    g, s, h, y, ok_ = sp452("Fatal Push", "Instant", "Destroy target creature.", alle452(kr452(0, "Zwei", "{2}", "3/3", "bf", "Creature — Elf", "Flying"), kr452(0, "Vier", "{4}", "6/6")))
    ck(ok_ and g["cards"][s["bot_todo"]["target"]]["n"] == "Zwei", "Fatal Push ohne Revolt bis Manawert 2")
    g, s, h, y, ok_ = sp452("Finale of Devastation", "Sorcery", "Search your library and/or graveyard.", kr452(1, "Riese", "{5}", "12/12", "gy"))
    y["xv"] = 5
    ck(M.ot_sp_finale_ok(g, 1, y), "Finale of Devastation: X gleich dem Manawert der besten Kreatur")
    y["xv"] = 6
    ck(not M.ot_sp_finale_ok(g, 1, y), "Finale of Devastation: kein Mana verschwenden")
    y["xv"] = 5
    M.ot_tfe(g, 1, y, "Ausl spfinale.")
    ck(any(x["n"] == "Riese" for x in M.ot_tfk(g, 1)), "Finale of Devastation holt aus dem Friedhof")
    g, s, h, y, ok_ = sp452("Intuition", "Instant", "Search your library for three cards.", alle452(*[kr452(1, n_, "{5}", "9/9", "lib") for n_ in ("Eins", "Zwei", "Drei")]))
    p_ = [q for q in g["prompts"] if q["to"] == 0]
    ck(ok_ and len(p_) == 1 and len(y["spsuch"]) == 3, "Intuition: der Mensch wählt", len(p_))
    M.ot_tfe(g, 1, y, "Ausl spteilung " + y["spsuch"][0])
    ck(len(s["z"]["hand"]) == 1 and len([x for x in s["z"]["gy"] if x != y["id"]]) == 2, "Intuition: eine auf die Hand, zwei in den Friedhof")
    g, s, h, y, ok_ = sp452("Tempt with Bunnies", "Sorcery", "Tempting offer.")
    ck(len(M.ot_tfk(g, 1)) == 1 and len(s["z"]["hand"]) == 1 and any(q["to"] == 0 for q in g["prompts"]), "Tempt with Bunnies: Angebot an den Menschen")
    M.ot_tfe(g, 1, y, "Ausl splockja " + "0")
    ck((len(M.ot_tfk(g, 1)), len(M.ot_tfk(g, 0)), len(h["z"]["hand"])) == (2, 1, 1), "Tempt with Bunnies angenommen", (len(M.ot_tfk(g, 1)), len(M.ot_tfk(g, 0)), len(h["z"]["hand"])))
    g, s, h, y, ok_ = sp452("Kindred Summons", "Instant", "Choose a creature type.", alle452(kr452(1, "E1", "{1}", "1/1"), kr452(1, "E2", "{1}", "1/1"), kr452(1, "E3", "{6}", "6/6", "lib"), kr452(1, "E4", "{6}", "6/6", "lib"), kr452(1, "E5", "{6}", "6/6", "lib")))
    ck(ok_ and len(M.ot_tfk(g, 1)) == 4, "Kindred Summons: so viele Elfen wie im Spiel", len(M.ot_tfk(g, 1)))
    g, s, h, y, ok_ = sp452("Lim-Dûl's Vault", "Instant", "Look at the top five cards.", lambda g, s, h: s["z"]["lib"].insert(len(s["z"]["lib"]) - 12, mk_(g, 1, "Bombe", "Creature — Dragon", "{7}", "Flying\nTrample\nHaste", "lib", "20/20")["id"]) or s["z"]["lib"].pop() and None)
    ck(g["cards"][s["z"]["lib"][-1]]["n"] == "Bombe" and s["life"] < g["life0"], "Lim-Dûl's Vault findet die beste Karte gegen Leben", (g["cards"][s["z"]["lib"][-1]]["n"], s["life"]))
    g, s, h, y, ok_ = sp452("Season of Weaving", "Sorcery", "Choose up to five.", kr452(1, "Großer", "{6}", "9/9"))
    ck(sum(1 for x in M.ot_tfk(g, 1) if x["n"].startswith("Großer")) == 3 and len(s["z"]["hand"]) == 1, "Season of Weaving: zwei Kopien und eine Karte", [x["n"] for x in M.ot_tfk(g, 1)])
    g, s, h, y, ok_ = sp452("Fade from History", "Sorcery", "Each player.", kr452(0, "Ring", "{5}", "", "bf", "Artifact", "{T}: Add {C}{C}{C}."))
    ck(sum(1 for x in M.ot_tfk(g, 0) if x["n"] == "Bear") == 1 and g["cards"][s["bot_todo"]["target"]]["n"] == "Ring", "Fade from History")
    g, s, h, y, ok_ = sp452("Parting Gust", "Instant", "Exile target nontoken creature.", kr452(0, "Drache", "{7}", "9/9"))
    ck(any(x["n"] == "Fish" and x["tap"] for x in M.ot_tfk(g, 0)) and s["bot_todo"]["act"] == "exile", "Parting Gust mit Geschenk")
    g, s, h, y, ok_ = sp452("Exhume", "Sorcery", "Each player puts a creature card from their graveyard onto the battlefield.", alle452(kr452(0, "Mensch A", "{3}", "3/3", "gy"), kr452(1, "Bot A", "{3}", "3/3", "gy"), kr452(1, "Bot B", "{3}", "3/3", "gy")))
    M.ot_tfe(g, 1, y, "Ausl spheim " + M.ot_tfk(g, 0, "gy")[0]["id"])
    ck(len(M.ot_tfk(g, 1)) == 1 and [x["n"] for x in M.ot_tfk(g, 0)] == ["Mensch A"], "Exhume: die Wahl des Menschen löst den Zauber nicht noch einmal aus", ([x["n"] for x in M.ot_tfk(g, 1)], [x["n"] for x in M.ot_tfk(g, 0)]))


# ---- Version 451: weitere Zauber mit eigener Umsetzung
with M.OT_LOCK:
    def dau451(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def sp451(name_, typ_, text_, vor=None, xv=None, prue=True):
        code, g, s, h, cs = dau451()
        s["z"]["cz"][:] = []
        for k_ in (0, 1):
            for i_ in range(40):
                mk_(g, k_, ("Forest", "Swamp", "Plains")[i_ % 3], "Basic Land — " + ("Forest", "Swamp", "Plains")[i_ % 3], "", "", "lib")
        y = mk_(g, 1, name_, typ_, "{3}{B}", text_, "hand")
        if xv:
            y["xv"] = xv
        if vor:
            vor(g, s, h)
        ok_ = M.ot_bot_fx_ok(g, 1, y, text_)
        M.ot_move(g, 1, y, "hand", "gy")
        M.ot_bot_effect(g, 1, y, text_)
        return g, s, h, y, ok_
    def gross451(g, s, h):
        for i_ in range(3):
            mk_(g, 0, f"Riese {i_}", "Creature — Giant", "{5}", "", "bf", f"{5 + i_}/{5 + i_}")["etb"] = -5
        mk_(g, 1, "Maus", "Creature — Mouse", "{1}", "", "bf", "1/1")["etb"] = -5
    def hand451(g, s, h):
        for n_, t_, m_ in (("Bär", "Creature — Bear", "{5}"), ("Wald", "Basic Land — Forest", ""), ("Ritual", "Sorcery", "{3}"), ("Ring", "Artifact", "{1}")):
            mk_(g, 0, n_, t_, m_, "", "hand")
    g, s, h, y, ok_ = sp451("Duress", "Sorcery", "Target opponent reveals their hand.", hand451)
    ck(ok_ and [g["cards"][x]["n"] for x in h["z"]["gy"]] == ["Ritual"], "Duress nimmt die teuerste Karte außer Kreaturen und Ländern", [g["cards"][x]["n"] for x in h["z"]["gy"]])
    g, s, h, y, ok_ = sp451("Thoughtseize", "Sorcery", "Target player reveals their hand.", hand451)
    ck([g["cards"][x]["n"] for x in h["z"]["gy"]] == ["Bär"] and s["life"] == g["life0"] - 2, "Thoughtseize nimmt auch Kreaturen und kostet 2 Leben", s["life"])
    g, s, h, y, ok_ = sp451("Cut Down", "Instant", "Destroy target creature with total power and toughness 5 or less.", lambda g, s, h: [mk_(g, 0, "Klein", "Creature — X", "{3}", "Flying\nDeathtouch", "bf", "2/3"), mk_(g, 0, "Groß", "Creature — X", "{3}", "", "bf", "3/3")] and None)
    ck(ok_ and g["cards"][s["bot_todo"]["target"]]["n"] == "Klein", "Cut Down trifft nur Stärke plus Widerstandskraft bis 5", s.get("bot_todo"))
    def marke451(g, s, h):
        mk_(g, 0, "Mit Marke", "Creature — X", "{6}", "", "bf", "6/6")["cnt"] = 1
        mk_(g, 0, "Ohne", "Creature — X", "{5}", "", "bf", "5/5")
    g, s, h, y, ok_ = sp451("Heartless Act", "Instant", "Choose one —\n• Destroy target creature with no counters on it.\n• Remove up to three counters from target creature.", marke451)
    ck(ok_ and g["cards"][s["bot_todo"]["target"]]["n"] == "Ohne", "Heartless Act nur ohne Marken")
    def grab451(g, s, h):
        for k_, n_, t_, m_ in ((1, "Zombie A", "Creature — Zombie", "{4}"), (1, "Zombie B", "Creature — Zombie", "{5}"), (1, "Elf", "Creature — Elf", "{1}"), (0, "Zombie C", "Creature — Zombie", "{2}"), (0, "Goblin", "Creature — Goblin", "{3}")):
            mk_(g, k_, n_, t_, m_, "", "gy", "3/3")
    g, s, h, y, ok_ = sp451("Exhume", "Sorcery", "Each player puts a creature card.", grab451)
    ck(ok_ and [x["n"] for x in M.ot_tfk(g, 1)] == ["Zombie B"] and any(p_["to"] == 0 for p_ in g["prompts"]), "Exhume: beste Kreatur, der Mensch wählt selbst", ([x["n"] for x in M.ot_tfk(g, 1)], len(g["prompts"])))
    g, s, h, y, ok_ = sp451("Patriarch's Bidding", "Sorcery", "Each player chooses a creature type.", grab451)
    ck(ok_ and {x["n"] for x in M.ot_tfk(g, 1)} == {"Zombie A", "Zombie B"} and [x["n"] for x in M.ot_tfk(g, 0)] == ["Zombie C"] and len(g["prompts"]) == 1, "Patriarch's Bidding", [x["n"] for k_ in (0, 1) for x in M.ot_tfk(g, k_)])
    g, s, h, y, ok_ = sp451("Afterlife from the Loam", "Sorcery", "For each player.", grab451)
    ck(ok_ and len(M.ot_tfk(g, 1)) == 2 and not M.ot_tfk(g, 0), "Afterlife from the Loam: je Friedhof eine Kreatur", ([(k_, x["n"]) for k_ in (0, 1) for x in M.ot_tfk(g, k_)], [l_[2] for l_ in g["log"][-4:]]))
    def meister451(g, s, h):
        mk_(g, 1, "Schatz der Bibliothek", "Artifact", "{4}", "", "lib")
        mk_(g, 1, "A", "Instant", "{1}", "", "gy")
        mk_(g, 1, "B", "Sorcery", "{1}", "", "gy")
    g, s, h, y, ok_ = sp451("Dark Petition", "Sorcery", "Search your library for a card.", meister451)
    ck(len(s["z"]["hand"]) == 1 and (s.get("pool") or {}).get("B") == 3, "Dark Petition mit Spell mastery", s.get("pool"))
    g, s, h, y, ok_ = sp451("Dark Petition", "Sorcery", "Search your library for a card.", lambda g, s, h: mk_(g, 1, "Schatz", "Artifact", "{4}", "", "lib") and None)
    ck(not (s.get("pool") or {}).get("B"), "Dark Petition ohne Spell mastery: kein Mana")
    g, s, h, y, ok_ = sp451("Into the North", "Sorcery", "Search your library for a snow land card.", lambda g, s, h: mk_(g, 1, "Snow-Covered Forest", "Basic Snow Land — Forest", "", "", "lib") and None)
    ck(ok_ and [(x["n"], x["tap"]) for x in M.ot_tfk(g, 1)] == [("Snow-Covered Forest", True)], "Into the North legt das verschneite Land getappt")
    g, s, h, y, ok_ = sp451("Shared Summons", "Instant", "Search your library for up to two creature cards.", lambda g, s, h: [mk_(g, 1, n_, "Creature — X", "{3}", "", "lib", "3/3") for n_ in ("Eins", "Eins", "Zwei")] and None)
    ck(len({g["cards"][x]["n"] for x in s["z"]["hand"]}) == 2, "Shared Summons: verschiedene Namen", [g["cards"][x]["n"] for x in s["z"]["hand"]])
    g, s, h, y, ok_ = sp451("Flame Rift", "Sorcery", "Flame Rift deals 4 damage to each player.")
    ck((s["life"], h["life"]) == (g["life0"] - 4, g["life0"] - 4) and not ok_, "Flame Rift: 4 Schaden an jedem, bei Gleichstand nicht gewirkt")
    g, s, h, y, ok_ = sp451("Stinging Study", "Instant", "You draw X cards.")
    mv_ = M.ot_sp_kommandant(g, 1)
    ck(len(s["z"]["hand"]) == mv_ and s["life"] == g["life0"] - mv_, "Stinging Study zählt den Commander", (mv_, len(s["z"]["hand"]), s["life"]))
    g, s, h, y, ok_ = sp451("Ravnica at War", "Sorcery", "Exile all multicolored permanents.", lambda g, s, h: [mk_(g, 0, "Bunt", "Creature — X", "{3}{W}{U}", "", "bf", "7/7"), mk_(g, 0, "Einfarbig", "Creature — X", "{3}{W}", "", "bf", "7/7")] and None)
    ck(g["cards"][s["bot_todo"]["target"]]["n"] == "Bunt" and not s["bot_todo"]["rest"], "Ravnica at War trifft nur Mehrfarbiges")


# ---- Version 450: Rettungszauber
with M.OT_LOCK:
    def dau450(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def rett450(name_, kost_, text_, land_, fremd_, ziel_=True, held_="Creature — Dragon"):
        """Der Mensch wirkt einen Zauber auf den Drachen des Computers -> Zustand nach Antwort und Auflösung."""
        code, g, s, h, cs = dau450()
        s["z"]["cz"][:] = []
        g["active"], s["bot_land"] = 0, g["tn"]
        for i_ in range(4):
            mk_(g, 1, land_, "Basic Land — " + land_, "", "", "bf")["etb"] = -5
        d_ = mk_(g, 1, "Drache", held_, "{5}", "Flying", "bf", "6/6")
        d_["etb"] = -5
        if not ziel_:
            mk_(g, 1, "Riese", "Creature — Giant", "{6}", "", "bf", "7/7")["etb"] = -5
        y = mk_(g, 1, name_, "Instant", kost_, text_, "hand")
        f_ = mk_(g, 0, "Fremdzauber", "Instant", "{2}", fremd_, "hand")
        r_ = M.ot_act(code, h["client"], "play", {"id": f_["id"], "pay": [], "ziele": [d_["id"]] if ziel_ else []}, h.get("uid"), None)
        for _ in range(12):
            if y["id"] in s["z"]["hand"] or not g["stack"]:
                break
            M.ot_resolve(g, g["stack"][-1])
            for z_ in range(4):
                if (g["cards"][y["id"]].get("botspell") or {}) and not y["id"] in g["stack"]:
                    r2_ = M.ot_bot_next(g, 1)
                    if r2_:
                        M.ot_act(code, s["client"], r2_[0], r2_[1], s.get("uid"), None)
        return code, g, s, h, d_, y, f_, r_
    BL_ = "Exile target creature you control, then return it to the battlefield under its owner's control.\nRebound"
    code, g, s, h, d_, y, f_, r_ = rett450("Ephemerate", "{W}", BL_, "Plains", "Destroy target creature.")
    ck(any("antwortet auf Fremdzauber mit Ephemerate" in l_[2] for l_ in g["log"]), "Ephemerate rettet als Antwort")
    ck(d_["id"] in s["z"]["bf"] and any("Fremdzauber von Mensch hat kein zulässiges Ziel mehr" in l_[2] for l_ in g["log"]), "Ephemerate: neues Objekt, der fremde Zauber verliert sein Ziel")
    WI_ = 'Until end of turn, target creature gains "When this creature dies, return it to the battlefield tapped under its owner\'s control with a +1/+1 counter on it."'
    code, g, s, h, d_, y, f_, r_ = rett450("Undying Malice", "{B}", WI_, "Swamp", "Destroy target creature.")
    ck(any("antwortet auf Fremdzauber mit Undying Malice" in l_[2] for l_ in g["log"]), "Undying Malice rettet als Antwort")
    M.ot_move(g, 1, d_, "bf", "gy")
    M.ot_ev_flush(g)
    ck(d_["id"] in s["z"]["bf"] and d_["tap"] and d_["cnt"] == 1, "Undying Malice: getappt mit Marke zurück", (M.ot_owner(g, d_["id"]), d_["tap"], d_["cnt"]))
    M.ot_move(g, 1, d_, "bf", "gy")
    M.ot_ev_flush(g)
    ck(d_["id"] in s["z"]["gy"], "Undying Malice: beim zweiten Sterben kein Auslöser mehr (neues Objekt)")
    code, g, s, h, d_, y, f_, r_ = rett450("Undying Malice", "{B}", WI_, "Swamp", "Exile target creature.")
    ck(y["id"] in s["z"]["hand"], "gegen Exil hilft Undying Malice nicht")
    TP_ = "Until your next turn, your life total can't change and you gain protection from everything. All permanents you control phase out.\nExile Teferi's Protection."
    code, g, s, h, d_, y, f_, r_ = rett450("Teferi's Protection", "{2}{W}", TP_, "Plains", "Destroy all creatures.", False, "Creature — Dragon")
    ck(d_["id"] in s["z"]["ex"] and d_.get("phased") and y["id"] in s["z"]["ex"], "Teferi's Protection: alles phast aus", (M.ot_owner(g, d_["id"]), M.ot_owner(g, y["id"])))
    vor_ = s["life"]
    M.ot_lose(s, 5)
    ck(s["life"] == vor_ and M.ot_schutz(g, 1), "Teferi's Protection: Leben bleibt fest")


# ---- Version 449: Zauber mit eigener Umsetzung
with M.OT_LOCK:
    def dau449(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def sp449(name_, typ_, text_, vor=None, xv=None, prue=True):
        code, g, s, h, cs = dau449()
        s["z"]["cz"][:] = []
        for k_ in (0, 1):
            for i_ in range(40):
                mk_(g, k_, ("Forest", "Swamp", "Plains")[i_ % 3], "Basic Land — " + ("Forest", "Swamp", "Plains")[i_ % 3], "", "", "lib")
        y = mk_(g, 1, name_, typ_, "{3}{B}", text_, "hand")
        if xv:
            y["xv"] = xv
        if vor:
            vor(g, s, h)
        ok_ = M.ot_bot_fx_ok(g, 1, y, text_)
        M.ot_move(g, 1, y, "hand", "gy")
        M.ot_bot_effect(g, 1, y, text_)
        return g, s, h, y, ok_
    def gross449(g, s, h):
        for i_ in range(3):
            mk_(g, 0, f"Riese {i_}", "Creature — Giant", "{5}", "", "bf", f"{5 + i_}/{5 + i_}")["etb"] = -5
        mk_(g, 1, "Maus", "Creature — Mouse", "{1}", "", "bf", "1/1")["etb"] = -5
    g, s, h, y, ok_ = sp449("Entish Restoration", "Instant", "Sacrifice a land.", lambda g, s, h: mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "bf") and None)
    ck(ok_ and sum(M.ot_tfland(x) for x in M.ot_tfk(g, 1)) == 2 and all(x["tap"] for x in M.ot_tfk(g, 1)), "Entish Restoration: ein Land opfern, zwei getappt holen")
    g, s, h, y, ok_ = sp449("Blasphemous Edict", "Sorcery", "Each player sacrifices thirteen creatures of their choice.", gross449)
    ck(ok_ and not M.ot_tfk(g, 1, "bf", "Creature") and any(p_["kind"] == "wipe" and p_["pick"] == 3 for p_ in g["prompts"]), "Blasphemous Edict trifft alle Kreaturen", (ok_, g["prompts"]))
    def ober449(g, s, h):
        mk_(g, 0, "Fremder Drache", "Creature — Dragon", "{6}", "", "lib", "6/6")
        mk_(g, 1, "Eigener Drache", "Creature — Dragon", "{6}", "", "lib", "6/6")
    g, s, h, y, ok_ = sp449("Breach the Multiverse", "Sorcery", "Each player mills ten cards.", ober449)
    ck({x["n"] for x in M.ot_tfk(g, 1)} >= {"Fremder Drache", "Eigener Drache"} and len(h["z"]["gy"]) == 9, "Breach the Multiverse holt je Spieler eine Kreatur", ([x["n"] for x in M.ot_tfk(g, 1)], len(h["z"]["gy"])))
    AP_ = "If this spell was cast from your hand and you've cast another spell named Approach of the Second Sun this game, you win the game."
    g, s, h, y, ok_ = sp449("Approach of the Second Sun", "Sorcery", AP_)
    ck(s["life"] == g["life0"] + 7 and s["z"]["lib"].index(y["id"]) == len(s["z"]["lib"]) - 7 and g["status"] == "play", "Approach: 7 Leben und an die siebte Stelle", s["life"])
    M.ot_move(g, 1, y, "lib", "gy")
    M.ot_bot_effect(g, 1, y, AP_)
    ck(any("gewinnt die Partie" in l_[2] for l_ in g["log"]), "Approach: das zweite Mal gewinnt", [l_[2] for l_ in g["log"][-4:]])
    def grab449(g, s, h):
        for n_, m_ in (("Elf", "{1}"), ("Zwerg", "{1}"), ("Ork", "{2}"), ("Troll", "{4}")):
            mk_(g, 1, n_, "Creature — X", m_, "", "gy", "2/2")
    g, s, h, y, ok_ = sp449("Agadeem's Awakening", "Sorcery", "Return from your graveyard.", grab449, 3)
    ck(ok_ and len(M.ot_tfk(g, 1)) == 2, "Agadeem's Awakening: verschiedene Manawerte bis X", [x["n"] for x in M.ot_tfk(g, 1)])
    g, s, h, y, ok_ = sp449("Raise the Past", "Sorcery", "Return all creature cards.", grab449)
    ck(ok_ and len(M.ot_tfk(g, 1)) == 3, "Raise the Past: alle bis Manawert 2")
    g, s, h, y, ok_ = sp449("Slaughter the Strong", "Sorcery", "Each player chooses.", gross449)
    ck(ok_ and [x["n"] for k_ in (0, 1) for x in M.ot_tfk(g, k_)] == ["Maus"], "Slaughter the Strong lässt nur Gesamtstärke 4 übrig")
    g, s, h, y, ok_ = sp449("Swarmyard Massacre", "Sorcery", "Create two 1/1 green Squirrel creature tokens.", gross449)
    ck([M.ot_bot_pt(g, x)[0] for x in M.ot_tfk(g, 0)] == [3, 4, 5] and "Maus" not in [x["n"] for x in M.ot_tfk(g, 1)], "Swarmyard Massacre: -2/-2 für alle anderen", [M.ot_bot_pt(g, x) for x in M.ot_tfk(g, 0)])
    g, s, h, y, ok_ = sp449("Price of Progress", "Instant", "Price of Progress deals damage.", lambda g, s, h: [mk_(g, 0, f"Turm {i_}", "Land", "", "", "bf") for i_ in range(4)] and None)
    ck(ok_ and h["life"] == g["life0"] - 8 and s["life"] == g["life0"], "Price of Progress: 2 Schaden je nicht standardmäßigem Land", (h["life"], s["life"]))
    g, s, h, y, ok_ = sp449("Expel the Interlopers", "Sorcery", "Choose a number between 0 and 10.", gross449)
    ck(ok_ and "Maus" in [x["n"] for x in M.ot_tfk(g, 1)] and any("wählt die Zahl" in l_[2] for l_ in g["log"]), "Expel the Interlopers schont die eigene Maus")
    g, s, h, y, ok_ = sp449("Tasha's Hideous Laughter", "Sorcery", "Each opponent exiles.", lambda g, s, h: [mk_(g, 0, f"Brocken {i_}", "Creature — X", "{8}", "", "lib", "8/8") for i_ in range(4)] and None)
    ck(len(h["z"]["ex"]) == 3, "Tasha's Hideous Laughter: bis Manawert 20", len(h["z"]["ex"]))
    g, s, h, y, ok_ = sp449("Debt to the Deathless", "Sorcery", "Each opponent loses two times X life.", None, 4)
    ck(ok_ and (h["life"], s["life"]) == (g["life0"] - 8, g["life0"] + 8), "Debt to the Deathless", (h["life"], s["life"]))
    g, s, h, y, ok_ = sp449("Ad Nauseam", "Instant", "Reveal the top card of your library.", ober449)
    ck(s["life"] >= 8 and len(s["z"]["hand"]) >= 8, "Ad Nauseam nimmt Karten, solange es sicher ist", (s["life"], len(s["z"]["hand"])))
    g, s, h, y, ok_ = sp449("Final Parting", "Sorcery", "Search your library for two cards.", ober449)
    ck(len(s["z"]["hand"]) == 1, "Final Parting: eine Karte auf die Hand")
    g, s, h, y, ok_ = sp449("Valakut Awakening", "Instant", "Put any number of cards.", lambda g, s, h: [mk_(g, 1, "Berg", "Creature — X", "{9}", "", "hand", "9/9") for i_ in range(3)] and None)
    ck(ok_ and len(s["z"]["hand"]) == 4, "Valakut Awakening: drei weg, vier ziehen", len(s["z"]["hand"]))


# ---- Version 448: Obeka, Jolrael, Alrund, Jinxed Choker und andere
with M.OT_LOCK:
    def dau448(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def fx448(karte_, satz_, typ_="Creature — Human", vor=None, wert="2/2", **ctx_):
        code, g, s, h, cs = dau448((karte_, typ_, "", wert))
        for i_ in range(12):
            for k_ in (0, 1):
                mk_(g, k_, f"Karte {i_}", "Instant" if i_ % 3 else "Artifact", "{2}", "", "lib")
        r_ = vor(g, s, h, cs[0]) if vor else None
        M.ot_tfe(g, 1, cs[0], satz_, **(r_ if isinstance(r_, dict) else {}), **ctx_)
        M.ot_ev_flush(g)
        return g, s, h, cs[0]
    def feld448(g, s, h, c):
        for k_ in (0, 1):
            for i_ in range(3):
                mk_(g, k_, f"Tier {k_} {i_}", "Creature — Bear", "{%d}" % (i_ + 1), "", "bf", f"{i_ + 1}/{i_ + 1}")["etb"] = -5
            mk_(g, k_, "Hand", "Instant", "{1}", "", "hand")
        for i_ in range(6):
            mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "bf")["etb"] = -5
    def zaehl448(g, s, h, c):
        mk_(g, 1, "Quelle", "Enchantment", "{2}", "At the beginning of your upkeep, you gain 1 life.", "bf")
    g, s, h, c = fx448("Obeka, Splitter of Seconds", "Ausl versorgungen", vor=zaehl448, n=3)
    ck(s["life"] == g["life0"] + 3, "Obeka: drei zusätzliche Versorgungssegmente", s["life"])
    g, s, h, c = fx448("Alrund, God of the Cosmos", "Ausl alrund", typ_="Legendary Creature — God")
    ck(len(s["z"]["hand"]) >= 1 and len(s["z"]["hand"]) + len(s["z"]["lib"]) == 12 or any("sagt den Kartentyp" in l_[2] for l_ in g["log"]), "Alrund deckt zwei Karten auf", len(s["z"]["hand"]))
    g, s, h, c = fx448("Jinxed Choker", "Ausl choker", typ_="Artifact")
    ck(c["id"] in h["z"]["bf"] and c["cnt"] == 1, "Jinxed Choker wandert mit einer Marke zum Gegner", c.get("cnt"))
    g, s, h, c = fx448("Hansk, Slayer Zealot", "Ausl walker")
    ck(sum(y["n"].startswith("Walker") for y in M.ot_tfk(g, 0)) == 3, "Hansk: Gegner bekommt drei Walker")
    g, s, h, c = fx448("Vampire Lacerator", "Ausl lacerator")
    ck(s["life"] == g["life0"] - 1, "Lacerator: 1 Leben verlieren", s["life"])
    def arm448(g, s, h, c):
        h["life"] = 9
    g, s, h, c = fx448("Vampire Lacerator", "Ausl lacerator", vor=arm448)
    ck(s["life"] == g["life0"], "Lacerator: kein Verlust, wenn ein Gegner 10 oder weniger Leben hat", s["life"])
    g, s, h, c = fx448("Charnel Troll", "Ausl troll")
    ck(c["id"] in s["z"]["gy"], "Charnel Troll ohne Futter wird geopfert")
    g, s, h, c = fx448("Charnel Troll", "Ausl troll", vor=lambda g, s, h, c: mk_(g, 1, "Futter", "Creature — Elf", "{1}", "", "gy", "1/1") and None)
    ck(c["cnt"] == 1 and len(s["z"]["ex"]) == 1, "Charnel Troll frisst und wächst", c.get("cnt"))
    def ratten448(g, s, h, c):
        for k_ in (0, 1, 1):
            mk_(g, k_, "Myr Servitor", "Artifact Creature — Myr", "{1}", "", "gy", "1/1")
    g, s, h, c = fx448("Myr Servitor", "Ausl servitor", typ_="Artifact Creature — Myr", vor=ratten448)
    ck((len(M.ot_tfk(g, 1, "bf", "Myr")), len(M.ot_tfk(g, 0, "bf", "Myr"))) == (3, 1), "Myr Servitor holt alle zurück")
    g, s, h, c = fx448("Tribune of Rot", "Ausl faeulnis", vor=lambda g, s, h, c: [mk_(g, 1, f"Wesen {i_}", "Creature — Elf", "{1}", "", "lib", "1/1") for i_ in range(2)] and None)
    ck(sum(bool(y["tok"]) for y in M.ot_tfk(g, 1)) == 2 and len(s["z"]["gy"]) == 2, "Tribune of Rot: je Kreatur ein Saproling")
    def thron448(g, s, h, c):
        g["monarch"] = 1
    g, s, h, c = fx448("Chief Magistrate of Mercadia", "Ausl magistrat", vor=thron448)
    ck(sum("Goblin" in y["n"] for y in M.ot_tfk(g, 1)) == 2, "Chief Magistrate kopiert als Monarch")
    g, s, h, c = fx448("Culling Scales", "Ausl waage", typ_="Artifact", vor=feld448)
    ck(g["cards"][s["bot_todo"]["target"]]["n"] == "Tier 0 0", "Culling Scales trifft den kleinsten Manawert beim Gegner")
    g, s, h, c = fx448("Aku Djinn", "Ausl akudjinn", vor=feld448)
    ck([y.get("cnt") for y in M.ot_tfk(g, 0)] == [1, 1, 1], "Aku Djinn stärkt die Gegner")
    g, s, h, c = fx448("Touch of the Eternal", "Ausl ewig", typ_="Enchantment", vor=feld448)
    ck(s["life"] == 10, "Touch of the Eternal setzt das Leben", s["life"])
    g, s, h, c = fx448("Lim-Dûl's Hex", "Ausl hex", typ_="Enchantment")
    ck(s["life"] == g["life0"] - 1 and any(p_["to"] == 0 for p_ in g["prompts"]), "Lim-Dûl's Hex: Schaden für den Computer, Wahl für den Menschen", (s["life"], len(g["prompts"])))
    g, s, h, c = fx448("Old Hob, Alleycat Blues", "Ausl hob")
    ck(any(y["n"] == "Mutant 2/2" and M.ot_bot_has(g, y, "Haste") for y in M.ot_tfk(g, 1)), "Old Hob: Mutant mit Eile")
    g, s, h, c = fx448("World Queller", "Ausl weltfrage", vor=lambda g, s, h, c: mk_(g, 0, "Drache", "Creature — Dragon", "{6}", "", "bf", "6/6") and mk_(g, 1, "Token", "Token Creature — Rat", "", "", "bf", "1/1").update(tok=True))
    ck(any("sagt den Kartentyp Creature an" in l_[2] for l_ in g["log"]), "World Queller sagt Kreatur an", [l_[2] for l_ in g["log"][-3:]])


# ---- Version 447: Phyrexianisches Mana, verliehener Schutz
with M.OT_LOCK:
    def dau447(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def wirk447(name_, kost_, typ_, laender_, leben_=40, *karten):
        code, g, s, h, cs = dau447(*karten)
        s["z"]["cz"][:] = []
        s["bot_land"], s["life"] = g.get("tn", 0), leben_
        for l_, t_ in laender_:
            mk_(g, 1, l_, "Basic Land — " + t_, "", "", "bf")["etb"] = -5
        y = mk_(g, 1, name_, typ_, kost_, "", "hand", "3/3")
        r_ = M.ot_bot_next(g, 1)
        if r_ and r_[0] == "play" and r_[1].get("id") == y["id"]:
            M.ot_act(code, s["client"], r_[0], r_[1], s.get("uid"), None)
        return g, s, y, r_
    W_, S_u, B_u = ("Forest", "Forest"), ("Swamp", "Swamp"), ("Island", "Island")
    g, s, y, r_ = wirk447("Metamorph", "{3}{U/P}", "Artifact Creature — Shapeshifter", [W_] * 3)
    ck(s["life"] == 38 and y["id"] not in s["z"]["hand"], "Phyrexianisches Mana: 2 Leben statt {U}", (s["life"], r_))
    ck(any("zahlt 2 Leben für 1 Manasymbol von Metamorph" in l_[2] for l_ in g["log"]), "Lebenszahlung steht im Protokoll")
    g, s, y, r_ = wirk447("Metamorph", "{3}{U/P}", "Artifact Creature — Shapeshifter", [W_] * 3 + [B_u])
    ck(s["life"] == 40 and y["id"] not in s["z"]["hand"], "mit blauer Quelle kein Leben zahlen", s["life"])
    g, s, y, r_ = wirk447("Metamorph", "{3}{U/P}", "Artifact Creature — Shapeshifter", [W_] * 3, 13)
    ck(s["life"] == 13 and y["id"] in s["z"]["hand"], "bei wenig Leben nicht zahlen", s["life"])
    g, s, y, r_ = wirk447("Metamorph", "{3}{U/P}", "Artifact Creature — Shapeshifter", [W_] * 2)
    ck(y["id"] in s["z"]["hand"], "allgemeine Kosten lassen sich nicht mit Leben bezahlen")
    K_ = ("K'rrik, Son of Yawgmoth", "Legendary Creature — Horror", "For each {B} in a cost, you may pay 2 life rather than pay that mana.")
    g, s, y, r_ = wirk447("Nachtwesen", "{1}{B}{B}", "Creature — Horror", [W_], 40, K_)
    ck(s["life"] == 36 and y["id"] not in s["z"]["hand"], "K'rrik: 2 Leben je {B}", (s["life"], r_))
    g, s, y, r_ = wirk447("Nachtwesen", "{1}{B}{B}", "Creature — Horror", [W_] * 3)
    ck(y["id"] in s["z"]["hand"] and s["life"] == 40, "ohne K'rrik zählt {B} normal")
    def schutz447(k_, text_, typ_="Artifact — Equipment", held_="Legendary Creature — Bird"):
        code, g, s, h, cs = dau447((k_, typ_, text_), ("Vogel", held_, ""))
        if "Equipment" in typ_:
            cs[0]["att"] = cs[1]["id"]
        return g, cs[1]
    H_ = "Equipped creature gets +2/+2.\nAs long as equipped creature is legendary, it has hexproof."
    g, y = schutz447("Champion's Helm", H_)
    ck(M.ot_bot_has(g, y, "Hexproof"), "Champion's Helm schützt Legendäres")
    g, y = schutz447("Champion's Helm", H_, held_="Creature — Bird")
    ck(not M.ot_bot_has(g, y, "Hexproof"), "Champion's Helm schützt nur Legendäres")
    g, y = schutz447("Whispersilk Cloak", "Equipped creature can't be blocked and has shroud.")
    ck(M.ot_bot_has(g, y, "Shroud"), "Whispersilk Cloak gibt Shroud")
    g, y = schutz447("Shalai, Voice of Plenty", "Flying\nYou, planeswalkers you control, and other creatures you control have hexproof.", "Legendary Creature — Angel")
    ck(M.ot_bot_has(g, y, "Hexproof"), "Shalai schützt die anderen Kreaturen")


# ---- Version 446: Zauberverbote, ausgelassene Kampfphasen, kleine Kampfauslöser
with M.OT_LOCK:
    def dau446(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def fx446(karte_, satz_, typ_="Creature — Human", vor=None, wert="2/2", **ctx_):
        code, g, s, h, cs = dau446((karte_, typ_, "", wert))
        for i_ in range(12):
            for k_ in (0, 1):
                mk_(g, k_, f"Karte {i_}", "Instant" if i_ % 3 else "Artifact", "{2}", "", "lib")
        r_ = vor(g, s, h, cs[0]) if vor else None
        M.ot_tfe(g, 1, cs[0], satz_, **(r_ if isinstance(r_, dict) else {}), **ctx_)
        M.ot_ev_flush(g)
        return g, s, h, cs[0]
    for n_, (a_, b_) in list(M.OT_EV_KARTE.items()):
        if n_ in ("Sinkhole Surveyor", "Inspirited Vanguard", "Dreamshackle Geist", "Machine Man, Model X-51", "Skymark Roc", "Kitesail Skirmisher", "Cruel Administrator"):
            code, g, s, h, cs = dau446((n_, "Creature — Human", ""))
            for k_ in (0, 1):
                mk_(g, k_, f"Bär {k_}", "Creature — Bear", "{1}{G}", "", "bf", "2/2")["etb"] = -5
            ck(M.ot_bot_fx_plan(g, 1, cs[0], b_, {"player": 0, "it": cs[0], "self": cs[0], "ev_": True, "defp": 0}) is not None, f"{n_}: Satz bekannt", b_)
    def leute446(g, s, h, c):
        mk_(g, 0, "Riese", "Creature — Giant", "{6}", "", "bf", "7/7")["etb"] = -5
        mk_(g, 0, "Zwerg", "Creature — Dwarf", "{1}", "", "bf", "1/1")["etb"] = -5
        mk_(g, 1, "Token", "Token Creature — Rat", "", "", "bf", "1/1")["tok"] = True
        for k_ in (0, 1):
            mk_(g, k_, "Handkarte", "Instant", "{1}", "", "hand")
    g, s, h, c = fx446("Rankle, Master of Pranks", "Ausl rankle", vor=leute446, player=0)
    ck(len(h["z"]["gy"]) >= 1 and h["life"] == g["life0"] - 1 and s["life"] == g["life0"] - 1, "Rankle: abwerfen, Leben und Karte für alle", (h["life"], s["life"]))
    ck(any(p_.get("act") == "sacrifice" and p_["to"] == 0 for p_ in g["prompts"]), "Rankle: Mensch muss opfern")
    g, s, h, c = fx446("Lightning, Army of One", "Ausl stagger", player=0)
    ck(M.ot_ers_schaden(g, c, 3, 0) == 6 and M.ot_ers_schaden(g, c, 3, 1) == 3, "Stagger verdoppelt nur beim getroffenen Spieler", M.ot_ers_schaden(g, c, 3, 0))
    M.ot_goad_expire(g, 0)
    ck(M.ot_ers_schaden(g, c, 3, 0) == 6, "Stagger gilt im Zug des Gegners weiter")
    M.ot_goad_expire(g, 1)
    ck(M.ot_ers_schaden(g, c, 3, 0) == 3, "Stagger endet im nächsten eigenen Zug")
    g, s, h, c = fx446("Xantid Swarm", "Ausl stumm ziel", defp=0)
    ck(M.ot_nocast(g, 0) and not M.ot_nocast(g, 1), "Xantid Swarm: verteidigender Spieler wirkt nichts")
    g, s, h, c = fx446("Xanathar, Guild Kingpin", "Ausl stumm wahl")
    ck(bool(M.ot_nocast(g, 0)), "Xanathar: Gegner wirkt nichts")
    g, s, h, c = fx446("Blinding Angel", "Ausl auslassen kampf", player=0)
    ck(h.get("aus_kampf") == 1, "Blinding Angel merkt die Kampfphase vor")
    g["active"], g["tn"] = 0, g.get("tn", 0) + 1
    M.ot_goad_expire(g, 0)
    code_ = next(k_ for k_, v_ in M.OT.items() if v_ is g)
    r_ = M.ot_act(code_, h["client"], "attack", {"target": 1, "atk": []}, h.get("uid"), None)
    ck("Kampfphase" in str((r_ or {}).get("error", "")) and not h.get("aus_kampf"), "Blinding Angel: kein Angriff in diesem Zug", r_)
    g, s, h, c = fx446("Shisato, Whispering Hunter", "Ausl auslassen wecken", player=0)
    ck(h.get("aus_wecken") == 1, "Shisato merkt das Enttappsegment vor")
    g, s, h, c = fx446("Padishah Emperor Shaddam IV", "Ausl padischah", vor=leute446)
    ck(g["cards"][s["bot_todo"]["target"]]["n"] == "Riese" and s["bot_todo"]["act"] == "destroy", "Shaddam zerstört die stärkste Kreatur", s.get("bot_todo"))
    g, s, h, c = fx446("Fire Navy Trebuchet", "Ausl geschoss")
    ck(any(y["n"] == "Ballistic Boulder" and y.get("exend") == "sac" and y["tap"] for y in M.ot_tfk(g, 1)), "Trebuchet: Geschoss getappt, wird geopfert")
    def march446(g, s, h, c):
        for k_ in (0, 1, 1):
            mk_(g, k_, "Relentless Rats", "Creature — Rat", "{1}{B}{B}", "", "gy", "2/2")
        return {"zauber": mk_(g, 1, "Relentless Rats", "Creature — Rat", "{1}{B}{B}", "", "hand", "2/2")}
    g, s, h, c = fx446("Bloodbond March", "Ausl bloodbond", typ_="Enchantment", vor=march446)
    ck((len(M.ot_tfk(g, 1, "bf", "Rat")), len(M.ot_tfk(g, 0, "bf", "Rat"))) == (2, 1), "Bloodbond March: jeder bekommt seine Ratten zurück")
    g, s, h, c = fx446("Radha's Firebrand", "Ausl nichtblocken eigen", vor=leute446, wert="3/3")
    ck([y["n"] for y in M.ot_tfk(g, 0) if (y.get("eot") or {}).get("noblk")] == ["Zwerg"], "Radha's Firebrand: nur kleinere Kreaturen")


# ---- Version 445: Auslöser mit Auswahlpunkten nur einmal; alle ziehen, die Gegner verlieren zuerst
with M.OT_LOCK:
    def dau445(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    code, g, s, h, cs = dau445(("Hullbreaker Horror", "Creature — Kraken Horror", "Whenever you cast a spell, choose up to one —\n• Return target spell you don't control to its owner's hand.\n• Return target nonland permanent to its owner's hand.", "7/8"))
    s["z"]["cz"][:] = []
    for i_ in range(3):
        mk_(g, 0, f"Stein {i_}", "Artifact", "{%d}" % (i_ + 2), "", "bf")
        mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "bf")["etb"] = -5
    y = mk_(g, 1, "Kiste", "Artifact", "{1}", "", "hand")
    n_ = len(g["log"])
    M.ot_act(code, s["client"], "play", {"id": y["id"], "pay": []}, s.get("uid"), None)
    ck(sum("zielt auf" in l_[2] for l_ in g["log"][n_:]) <= 1, "Hullbreaker Horror zielt je Zauber nur einmal", [l_[2] for l_ in g["log"][n_:]])
    ck(sum("Hullbreaker Horror" in l_[2] for l_ in g["log"][n_:]) >= 1, "Hullbreaker Horror löst weiter aus")
    ck(not M.OT_ATKALL.match("Whenever you attack, you may sacrifice another creature. When you do, choose two —"), "Caesar: Auswahlzeile nicht im alten Weg")
    ck(bool(M.OT_ATKALL.match("Whenever you attack, draw a card.")) and bool(M.OT_CASTTRIG.match("Whenever you cast a noncreature spell, draw a card.")), "normale Zeilen weiter im alten Weg")
    ck(not M.OT_CASTTRIG.match("Whenever you cast a spell, choose up to one —"), "Hullbreaker: Auswahlzeile nicht im alten Weg")
    code, g, s, h, cs = dau445(("Faerie Mastermind", "Creature — Faerie Rogue", "", "2/1"), ("Smothering Tithe", "Enchantment", ""))
    for k_, n_ in ((1, 30), (0, 20)):
        g["seats"][k_]["z"]["lib"][:] = []
        for i_ in range(n_):
            mk_(g, k_, f"Karte {k_} {i_}", "Instant", "{2}", "", "lib")
    ck(M.ot_ko_alle_leer(g, 1) == 21, "alle ziehen: 21 Karten leeren die kleinere Bibliothek", M.ot_ko_alle_leer(g, 1))
    ck(M.ot_ko_alle_leer(g, 0) == 0, "mit der kleineren Bibliothek zieht der Computer nicht")
    ck(M.ot_ko_zieh_alle(g, 1, M.ot_ko_lage(g, 1)), "Schleife lohnt sich ohne Thassa's Oracle")
    M.ot_ko_e_allezieh(g, 1, cs[0], {"plus": ""}, M.ot_ko_lage(g, 1))
    ck(h.get("drew_empty") or h["conceded"], "Gegner zieht aus leerer Bibliothek")
    ck(not s.get("drew_empty") and len(s["z"]["lib"]) == 9, "Computer behält Karten übrig", len(s["z"]["lib"]))
    code, g, s, h, cs = dau445(("Platinum Angel", "Artifact Creature — Angel", "", "4/4"), wer=0)
    ck(M.ot_ko_alle_leer(g, 1) == 0, "Platinum Angel beim Gegner: kein Leerziehen")


# ---- Version 444: weitere Auslöser beliebter Karten
with M.OT_LOCK:
    def dau444(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def fx444(karte_, satz_, typ_="Creature — Human", vor=None, wert="2/2", **ctx_):
        code, g, s, h, cs = dau444((karte_, typ_, "", wert))
        for i_ in range(12):
            for k_ in (0, 1):
                mk_(g, k_, f"Karte {i_}", "Instant" if i_ % 3 else "Artifact", "{2}", "", "lib")
        r_ = vor(g, s, h, cs[0]) if vor else None
        M.ot_tfe(g, 1, cs[0], satz_, **(r_ if isinstance(r_, dict) else {}), **ctx_)
        M.ot_ev_flush(g)
        return g, s, h, cs[0]
    for n_ in ("Jorn, God of Winter", "Territorial Bruntar", "The Fifteenth Doctor", "Tolsimir, Friend to Wolves", "Eye of Jace", "Creeping Dread", "Frodo, Determined Hero"):
        ck(n_ in M.OT_EV_KARTE and M.OT_EV_KARTE[n_][1].startswith("ausl "), f"{n_} hat einen Baustein")
    def schnee444(g, s, h, c):
        for t_ in ("Snow Land — Forest", "Basic Land — Forest"):
            mk_(g, 1, t_, t_, "", "", "bf")["tap"] = True
    g, s, h, c = fx444("Jorn, God of Winter", "Ausl schneewecken", vor=schnee444)
    ck([g["cards"][x]["tap"] for x in s["z"]["bf"][1:]] == [False, True], "Jorn enttappt nur Verschneites")
    g, s, h, c = fx444("Territorial Bruntar", "Ausl bruntar", vor=lambda g, s, h, c: mk_(g, 1, "Wald", "Basic Land — Forest", "", "", "lib") and None)
    ck(len(s["z"]["ex"]) == 2 and (g["cards"][s["z"]["ex"][-1]].get("imp") or {}).get("until") == "eot", "Bruntar: bis zur ersten Karte außer einem Land", s["z"]["ex"])
    g, s, h, c = fx444("The Fifteenth Doctor", "Ausl doctor15")
    ck(len(s["z"]["gy"]) + len(s["z"]["hand"]) == 3 and len(s["z"]["hand"]) == 1, "Fifteenth Doctor: Artefakt auf die Hand", (len(s["z"]["gy"]), len(s["z"]["hand"])))
    def wolf444(g, s, h, c):
        y = mk_(g, 1, "Voja", "Creature — Wolf", "{3}", "", "bf", "3/3")
        mk_(g, 0, "Opfer", "Creature — Bear", "{1}{G}", "", "bf", "2/2")
        mk_(g, 0, "Riese", "Creature — Giant", "{6}", "", "bf", "7/7")
        return {"it": y}
    g, s, h, c = fx444("Tolsimir, Friend to Wolves", "Ausl tolsimir 3", vor=wolf444)
    for _ in range(3):
        if s.get("bot_todo") or s.get("bot_todos"):
            M.ot_bot_run(g, None) if False else None
    ck(s["life"] == 43 and any("Voja kämpft gegen Opfer" in l_[2] for l_ in g["log"]), "Tolsimir: 3 Leben und Kampf gegen das schlagbare Ziel", [l_[2] for l_ in g["log"][-3:]])
    g, s, h, c = fx444("Boxing Ring", "Ausl tolsimir gleich", "Artifact", vor=wolf444)
    ck(not any("kämpft gegen" in l_[2] for l_ in g["log"]), "Boxing Ring: nur bei gleichem Manawert")
    g, s, h, c = fx444("Eye of Jace", "Ausl jaceauge", "Artifact", vor=lambda g, s, h, c: [mk_(g, 1, "Alt", "Instant", "{R}", "", "gy") for _ in range(8)] and None)
    ck(c["id"] in s["z"]["gy"] and h["life"] == 38 and s["life"] == 42, "Eye of Jace löst bei sieben Karten aus", (h["life"], s["life"]))
    g, s, h, c = fx444("Eye of Jace", "Ausl jaceauge", "Artifact")
    ck(c["id"] in s["z"]["bf"] and h["life"] == 40, "… sonst bleibt es liegen")
    g, s, h, c = fx444("Axis of Mortality", "Ausl lebenstausch", "Enchantment", vor=lambda g, s, h, c: s.update(life=7))
    ck((s["life"], h["life"]) == (40, 7), "Axis of Mortality tauscht, wenn es sich lohnt", (s["life"], h["life"]))
    g, s, h, c = fx444("Axis of Mortality", "Ausl lebenstausch", "Enchantment", vor=lambda g, s, h, c: h.update(life=7))
    ck((s["life"], h["life"]) == (40, 7), "… sonst nicht")
    g, s, h, c = fx444("Triceraton Commander", "Ausl dinos", vor=lambda g, s, h, c: mk_(g, 1, "Dino", "Creature — Dinosaur", "{2}", "", "bf", "2/2") and None)
    d_ = g["cards"][s["z"]["bf"][-1]]
    ck(M.ot_bot_pt(g, d_) == (3, 3) and M.ot_bot_has(g, d_, "Flying"), "Triceraton Commander stärkt Dinosaurier", M.ot_bot_pt(g, d_))
    g, s, h, c = fx444("Veteran Ice Climber", "Ausl eiskletterer", wert="4/2")
    ck(len(h["z"]["gy"]) == 4, "Veteran Ice Climber: Stärke Karten in den Friedhof", len(h["z"]["gy"]))
    g, s, h, c = fx444("Homer, the Hermit", "Ausl krabben", "Creature — Crab")
    ck(len(h["z"]["gy"]) == 2 and not s["z"]["gy"], "Homer: zweimal die Zahl der Krabben, nur bei Gegnern", len(h["z"]["gy"]))
    def viele444(g, s, h, c):
        mk_(g, 0, "Tier", "Creature — Bear", "{1}", "", "bf", "2/2")
        mk_(g, 1, "Wald", "Basic Land — Forest", "", "", "bf")
        mk_(g, 0, "Gott", "Creature — God", "{1}", "Indestructible", "bf", "2/2")
    g, s, h, c = fx444("Worldslayer", "Ausl weltentod", "Artifact — Equipment", vor=viele444)
    ck(s["z"]["bf"] == [c["id"]] and [g["cards"][x]["n"] for x in h["z"]["bf"]] == ["Gott"], "Worldslayer lässt nur sich und Unzerstörbares", [g["cards"][x]["n"] for x in h["z"]["bf"]])
    g, s, h, c = fx444("Stable Wormhole", "Ausl planet", "Artifact")
    y = g["cards"][s["z"]["bf"][-1]]
    ck(y["n"] == "New Planet" and y["tap"] and "Land" in y["t"], "Stable Wormhole: getapptes Land New Planet")
    g, s, h, c = fx444("Frodo, Determined Hero", "Ausl frodo", vor=lambda g, s, h, c: [mk_(g, 1, n_, "Artifact — Equipment", k_, "", "bf") for n_, k_ in (("Klinge", "{3}"), ("Hammer", "{5}"))] and None)
    ck([g["cards"][x].get("att") for x in s["z"]["bf"][1:]] == [c["id"], None], "Frodo legt Ausrüstung mit Manawert 2 oder 3 an")
    def hand444(g, s, h, c):
        mk_(g, 1, "Spontan", "Instant", "{R}", "", "hand")
        mk_(g, 0, "Spontan 2", "Instant", "{R}", "", "hand")
    g, s, h, c = fx444("Creeping Dread", "Ausl grauen", "Enchantment", vor=hand444)
    ck(not s["z"]["hand"], "Creeping Dread: der Computer wirft ab", len(s["z"]["hand"]))
    code, g, s, h, cs = dau444(("Gisa, Glorious Resurrector", "Legendary Creature — Human Wizard", "If a creature an opponent controls would die, exile it instead.\nAt the beginning of your upkeep, put all creature cards exiled with Gisa onto the battlefield under your control. They gain decayed."))
    y = mk_(g, 0, "Beute", "Creature — Bear", "{1}{G}", "", "bf", "3/3")
    M.ot_move(g, 0, y, "bf", "gy")
    M.ot_ev_flush(g)
    ck(y["id"] in h["z"]["ex"] and y.get("gisa") == cs[0]["id"], "Gisa: gegnerische Kreatur ins Exil", y.get("gisa"))
    M.ot_tfe(g, 1, cs[0], "Ausl gisa")
    M.ot_ev_flush(g)
    ck(y["id"] in s["z"]["bf"] and y["o"] == 1 and M.ot_bot_has(g, y, "Decayed"), "… und kommt mit Decayed zurück", [l_[2] for l_ in g["log"][-2:]])
    ck('setdefault("eot", {})' not in open(M.__file__, encoding="utf-8").read(), "„bis Zugende“ wird immer vollständig angelegt (kein KeyError 'kw')")


# ---- Version 443: Fälle und Schadensverdoppler
with M.OT_LOCK:
    def dau443(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    FALL = lambda n, b, l: (n, "Enchantment — Case", f"{b}To solve — {l[0]}\nSolved — {l[1]}")
    def faelle443(c_, vor=None):
        code, g, s, h, cs = dau443(c_)
        if vor:
            vor(g, s)
        M.ot_faelle(g, 1)
        return code, g, s, h, cs[0]
    def mach443(n, typ, wert="2/2", mana="{1}{G}"):
        return lambda g, s: [mk_(g, 1, f"Karte {i_}", typ, mana, "", "bf", wert) for i_ in range(n)]
    for bed_, vor_, soll_ in (("You control seven or more lands. (If unsolved, solve at the beginning of your end step.)", mach443(7, "Land"), True),
                              ("You control seven or more lands.", mach443(6, "Land"), False),
                              ("You've cast four or more instant and sorcery spells this turn.", lambda g, s: M.ot_turn_add(g, 1, "iscast_t", 4), True),
                              ("You've gained 5 or more life this turn.", lambda g, s: M.ot_turn_add(g, 1, "gain_t", 5), True),
                              ("You've gained 5 or more life this turn.", None, False),
                              ("You control no suspected Skeletons.", None, True),
                              ("There are fifteen or more cards in your graveyard.", lambda g, s: [mk_(g, 1, "Alt", "Instant", "{R}", "", "gy") for _ in range(15)], True),
                              ("Creatures you control have total power 8 or greater.", mach443(4, "Creature — Bear"), True),
                              ("Creatures you control have total power 8 or greater.", mach443(3, "Creature — Bear"), False),
                              ("There are five colors among permanents you control.", mach443(1, "Creature — Bear", "2/2", "{W}{U}{B}{R}{G}"), True),
                              ("You have no cards in hand.", None, True),
                              ("You control three or more artifacts.", mach443(3, "Artifact"), True),
                              ("You control three or more Detectives.", mach443(2, "Creature — Human Detective"), False)):
        code, g, s, h, c = faelle443(FALL("Case of the Test", "", (bed_, "Whenever you attack, you gain 1 life.")), vor_)
        ck(bool(c.get("geloest")) == soll_, f"Fall „{bed_[:45]}“ {'gelöst' if soll_ else 'offen'}")
    code, g, s, h, c = faelle443(FALL("Case of the Gateway Express", "", ("You have no cards in hand.", "Creatures you control get +1/+0.")))
    c.pop("geloest")
    ck(not any("get +1/+0" in z_ for z_ in M.ot_lines(g, c)), "ungelöst: die Wirkung fehlt")
    c["geloest"] = True
    ck("Creatures you control get +1/+0." in M.ot_lines(g, c), "gelöst: die Wirkung gilt")
    y = mk_(g, 1, "Tier 443", "Creature — Bear", "{G}", "", "bf", "2/2")
    ck(M.ot_bot_pt(g, y)[0] == 3, "… und erhöht die Stärke", M.ot_bot_pt(g, y))
    c.pop("geloest")
    ck(M.ot_bot_pt(g, y)[0] == 2, "… ungelöst nicht", M.ot_bot_pt(g, y))
    code, g, s, h, c = faelle443(FALL("Case of the Crimson Pulse", "", ("You have no cards in hand.", "Whenever another creature enters, you gain 2 life.")))
    y = mk_(g, 1, "Neu 443", "Creature — Bear", "{G}", "", "hand", "2/2")
    M.ot_move(g, 1, y, "hand", "bf")
    M.ot_ev_flush(g)
    ck(s["life"] == 42, "gelöst: der Auslöser wirkt", s["life"])
    # Schaden
    for n_, s_, f_ in (("City on Fire", "Convoke\nIf a source you control would deal damage to a permanent or player, it deals triple that damage instead.", 6),
                       ("Solphim", "If a source you control would deal noncombat damage to an opponent or a permanent an opponent controls, it deals double that damage instead.", 4),
                       ("Torbran", "If a red source you control would deal damage to an opponent or a permanent an opponent controls, it deals that much damage plus 2 instead.", 4),
                       ("Gratuitous Violence", "If a creature you control would deal damage to a permanent or player, it deals double that damage instead.", 2)):
        code, g, s, h, cs = dau443((n_, "Enchantment", s_))
        q_ = mk_(g, 1, "Funke 443", "Enchantment", "{R}", "", "bf")
        for satz_ in ("This enchantment deals 2 damage to each opponent.", "Funke 443 deals 2 damage to any target."):
            v_ = h["life"]
            M.ot_tfe(g, 1, q_, satz_)
            M.ot_ev_flush(g)
            ck(v_ - h["life"] == f_, f"{n_}: „{satz_[-22:]}“ macht {f_} Schaden", v_ - h["life"])


# ---- Version 442: aus dem Friedhof spielen, Verbote, Angriffssteuer, fremde Enttappsegmente
with M.OT_LOCK:
    def dau442(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    def reihe442(n=6, wer=1, g=None):
        for i_ in range(n):
            mk_(g, wer, "Swamp", "Basic Land — Swamp", "", "{T}: Add {B}.", "bf")
    def naechst442(code, g, s, was, n=8):
        """Computer ziehen lassen, bis eine Aktion „was“ kommt -> (Aktion, Daten) oder None."""
        for _ in range(n):
            r = M.ot_bot_next(g, 1)
            if not r or r[0] == was:
                return r
            if r[0] == "pass":
                return None
            M.ot_act(code, s["client"], r[0], r[1], s["uid"], None)
            while g["stack"]:
                M.ot_resolve(g, g["stack"][-1])
        return None
    def grab442(quelle, karte, land=False):
        code, g, s, h, cs = dau442(quelle) if quelle else dau442()
        reihe442(6, 1, g)
        y = mk_(g, 1, *karte, "gy")
        s["bot_land"] = None if land else g.get("tn", 0)
        return code, g, s, h, cs, y
    KRE = ("Rückkehrer 442", "Creature — Zombie", "{1}{B}", "")
    CRU = ("Crucible of Worlds", "Artifact", "You may play lands from your graveyard.")
    code, g, s, h, cs, y = grab442(CRU, ("Sumpf 442", "Land", "", "{T}: Add {B}."), True)
    r_ = naechst442(code, g, s, "play")
    ck(r_ and r_[1].get("id") == y["id"] and r_[1].get("gruft"), "Crucible of Worlds: Land aus dem Friedhof", r_)
    code, g, s, h, cs, y = grab442(None, ("Sumpf 442", "Land", "", "{T}: Add {B}."), True)
    ck(not M.ot_gruft_karten(g, 1, True), "… ohne Crucible nicht")
    for n_, s_, k_, soll_ in (("Muldrotha", "During each of your turns, you may play a land and cast a permanent spell of each permanent type from your graveyard.", KRE, True),
                              ("Lurrus", "Once during each of your turns, you may cast a permanent spell with mana value 2 or less from your graveyard.", KRE, True),
                              ("Lurrus", "Once during each of your turns, you may cast a permanent spell with mana value 2 or less from your graveyard.", ("Groß 442", "Creature — Ogre", "{3}{B}", ""), False),
                              ("Gisa and Geralf", "Once during each of your turns, you may cast a Zombie creature spell from your graveyard.", KRE, True),
                              ("Rivaz", "Once during each of your turns, you may cast a Dragon creature spell from your graveyard.", KRE, False),
                              ("Serra Paragon", "Once during each of your turns, you may play a land from your graveyard or cast a permanent spell with mana value 3 or less from your graveyard. If you do, it gains \"When this permanent is put into a graveyard from the battlefield, exile it and you gain 2 life.\"", KRE, True)):
        code, g, s, h, cs, y = grab442((n_, "Legendary Creature — Avatar", s_), k_)
        ck(bool(M.ot_gruft_karten(g, 1)) == soll_, f"{n_}: {k_[0]} aus dem Friedhof {'ja' if soll_ else 'nein'}")
        if soll_:
            r_ = M.ot_bot_cast(g, 1, [0])
            ck(r_ and r_[1]["id"] == y["id"], f"{n_}: der Computer wirkt sie", r_)
            M.ot_act(code, s["client"], r_[0], r_[1], s["uid"], None)
            while g["stack"]:
                M.ot_resolve(g, g["stack"][-1])
            y2 = mk_(g, 1, "Zweiter 442", "Creature — Zombie", "{1}{B}", "", "gy")
            ck(not M.ot_gruft_karten(g, 1), f"{n_}: nur einmal je Zug")
    M.ot_move(g, 1, y, "bf", "gy")
    ck(y["id"] in s["z"]["ex"] and s["life"] == 42, "Serra Paragon: später ins Exil und 2 Leben", s["life"])
    GRA = ("Gravecrawler", "Creature — Zombie", "{B}", "This creature can't block.\nYou may cast this card from your graveyard as long as you control a Zombie.")
    code, g, s, h, cs, y = grab442(("Zombie 442", "Creature — Zombie", ""), GRA)
    ck(M.ot_gruft_karten(g, 1) == [y], "Gravecrawler mit einem Zombie")
    code, g, s, h, cs, y = grab442(None, GRA)
    ck(not M.ot_gruft_karten(g, 1), "Gravecrawler ohne Zombie nicht")
    # Verbote
    ZAU = ("Blitz 442", "Instant", "{R}", "Blitz 442 deals 3 damage to any target.")
    for n_, s_, akt_t, soll_ in (("Grand Abolisher", "During your turn, your opponents can't cast spells or activate abilities of artifacts, creatures, or enchantments.", 1, True),
                                 ("Grand Abolisher", "During your turn, your opponents can't cast spells or activate abilities of artifacts, creatures, or enchantments.", 0, False),
                                 ("Kutzil", "Your opponents can't cast spells during your turn.", 1, True),
                                 ("Teferi, Time Raveler", "Each opponent can cast spells only any time they could cast a sorcery.", 1, True),
                                 ("Teferi, Time Raveler", "Each opponent can cast spells only any time they could cast a sorcery.", 0, False),
                                 ("Void Winnower", "Your opponents can't cast spells with even mana values.", 0, False),
                                 ("Drannith Magistrate", "Your opponents can't cast spells from anywhere other than their hands.", 0, False)):
        code, g, s, h, cs = dau442((n_, "Creature — Cat", s_))
        g["active"] = akt_t
        y = mk_(g, 0, *ZAU, "hand")
        r_ = M.ot_act(code, h["client"], "play", {"id": y["id"]}, h["uid"], None)
        ck(("verbietet das" in str((r_ or {}).get("error"))) == soll_, f"{n_}, Zug von Platz {akt_t}: Mensch {'darf nicht' if soll_ else 'darf'} wirken", (r_ or {}).get("error"))
    code, g, s, h, cs = dau442(("Void Winnower", "Creature — Eldrazi", "Your opponents can't cast spells with even mana values."), wer=0)
    reihe442(6, 1, g)
    a_, b_ = mk_(g, 1, "Gerade 442", "Creature — Bear", "{3}{B}", "", "hand"), mk_(g, 1, "Ungerade 442", "Creature — Bear", "{2}{B}", "", "hand")
    r_ = M.ot_bot_cast(g, 1, [0])
    ck(r_ and r_[1]["id"] == b_["id"], "Void Winnower beim Menschen: der Computer wirkt nur ungerade", r_)
    # Omniscience
    code, g, s, h, cs = dau442(("Omniscience", "Enchantment", "You may cast spells from your hand without paying their mana costs."))
    y = mk_(g, 1, "Riese 442", "Creature — Giant", "{7}{G}{G}", "", "hand")
    s["bot_land"] = g.get("tn", 0)
    r_ = M.ot_bot_cast(g, 1, [0])
    ck(r_ and r_[1]["id"] == y["id"] and not r_[1]["pay"], "Omniscience: neun Mana umsonst", r_)
    # Angriffssteuer
    PRO = ("Propaganda", "Enchantment", "Creatures can't attack you unless their controller pays {2} for each creature they control that's attacking you.")
    LAE = ("Läufer 442", "Creature — Rat", "", "5/5")
    for laender, soll_ in ((0, 0), (2, 1), (5, 2)):
        code, g, s, h, cs = dau442(LAE, LAE)
        mk_(g, 0, PRO[0], PRO[1], "{2}{U}", PRO[2], "bf")
        reihe442(laender, 1, g)
        r_ = M.ot_bot_attack(g, 1, [0])
        ck((len(r_[1]["atk"]) if r_ else 0) == soll_, f"Propaganda: mit {laender} Ländern {soll_} Angreifer", r_)
    M.ot_act(code, s["client"], *r_, s["uid"], None)
    ck(sum(1 for x in s["z"]["bf"] if g["cards"][x]["tap"] and "Land" in g["cards"][x]["t"]) == 4, "… und bezahlt vier Mana")
    code, g, s, h, cs = dau442(PRO)
    y = mk_(g, 0, *("Läufer 442", "Creature — Rat", "{B}", ""), "bf", "5/5")
    g["active"] = 0
    M.ot_act(code, h["client"], "attack", {"target": 1, "atk": [{"id": y["id"], "p": 5}]}, h["uid"], None)
    ck(any("kostet 2 Mana" in l_[2] for l_ in g["log"]), "Propaganda beim Computer: Hinweis für den Menschen")
    code, g, s, h, cs = dau442(LAE, LAE, LAE)
    mk_(g, 0, "Crawlspace", "Artifact", "{3}", "No more than two creatures can attack you each combat.", "bf")
    ck(len(M.ot_bot_attack(g, 1, [0])[1]["atk"]) == 2, "Crawlspace: höchstens zwei Angreifer")
    # Seedborn Muse
    code, g, s, h, cs = dau442(("Seedborn Muse", "Creature — Spirit", "Untap all permanents you control during each other player's untap step."), LAE)
    cs[1]["tap"] = True
    g["active"] = 0
    M.ot_fremd_wecken(g)
    ck(not cs[1]["tap"], "Seedborn Muse enttappt im fremden Zug")
    cs[1]["tap"] = True
    g["active"] = 1
    M.ot_fremd_wecken(g)
    ck(cs[1]["tap"], "… im eigenen Zug macht sie nichts")


# ---- Version 441: zusätzliche Auslösungen und Ersatzeffekte
with M.OT_LOCK:
    def dau441(*karten, wer=1):
        """karten: (Name, Typ, Text[, Werte]) liegen beim Spieler wer -> (code, g, Computer, Mensch, Karten)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy", "ex"):
                s["z"][z][:] = []
            s["bot_land"] = None
        cs = []
        for k_ in karten:
            c = mk_(g, wer, k_[0], k_[1], "{2}", k_[2], "bf", k_[3] if len(k_) > 3 else "2/2")
            c["etb"] = -5
            cs.append(c)
        return code, g, g["seats"][1], g["seats"][0], cs
    WART = ("Wärter 441", "Creature — Human Cleric", "Whenever another creature enters, you gain 1 life.", "1/1")
    AAS = ("Aas 441", "Creature — Vampire", "Whenever another creature dies, you gain 1 life.", "1/1")
    TRO = ("Trommler 441", "Creature — Goblin", "Whenever a creature you control attacks, you gain 1 life.", "1/1")
    def rein441(g, typ="Creature — Bear", wer=1):
        y = mk_(g, wer, "Neu 441", typ, "{1}", "", "hand", "2/2")
        M.ot_move(g, wer, y, "hand", "bf")
        M.ot_ev_flush(g)
        return y
    for n_, s_, soll_ in (("Panharmonicon", "If an artifact or creature entering causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time.", 2),
                          ("Ancient Greenwarden", "If a land entering causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time.", 1),
                          ("Yarok", "If a permanent entering causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time.", 2),
                          ("Harmonic Prodigy", "If a triggered ability of a Shaman or another Wizard you control triggers, that ability triggers an additional time.", 1),
                          ("Delney", "If a triggered ability of a creature you control with power 2 or less triggers, that ability triggers an additional time.", 2),
                          ("Torpor Orb", "Creatures entering don't cause abilities to trigger.", 0)):
        code, g, s, h, cs = dau441((n_, "Artifact", s_), WART)
        rein441(g)
        ck(s["life"] - 40 == soll_, f"{n_}: Betreten bringt {soll_} Leben", s["life"])
    code, g, s, h, cs = dau441(("Elesh Norn, Mother of Machines", "Creature — Praetor", "Vigilance\nIf a permanent entering causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time.\nPermanents entering don't cause abilities of permanents your opponents control to trigger.", "4/7"), wer=0)
    w_ = mk_(g, 1, WART[0], WART[1], "{W}", WART[2], "bf", "1/1")
    rein441(g)
    ck(s["life"] == 40, "Elesh Norn beim Gegner: Betreten löst beim Computer nichts aus", s["life"])
    code, g, s, h, cs = dau441(("Roaming Throne", "Artifact Creature — Golem", "Ward {2}\nIf a triggered ability of another creature you control of the chosen type triggers, it triggers an additional time.", "4/4"), WART)
    cs[0]["chosen"] = "Cleric"
    rein441(g)
    ck(s["life"] == 42, "Roaming Throne (Cleric): zwei Leben", s["life"])
    code, g, s, h, cs = dau441(("Teysa Karlov", "Legendary Creature — Human", "If a creature dying causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time."), AAS, ("Opfer 441", "Creature — Rat", ""))
    M.ot_move(g, 1, cs[2], "bf", "gy")
    M.ot_ev_flush(g)
    ck(s["life"] == 42, "Teysa: Sterben löst zweimal aus", s["life"])
    code, g, s, h, cs = dau441(("Isshin", "Legendary Creature — Human", "If a creature attacking causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time."), TRO, ("Läufer 441", "Creature — Rat", ""))
    M.ot_act(code, s["client"], "attack", {"target": 0, "atk": [{"id": cs[2]["id"], "p": 2}]}, s["uid"], None)
    ck(s["life"] == 42, "Isshin: Angriff löst zweimal aus", (s["life"], [l_[2] for l_ in g["log"][-4:]]))
    # Friedhof
    BAER = ("Bär 441", "Creature — Bear", "")
    for n_, s_, wer_, soll_ in (("Rest in Peace", "When this enchantment enters, exile all graveyards.\nIf a card or token would be put into a graveyard from anywhere, exile it instead.", 1, "ex"),
                                ("Rest in Peace", "When this enchantment enters, exile all graveyards.\nIf a card or token would be put into a graveyard from anywhere, exile it instead.", 0, "ex"),
                                ("Leyline of the Void", "If a card would be put into an opponent's graveyard from anywhere, exile it instead.", 0, "ex"),
                                ("Leyline of the Void", "If a card would be put into an opponent's graveyard from anywhere, exile it instead.", 1, "gy"),
                                ("Kalitas", "Lifelink\nIf a nontoken creature an opponent controls would die, instead exile that card and create a 2/2 black Zombie creature token.", 0, "ex"),
                                ("The Darkness Crystal", "If a nontoken creature an opponent controls would die, instead exile it and you gain 2 life.", 0, "ex")):
        code, g, s, h, cs = dau441((n_, "Enchantment", s_))
        y = mk_(g, wer_, "Bär 441", "Creature — Bear", "{1}{G}", "", "bf", "2/2")
        M.ot_move(g, wer_, y, "bf", "gy")
        M.ot_ev_flush(g)
        ck(y["id"] in g["seats"][wer_]["z"][soll_], f"{n_}: Kreatur von Platz {wer_} landet in „{soll_}“")
    ck(s["life"] == 42, "The Darkness Crystal: zwei Leben dazu", s["life"])
    code, g, s, h, cs = dau441(("Blightsteel Colossus", "Artifact Creature — Phyrexian Golem", "Trample, infect, indestructible\nIf Blightsteel Colossus would be put into a graveyard from anywhere, reveal Blightsteel Colossus and shuffle it into its owner's library instead.", "11/11"))
    M.ot_move(g, 1, cs[0], "bf", "gy")
    ck(cs[0]["id"] in s["z"]["lib"] and not s["z"]["gy"], "Blightsteel Colossus wird in die Bibliothek gemischt")
    # Ziehen
    def zieh441(name, satz, wer, n, vorher=0):
        code, g, s, h, cs = dau441((name, "Enchantment", satz))
        if vorher:
            M.ot_turn_add(g, wer, "drawn_t", vorher)
        a_, b_ = len(s["z"]["hand"]), len(h["z"]["hand"])
        M.ot_draw(g, wer, n)
        return len(s["z"]["hand"]) - a_, len(h["z"]["hand"]) - b_
    ARC = "If you would draw a card except the first one you draw in each of your draw steps, draw two cards instead."
    ck(zieh441("Alhammarret's Archive", ARC, 1, 1) == (1, 0), "Archive: die erste Karte im eigenen Zug bleibt eine")
    ck(zieh441("Alhammarret's Archive", ARC, 1, 2, 1) == (4, 0), "… danach zwei je Karte")
    ck(zieh441("Narset", "Each opponent can't draw more than one card each turn.", 0, 3) == (0, 1), "Narset: Gegner zieht höchstens eine")
    ck(zieh441("Narset", "Each opponent can't draw more than one card each turn.", 1, 3) == (3, 0), "… der Computer selbst alle")
    ck(zieh441("Notion Thief", "If an opponent would draw a card except the first one they draw in each of their draw steps, instead that player skips that draw and you draw a card.", 0, 2) == (2, 0), "Notion Thief zieht stattdessen")
    code, g, s, h, cs = dau441(("Laboratory Maniac", "Creature — Human Wizard", "If you would draw a card while your library has no cards in it, you win the game instead."))
    s["z"]["lib"][:] = []
    M.ot_act(code, s["client"], "draw", {"n": 1}, s["uid"], None)
    ck(g["status"] != "play" and not s["conceded"], "Laboratory Maniac gewinnt bei leerer Bibliothek", (g["status"], g["log"][-1][2]))
    # Getappt ins Spiel
    code, g, s, h, cs = dau441(("Authority of the Consuls", "Enchantment", "Creatures your opponents control enter tapped."))
    ck(rein441(g, wer=0)["tap"] and not rein441(g, wer=1)["tap"], "Authority: nur Kreaturen der Gegner kommen getappt")
    code, g, s, h, cs = dau441(("Blind Obedience", "Enchantment", "Extort\nArtifacts and creatures your opponents control enter tapped."))
    ck(rein441(g, "Artifact", 0)["tap"] and not rein441(g, "Enchantment", 0)["tap"], "Blind Obedience: auch Artefakte, keine Verzauberungen")
    code, g, s, h, cs = dau441(("Spelunking", "Enchantment", "Lands you control enter untapped."))
    y = mk_(g, 1, "Tempel 441", "Land", "", "This land enters tapped.\n{T}: Add {G}.", "hand")
    ck(M.ot_land_tapped(g, 1, y)[0] is False, "Spelunking: Länder kommen ungetappt")
    code, g, s, h, cs = dau441(("Thalia, Heretic Cathar", "Creature — Human", "First strike\nCreatures and nonbasic lands your opponents control enter tapped."))
    ck(M.ot_land_tapped(g, 0, dict(y, o=0))[0] is True and M.ot_land_tapped(g, 0, dict(y, o=0, t="Basic Land — Forest"))[0] is False, "Thalia: nur Nichtstandardländer der Gegner getappt")
    # Lebensverlust und Umbra armor
    code, g, s, h, cs = dau441(("Bloodletter", "Creature — Vampire Demon", "Flying\nIf an opponent would lose life during your turn, they lose twice that much life instead."))
    M.ot_tfe(g, 1, cs[0], "Each opponent loses 3 life.")
    ck(h["life"] == 34, "Bloodletter: sechs statt drei Leben", h["life"])
    g["active"] = 0
    M.ot_tfe(g, 1, cs[0], "Each opponent loses 3 life.")
    ck(h["life"] == 31, "… im Zug des Gegners nur drei", h["life"])
    code, g, s, h, cs = dau441(("Träger 441", "Creature — Bear", ""), ("Bear Umbra", "Enchantment — Aura", "Enchant creature\nEnchanted creature gets +2/+2.\nUmbra armor"))
    cs[1]["att"] = cs[0]["id"]
    ck(M.ot_regen(g, cs[0]) and cs[0]["id"] in s["z"]["bf"] and cs[1]["id"] in s["z"]["gy"], "Umbra armor: die Aura geht statt der Kreatur")
    ck(not M.ot_regen(g, cs[0]), "… nur einmal")
    # Eigene Auslöser beim Betreten und Sterben, über den echten Spielablauf
    PAN = ("Panharmonicon", "Artifact", "If an artifact or creature entering causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time.")
    TOR = ("Torpor Orb", "Artifact", "Creatures entering don't cause abilities to trigger.")
    def lauf441(g, code, s):
        for _ in range(12):
            r = M.ot_bot_next(g, 1)
            if not r or r[0] != "botfx":
                break
            M.ot_act(code, s["client"], r[0], r[1], s["uid"], None)
            while g["stack"]:
                M.ot_resolve(g, g["stack"][-1])
    for k_, soll_ in ((PAN, 6), (TOR, 0)):
        code, g, s, h, cs = dau441(k_)
        y = mk_(g, 1, "Bote 441", "Creature — Cleric", "{1}{W}", "When this creature enters, you gain 3 life.", "hand", "2/2")
        M.ot_move(g, 1, y, "hand", "bf")
        M.ot_ev_flush(g)
        lauf441(g, code, s)
        ck(s["life"] - 40 == soll_, f"{k_[0]}: eigener Betreten-Auslöser bringt {soll_} Leben", s["life"])
    code, g, s, h, cs = dau441(("Teysa Karlov", "Legendary Creature — Human", "If a creature dying causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time."), ("Gabe 441", "Creature — Rat", "When this creature dies, you gain 3 life."))
    M.ot_move(g, 1, cs[1], "bf", "gy")
    M.ot_ev_flush(g)
    lauf441(g, code, s)
    ck(s["life"] == 46, "Teysa: eigener Sterbe-Auslöser zweimal", s["life"])
    code, g, s, h, cs = dau441()
    y = mk_(g, 0, "Leihe 441", "Sorcery", "{W}", "You gain 3 life. Put Leihe 441 on the bottom of its owner's library.", "lib")
    h["z"]["lib"].remove(y["id"])
    h["z"]["lib"].insert(0, y["id"])
    y["botspell"] = {"kind": "spell", "by": 1}
    r_ = M.ot_bot_next(g, 1)
    ck(r_ and r_[0] == "botfx" and r_[1].get("id") == y["id"], "geliehener Zauber unter fremder Bibliothek wird noch ausgeführt", r_)
    LEG = ("Narset 441", "Legendary Planeswalker — Narset", "+1: Draw a card.", "")
    code, g, s, h, cs = dau441(LEG, LEG)
    cs[0]["cnt"], cs[1]["cnt"] = 1, 4
    M.ot_ev_flush(g)
    ck(cs[1]["id"] in s["z"]["bf"] and cs[0]["id"] in s["z"]["gy"], "Legendenregel: das Exemplar mit mehr Marken bleibt")
    code, g, s, h, cs = dau441(LEG, LEG, ("Mirror Gallery", "Artifact", "The “legend rule” doesn't apply."))
    M.ot_ev_flush(g)
    ck(len(s["z"]["bf"]) == 3, "Mirror Gallery: beide bleiben")


# ---- Version 440: Boni und Schlüsselwörter durch andere Karten
with M.OT_LOCK:
    def lord440(name, typ, satz, pt="2/2", wer=1, **feld):
        """Computer (Platz 1) mit der Karte; auf Platz wer liegt ein „Wicht“ (Goblin 2/2) -> (g, Karte, Wicht)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        for s in g["seats"]:
            for z in ("hand", "bf", "gy"):
                s["z"][z][:] = []
        c = mk_(g, 1, name, typ, "{2}{R}", satz, "bf", pt)
        c["etb"] = -5
        c.update(feld)
        y = mk_(g, wer, "Wicht 440", "Creature — Goblin Warrior", "{1}{R}", "", "bf", "2/2")
        return g, c, y
    for n_, s_, soll_, wer_ in (("Goblin Chieftain", "Haste\nOther Goblin creatures you control get +1/+1 and have haste.", (3, 3), 1),
                                ("Goblin King", "Other Goblins get +1/+1 and have mountainwalk.", (3, 3), 0),
                                ("Elesh Norn, Grand Cenobite", "Vigilance\nOther creatures you control get +2/+2.\nCreatures your opponents control get -2/-2.", (4, 4), 1),
                                ("Elesh Norn, Grand Cenobite", "Vigilance\nOther creatures you control get +2/+2.\nCreatures your opponents control get -2/-2.", (0, 0), 0),
                                ("Glorious Anthem", "Creatures you control get +1/+1.", (3, 3), 1),
                                ("Glorious Anthem", "Creatures you control get +1/+1.", (2, 2), 0),
                                ("Dictate of Heliod", "Flash\nCreatures you control get +2/+2.", (4, 4), 1),
                                ("Bad Moon", "Black creatures get +1/+1.", (2, 2), 1),
                                ("Orcish Oriflamme", "Attacking creatures you control get +1/+0.", (2, 2), 1)):
        g, c, y = lord440(n_, "Creature — Goblin" if "Goblin" in n_ else "Enchantment", s_, wer=wer_)
        ck(tuple(M.ot_bot_pt(g, y)) == soll_, f"{n_}: Wicht auf Platz {wer_} ist {soll_}", M.ot_bot_pt(g, y))
    g, c, y = lord440("Goblin Chieftain", "Creature — Goblin", "Haste\nOther Goblin creatures you control get +1/+1 and have haste.")
    ck(tuple(M.ot_bot_pt(g, c)) == (2, 2), "Chieftain stärkt sich nicht selbst")
    ck(M.ot_bot_has(g, y, "Haste") and not M.ot_bot_has(g, y, "Flying"), "… verleiht Eile, sonst nichts")
    g, c, y = lord440("Door of Destinies", "Artifact", "Creatures you control of the chosen type get +1/+1 for each charge counter on this artifact.", chosen="Goblin")
    ck(tuple(M.ot_bot_pt(g, y)) == (2, 2), "Door of Destinies ohne Marke: kein Bonus", M.ot_bot_pt(g, y))
    c["nc"] = {"charge": 3}
    ck(tuple(M.ot_bot_pt(g, y)) == (5, 5), "… mit drei Marken +3/+3", M.ot_bot_pt(g, y))
    c["chosen"] = "Elf"
    ck(tuple(M.ot_bot_pt(g, y)) == (2, 2), "… anderer Typ: kein Bonus")
    for n_, s_, kw_, wer_, soll_ in (("Rising of the Day", "Creatures you control have haste.", "Haste", 1, True), ("Rising of the Day", "Creatures you control have haste.", "Haste", 0, False),
                                     ("Concordant Crossroads", "All creatures have haste.", "Haste", 0, True), ("Asceticism", "Creatures you control have hexproof.", "Hexproof", 1, True),
                                     ("Akroma's Memorial", "Creatures you control have flying, first strike, vigilance, trample, haste, and protection from black and from red.", "Trample", 1, True),
                                     ("Teysa Karlov", "Creature tokens you control have vigilance and lifelink.", "Lifelink", 1, False),
                                     ("Abzan Falconer", "Each creature you control with a +1/+1 counter on it has flying.", "Flying", 1, False),
                                     ("Saryth", "Other tapped creatures you control have deathtouch.\nOther untapped creatures you control have hexproof.", "Hexproof", 1, True),
                                     ("Saryth", "Other tapped creatures you control have deathtouch.\nOther untapped creatures you control have hexproof.", "Deathtouch", 1, False)):
        g, c, y = lord440(n_, "Enchantment", s_, wer=wer_)
        ck(bool(M.ot_bot_has(g, y, kw_)) == soll_, f"{n_}: {kw_} auf Platz {wer_}: {soll_}")
    ck(M.ot_prot_cols(*(lambda t: (t[0], t[2]))(lord440("Akroma's Memorial", "Artifact", "Creatures you control have flying, first strike, vigilance, trample, haste, and protection from black and from red."))) == {"B", "R"}, "… mit Schutz vor Schwarz und Rot")
    g, c, y = lord440("Abzan Falconer", "Creature — Bird", "Each creature you control with a +1/+1 counter on it has flying.")
    y["cnt"] = 1
    ck(M.ot_bot_has(g, y, "Flying"), "Abzan Falconer: mit Marke fliegt der Wicht")
    g, c, y = lord440("Anger", "Creature — Incarnation", "Haste\nAs long as this card is in your graveyard and you control a Mountain, creatures you control have haste.")
    ck(not M.ot_bot_has(g, y, "Haste"), "Anger im Spiel: keine Eile")
    M.ot_move(g, 1, c, "bf", "gy")
    ck(not M.ot_bot_has(g, y, "Haste"), "Anger im Friedhof ohne Gebirge: keine Eile")
    mk_(g, 1, "Mountain", "Basic Land — Mountain", "", "", "bf")
    ck(M.ot_bot_has(g, y, "Haste"), "… mit Gebirge: Eile")
    g, c, y = lord440("Tetsuko", "Creature — Human", "Creatures you control with power or toughness 1 or less can't be blocked.")
    b_ = mk_(g, 0, "Mauer 440", "Creature — Wall", "{W}", "", "bf", "3/3")
    ck(M.ot_evade_ok(g, b_, y), "Tetsuko: Stärke 2 bleibt blockbar")
    y["cnt"] = -1
    ck(not M.ot_evade_ok(g, b_, y), "… Stärke 1 ist nicht blockbar")
    g, c, y = lord440("Delney", "Creature — Human", "Creatures you control with power 2 or less can't be blocked by creatures with power 3 or greater.")
    b_, k_ = mk_(g, 0, "Mauer 440", "Creature — Wall", "{W}", "", "bf", "3/3"), mk_(g, 0, "Zwerg 440", "Creature — Dwarf", "{W}", "", "bf", "1/1")
    ck(not M.ot_evade_ok(g, b_, y) and M.ot_evade_ok(g, k_, y), "Delney: nur kleine Kreaturen dürfen blocken")
    # Götter und Hingabe
    code, g = setup(["Forest"])
    g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
    s = g["seats"][1]
    s["z"]["bf"][:] = []
    h_ = mk_(g, 1, "Heliod 440", "Legendary Enchantment Creature — God", "{2}{W}", "Indestructible\nAs long as your devotion to white is less than five, Heliod isn't a creature.", "hand", "5/5")
    M.ot_move(g, 1, h_, "hand", "bf")
    ck("Creature" not in h_["t"] and h_["t"] == "Legendary Enchantment", "Gott mit Hingabe 1 ist keine Kreatur", h_["t"])
    w_ = mk_(g, 1, "Ritter 440", "Creature — Knight", "{W}{W}{W}{W}", "", "hand", "2/2")
    M.ot_move(g, 1, w_, "hand", "bf")
    ck("Creature" in h_["t"], "… mit Hingabe 5 schon", h_["t"])
    M.ot_move(g, 1, w_, "bf", "gy")
    ck("Creature" not in h_["t"], "… und danach wieder nicht")
    M.ot_move(g, 1, h_, "bf", "gy")
    ck("Creature — God" in h_["t"] and not h_.get("gott"), "Im Friedhof ist sie eine Kreaturenkarte", h_["t"])
    # Widerstand 0
    g, c, y = lord440("Elesh Norn, Grand Cenobite", "Creature — Praetor", "Vigilance\nOther creatures you control get +2/+2.\nCreatures your opponents control get -2/-2.", wer=0)
    M.ot_ev_flush(g)
    ck(y["id"] in g["seats"][0]["z"]["gy"] and "Widerstandskraft 0" in g["log"][-1][2], "Elesh Norn: der gegnerische Wicht stirbt", g["log"][-1][2])
    ck(c["id"] in g["seats"][1]["z"]["bf"], "… Elesh Norn bleibt")
    # Tempo
    code, g = setup(["Forest"])
    g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
    s = g["seats"][1]
    s["z"]["bf"][:] = []
    r_ = mk_(g, 1, "Raceway 440", "Land", "", "Start your engines!\n{T}: Add {C}.\nMax speed — {T}: Add {C}{C}.", "bf")
    b_ = mk_(g, 1, "Raser 440", "Creature — Pilot", "{R}", "Start your engines!\nMax speed — This creature gets +1/+1 and has menace.", "bf", "2/2")
    M.ot_ev_flush(g)
    ck(s.get("tempo") == 1 and max(n_ for n_, _ in M.ot_bot_mana(g, r_)) == 1, "Tempo beginnt bei 1, Raceway gibt ein Mana", (s.get("tempo"), M.ot_bot_mana(g, r_)))
    M.ot_ev_flush(g)
    ck(s["tempo"] == 1, "… ohne Lebensverlust kein Zuwachs")
    for n_ in (2, 3, 4):
        g["tn"] = g.get("tn", 0) + 1
        M.ot_lose(g["seats"][0], 1)
        M.ot_ev_flush(g)
        M.ot_lose(g["seats"][0], 1)
        M.ot_ev_flush(g)
        ck(s["tempo"] == n_, f"… Tempo {n_}, nur einmal je Zug", s["tempo"])
        if n_ == 3:
            ck(tuple(M.ot_bot_pt(g, b_)) == (2, 2) and not M.ot_bot_has(g, b_, "Menace"), "… bei Tempo 3 noch kein Höchsttempo")
    ck(max(n_ for n_, _ in M.ot_bot_mana(g, r_)) == 2 and tuple(M.ot_bot_pt(g, b_)) == (3, 3) and M.ot_bot_has(g, b_, "Menace"), "Höchsttempo: zwei Mana, +1/+1 und Bedrohlich", (M.ot_bot_mana(g, r_), M.ot_bot_pt(g, b_)))


# ---- Version 439: Karten von oben auf der Bibliothek spielen
with M.OT_LOCK:
    def oben439(name, typ, satz, oben, wald=6, bf=(), pt="2/4", **feld):
        """Computer (Platz 1) mit der Karte, sechs Wäldern und „oben“ auf der Bibliothek -> (g, s, Karte, oberste, nächste Aktion)."""
        code, g = setup(["Forest"])
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        s = g["seats"][1]
        s["bot_land"] = None
        for z in ("hand", "bf"):
            s["z"][z][:] = []
        for _ in range(wald):
            mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "bf")["etb"] = -5
        c = mk_(g, 1, name, typ, "{2}{G}", satz, "bf", pt)
        c["etb"] = -5
        c.update(feld)
        for n_, t_, p_ in bf:
            mk_(g, 1, n_, t_, "{1}{G}", "", "bf", p_)["etb"] = -5
        y = mk_(g, 1, oben[0], oben[1], oben[2], oben[3] if len(oben) > 3 else "", "lib", oben[4] if len(oben) > 4 else "2/2")
        s["z"]["lib"].remove(y["id"])
        s["z"]["lib"].append(y["id"])
        return code, g, s, c, y
    LAND439, TIER439, DING439 = ("Island", "Basic Land — Island", ""), ("Tier 439", "Creature — Bear", "{1}{G}"), ("Ding 439", "Artifact", "{2}")
    SATZ_L = "Play with the top card of your library revealed.\nYou may play lands from the top of your library."
    code, g, s, c, y = oben439("Courser of Kruphix", "Enchantment Creature — Centaur", SATZ_L, LAND439)
    a_ = M.ot_bot_next(g, 1)
    ck(a_ and a_[0] == "play" and a_[1]["id"] == y["id"], "Courser: Land von oben gespielt", a_)
    r_ = M.ot_act(code, s["client"], "play", a_[1], s["uid"], None)
    ck(y["id"] in s["z"]["bf"] and "aus der Bibliothek" in " ".join(l_[2] for l_ in g["log"][-4:]), "… liegt im Spiel", (r_ or {}).get("error"))
    code, g, s, c, y = oben439("Courser of Kruphix", "Enchantment Creature — Centaur", SATZ_L, TIER439)
    ck(M.ot_oben_karte(g, 1) is None, "Courser: keine Zauber von oben")
    FALL439 = [
        ("Mystic Forge", "Artifact", "You may cast artifact spells and colorless spells from the top of your library.", DING439, True),
        ("Mystic Forge", "Artifact", "You may cast artifact spells and colorless spells from the top of your library.", TIER439, False),
        ("Vizier of the Menagerie", "Creature — Snake Cleric", "You may cast creature spells from the top of your library.", TIER439, True),
        ("Vizier of the Menagerie", "Creature — Snake Cleric", "You may cast creature spells from the top of your library.", DING439, False),
        ("Thundermane Dragon", "Creature — Dragon", "You may cast creature spells with power 4 or greater from the top of your library. If you cast a creature spell this way, it gains haste until end of turn.", TIER439, False),
        ("Thundermane Dragon", "Creature — Dragon", "You may cast creature spells with power 4 or greater from the top of your library. If you cast a creature spell this way, it gains haste until end of turn.", ("Riese 439", "Creature — Giant", "{3}{G}", "", "5/5"), True),
        ("Glarb, Calamity's Augur", "Legendary Creature — Frog", "You may play lands and cast spells with mana value 4 or greater from the top of your library.", TIER439, False),
        ("Glarb, Calamity's Augur", "Legendary Creature — Frog", "You may play lands and cast spells with mana value 4 or greater from the top of your library.", LAND439, True),
        ("Sigarda, Font of Blessings", "Legendary Creature — Angel", "You may cast Angel spells and Human spells from the top of your library.", ("Mensch 439", "Creature — Human", "{1}{G}"), True),
        ("Nalia de'Arnise", "Legendary Creature — Human", "You may cast Cleric, Rogue, Warrior, and Wizard spells from the top of your library.", ("Dieb 439", "Creature — Rogue", "{1}{G}"), True),
        ("Crystal Skull, Isu Spyglass", "Legendary Artifact", "You may play historic lands and cast historic spells from the top of your library.", LAND439, False),
        ("Crystal Skull, Isu Spyglass", "Legendary Artifact", "You may play historic lands and cast historic spells from the top of your library.", DING439, True),
        ("Future Sight", "Enchantment", "You may play lands and cast spells from the top of your library.", TIER439, True),
        ("Errant and Giada", "Legendary Creature — Human", "You may cast spells with flash or flying from the top of your library.", ("Vogel 439", "Creature — Bird", "{1}{G}", "Flying"), True),
        ("Errant and Giada", "Legendary Creature — Human", "You may cast spells with flash or flying from the top of your library.", TIER439, False),
        ("The Reality Chip", "Legendary Artifact Creature — Equipment", "As long as The Reality Chip is attached to a creature, you may play lands and cast spells from the top of your library.", TIER439, False),
        ("Fortune Teller's Talent", "Enchantment", "As long as you've cast a spell this turn, you may play cards from the top of your library.", TIER439, False),
        ("Into the Pit", "Enchantment", "You may cast spells from the top of your library by sacrificing a nonland permanent in addition to paying their other costs.", TIER439, False),
        ("Case of the Locked Hothouse", "Enchantment — Case", "Solved — You may look at the top card of your library any time, and you may play lands and cast creature and enchantment spells from the top of your library.", TIER439, False),
        ("Radha, Heart of Keld", "Legendary Creature — Elf", "You may look at the top card of your library any time, and you may play lands from the top of your library.", LAND439, True),
    ]
    for n_, t_, x_, o_, soll_ in FALL439:
        code, g, s, c, y = oben439(n_, t_, x_, o_)
        ck(bool(M.ot_oben_recht(g, 1, y)) == soll_, f"{n_}: {o_[0]} {'erlaubt' if soll_ else 'nicht erlaubt'}")
    code, g, s, c, y = oben439("Realmwalker", "Creature — Shapeshifter", "You may cast creature spells of the chosen type from the top of your library.", TIER439, chosen="Bear")
    ck(M.ot_oben_recht(g, 1, y), "Realmwalker: gewählter Typ")
    c["chosen"] = "Elf"
    ck(not M.ot_oben_recht(g, 1, y), "… anderer Typ nicht")
    code, g, s, c, y = oben439("Augur of Autumn", "Creature — Human", "You may play lands from the top of your library.\nCoven — As long as you control three or more creatures with different powers, you may cast creature spells from the top of your library.", TIER439)
    vor_ = bool(M.ot_oben_recht(g, 1, y))
    for p_ in ("1/1", "3/3"):
        mk_(g, 1, "Wesen " + p_, "Creature — Bear", "{G}", "", "bf", p_)
    ck(not vor_ and M.ot_oben_recht(g, 1, y), "Augur of Autumn: erst mit Coven")
    code, g, s, c, y = oben439("Assemble the Players", "Enchantment", "Once each turn, you may cast a creature spell with power 2 or less from the top of your library.", TIER439)
    a_ = M.ot_bot_next(g, 1)
    ck(a_ and a_[0] == "play" and a_[1].get("oben") and len(a_[1]["pay"]) == 2, "Assemble the Players: Zauber mit Mana bezahlt", a_)
    M.ot_act(code, s["client"], "play", a_[1], s["uid"], None)
    y2_ = mk_(g, 1, *TIER439, "", "lib", "2/2")
    s["z"]["lib"].remove(y2_["id"])
    s["z"]["lib"].append(y2_["id"])
    ck(y["id"] not in s["z"]["lib"] and not M.ot_oben_recht(g, 1, y2_), "… nur einmal je Zug")
    ZIT_ = "You may play lands and cast spells from the top of your library. If you cast a spell this way, pay life equal to its mana value rather than pay its mana cost."
    code, g, s, c, y = oben439("Bolas's Citadel", "Legendary Artifact", ZIT_, ("Riese 439", "Creature — Giant", "{4}{R}", "", "5/5"), wald=0)
    a_ = M.ot_bot_next(g, 1)
    ck(a_ and a_[0] == "play" and not a_[1]["pay"], "Bolas's Citadel: ohne Mana", a_)
    M.ot_act(code, s["client"], "play", a_[1], s["uid"], None)
    ck(s["life"] == 35 and y["id"] not in s["z"]["lib"], "… 5 Leben bezahlt", s["life"])
    code, g, s, c, y = oben439("Bolas's Citadel", "Legendary Artifact", ZIT_, ("Riese 439", "Creature — Giant", "{4}{R}", "", "5/5"), wald=0)
    s["life"] = 9
    a_ = M.ot_bot_next(g, 1)
    ck(not a_ or a_[0] != "play", "… bei wenig Leben nicht", a_)
    code, g, s, c, y = oben439("Gwenom, Remorseless", "Legendary Creature — Symbiote", "", TIER439)
    M.ot_tfe(g, 1, c, "Ausl obengwenom.")
    ck((M.ot_oben_recht(g, 1, y) or {}).get("leben"), "Gwenom: bis Zugende gegen Leben")


# ---- Version 438: knifflige beliebte Karten
with M.OT_LOCK:
    def k438(name, satz, typ="Legendary Creature — Human", **kw):
        g, s, c, l_ = karte436(name, typ, satz, **kw)
        ck(not any("selbst" in x_ for x_ in l_), f"{name}: verstanden", l_)
        return g, s, c, l_
    TIER = lambda n_, sa_=1, typ_="Creature — Bear": (sa_, n_, typ_)
    g, s, c, l_ = k438("Kuja, Genome Sorcerer", 'create a tapped 0/1 black Wizard creature token with "Whenever you cast a noncreature spell, this token deals 1 damage to each opponent." Then if you control four or more Wizards, transform Kuja.')
    ck(zahl_(g, 1, "Black Wizard") == 1, "… Zauberer getappt", l_)
    g, s, c, l_ = k438("Eluge, the Shoreless Sea", "put a flood counter on target land. It's an Island in addition to its other types for as long as it has a flood counter on it.", mit=[("Forest", "Basic Land — Forest", None)])
    ck(any("Island" in g["cards"][x_]["t"] and "Forest" in g["cards"][x_]["t"] for x_ in s["z"]["bf"]), "… Wald ist auch Insel", l_)
    g, s, c, l_ = k438("Bumi, Unleashed", "untap all lands you control. After this phase, there is an additional combat phase. Only land creatures can attack during that combat phase.", mit=[("Waldwesen", "Land Creature — Forest Elemental", "3/3")] + B436)
    ck((s.get("xcombat") or {}).get("bumi"), "… Zusatzkampf für Länder", s.get("xcombat"))
    s["nurland"] = g["tn"]
    ck([y["n"] for y in M.ot_bot_attackers(g, 1)] == ["Waldwesen"], "… nur die Landkreatur darf angreifen", [y["n"] for y in M.ot_bot_attackers(g, 1)])
    g, s, c, l_ = k438("The Second Doctor", "each player may draw a card. Each opponent who does can't attack you or permanents you control during their next turn.")
    ck(any(p_["to"] == 0 for p_ in g["prompts"]), "… der Mensch wird gefragt", l_)
    g, s, c, l_ = k438("Triple Triad", "each player exiles the top card of their library. Until end of turn, you may play the card you own exiled this way and each other card exiled this way with lesser mana value than it without paying their mana costs.", typ="Enchantment", lib=[("Tier 438", "Creature — Bear")])
    ck(zahl_(g, 1, "Tier 438") == 1, "… eigene Karte kostenlos gewirkt", l_)
    g, s, c, l_ = k438("Olivia, Crimson Bride", 'return target creature card from your graveyard to the battlefield tapped and attacking. It gains "When you don\'t control a legendary Vampire, exile this creature."', typ="Legendary Creature — Vampire Noble", gy=[TIER("Tier 438")])
    y_ = next(y for y in g["cards"].values() if y["n"] == "Tier 438")
    ck(y_["id"] in s["z"]["bf"], "… Kreatur ist zurück", l_)
    M.ot_bt_olivia(g)
    da_ = y_["id"] in s["z"]["bf"]
    M.ot_move(g, 1, c, "bf", "gy")
    M.ot_schwellen(g, 1)
    ck(da_ and y_["id"] in s["z"]["ex"], "… ohne legendären Vampir geht sie ins Exil")
    g, s, c, l_ = k438("Narset, Enlightened Exile", "exile target noncreature, nonland card with mana value less than Narset's power from a graveyard and copy it. You may cast the copy without paying its mana cost.", gy=[(0, "Ding 438", "Artifact")])
    ck(M.ot_bot_pt(g, c)[0] <= 2 or zahl_(g, 1, "Ding 438") == 1, "… Kopie aus fremdem Friedhof", l_)
    g, s, c, l_ = k438("The Mycotyrant", 'create X 1/1 black Fungus creature tokens with "This token can\'t block," where X is the number of times you descended this turn.')
    for n_ in ("Tier A", "Tier B"):
        M.ot_move(g, 1, mk_(g, 1, n_, "Creature — Bear", "{1}{G}", "", "bf", "2/2"), "bf", "gy")
    M.ot_tfe(g, 1, c, "Ausl btpilz.")
    ck(zahl_(g, 1, "Fungus") == 2, "… zwei Pilze", zahl_(g, 1, "Fungus"))
    g, s, c, l_ = k438("The Tenth Doctor", "exile cards from the top of your library until you exile a nonland card. Put three time counters on it. If it doesn't have suspend, it gains suspend.", lib=[("Tier 438", "Creature — Bear")])
    ck(any((g["cards"][x_].get("nc") or {}).get("time") == 3 for x_ in s["z"]["ex"]), "… drei Zeitmarken", l_)
    g, s, c, l_ = k438("Iron Mastiff", "roll a d20 for each player being attacked and ignore all but the highest roll.", typ="Artifact Creature — Dog")
    ck(s["life"] + g["seats"][0]["life"] < 80, "… Schaden an einen Spieler", l_)
    g, s, c, l_ = k438("Arna Kennerüd, Skycaptain", "double the number of each kind of counter on it. Then for each nontoken permanent attached to it, create a token that's a copy of that permanent attached to that creature.", mit=[("Schwert 438", "Artifact — Equipment", None)])
    c["cnt"] = 2
    next(y for y in g["cards"].values() if y["n"] == "Schwert 438")["att"] = c["id"]
    M.ot_tfe(g, 1, c, "Ausl btarna.", it=c)
    ck(c["cnt"] == 4 and sum(y.get("att") == c["id"] for y in g["cards"].values()) == 2, "… Marken und Ausrüstung verdoppelt", [c["cnt"]])
    g, s, c, l_ = k438("Kain, Traitorous Dragoon", "that player gains control of Kain. If they do, you draw that many cards, create that many tapped Treasure tokens, then lose that much life.", n=2)
    ck(c["id"] in g["seats"][0]["z"]["bf"] and len(s["z"]["hand"]) == 2 and zahl_(g, 1, "Treasure") == 2 and s["life"] == 38, "… Gegner bekommt Kain, 2 Karten, 2 Schätze", [len(s["z"]["hand"]), zahl_(g, 1, "Treasure"), s["life"]])
    g, s, c, l_ = k438("Puca's Mischief", "you may exchange control of target nonland permanent you control and target nonland permanent an opponent controls with equal or lesser mana value.", typ="Enchantment", mit=[("Zwerg", "Creature — Dwarf", "1/1")], feind=[("Riese", "Creature — Giant", "8/8")])
    ck(zahl_(g, 1, "Riese") == 1 and zahl_(g, 0, "Zwerg") == 1, "… Zwerg gegen Riese getauscht", l_)
    g, s, c, l_ = k438("Vaevictis Asmadi, the Dire", "for each player, choose target permanent that player controls. Those players sacrifice those permanents. Each player who sacrificed a permanent this way reveals the top card of their library, then puts it onto the battlefield if it's a permanent card.", mit=B436[:1], feind=B436[1:], lib=[("Tier 438", "Creature — Bear")])
    ck(zahl_(g, 1, "Tier 438") == 1 and zahl_(g, 0, "Wolf 436") == 0, "… beide opfern, eigene Karte kommt ins Spiel", l_)
    g, s, c, l_ = k438("Livaan, Cultist of Tiamat", "target creature gets +X/+0 until end of turn, where X is that spell's mana value.", zauber={"id": "x", "n": "Spruch", "t": "Sorcery", "m": "{3}{U}"})
    ck((c.get("eot") or {}).get("p") == 4, "… +4/+0", l_)
    g, s, c, l_ = k438("Sensational Spider-Man", "tap target creature defending player controls and put a stun counter on it. Then you may remove up to three stun counters from among all permanents. Draw cards equal to the number of stun counters removed this way.", feind=B436[:1])
    ck(any(g["cards"][x_]["tap"] and g["cards"][x_].get("nountap") for x_ in g["seats"][0]["z"]["bf"]), "… getappt und betäubt", l_)
    g, s, c, l_ = k438("Disa the Restless", "create a Tarmogoyf token.")
    ck(zahl_(g, 1, "Tarmogoyf") == 1, "… Tarmogoyf", l_)
    g, s, c, l_ = k438("Karona, False God", "creatures of the creature type of your choice get +3/+3 until end of turn.", mit=B436 + [("Bär 437", "Creature — Bear", "2/2")])
    ck(sum((y.get("eot") or {}).get("p") == 3 for y in g["cards"].values()) == 2, "… beide Bären +3/+3", l_)
    g, s, c, l_ = k438("Tatsunari, Toad Rider", 'if you don\'t control a creature named Keimi, create Keimi, a legendary 3/3 black and green Frog creature token with "Whenever you cast an enchantment spell, each opponent loses 1 life and you gain 1 life."')
    M.ot_tfe(g, 1, c, "Ausl btkeimi.")
    ck(zahl_(g, 1, "Keimi") == 1, "… nur ein Keimi", zahl_(g, 1, "Keimi"))
    g, s, c, l_ = k438("Embodiment of Insight", "you may have target land you control become a 3/3 Elemental creature with haste until end of turn. It's still a land.", typ="Creature — Elemental")
    g, s, c, l_ = k438("The Animus", "exile up to one target legendary creature card from a graveyard with a memory counter on it.", typ="Legendary Artifact", gy=[(0, "Held 438", "Legendary Creature — Human")])
    ck(len(M.ot_ev_exvon(g, c)) == 1, "… Karte bleibt mit dem Animus verbunden", l_)
    g, s, c, l_ = k438("Sen Triplets", "choose target opponent. This turn, that player can't cast spells or activate abilities and plays with their hand revealed. You may play lands and cast spells from that player's hand this turn.")
    g, s, c, l_ = k438("Firion, Wild Rose Warrior", 'create a token that\'s a copy of it, except it has "This Equipment\'s equip abilities cost {2} less to activate." Sacrifice that token at the beginning of the next upkeep.')
    y_ = mk_(g, 1, "Schwert 438", "Artifact — Equipment", "{1}", "", "bf")
    M.ot_tfe(g, 1, c, "Ausl btfirion.", it=y_)
    n_ = zahl_(g, 1, "Schwert 438")
    M.ot_bt_opfern(g)
    ck(n_ == 2 and zahl_(g, 1, "Schwert 438") == 1, "… Kopie da, danach geopfert", n_)
    g, s, c, l_ = k438("Mog, Moogle Warrior", "each player may discard a card. Each player who discarded a card this way draws a card. If a creature card was discarded this way, you create a 1/2 white Moogle creature token with lifelink. Then if a noncreature card was discarded this way, put a +1/+1 counter on each Moogle you control.")
    y_ = mk_(g, 1, "Tier 438", "Creature — Bear", "{1}{G}", "", "hand", "2/2")
    M.ot_tfe(g, 1, c, "Ausl btmog.")
    ck(y_["id"] in s["z"]["gy"] and zahl_(g, 1, "Moogle") == 2 and len(s["z"]["hand"]) == 1, "… Kreatur abgeworfen, Moogle und Karte", [zahl_(g, 1, "Moogle"), len(s["z"]["hand"])])
    g, s, c, l_ = k438("Commander Liara Portyr", "spells you cast from exile this turn cost {X} less to cast, where X is the number of players being attacked. Exile the top X cards of your library. Until end of turn, you may cast spells from among those exiled cards.", lib=[TIER("Tier 438")[1:]])
    y_ = next(y for y in g["cards"].values() if y["n"] == "Tier 438")
    ck(y_["id"] in s["z"]["ex"] and M.ot_cost_less(g, 1, y_) == 1, "… Karte im Exil, 1 Mana billiger", l_)
    g, s, c, l_ = k438("Coveted Falcon", "target opponent gains control of any number of target permanents you control. Draw a card for each one they gained control of this way.")
    g, s, c, l_ = k438("Rocco, Street Chef", "you put a +1/+1 counter on target creature and create a Food token.")
    ck(c["cnt"] == 1 and zahl_(g, 1, "Food") == 1, "… Marke und Food", l_)


# ---- Version 437: weitere beliebte Karten
with M.OT_LOCK:
    OK437 = lambda l: not any("selbst" in x_ for x_ in l)
    def leise437(name, typ, satz, **kw):
        g, s, c, l_ = karte436(name, typ, satz, **kw)
        ck(OK437(l_), f"{name}: verstanden", l_)
        return g, s, c, l_
    g, s, c, l_ = leise437("Dancing from Dark to Dawn", "Enchantment", "put X +1/+1 counters on target creature you control, where X is that spell's mana value.", mit=B436, zauber={"id": "x", "n": "Spruch", "t": "Sorcery", "m": "{3}{U}"})
    ck(sum(y["cnt"] for y in g["cards"].values()) == 4, "… vier Marken", l_)
    g, s, c, l_ = leise437("The Infamous Cruelclaw", "Legendary Creature — Weasel", "exile cards from the top of your library until you exile a nonland card. You may cast that card by discarding a card rather than paying its mana cost.", lib=[("Tier 437", "Creature — Bear"), ("Wald 437", "Land")])
    ck(zahl_(g, 1, "Tier 437") == 0 and sum("437" in g["cards"][x_]["n"] for x_ in s["z"]["ex"]) == 2, "… ohne Handkarte bleibt die Karte im Exil", [g["cards"][x_]["n"] for x_ in s["z"]["ex"]])
    g, s, c, l_ = leise437("Grand Warlord Radha", "Legendary Creature — Elf", "add that much mana in any combination of {R} and/or {G}. Until end of turn, you don't lose this mana as steps and phases end.")
    ck(sum((s.get("pool") or {}).values()) >= 1, "… Mana", l_)
    g, s, c, l_ = leise437("Sauron, the Necromancer", "Legendary Creature — Avatar", "exile target creature card from your graveyard. Create a tapped and attacking token that's a copy of that card, except it's a 3/3 black Wraith with menace. At the beginning of the next end step, exile that token unless Sauron is your Ring-bearer.", gy=[(1, "Tier 437", "Creature — Bear")])
    ck(zahl_(g, 1, "Tier 437") == 1 and any(g["cards"][x_]["n"] == "Tier 437" for x_ in s["z"]["ex"]), "… Kopie im Spiel, Karte im Exil", l_)
    g, s, c, l_ = leise437("The Speed Demon", "Legendary Creature — Demon", "you draw X cards and lose X life, where X is your speed.")
    ck(len(s["z"]["hand"]) == 1 and s["life"] == 39, "… Tempo 1", [len(s["z"]["hand"]), s["life"]])
    g["seats"][0].setdefault("turnst", {})
    g, s, c, l_ = leise437("Combustion Man", "Legendary Creature — Human", "destroy target permanent unless its controller has Combustion Man deal damage to them equal to his power.", feind=[("Ziel 437", "Creature — Ogre", "5/5")])
    pr_ = [p_ for p_ in g["prompts"] if p_["to"] == 0]
    ck(pr_ and any("wird zerstört" in o_ for o_ in pr_[-1]["opts"]), "… der Mensch wählt", l_)
    g, s, c, l_ = leise437("Drana, the Last Bloodchief", "Legendary Creature — Vampire", "defending player chooses a nonlegendary creature card in your graveyard. You return that card to the battlefield with an additional +1/+1 counter on it. The creature is a Vampire in addition to its other types.", gy=[(1, "Tier 437", "Creature — Bear")])
    y_ = next(y for y in g["cards"].values() if y["n"] == "Tier 437")
    ck(y_["id"] in s["z"]["bf"] and y_["cnt"] == 1 and "Vampire" in y_["t"], "… zurück als Vampir", l_)
    g, s, c, l_ = leise437("Vaan, Street Thief", "Legendary Creature — Human", "exile the top card of that player's library. You may cast it. If you don't, create a Treasure token.")
    ck(len(g["seats"][0]["z"]["ex"]) == 1, "… Karte ins Exil", l_)
    g, s, c, l_ = leise437("Charitable Levy", "Enchantment", "put a collection counter on this enchantment. Then if there are three or more collection counters on it, sacrifice it. If you do, draw a card, then you may search your library for a Plains card, put it onto the battlefield tapped, then shuffle.")
    M.ot_tfe(g, 1, c, "Ausl bsabgabe."), M.ot_tfe(g, 1, c, "Ausl bsabgabe.")
    ck(c["id"] in s["z"]["gy"] and len(s["z"]["hand"]) == 1, "… nach drei Marken geopfert, Karte gezogen", len(s["z"]["hand"]))
    g, s, c, l_ = leise437("Sin Prodder", "Creature — Devil", "reveal the top card of your library. Any opponent may have you put that card into your graveyard. If a player does, this creature deals damage to that player equal to that card's mana value. Otherwise, put that card into your hand.")
    pr_ = [p_ for p_ in g["prompts"] if p_["to"] == 0]
    ck(pr_ and len(pr_[-1]["opts"]) == 2, "… der Gegner wählt", l_)
    g, s, c, l_ = leise437("Mistbreath Elder", "Creature — Frog", "return another creature you control to its owner's hand. If you do, put a +1/+1 counter on this creature. Otherwise, you may return this creature to its owner's hand.", mit=B436)
    ck(c["id"] in s["z"]["bf"], "… bleibt liegen", l_)
    g, s, c, l_ = leise437("Goblin Traprunner", "Creature — Goblin", "flip three coins. For each flip you win, create a 1/1 red Goblin creature token that's tapped and attacking.")
    ck(any("Münzen" in x_ for x_ in l_), "… Münzwurf im Protokoll", l_)
    g, s, c, l_ = leise437("Parker Luck", "Enchantment", "two target players each reveal the top card of their library. They each lose life equal to the mana value of the card revealed by the other player. Then they each put the card they revealed into their hand.")
    ck(len(s["z"]["hand"]) == 1 and len(g["seats"][0]["z"]["hand"]) == 1, "… beide nehmen ihre Karte", l_)
    g, s, c, l_ = leise437("Acererak the Archlich", "Legendary Creature — Zombie Wizard", "for each opponent, you create a 2/2 black Zombie creature token unless that player sacrifices a creature of their choice.")
    ck(zahl_(g, 1, "Zombie") == 1, "… ohne Kreatur beim Gegner ein Zombie", l_)
    g, s, c, l_ = leise437("Eternity Vessel", "Artifact", "you may have your life total become the number of charge counters on this artifact.")
    c.setdefault("nc", {})["charge"] = 50
    M.ot_tfe(g, 1, c, "Ausl bsgefaess.")
    ck(s["life"] == 50, "… 50 Leben", s["life"])
    g, s, c, l_ = leise437("Draco", "Artifact Creature — Dragon", "sacrifice this creature unless you pay {10}. This cost is reduced by {2} for each basic land type among lands you control.")
    ck(c["id"] in s["z"]["gy"], "… ohne Mana geopfert", l_)
    g, s, c, l_ = leise437("Mirko Vosk, Mind Drinker", "Legendary Creature — Vampire", "that player reveals cards from the top of their library until they reveal four land cards, then puts those cards into their graveyard.")
    ck(sum(bool(M.ot_tfland(g["cards"][x_])) for x_ in g["seats"][0]["z"]["gy"]) in range(0, 5) and len(g["seats"][0]["z"]["gy"]) > 0, "… mahlt bis vier Länder", l_)
    g, s, c, l_ = leise437("Smoldering Egg", "Creature — Dragon Egg", "put a number of ember counters on this creature equal to the amount of mana spent to cast that spell. Then if this creature has seven or more ember counters on it, remove them and transform this creature.", zauber={"id": "x", "n": "Spruch", "t": "Sorcery", "m": "{3}{U}"})
    ck((c.get("nc") or {}).get("ember") == 4, "… vier Glutmarken", c.get("nc"))
    g, s, c, l_ = leise437("Niv-Mizzet, Guildpact", "Legendary Creature — Dragon", "it deals X damage to any target, target player draws X cards, and you gain X life, where X is the number of different color pairs among permanents you control that are exactly two colors.")
    g, s, c, l_ = leise437("Necron Monolith", "Artifact — Vehicle", "mill three cards. For each creature card milled this way, create a 2/2 black Necron Warrior artifact creature token.", lib=[("Tier 437", "Creature — Bear")] * 2 + [("Spruch 437", "Sorcery")])
    ck(zahl_(g, 1, "Necron Warrior") == 2, "… zwei Krieger", l_)
    g, s, c, l_ = leise437("Starlight Spectacular", "Enchantment", "choose creatures you control one at a time until each creature you control has been chosen. Each of those creatures gets +1/+1 until end of turn for each creature chosen before it.", mit=B436)
    ck(sorted((y.get("eot") or {}).get("p", 0) for y in g["cards"].values() if y["n"] in ("Bär 436", "Wolf 436")) == [0, 1], "… 0 und +1", l_)
    g, s, c, l_ = leise437("Dreadfeast Demon", "Creature — Demon", "sacrifice a non-Demon creature. If you do, create a token that's a copy of this creature.", mit=B436[:1])
    ck(zahl_(g, 1, "Dreadfeast") == 2 and zahl_(g, 1, "Bär 436") == 0, "… Bär geopfert, zweiter Dämon", l_)
    g, s, c, l_ = leise437("Gor Muldrak, Amphinologist", "Legendary Creature — Human", "each player who controls the fewest creatures creates a 4/3 blue Salamander Warrior creature token.", mit=B436)
    ck(zahl_(g, 0, "Salamander") == 1 and zahl_(g, 1, "Salamander") == 0, "… nur wer die wenigsten hat", l_)
    g, s, c, l_ = leise437("Thornbow Archer", "Creature — Elf Archer", "each opponent who doesn't control an Elf loses 1 life.")
    ck(g["seats"][0]["life"] == 39, "… 1 Leben", l_)
    g, s, c, l_ = leise437("Goblin Guide", "Creature — Goblin", "defending player reveals the top card of their library. If it's a land card, that player puts it into their hand.")
    g, s, c, l_ = leise437("Rakdos the Defiler", "Legendary Creature — Demon", "that player sacrifices half the non-Demon permanents they control of their choice, rounded up.", feind=[(f"Ding {i_}", "Artifact", None) for i_ in range(3)])
    ck(len(g["seats"][0]["z"]["bf"]) == 1, "… zwei von drei geopfert", l_)
    g, s, c, l_ = leise437("Korvold, Gleeful Glutton", "Legendary Creature — Dragon", "put X +1/+1 counters on Korvold and draw X cards, where X is the number of permanent types among cards in your graveyard.", gy=[(1, "Wald 437", "Land"), (1, "Tier 437", "Artifact Creature — Bear"), (1, "Spruch 437", "Sorcery")])
    ck(c["cnt"] == 3 and len(s["z"]["hand"]) == 3, "… drei Typen", [c["cnt"], len(s["z"]["hand"])])
    g, s, c, l_ = leise437("Torrent Elemental", "Creature — Elemental", "tap all creatures defending player controls.", feind=B436)
    ck(all(g["cards"][x_]["tap"] for x_ in g["seats"][0]["z"]["bf"]), "… alle getappt", l_)
    g, s, c, l_ = leise437("Ghastlord of Fugue", "Creature — Spirit", "that player reveals their hand. You choose a card from it. That player exiles that card.")
    g, s, c, l_ = leise437("Phage the Untouchable", "Legendary Creature — Avatar Minion", "if you didn't cast it from your hand, you lose the game.")
    ck(s.get("altlose") or s["conceded"], "… nicht aus der Hand gewirkt: Partie verloren", l_)
    g, s, c, l_ = leise437("Nahiri's Resolve", "Enchantment", "exile any number of nontoken artifacts and/or creatures you control. At the beginning of your next upkeep, return those cards to the battlefield under their owners' control.", mit=B436)
    y_ = next(y for y in g["cards"].values() if y["n"] == "Bär 436")
    M.ot_move(g, 1, y_, "bf", "ex")
    g["bsheim"] = [{"id": y_["id"], "j": 1}]
    M.ot_bs_heim(g, 1)
    ck(y_["id"] in s["z"]["bf"] and not g["bsheim"], "… Karte kehrt zurück")
    g, s, c, l_ = leise437("Luxurious Locomotive", "Artifact — Vehicle", "create a Treasure token for each creature that crewed it this turn. Do this only once each turn.", mit=B436)
    c["crewed"] = {"tn": g["tn"], "ids": [y["id"] for y in g["cards"].values() if y["n"] in ("Bär 436", "Wolf 436")]}
    M.ot_tfe(g, 1, c, "Ausl bslok.")
    ck(zahl_(g, 1, "Treasure") == 2, "… zwei Schätze für zwei Bemannende", zahl_(g, 1, "Treasure"))
    g, s, c, l_ = leise437("Lord Xander, the Collector", "Legendary Creature — Vampire", "target opponent sacrifices half the nonland permanents they control of their choice, rounded down.", feind=[(f"Ding {i_}", "Artifact", None) for i_ in range(3)])
    ck(len(g["seats"][0]["z"]["bf"]) == 2, "… eins von drei geopfert", l_)
    g, s, c, l_ = leise437("Omenpath Journey", "Enchantment", "search your library for up to five land cards that have different names, exile them, then shuffle.")
    M.ot_tfe(g, 1, c, "Ausl bsreise.")
    ck(sum(bool(M.ot_tfland(g["cards"][x_])) for x_ in s["z"]["bf"]) >= 1, "… ein Land davon kommt ins Spiel", l_)
    g, s, c, l_ = leise437("Headliner Scarlett", "Legendary Creature — Human", "creatures target player controls can't block this turn.", feind=B436)
    ck(all((g["cards"][x_].get("eot") or {}).get("noblk") for x_ in g["seats"][0]["z"]["bf"]), "… die Gegner blocken nicht", l_)
    g, s, c, l_ = leise437("Argentum Masticore", "Artifact Creature — Phyrexian Masticore", "sacrifice this creature unless you discard a card. When you discard a card this way, destroy target nonland permanent an opponent controls with mana value less than or equal to the mana value of the discarded card.")
    ck(c["id"] in s["z"]["gy"], "… ohne Handkarte geopfert", l_)
    g, s, c, l_ = leise437("Claim the Kingdom", "Enchantment", "put a +1/+1 counter on target creature you control and a plan counter on this enchantment.", mit=B436[:1])
    ck((c.get("nc") or {}).get("plan") == 1 and sum(y["cnt"] for y in g["cards"].values()) == 1, "… eine Planmarke, eine +1/+1-Marke, kein Endlosaufruf", l_)


# ---- Version 436: beliebte Karten mit eigenem Ablauf
with M.OT_LOCK:
    g, s, c, l_ = karte436("Sword of Feast and Famine", "Artifact — Equipment", "that player discards a card and you untap all lands you control.")
    ck(not any("selbst" in x_ for x_ in l_), "Feast and Famine: verstanden", l_)
    g, s, c, l_ = karte436("Guide of Souls", "Creature — Human", "you gain 1 life and get {E}.")
    ck(s["life"] == 41 or any("Energie" in x_ for x_ in l_), "Guide of Souls: Leben und Energie", l_)
    g, s, c, l_ = karte436("Creeping Bloodsucker", "Creature — Vampire", "this creature deals 1 damage to each opponent. You gain life equal to the damage dealt this way.")
    ck(g["seats"][0]["life"] == 39, "Creeping Bloodsucker: Schaden", l_)
    g, s, c, l_ = karte436("Moraug, Fury of Akoum", "Legendary Creature — Minotaur", "if it's your main phase, there's an additional combat phase after this phase. At the beginning of that combat, untap all creatures you control.")
    ck((s.get("xcombat") or {}).get("auf") == 1 and s["xcombat"]["n"] == 1, "Moraug: Zusatzkampf mit Enttappen", [s.get("xcombat"), l_])
    c["tap"], c["etb"], g["phase"], s["bot_atk"], s["bot_bc"] = True, -5, "main2", g["tn"], g["tn"]
    s["z"]["bf"] = [i_ for i_ in s["z"]["bf"] if i_ == c["id"]]
    M.ot_bot_next(g, 1)
    ck(not s["xcombat"].get("auf") and any("enttappt alle eigenen" in y[2] for y in g["log"][-8:]), "… zu Beginn des Kampfs enttappt", [y[2] for y in g["log"][-4:]])
    g, s, c, l_ = karte436("Ardenn, Intrepid Archaeologist", "Legendary Creature — Kor", "you may attach any number of Auras and Equipment you control to target permanent or player.", mit=B436 + [("Schwert 436", "Artifact — Equipment", None)])
    w_ = next(y for y in g["cards"].values() if y["n"] == "Schwert 436")
    ck(g["cards"].get(w_.get("att") or "", {}).get("n") == "Wolf 436", "Ardenn legt die Ausrüstung an", l_)
    g, s, c, l_ = karte436("Overlord of the Hauntwoods", "Enchantment Creature — Avatar", "create a tapped colorless land token named Everywhere that is every basic land type.")
    e_ = next((y for y in g["cards"].values() if y["n"] == "Everywhere"), None)
    ck(e_ and e_["tap"] and set("WUBRG") <= set("".join(q_ for _, q_ in M.ot_bot_mana(g, dict(e_, tap=False)))), "Everywhere gibt alle Farben", [l_, e_ and M.ot_bot_mana(g, dict(e_, tap=False))])
    g, s, c, l_ = karte436("Ojer Kaslem, Deepest Growth", "Legendary Creature — God", "reveal that many cards from the top of your library. You may put a creature card and/or a land card from among them onto the battlefield. Put the rest on the bottom in a random order.",
                           lib=[("Tier 436", "Creature — Bear"), ("Wald 436", "Land"), ("Spruch 436", "Sorcery")], n=3)
    ck(zahl_(g, 1, "Tier 436") == 1 and zahl_(g, 1, "Wald 436") == 1, "Ojer Kaslem: Kreatur und Land", l_)
    g, s, c, l_ = karte436("Overlord of the Balemurk", "Enchantment Creature — Avatar", "mill four cards, then you may return a non-Avatar creature card or a planeswalker card from your graveyard to your hand.", lib=[("Tier 436", "Creature — Bear")] + [("Spruch 436", "Sorcery")] * 3)
    ck("Tier 436" in hand_(g), "Overlord of the Balemurk: Kreatur auf die Hand", l_)
    g, s, c, l_ = karte436("Sovereign Okinec Ahau", "Legendary Creature — Cat", "for each creature you control with power greater than that creature's base power, put a number of +1/+1 counters on that creature equal to the difference.", mit=B436)
    ck(not any("selbst" in x_ for x_ in l_), "Okinec Ahau: ohne Boni keine Marken", l_)
    y_ = next(y for y in g["cards"].values() if y["n"] == "Bär 436")
    y_["cnt"] = 3
    M.ot_tfe(g, 1, c, "Ausl brahau.")
    ck(y_["cnt"] == 6, "… drei Marken werden sechs", y_["cnt"])
    g, s, c, l_ = karte436("The Endstone", "Legendary Artifact", "your life total becomes half your starting life total, rounded up.")
    ck(s["life"] == 20, "The Endstone: 20 Leben", [s["life"], l_])
    g, s, c, l_ = karte436("Ovika, Enigma Goliath", "Legendary Creature — Phyrexian", "create X 1/1 red Phyrexian Goblin creature tokens, where X is the mana value of that spell. They gain haste until end of turn.", zauber={"id": "x", "n": "Spruch", "t": "Sorcery", "m": "{3}{U}"})
    ck(zahl_(g, 1, "Goblin") == 4, "Ovika: vier Goblins für Manawert 4", l_)
    g, s, c, l_ = karte436("Nesting Dragon", "Creature — Dragon", 'create a 0/2 red Dragon Egg creature token with defender and "When this token dies, create a 2/2 red Dragon creature token with flying and \'{R}: This token gets +1/+0 until end of turn.\'"')
    e_ = next((y for y in g["cards"].values() if y["n"] == "Dragon Egg"), None)
    ck(e_ is not None, "Nesting Dragon: Drachenei", l_)
    M.ot_move(g, 1, e_, "bf", "gy")
    M.ot_ev_flush(g)
    ck(zahl_(g, 1, "Dragon") >= 1 and any("Dragon" in g["cards"][i_]["n"] and g["cards"][i_]["tok"] for i_ in s["z"]["bf"]), "… daraus schlüpft ein Drache", [y[2] for y in g["log"][-4:]])
    g, s, c, l_ = karte436("Rose Room Treasurer", "Creature — Ogre", "create a Treasure token if this is the first or second time this ability has resolved this turn. Otherwise, you may pay {X}. When you do, this creature deals X damage to any target.")
    for _ in range(3):
        M.ot_tfe(g, 1, c, "Ausl brrose.")
    ck(zahl_(g, 1, "Treasure") == 3, "Rose Room Treasurer: nur zwei Schätze je Zug", zahl_(g, 1, "Treasure"))
    g, s, c, l_ = karte436("Orcrist, Goblin-cleaver", "Legendary Artifact — Equipment", "choose a creature type. Create a Treasure token for each creature you control of that type.", mit=B436 + [("Bär 437", "Creature — Bear", "2/2")])
    ck(zahl_(g, 1, "Treasure") == 2, "Orcrist: zwei Bären, zwei Schätze", l_)
    g, s, c, l_ = karte436("Bonny Pall, Clearcutter", "Legendary Creature — Giant", "draw a card, then you may put a land card from your hand or graveyard onto the battlefield.", gy=[(1, "Wald 436", "Land")])
    ck(zahl_(g, 1, "Wald 436") == 1, "Bonny Pall: Land aus dem Friedhof", l_)
    g, s, c, l_ = karte436("Rug of Smothering", "Artifact Creature — Construct", "they lose 1 life for each spell they've cast this turn.")
    ck(g["seats"][0]["life"] == 39, "Rug of Smothering: 1 Leben beim ersten Zauber", l_)
    g, s, c, l_ = karte436("Dawn of a New Age", "Enchantment", "remove a hope counter from this enchantment. If you do, draw a card. Then if this enchantment has no hope counters on it, sacrifice it and you gain 4 life.")
    ck(c["id"] not in s["z"]["bf"] and s["life"] == 44, "Dawn of a New Age: ohne Marken geopfert, 4 Leben", l_)
    g, s, c, l_ = karte436("Thundering Raiju", "Creature — Spirit", "put a +1/+1 counter on target creature you control. Then this creature deals X damage to each opponent, where X is the number of modified creatures you control other than this creature.", mit=B436)
    ck(g["seats"][0]["life"] in (39, 40) and not any("selbst" in x_ for x_ in l_), "Thundering Raiju", [g["seats"][0]["life"], l_])
    g, s, c, l_ = karte436("Gilgamesh, Master-at-Arms", "Legendary Creature — Human Samurai", "look at the top six cards of your library. You may put any number of Equipment cards from among them onto the battlefield. Put the rest on the bottom of your library in a random order. When you put one or more Equipment onto the battlefield this way, you may attach one of them to a Samurai you control.", lib=[("Klinge 436", "Artifact — Equipment")] * 2 + [("Spruch 436", "Sorcery")] * 4)
    ck(zahl_(g, 1, "Klinge 436") == 2 and any(y.get("att") == c["id"] for y in g["cards"].values()), "Gilgamesh: Ausrüstungen ins Spiel und angelegt", l_)
    g, s, c, l_ = karte436("Finneas, Ace Archer", "Legendary Creature — Rabbit", "put a +1/+1 counter on each other creature you control that's a token or a Rabbit. Then if creatures you control have total power 10 or greater, draw a card.", mit=[("Hase 436", "Creature — Rabbit", "9/9"), ("Bär 436", "Creature — Bear", "2/2")])
    ck([y["cnt"] for y in g["cards"].values() if y["n"] in ("Hase 436", "Bär 436")] == [1, 0] and len(s["z"]["hand"]) == 1, "Finneas: nur der andere Hase, Karte ab Stärke 10", l_)
    g, s, c, l_ = karte436("Kroxa, Titan of Death's Hunger", "Legendary Creature — Elder Giant", "each opponent discards a card, then each opponent who didn't discard a nonland card this way loses 3 life.")
    ck(g["seats"][0]["life"] == 37, "Kroxa: leere Hand kostet 3 Leben", [g["seats"][0]["life"], l_])
    g, s, c, l_ = karte436("Great Unclean One", "Creature — Demon", "each opponent loses 2 life. Then for each opponent who has less life than you, create a 1/3 black Demon creature token named Plaguebearer of Nurgle.")
    ck(zahl_(g, 1, "Plaguebearer") == 1 and g["seats"][0]["life"] == 38, "Great Unclean One", l_)
    g, s, c, l_ = karte436("Hollowhenge Overlord", "Creature — Wolf", "for each creature you control that's a Wolf or a Werewolf, create a 2/2 green Wolf creature token.", mit=B436)
    ck(sum("Wolf" in g["cards"][i_]["t"] for i_ in s["z"]["bf"]) == 4, "Hollowhenge Overlord verdoppelt die Wölfe", l_)
    g, s, c, l_ = karte436("Terisian Mindbreaker", "Artifact Creature — Juggernaut", "defending player mills half their library, rounded up.")
    ck(not any("selbst" in x_ for x_ in l_) and any("halbe Bibliothek" in x_ for x_ in l_), "halbe Bibliothek mahlen", l_)
    g, s, c, l_ = karte436("Phage the Untouchable", "Legendary Creature — Avatar Minion", "that player loses the game.")
    ck(g["seats"][0].get("altlose") or g["seats"][0]["conceded"], "Phage: der getroffene Spieler verliert", l_)
    g, s, c, l_ = karte436("Plague Reaver", "Creature — Phyrexian Beast", "sacrifice each other creature you control.", mit=B436)
    ck(zahl_(g, 1, "Bär 436") == 0 and c["id"] in s["z"]["bf"], "Plague Reaver opfert alle anderen", l_)
    g, s, c, l_ = karte436("Cadira, Caller of the Small", "Legendary Creature — Centaur", "for each token you control, create a 1/1 white Rabbit creature token.")
    ck(not any("selbst" in x_ for x_ in l_), "Cadira ohne Spielsteine: keine Meldung zum Selbstausführen", l_)
    M.ot_make_token(g, 1, "Schaf", "Creature — Sheep", "0/1", "W", "", 3)
    M.ot_bot_effect(g, 1, c, "for each token you control, create a 1/1 white Rabbit creature token.", {"player": 0, "it": c, "self": c})
    ck(zahl_(g, 1, "Rabbit") == 3, "… drei Spielsteine geben drei Hasen", zahl_(g, 1, "Rabbit"))
    g, s, c, l_ = karte436("Avatar Roku, Firebender", "Legendary Creature — Avatar", "add six {R}. Until end of combat, you don't lose this mana as steps end.")
    ck(not any("selbst" in x_ for x_ in l_), "Avatar Roku: sechs rotes Mana", [l_, s.get("pool")])
    g, s, c, l_ = karte436("Necrodominance", "Legendary Enchantment", "you may pay any amount of life. If you do, draw that many cards.")
    ck(len(s["z"]["hand"]) in (4, 5) and s["life"] < 40, "Necrodominance füllt die Hand auf fünf Karten", [len(s["z"]["hand"]), s["life"], l_])
    g, s, c, l_ = karte436("Rottenmouth Viper", "Creature — Elemental Snake", "put a blight counter on it. Then for each blight counter on it, each opponent loses 4 life unless that player sacrifices a nonland permanent of their choice or discards a card.")
    ck(g["seats"][0]["life"] == 36, "Rottenmouth Viper: ohne Karten 4 Leben", [g["seats"][0]["life"], l_])


# ---- Version 435: Schleifen mit Storm, Springheart, Breath of Fury
with M.OT_LOCK:
    def lab435(karten, hand, laender=9):
        code, g, s, c = tisch429("Bote 435", "Creature — Elf", "")
        g["phase"] = "main1"
        s["z"]["hand"].clear(), s["z"]["cz"].clear()
        for n_, t_, m_, x_ in karten:
            mk_(g, 1, n_, t_, m_, x_, "bf", *(["2/2"] if "Creature" in t_ else []))["etb"] = -5
        for n_, t_, m_, x_ in hand:
            mk_(g, 1, n_, t_, m_, x_, "hand", *(["2/2"] if "Creature" in t_ else []))
        for k_ in range(laender):
            mk_(g, 1, "Mountain" if k_ % 3 else "Island", "Basic Land — " + ("Mountain" if k_ % 3 else "Island"), "", "", "bf")["etb"] = -5
        return code, g, s
    RE435, SO435 = ("Reiterate", "Instant", "{1}{R}{R}", "Buyback {3}\nCopy target instant or sorcery spell. You may choose new targets for the copy."), ("Seething Song", "Instant", "{2}{R}", "Add {R}{R}{R}{R}{R}.")
    BI435 = ("Birgi, God of Storytelling // Harnfel, Horn of Bounty", "Legendary Creature — God // Legendary Artifact", "{2}{R}", "Whenever you cast a spell, add {R}.")
    GU435 = ("Funkenmagier 435", "Creature — Wizard", "{2}{R}", "Whenever you cast an instant or sorcery spell, this creature deals 2 damage to each opponent.")
    code, g, s = lab435([BI435, GU435], [RE435, SO435])
    r_ = M.ot_bot_combo(g, 1)
    ck(r_ and r_[0] == "play" and g["cards"][r_[1]["id"]]["n"] == "Seething Song", "Birgi + Reiterate + Seething Song mit Ausgang", r_)
    code, g, s = lab435([BI435], [RE435, SO435])
    ck(M.ot_bot_combo(g, 1) is None, "… ohne Ausgang keine Schleife", M.ot_bot_combo(g, 1))
    code, g, s = lab435([BI435], [RE435, SO435, ("Grapeshot", "Sorcery", "{1}{R}", "Grapeshot deals 1 damage to any target.\nStorm")], 12)
    da_ = M.ot_ko_lage(g, 1)
    ck(M.ot_bot_combo(g, 1) is not None and M.ot_ko_n(M.ot_ko_sturm(g, 1, da_, "{6}{R}{R}")) == "Grapeshot", "… mit Grapeshot auf der Hand", M.ot_bot_combo(g, 1))
    M.OT_KO_ERG["sturm"](g, 1, None, {"hand": ["Reiterate"]}, da_)
    ck(g["seats"][0]["life"] <= 0, "Grapeshot beendet die Partie", g["seats"][0]["life"])
    CAM435, HE435 = ("Sewer-veillance Cam", "Artifact", "{U}", "Flash\nWhen this artifact enters or leaves the battlefield, you may tap or untap target creature."), ("Retraction Helix", "Instant", "{U}", 'Until end of turn, target creature gains "{T}: Return target nonland permanent to its owner\'s hand."')
    VI435 = ("Funkenrufer 435", "Creature — Wizard", "{1}{U}{R}", "Whenever you cast a noncreature spell, this creature deals 1 damage to each opponent.")
    EL435 = ("Quellelf 435", "Creature — Elf", "{U}", "{T}: Add {U}.")
    code, g, s = lab435([VI435, EL435], [CAM435, HE435], 3)
    r_ = M.ot_bot_combo(g, 1)
    ck(r_ and r_[0] == "play" and g["cards"][r_[1]["id"]]["n"] == "Retraction Helix", "Retraction Helix + Sewer-veillance Cam mit Ausgang", r_)
    M.OT_KO_ERG["helix"](g, 1, None, {"hand": ["Sewer-veillance Cam"]}, M.ot_ko_lage(g, 1))
    ck(g["seats"][0]["life"] <= 0, "… und der Schaden tötet", g["seats"][0]["life"])
    code, g, s = lab435([GU435, EL435], [CAM435, HE435], 3)
    ck(M.ot_bot_combo(g, 1) is None, "Artefakte zählen nicht als Spontanzauber", M.ot_bot_combo(g, 1))
    # Breath of Fury: angreifende, entbehrliche Kreatur statt des Commanders
    code, g, s, c = tisch429("Boss 435", "Legendary Creature — Giant", "")
    c["cmd"] = True
    f_ = mk_(g, 1, "Flieger 435", "Creature — Bird", "{1}{W}", "Flying", "bf", "1/1")
    f_["etb"] = -5
    n_ = mk_(g, 1, "Neu 435", "Creature — Bird", "{1}{W}", "Flying", "bf", "3/3")
    n_["etb"] = g["tn"]
    bf_ = "Enchant creature you control\nWhen enchanted creature deals combat damage to a player, sacrifice it and attach this Aura to a creature you control. If you do, untap all creatures you control and after this phase, there is an additional combat phase."
    a_ = mk_(g, 1, "Breath of Fury", "Enchantment — Aura", "{2}{R}{R}", bf_, "hand")
    ck(M.ot_bot_aura_target(g, 1, a_, bf_) == f_["id"], "Breath of Fury auf einen Flieger, der angreifen kann", [M.ot_bot_aura_target(g, 1, a_, bf_), f_["id"]])
    # unendliches Mana lohnt sich, wenn die Handkarten nur zusammen zu teuer sind
    code, g, s = lab435([], [(f"Riese 435 {k_}", "Creature — Giant", "{4}{R}", "") for k_ in range(3)], 6)
    ck(M.ot_ko_nutzt(g, 1, M.ot_ko_lage(g, 1), {}), "drei Karten zu je 5 Mana bei 6 Ländern: viel Mana lohnt sich")
    code, g, s = lab435([], [("Riese 435", "Creature — Giant", "{4}{R}", "")], 6)
    ck(not M.ot_ko_nutzt(g, 1, M.ot_ko_lage(g, 1), {}), "eine bezahlbare Karte: lohnt sich nicht")
    # lange Kette: 120 Schaden in Einzelpunkten
    code, g, s, c = tisch429("Casey 435", "Creature — Human", "Whenever you put one or more +1/+1 counters on a creature you control, this creature deals that much damage to target opponent.")
    o_ = mk_(g, 1, "Ob 435", "Creature — Demon", "{2}{B}{R}", "Whenever one or more opponents each lose exactly 1 life, put a +1/+1 counter on this creature.", "bf", "4/3")
    o_["etb"] = -5
    for x_ in g["seats"]:
        x_["life"] = 180
    M.ot_tfe(g, 1, o_, "Put a +1/+1 counter on this creature.")
    M.ot_ev_flush(g)
    ck(g["seats"][0]["life"] <= 0, "Kette Casey Jones + Ob Nixilis läuft bis zum Ende", [g["seats"][0]["life"], o_["cnt"]])
    # unendliches Mana in Fähigkeiten stecken
    SI435 = ("Sisay 435", "Legendary Creature — Human", "{2}{W}", "{2}{U}: Draw a card.")
    code, g, s = lab435([SI435], [], 1)
    for k_ in range(30):
        mk_(g, 1, f"Buch 435 {k_}", "Sorcery", "{9}{B}{B}", "", "lib")
    ck(M.ot_ko_nutzt(g, 1, M.ot_ko_lage(g, 1), {"plus": "U"}) and not M.ot_ko_nutzt(g, 1, M.ot_ko_lage(g, 1), {"plus": "G"}), "Fähigkeit für {2}{U} macht blaues unendliches Mana lohnend, grünes nicht")
    M.ot_ko_mana(g, 1, "U")
    r_ = M.ot_bot_akt(g, 1)
    ck(r_ and any(str(x_).startswith("pool:") for x_ in r_[1]["pay"]), "… und wird aus dem Manapool bezahlt", r_)
    n_ = len(s["z"]["hand"])
    ck(not (M.ot_akt_tun(g, 1, r_[1]) or {}).get("error") and s["pool"]["U"] == 96, "Pool wird belastet", [s["pool"], [z_[2] for z_ in g["log"][-3:]]])
    # zusätzliche Kampfphase: „At the beginning of combat“ löst wieder aus
    code, g, s, c = tisch429("Rufer 435", "Creature — Goblin", "At the beginning of combat on your turn, create a 1/1 red Goblin creature token with haste.")
    s["z"]["hand"].clear(), s["z"]["cz"].clear()
    tn_ = g["tn"]
    g["phase"], s["bot_atk"], s["bot_bc"], s["xcombat"] = "main2", tn_, tn_, {"tn": tn_, "n": 1}
    for k_ in ("bot_etb", "bot_ups"):
        s.pop(k_, None)
    r_ = M.ot_bot_next(g, 1)
    ck(r_ and r_[1].get("kind") == "begcombat" and s["xcombat"]["n"] == 1, "Zusatzkampf beginnt mit den Auslösern zu Beginn des Kampfs", r_)
    r_ = M.ot_bot_next(g, 1)
    ck(s["xcombat"]["n"] == 0, "… danach folgt der Angriff", [r_, s["xcombat"]])
    # Breath of Fury löst je Kampf nur für die Kreatur aus, an der es beim Angriff hing
    code, g, s, c = tisch429("Erster 435", "Creature — Goblin", "")
    a_ = mk_(g, 1, "Breath of Fury", "Enchantment — Aura", "{2}{R}{R}", bf_, "bf")
    a_["att"] = c["id"]
    for k_ in range(3):
        mk_(g, 1, f"Weiterer 435 {k_}", "Creature — Goblin", "{R}", "", "bf", "1/1")["etb"] = -5
    M.ot_attack_triggers(g, 1, {"to": 0, "total": 2, "atk": [{"id": c["id"], "p": 2}]})
    for _ in range(3):
        M.ot_tfe(g, 1, a_, "Ausl zornatem.")
    ck(sum(g["cards"][i_]["n"].startswith("Weiterer 435") for i_ in s["z"]["bf"]) == 3 and c["id"] not in s["z"]["bf"], "Breath of Fury opfert je Kampf nur eine Kreatur", [y[2] for y in g["log"][-6:]])
    # Lumra: Land für die Schleife aufheben
    LU435 = [("Lumra, Bellow of the Woods", "Legendary Creature — Elemental Bear", "{4}{G}{G}", ""), ("Lotus Cobra", "Creature — Snake", "{1}{G}", "")]
    code, g, s = lab435(LU435, [("Springheart Nantuko", "Enchantment Creature — Insect Monk", "{1}{G}", "Bestow {1}{G}"), ("Zuran Orb", "Artifact", "{0}", "Sacrifice a land: You gain 2 life."), ("Forest", "Basic Land — Forest", "", "")], 7)
    ck(M.ot_ko_land_warten(g, 1), "Land bleibt für Lumras Schleife auf der Hand")
    g["phase"] = "main2"
    ck(not M.ot_ko_land_warten(g, 1), "… in der zweiten Hauptphase wird es gelegt")


# ---- Version 434: Dinosaurier, W6, gleiche Manawerte, Sagen in Friedhöfen
with M.OT_LOCK:
    c434 = lambda g: ([g["cards"][i_]["n"] for i_ in g["seats"][1]["z"]["bf"] if not g["cards"][i_]["n"].startswith("Bote")])
    code, g, s, c = tisch429("Bote 434", "Creature — Dinosaur", "")
    for n_, t_ in (("Saurier 434 a", "Creature — Dinosaur"), ("Bär 434", "Creature — Bear"), ("Saurier 434 b", "Creature — Dinosaur")):
        y = mk_(g, 1, n_, t_, "{3}{G}", "", "lib", "4/4")
        s["z"]["lib"].remove(y["id"]); s["z"]["lib"].append(y["id"])
    cx_ = {"player": 0, "it": c, "self": c, "n": 3}
    M.ot_bot_effect(g, 1, c, M.ot_ev_text(g, 1, c, "Reveal that many cards from the top of your library. Put any number of Dinosaur creature cards from among them onto the battlefield and the rest on the bottom of your library in a random order.", dict(cx_)), cx_)
    ck(sorted(c434(g)) == ["Saurier 434 a", "Saurier 434 b"], "Gishath: alle Dinosaurier ins Spiel", [c434(g), [y[2] for y in g["log"][-3:]]])
    r_ = satz433("Mill three cards. You may put a land card from among them into your hand. If you don't, put a +1/+1 counter on this creature.", lib=[("Tier 434", "Creature — Bear")] * 3)
    ck(r_[1]["cnt"] == 1, "Mahlen ohne Land: dafür eine Marke", r_[2])
    r_ = satz433("Mill three cards. You may put a land card from among them into your hand. If you don't, put a +1/+1 counter on this creature.", lib=MA433)
    ck(r_[1]["cnt"] == 0 and hand_(r_[0]) == ["Baum 433"], "Mahlen mit Land: Karte, keine Marke", r_[2])
    r_ = satz433("Roll a six-sided die. This creature gets +X/+0 until end of turn, where X is the result minus 1.")
    n_ = int(re.search(r"würfelt eine (\d)", " ".join(r_[2])).group(1))
    ck(M.ot_bot_pt(r_[0], r_[1]) == (1 + n_, 2), "W6: Stärke um das Ergebnis minus 1", [M.ot_bot_pt(r_[0], r_[1]), r_[2]])
    r_ = satz433("Roll a six-sided die. If you roll a 1 or higher, you gain 4 life.")
    ck(r_[3] == 4, "W6 mit Bedingung", r_[2])
    r_ = satz433("When you next cast a creature spell this turn, that creature enters with an additional +1/+1 counter on it.")
    g = r_[0]
    x_ = mk_(g, 1, "Nächster 434", "Creature — Bear", "{1}{G}", "", "hand", "2/2")
    M.ot_move(g, 1, x_, "hand", "bf")
    z_ = mk_(g, 1, "Übernächster 434", "Creature — Bear", "{1}{G}", "", "hand", "2/2")
    M.ot_move(g, 1, z_, "hand", "bf")
    ck((x_["cnt"], z_["cnt"]) == (1, 0), "nur die nächste Kreatur bekommt die Marke", [x_["cnt"], z_["cnt"]])
    code, g, s, c = tisch429("Bote 434", "Creature — Elf", "")
    for n_, mz_ in (("Eins", "{2}{G}"), ("Zwei", "{1}{B}{B}"), ("Drei", "{R}"), ("Vier", "{3}{U}")):
        mk_(g, 1, n_ + " 434", "Sorcery", mz_, "", "hand")
    M.ot_tfe(g, 1, c, "Ausl gleichwert.")
    ck(sum(g["cards"][i_]["n"] == "Treasure" for i_ in s["z"]["bf"]) == 2, "zwei Handkarten mit gleichem Manawert: zwei Schätze", [y[2] for y in g["log"][-2:]])
    code, g, s, c = tisch429("Bote 434", "Creature — Elf", "")
    sa_ = mk_(g, 0, "Alte Sage 434", "Enchantment — Saga", "{1}{W}", "(As this Saga enters and after your draw step, add a lore counter. Sacrifice after II.)\nI — You gain 2 life.\nII — You gain 5 life.", "gy")
    l_ = s["life"]
    M.ot_bot_effect(g, 1, c, M.ot_ev_text(g, 1, c, "Exile up to one target Saga card from a graveyard. Copy its chapter II ability.", {"player": 0}), {"player": 0})
    ck(s["life"] == l_ + 5 and sa_["id"] in g["seats"][0]["z"]["ex"], "Kapitel einer Saga aus dem Friedhof", [s["life"] - l_, [y[2] for y in g["log"][-3:]]])
    wurf_ = lambda r: int(re.search(r"würfelt eine (\d)", " ".join(r[2])).group(1))
    r_ = satz433("Roll a six-sided die. You gain life equal to the result.")
    ck(r_[3] == wurf_(r_), "W6: Leben in Höhe des Ergebnisses", [r_[3], r_[2]])
    for _ in range(4):
        r_ = satz433("Roll a six-sided die and put a number of +1/+1 counters on this creature equal to the result.")
        ck(r_[1]["cnt"] == wurf_(r_), "W6: Marken in Höhe des Ergebnisses", [r_[1]["cnt"], r_[2]])
    for _ in range(6):
        r_ = satz433("Roll a six-sided die. On a 3 or 4, put a +1/+1 counter on this creature. On a 5 or higher, put two +1/+1 counters on it. On a 1, you gain 9 life.")
        n_ = wurf_(r_)
        ck((r_[1]["cnt"], r_[3]) == ({3: 1, 4: 1, 5: 2, 6: 2}.get(n_, 0), 9 if n_ == 1 else 0), "W6 mit Stufen", [n_, r_[1]["cnt"], r_[3], r_[2]])
    code, g, s, c = tisch429("Liste 434", "Creature — Treefolk", "")
    x_ = mk_(g, 1, "Orkbär 434", "Creature — Ork", "{1}{G}", "", "hand", "2/2")
    y_ = mk_(g, 1, "Orkbär 434 b", "Creature — Ork", "{1}{G}", "", "hand", "2/2")
    M.ot_bot_effect(g, 1, c, M.ot_ev_text(g, 1, c, "Note a creature type that hasn't been noted for this Saga. When you next cast a creature spell of that type this turn, that creature enters with an additional +1/+1 counter on it.", {"player": 0}), {"player": 0})
    e_ = mk_(g, 1, "Elfe 434", "Creature — Elf", "{1}{G}", "", "hand", "2/2")
    M.ot_move(g, 1, e_, "hand", "bf")
    M.ot_move(g, 1, x_, "hand", "bf")
    ck(c.get("notiert") == ["Ork"] and (e_["cnt"], x_["cnt"]) == (0, 1), "notierter Typ: nur die passende Kreatur bekommt die Marke", [c.get("notiert"), e_["cnt"], x_["cnt"], [z_[2] for z_ in g["log"][-4:]]])
    for zahl_, soll_ in ((1, 1), (3, 2)):
        code, g, s, c = tisch429("Worf 434", "Legendary Creature — Klingon Warrior", "Whenever you attack while creatures you control have total power 8 or greater, double Worf 434's power until end of turn.")
        for k_ in range(zahl_):
            mk_(g, 1, f"Freund 434 {k_}", "Creature — Bear", "{3}{G}", "", "bf", "3/3")["etb"] = -5
        n_ = M.ot_bot_pt(g, c)[0]
        M.ot_attack_triggers(g, 1, {"to": 0, "total": n_, "atk": [{"id": c["id"], "p": n_}]})
        ck(M.ot_bot_pt(g, c)[0] == n_ * soll_, f"Worf mit {zahl_} Helfern: Stärke mal {soll_}", [n_, M.ot_bot_pt(g, c), [z_[2] for z_ in g["log"][-3:]]])


# ---- Version 433: Tag und Nacht, Werwölfe
def wolf432(name, vorn, hinten, k=1):
    code, g, s, c = tisch429("Bote 432", "Creature — Elf", "")
    w = mk_(g, k, name, "Creature — Human Werewolf // Creature — Werewolf", "{1}{G}", vorn + "\n//\n" + hinten, "bf", "2/2 // 4/4")
    w["etb"] = -5
    g["zeit"] = None
    M.ot_ev_flush(g)
    return code, g, w


def weiter432(g, zauber):
    """Zug des Computers (Platz 1) mit so vielen Zaubern beenden, der nächste Zug beginnt."""
    prev, g["tn"] = g["active"], g.get("tn", 0)
    g["gewz"] = {"tn": g["tn"], "n": {str(prev): zauber}, "hand": {}, "alt": {}}
    g["tn"] += 1
    M.ot_tn_zug(g, prev)
    M.ot_ev_flush(g)


with M.OT_LOCK:
    for k_ in (0, 1):
        code, g, w_ = wolf432("Dorfwache 432 // Nachtwolf 432", "Daybound", "Nightbound", k_)
        ck(g.get("zeit") == "tag" and w_["n"].startswith("Dorfwache"), "Daybound: die erste Karte macht es Tag", g.get("zeit"))
        weiter432(g, 1)
        ck(g["zeit"] == "tag", "ein Zauber: es bleibt Tag", g["zeit"])
        weiter432(g, 0)
        ck(g["zeit"] == "nacht" and w_["n"] == "Nachtwolf 432", "kein Zauber: Nacht, der Werwolf dreht sich", [g["zeit"], w_["n"]])
        weiter432(g, 1)
        ck(g["zeit"] == "nacht", "ein Zauber: es bleibt Nacht", g["zeit"])
        weiter432(g, 2)
        ck(g["zeit"] == "tag" and w_["n"].startswith("Dorfwache"), "zwei Zauber: wieder Tag", [g["zeit"], w_["n"]])
    M.ot_tn_setze(g, "nacht")
    ne_ = mk_(g, 0, "Jäger 432 // Reißer 432", "Creature — Human Werewolf // Creature — Werewolf", "{1}{G}", "Daybound\n//\nNightbound", "bf", "2/2 // 4/4")
    M.ot_ev_flush(g)
    ck(ne_["n"] == "Reißer 432", "bei Nacht gespielt: gleich die Nachtseite", ne_["n"])

    code, g, s, c = tisch429("Sage 432", "Creature — Human Wizard", "Whenever day becomes night or night becomes day, you gain 3 life.")
    g["zeit"], l_ = "tag", s["life"]
    M.ot_tn_setze(g, "nacht")
    M.ot_ev_flush(g)
    ck(s["life"] == l_ + 3, "Auslöser „day becomes night or night becomes day“", s["life"] - l_)
    ck(M.ot_ev_cond(g, 1, c, "it's night", {}) is True and M.ot_ev_cond(g, 1, c, "it's day", {}) is False, "Bedingung „it's night“")
    ce_ = "If it's night, it becomes day. Otherwise, it becomes night."
    M.ot_bot_effect(g, 1, c, M.ot_ev_text(g, 1, c, ce_, {"player": 0}), {"player": 0})
    ck(g["zeit"] == "tag", "The Celestus: wechselt zurück zum Tag", g["zeit"])

    code, g, w_ = wolf432("Altwolf 432 // Altbestie 432", "At the beginning of each upkeep, if no spells were cast last turn, transform this creature.", "At the beginning of each upkeep, if a player cast two or more spells last turn, transform this creature.")
    ck(not g.get("zeit"), "ältere Werwölfe brauchen keinen Tag", g.get("zeit"))
    for n_, soll_ in ((1, "Altwolf 432 // Altbestie 432"), (0, "Altbestie 432"), (1, "Altbestie 432"), (2, "Altwolf 432 // Altbestie 432")):
        g["gewz"] = {"tn": g.get("tn", 0), "n": {"1": n_} if n_ else {}, "hand": {}, "alt": {}}
        g["tn"] = g.get("tn", 0) + 1
        zug429(code, g, g["seats"][1], "upkeep")
        ck(w_["n"] == soll_, f"alter Werwolf nach {n_} Zaubern", [w_["n"], [y[2] for y in g["log"][-2:]]])
    code, g, w_ = wolf432("Altwolf 432 // Altbestie 432", "At the beginning of each upkeep, if no spells were cast last turn, transform this creature.", "Trample")
    g["active"], g["gewz"], g["tn"] = 0, {"tn": g.get("tn", 0), "n": {}, "hand": {}, "alt": {}}, g.get("tn", 0) + 1
    M.ot_ev_phase(g, "upkeep")
    ck(w_["n"] == "Altbestie 432", "alter Werwolf dreht sich auch im Versorgungssegment des Gegners", w_["n"])
    code, g, w_ = wolf432("Dorfwache 432 // Nachtwolf 432", "Daybound", "Nightbound")
    ce_ = mk_(g, 1, "Tagesuhr 432", "Legendary Artifact", "{3}", "{3}, {T}: If it's night, it becomes day. Otherwise, it becomes night. Activate only as a sorcery.", "bf")
    ce_["etb"] = -5
    for k_ in range(4):
        mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "bf")["etb"] = -5
    a_ = M.ot_akt_plan(g, 1, ce_, "bf")
    ck(bool(a_) and a_[1]["txt"] == "It becomes night.", "The Celestus: der Computer macht Nacht für seinen Werwolf", a_)
    M.ot_tn_setze(g, "nacht")
    ck(not M.ot_akt_plan(g, 1, ce_, "bf"), "The Celestus: bei Nacht bleibt es dabei", M.ot_akt_plan(g, 1, ce_, "bf"))
    code, g, s, c = tisch429("Bote 432", "Creature — Elf", "")
    g["zeit"], l_ = "nacht", s["life"]
    he_ = mk_(g, 1, "Heuler 432 // Rufer 432", "Creature — Human Werewolf // Creature — Werewolf", "{1}{G}", "Daybound\n//\nWhenever this creature enters or transforms into Rufer 432, you gain 3 life.\nNightbound", "hand", "2/2 // 4/4")
    M.ot_move(g, 1, he_, "hand", "bf")
    M.ot_ev_flush(g)
    ck(s["life"] == l_, "bei Nacht betreten: kein zusätzliches Verwandeln", s["life"] - l_)
    he_["etb"], a_ = g.get("tn", 0), M.ot_bot_next(g, 1)
    ck(bool(a_) and a_[0] == "botfx" and a_[1].get("kind") == "etb", "danach folgt der Auslöser beim Betreten", a_)
    M.ot_act(code, s["client"], a_[0], a_[1], s["uid"], None)
    ck(he_["n"] == "Rufer 432" and s["life"] == l_ + 3, "bei Nacht betreten: der Auslöser wirkt genau einmal", [he_["n"], s["life"] - l_])


# ---- Version 433: weitere Sätze der Kartensprache
with M.OT_LOCK:
    MA433 = [("Baum 433", "Land"), ("Tier 433", "Creature — Bear"), ("Spruch 433", "Sorcery")]
    hand_ = lambda g: sorted(g["cards"][i_]["n"] for i_ in g["seats"][1]["z"]["hand"])
    r_ = satz433("Mill three cards. You may put a land card from among them into your hand.", lib=MA433)
    ck(hand_(r_[0]) == ["Baum 433"] and len(r_[0]["seats"][1]["z"]["gy"]) == 2, "Mahlen und ein Land davon auf die Hand", r_[2])
    r_ = satz433("Mill three cards. You may put a creature card and/or a land card from among them into your hand.", lib=MA433)
    ck(hand_(r_[0]) == ["Baum 433", "Tier 433"], "Mahlen: Kreatur und/oder Land auf die Hand", r_[2])
    G433 = [(0, "Tot 433 a", "Creature — Orc", "{1}{B}"), (0, "Tot 433 b", "Creature — Orc", "{1}{B}"), (0, "Rest 433", "Sorcery", "{B}")]
    r_ = satz433("Exile up to two target cards from graveyards. For each creature card exiled this way, you gain 1 life.", gy=G433)
    ck(r_[3] == 2 and len(r_[0]["seats"][0]["z"]["ex"]) >= 2, "Karten aus Friedhöfen ins Exil, je Kreatur 1 Leben", r_[2])
    r_ = satz433("Roll a six-sided die. Create a number of 1/1 red Goblin creature tokens equal to the result.")
    n_ = int(re.search(r"würfelt eine (\d)", " ".join(r_[2])).group(1))
    ck(sum(1 for i_ in r_[0]["seats"][1]["z"]["bf"] if r_[0]["cards"][i_]["tok"]) == n_, "Würfeln und so viele Spielsteine", r_[2])
    B433 = [(1, "Akte 433 a", "Sorcery", "{3}{B}"), (1, "Akte 433 b", "Sorcery", "{2}{B}")]
    ck(satz433("You may collect evidence 6. If you do, you gain 4 life.", gy=B433)[3] == 4, "Beweise sammeln: Karten mit Manawert 6 genügen")
    ck(satz433("You may collect evidence 8. If you do, you gain 4 life.", gy=B433)[3] == 0, "Beweise sammeln: zu wenig im Friedhof, keine Wirkung")
    r_ = satz433("Target creature other than this creature gets +2/+2 until end of turn.", mit=["3/3"])
    ck(M.ot_bot_pt(r_[0], r_[4][0]) == (5, 5), "„target creature other than this creature“", r_[2])
    r_ = satz433("Exile target nonland permanent other than this creature.", feind=["3/3"])
    ck((r_[0]["seats"][1].get("bot_todo") or {}).get("target") == r_[5][0]["id"], "„other than this creature“: gegnerische Karte ins Exil", r_[2])
    r_ = satz433("This creature gains your choice of flying or first strike until end of turn.")
    ck(M.ot_bot_has(r_[0], r_[1], "Flying"), "„gains your choice of …“", r_[2])
    r_ = satz433("This creature gains intimidate until end of turn.")
    ck(M.ot_bot_has(r_[0], r_[1], "Intimidate"), "Intimidate bis Zugende", r_[2])
    r_ = satz433("This creature can attack this turn as though it didn't have defender.", wort="Defender")
    ck(not M.ot_bot_has(r_[0], r_[1], "Defender"), "Verteidiger darf in diesem Zug angreifen", r_[2])
    r_ = satz433("Return target Goblin card from your graveyard to your hand.", gy=[(1, "Kobold 433", "Creature — Goblin", "{R}"), (1, "Elf 433", "Creature — Elf", "{G}")])
    ck(hand_(r_[0]) == ["Kobold 433"], "Karte eines Kreaturentyps aus dem Friedhof zurück", r_[2])
    r_ = satz433("Exchange control of two other target creatures.", mit=["1/1"], feind=["6/6"])
    ck(r_[5][0]["o"] == 1 and r_[4][0]["o"] == 0, "Kontrolle zweier Kreaturen tauschen", r_[2])
    r_ = satz433("Goad each creature target player controls.", feind=["3/3", "2/2"])
    ck(all(y.get("goad") == [1] for y in r_[5]), "alle Kreaturen eines Spielers reizen", r_[2])
    r_ = satz433("This creature deals 2 damage to each of up to one target creature, up to one target player, and/or up to one target planeswalker.", feind=["2/2"])
    ck(r_[0]["seats"][0]["life"] == 38 and (r_[0]["seats"][1].get("bot_todo") or {}).get("target") == r_[5][0]["id"], "Schaden an Kreatur und Spieler", [r_[0]["seats"][0]["life"], r_[2]])
    r_ = satz433("At the beginning of the next end step, return this creature to its owner's hand.")
    M.ot_end_step(r_[0])
    ck(r_[1]["id"] in r_[0]["seats"][1]["z"]["hand"], "Rückkehr auf die Hand im nächsten Endsegment", r_[2])


# ---- Version 431: Sagen, Rückkehr und Auswahl für Menschen
def mensch431(text, name="Sage 431"):
    """Mensch (Platz 0) bekommt eine Wirkung angeboten und führt sie aus -> (Schritte, Tisch, Karte)"""
    code, g, s, c = tisch429("Bote 431", "Creature — Elf", "")
    x = mk_(g, 0, name, "Enchantment — Saga", "{2}{G}", "", "bf")
    d = mk_(g, 0, "Fremder 431", "Creature — Vampire", "{2}{G}", "", "bf", "3/3")
    d["own"], d["etb"] = 1, -5
    sch, rest = M.ot_mw_plan(g, 0, x, text)
    if sch:
        M.ot_mw_tun(g, 0, {"cid": x["id"], "schritte": sch, "rest": rest, "src": name}, [""] * len(sch))
    return sch, g, x


with M.OT_LOCK:
    sch_, g, x_ = mensch431("For each opponent, you create a 2/1 red Klingon Warrior creature token with haste.")
    ck(sum(1 for i_ in g["seats"][0]["z"]["bf"] if g["cards"][i_]["tok"]) == 1, "Sagenkapitel eines Menschen: „For each opponent“ wird ausgeführt", [y[2] for y in g["log"][-3:]])
    n_ = len(g["seats"][0]["z"]["hand"])
    sch_, g, x_ = mensch431("Draw a card for each creature you control but don't own.")
    ck(bool(sch_) and "zieht 1 Karte." in g["log"][-1][2], "Karte je Kreatur, die einem anderen gehört", [y[2] for y in g["log"][-2:]])
    sch_, g, x_ = mensch431("Each opponent sacrifices a nontoken creature of their choice.")
    ck(bool(sch_) and not any(g["cards"][i_]["n"] == "Bote 431" for i_ in g["seats"][1]["z"]["bf"]), "Sagenkapitel: Gegner opfert eine Kreatur", [y[2] for y in g["log"][-2:]])

    code, g, s, c = tisch429("Bote 431", "Creature — Elf", "")
    q_ = mk_(g, 1, "Arcane Denial", "Instant", "{1}{U}", "", "gy")
    M.ot_ziehwahl(g, 0, "Arcane Denial", 2)
    p_ = g["prompts"][-1]
    n_ = len(g["seats"][0]["z"]["hand"])
    ck(p_["to"] == 0 and len(p_["opts"]) == 3 and p_["opts"][2] == "Nicht ziehen", "Arcane Denial: Ziehen per Knopf", p_["opts"])
    M.ot_tfe(g, 1, q_, p_["do"][0][2])
    ck(len(g["seats"][0]["z"]["hand"]) == n_ + 2, "Arcane Denial: zwei Karten gezogen", len(g["seats"][0]["z"]["hand"]) - n_)

    code, g, s, c = tisch429("Cataclysmic Gearhulk", "Artifact Creature — Construct", "")
    ks_ = [mk_(g, 0, f"Kreatur 431 {k}", "Creature — Elf", "{G}", "", "bf", f"{k}/1") for k in (1, 2, 3)] + [mk_(g, 0, "Stein 431", "Artifact", "{2}", "", "bf")]
    M.ot_kata_weiter(g, 1, c, 0)
    p_ = g["prompts"][-1]
    ck(len(p_["opts"]) == 3 and len(ks_) == 4 and all(y["id"] in g["seats"][0]["z"]["bf"] for y in ks_), "Cataclysmic Gearhulk: Mensch wählt die Kreatur", p_["opts"])
    M.ot_tfe(g, 1, c, p_["do"][0][2])
    ck([y["n"] for y in ks_ if y["id"] in g["seats"][0]["z"]["bf"]] == ["Kreatur 431 1", "Stein 431"], "… und opfert den Rest", [g["cards"][i_]["n"] for i_ in g["seats"][0]["z"]["bf"]])
    code, g, s, c = tisch429("Bote 431", "Creature — Elf", "")
    sg_ = mk_(g, 0, "Sage 431 // Held 431", "Enchantment — Saga // Enchantment Creature — Human", "{1}{R}", "(As this Saga enters and after your draw step, add a lore counter.)\nI — You gain 2 life.\nII — Exile this Saga, then return it to the battlefield transformed under your control.\n//\nHaste", "bf")
    n_ = len(g["log"])
    M.ot_saga_lore(g, sg_, 0, 2)
    z_ = [y[2] for y in g["log"][n_:]]
    ck(any(g["cards"][i_]["n"].startswith("Held 431") for i_ in g["seats"][0]["z"]["bf"]) and not any("bitte selbst" in y for y in z_), "Saga eines Menschen verwandelt sich beim letzten Kapitel selbst", z_)


# ---- Version 430: Coven, Lieutenant, Pack tactics, Formidable, Werwölfe, Marken mit Zusatz
def lage430(text, *freunde, ph="combat", vor=None):
    """Karte mit Text und Mitstreitern auf den Tisch, Auslöser der Phase ausführen -> (Leben dazu, Karte, Tisch)"""
    with M.OT_LOCK:
        code, g, s, c = tisch429("Bote 430", "Creature — Elf", text)
        for k, pt in enumerate(freunde):
            mk_(g, 1, f"Freund 430 {k}", "Creature — Bear", "{1}{G}", "", "bf", pt)["etb"] = -5
        if vor:
            vor(g, s, c)
        l0 = s["life"]
        zug429(code, g, s, ph)
    return s["life"] - l0, c, g


COV430 = "Coven — At the beginning of combat on your turn, if you control three or more creatures with different powers, you gain 3 life."
ck([lage430(COV430, "3/3", "3/3")[0], lage430(COV430, "3/3", "4/4")[0]] == [0, 3], "Coven: drei verschiedene Stärken nötig", "")
LEU430 = "Lieutenant — At the beginning of combat on your turn, if you control your commander, you gain 3 life."


def chef430(g, s, c):
    mk_(g, 1, "Chef 430", "Legendary Creature — Elf", "{G}", "", "bf", "3/3")["cmd"] = True


ck([lage430(LEU430)[0], lage430(LEU430, vor=chef430)[0]] == [0, 3], "Lieutenant: nur mit dem eigenen Commander", "")
FOR430 = "Formidable — At the beginning of combat on your turn, if creatures you control have total power 8 or greater, you gain 3 life."
ck([lage430(FOR430, "3/3")[0], lage430(FOR430, "3/3", "3/1")[0]] == [0, 3], "Formidable: Gesamtstärke 8", "")


def marken430(text, **k):
    with M.OT_LOCK:
        code, g, s, c = tisch429("Bote 430", "Creature — Elf", "")
        d = mk_(g, 1, "Vampir 430", "Creature — Vampire", "{1}{B}", "", "bf", "3/3")
        d["etb"], l0 = -5, s["life"]
        M.ot_bot_effect(g, 1, c, text, {"player": 0, "it": d, "self": c, **({"ids": [d["id"]]} if k else {})})
    return c, d, s["life"] - l0, [x[2] for x in g["log"][-2:]], g


c, d, l_, log_, g = marken430("Put a +1/+1 counter on this creature and you gain 2 life.")
ck((c["cnt"], l_) == (1, 2), "Marke und zweiter Satzteil werden beide ausgeführt", log_)
c, d, l_, log_, g = marken430("Until end of turn, this creature has base power and toughness 4/4 and gains flying.")
ck(M.ot_bot_pt(g, c) == (4, 4) and M.ot_bot_has(g, c, "Flying"), "„Until end of turn, …“ am Satzanfang: 4/4 und fliegend", [M.ot_bot_pt(g, c), log_])
c, d, l_, log_, g = marken430("Put a +1/+1 counter on each of those creatures.", ids=1)
ck((c["cnt"], d["cnt"]) == (0, 1), "„each of those creatures“: nur die Angreifer", log_)

for alt_, soll_ in (({}, True), ({"0": 1}, False)):
    with M.OT_LOCK:
        code, g, s, c = tisch429("Wolf 430", "Creature — Human Werewolf", "")
        g["gewz"] = {"tn": g.get("tn", 0) - 1, "n": alt_, "hand": {}, "alt": {}}
        r_ = M.ot_ev_cond(g, 1, c, "no spells were cast last turn", {})
        r2_ = M.ot_ev_cond(g, 1, c, "a player cast two or more spells last turn", {})
    ck(r_ is soll_ and r2_ is False, "Werwölfe: Zauber des vorigen Zuges " + str(alt_), [r_, r2_])


# ---- Version 429: Kinship, Parley, Opus, Landtyp beim Landfall, „unless …“
KIN429 = "Kinship — At the beginning of your upkeep, you may look at the top card of your library. If it shares a creature type with this creature, you may reveal it. If you do, "
for typ_, soll_ in (("Creature — Elf Scout", 3), ("Creature — Bear", 0), ("Sorcery", 0)):
    with M.OT_LOCK:
        code, g, s, c = tisch429("Sippe 429", "Creature — Elf Warrior", KIN429 + "you gain 3 life.", ("Oben 429", typ_))
        l0 = s["life"]
        zug429(code, g, s, "upkeep")
    ck(s["life"] - l0 == soll_, "Kinship: oberste Karte " + typ_, s["life"] - l0)
with M.OT_LOCK:
    code, g, s, c = tisch429("Sippe 429b", "Creature — Elf Warrior", KIN429 + "put a +1/+1 counter on this creature.", ("Oben 429", "Creature — Elf Scout"))
    zug429(code, g, s, "upkeep")
ck(c["cnt"] == 1, "Kinship: Marke auf die eigene Kreatur (Winnower Patrol)", c["cnt"])

with M.OT_LOCK:
    code, g, s, c = tisch429("Parley 429", "Creature — Bear", "Parley — At the beginning of combat on your turn, each player reveals the top card of their library. For each nonland card revealed this way, you gain 2 life. Then each player draws a card.", ("Oben 429", "Creature — Elf Scout"))
    y_ = mk_(g, 0, "Oben 429c", "Creature — Bear", "{1}", "", "lib", "1/1")
    g["seats"][0]["z"]["lib"].remove(y_["id"])
    g["seats"][0]["z"]["lib"].insert(0, y_["id"])
    l0, h0 = s["life"], [len(x["z"]["hand"]) for x in g["seats"]]
    zug429(code, g, s, "combat")
h1 = [len(x["z"]["hand"]) for x in g["seats"]]
ck(s["life"] - l0 == 4 and [b - a for a, b in zip(h0, h1)] == [1] * len(h0), "Parley: zwei Nichtländer zählen, alle ziehen eine Karte", [s["life"] - l0, h0, h1])

for land_, soll_ in (("Basic Land — Mountain", 2), ("Basic Land — Forest", 1)):
    with M.OT_LOCK:
        code, g, s, c = tisch429("Hydra 429", "Creature — Hydra", "Landfall — Whenever a land you control enters, put a +1/+1 counter on this creature. If that land is a Mountain, put two +1/+1 counters on this creature instead.")
        w_ = mk_(g, 1, "Land 429", land_, "", "", "hand")
        M.ot_move(g, 1, w_, "hand", "bf")
        M.ot_landfall(g, 1, w_)
        M.ot_ev_flush(g)
    ck(c["cnt"] == soll_, "Landfall mit Landtyp: " + land_, c["cnt"])

with M.OT_LOCK:
    code, g, s, c = tisch429("Omnath 429", "Creature — Elemental", "Landfall — Whenever a land you control enters, you gain 4 life if this is the first time this ability has resolved this turn. If it's the second time, you gain 1 life. If it's the third time, you gain 100 life.")
    l0, st_ = s["life"], []
    for _ in range(4):
        w_ = mk_(g, 1, "Land 429", "Basic Land — Forest", "", "", "hand")
        M.ot_move(g, 1, w_, "hand", "bf")
        M.ot_landfall(g, 1, w_)
        M.ot_ev_flush(g)
        st_.append(s["life"] - l0)
ck(st_ == [4, 5, 105, 105], "Landfall: erste, zweite und dritte Auflösung im Zug (Omnath)", st_)

for kost_, n_, soll_ in (("{1}{R}", 2, 1), ("{4}{R}", 5, 3)):
    with M.OT_LOCK:
        code, g, s, c = tisch429("Opus 429", "Creature — Bard", "Opus — Whenever you cast an instant or sorcery spell, you gain 1 life. If five or more mana was spent to cast that spell, you gain 3 life instead.")
        berge_ = [mk_(g, 1, "Mountain", "Basic Land — Mountain", "", "", "bf") for _ in range(n_)]
        z_ = mk_(g, 1, "Spruch 429", "Sorcery", kost_, "", "hand")
        g["_botrun"], l0 = True, s["life"]
    M.ot_act(code, s["client"], "play", {"id": z_["id"], "pay": [x["id"] for x in berge_]}, s["uid"], None)
    ck(s["life"] - l0 == soll_, f"Opus: {n_} Mana ausgegeben", s["life"] - l0)

for ph_, vor_, soll_ in (("end", False, 0), ("end", True, 1)):
    with M.OT_LOCK:
        code, g, s, c = tisch429("Tribut 429", "Creature — Demon", "Infusion — At the beginning of your end step, sacrifice a permanent unless you gained life this turn.")
        if vor_:
            M.ot_tfe(g, 1, c, "You gain 1 life.")
        zug429(code, g, s, ph_)
    ck(sum(1 for x in s["z"]["bf"] if x == c["id"]) == soll_, "„unless you gained life“: " + ("Leben erhalten, nichts opfern" if vor_ else "opfern"), s["z"]["bf"])


# ---- Version 428: „Whenever … enters or deals combat damage to a player“ und Teferi, Time Raveler
def schlag428(name, typ, text):
    code, g = setup(["Forest"])
    with M.OT_LOCK:
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "combat", [], []
        g["seats"][1]["z"]["hand"] = []
        c = mk_(g, 1, name, typ, "{3}{U}", text, "bf", "2/4")
        n0 = len(g["log"])
        M.ot_damage_triggers(g, 1, 0, [{"id": c["id"], "p": 2}])
        M.ot_ev(g, "dmg", o=1, c=dict(c), pt=(2, 4), n=2, to=0, tgt=None, combat=True)
        M.ot_ev_flush(g)
    return g, c, [x[2] for x in g["log"][n0:]]


g, c, l_ = schlag428("Tomebound Lich", "Creature — Zombie Wizard", "Deathtouch, lifelink\nWhenever this creature enters or deals combat damage to a player, draw a card, then discard a card.")
ck(sum("zieht 1 Karte" in x for x in l_) == 1, "enters or deals combat damage: Tomebound Lich zieht genau einmal", l_)
g, c, l_ = schlag428("Tivit, Seller of Secrets", "Legendary Creature — Sphinx Rogue", "Flying, ward {3}\nCouncil's dilemma — Whenever Tivit enters or deals combat damage to a player, starting with you, each player votes for evidence or bribery. For each evidence vote, investigate. For each bribery vote, create a Treasure token.\nWhile voting, you may vote an additional time. (The votes can be for different choices or for the same choice.)")
ck(sum("Alle Spieler stimmen ab" in x for x in l_) == 1, "Tivit: Kampfschaden startet genau eine Abstimmung", l_)
with M.OT_LOCK:
    n0 = len(g["log"])
    M.ot_bot_effect(g, 1, c, "Until your next turn, you may cast sorcery spells as though they had flash.", {})
ck(not any("selbst ausführen" in x[2] for x in g["log"][n0:]), "Teferi, Time Raveler: +1 braucht keine Handarbeit", [x[2] for x in g["log"][n0:]])


def wort428(wort, satz, tun):
    code, g = setup(["Forest"])
    with M.OT_LOCK:
        s = g["seats"][1]
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        s["z"]["hand"] = []
        for x in list(s["z"]["bf"]):
            M.ot_move(g, 1, g["cards"][x], "bf", "ex")
        c = mk_(g, 1, "Test Bote 428", "Creature — Bear", "{3}{U}", wort + satz + ", you gain 3 life.", "bf", "2/4")
        d = mk_(g, 1, "Test Freund 428", "Creature — Bear", "{1}{G}", "", "bf", "2/2")
        c["etb"] = d["etb"] = -5
        M.ot_ev_flush(g)
        g["evq"], l0 = [], s["life"]
        tun(code, g, s, d)
        M.ot_ev_flush(g)
    return s["life"] - l0


def angriff428(code, g, s, d):
    p_ = M.ot_prompt(g, kind="attack", **{"from": 1}, to=0, atk=[{"id": d["id"], "p": 2, "n": d["n"]}], total=2, pw=None)
    M.ot_ev(g, "atk", o=1, to=0, pw=False, ids=[d["id"]], p_=p_)
    M.ot_attack_triggers(g, 1, p_)


def treffer428(code, g, s, d):
    M.ot_damage_triggers(g, 1, 0, [{"id": d["id"], "p": 2}])
    M.ot_ev(g, "dmg", o=1, c=dict(d), pt=(2, 2), n=2, to=0, tgt=None, combat=True)


def phase428(ph, rx):
    def tun(code, g, s, d):
        g["phase"] = ph
        M.ot_ev_phase(g, ph)
        M.ot_phase_triggers(g, 1, rx)
    return tun


def versorgung428(code, g, s, d):
    g["phase"], g["_botrun"] = "upkeep", True
    M.ot_ev_phase(g, "upkeep")
    M.ot_act(code, s["client"], "botfx", {"kind": "upkeep"}, s["uid"], None)


for satz_, tun_ in (("Whenever a creature you control attacks", angriff428), ("Whenever you attack", angriff428), ("Whenever a creature you control deals combat damage to a player", treffer428),
                    ("Whenever one or more creatures you control deal combat damage to a player", treffer428), ("Whenever you draw a card", lambda code, g, s, d: M.ot_draw(g, 1, 1)),
                    ("At the beginning of combat on your turn", phase428("combat", M.OT_BEGCOMBAT)), ("At the beginning of your end step", phase428("end", M.OT_ENDSTEP)), ("At the beginning of your upkeep", versorgung428)):
    w_ = [wort428(x, satz_, tun_) for x in ("", "Pack tactics — ", "Max speed — ")]
    ck(w_[0] == w_[1] == 3 and w_[2] == 0, "Fähigkeitswort vor dem Auslöser: " + satz_, w_)


# ---- Version 427: Abstimmungen und ihre Folgen nach eigener Wahl
def tisch427(*karten):
    code, g = setup(["Forest", "Island", "Swamp"])
    cs = {}
    with M.OT_LOCK:
        g["seats"][1]["z"]["hand"], g["seats"][1]["z"]["cz"], g["prompts"] = [], [], []
        for n, t, m, tx, z, pt, o in karten:
            cs[n] = mk_(g, o, n, t, m, tx, z, pt)
            cs[n]["etb"] = -5
        g["phase"], g["active"] = "main1", 1
        M.ot_ev_flush(g)
    return code, g, cs


def wahl427(g, text):
    """Offene Frage des Menschen mit dem Text beantworten."""
    p_ = next((p for p in g["prompts"] if p["state"] == "open" and p["to"] == 0 and p["kind"] == "choice" and any(text in o for o in p["opts"])), None)
    if not p_:
        return None
    p_["state"] = "done"
    M.ot_ev_wahl(g, p_, next(i_ for i_, o in enumerate(p_["opts"]) if text in o))
    return p_


def votum427(name, typ, wahl, *karten, sitz=0):
    code, g, c_ = tisch427((name, typ, "{4}", "", "bf" if "Creature" in typ or "Saga" in typ else "gy", "4/4" if "Creature" in typ else None, sitz), *karten)
    with M.OT_LOCK:
        g["seats"][0]["z"]["hand"] = [x for x in g["seats"][0]["z"]["hand"] if g["cards"][x]["n"].endswith("427")]
        g["phase"] = "main1"
        M.ot_tfe(g, sitz, c_[name], "Ausl votum.")
        p_ = wahl427(g, wahl)
    return code, g, c_, p_


KREA_, ART_ = "Creature — Bear", "Artifact"
with M.OT_LOCK:
    code, g, c_, p_ = votum427("Selvala's Stampede", "Sorcery", "free", ("Test Handbär 427", KREA_, "{1}{G}", "", "hand", "2/2", 0), ("Test Spruch 427", "Sorcery", "{G}", "", "hand", None, 0))
    fr427_ = wahl427(g, "Test Handbär 427")
    ck(p_ and fr427_ and c_["Test Handbär 427"]["id"] in g["seats"][0]["z"]["bf"], "Selvala's Stampede: Handkarte nach eigener Wahl ins Spiel", [x[2] for x in g["log"][-4:]])
    ck(fr427_ and fr427_.get("geheim") and not any("Test Spruch" in o for o in fr427_["opts"]) and M.ot_frage_sicht(g, dict(fr427_, state="open"), 1)["opts"] == [], "Selvala's Stampede: Mitspieler sehen die Handkarten nicht", fr427_ and fr427_["opts"])
    code, g, c_, p_ = votum427("Travel Through Caradhras", "Sorcery", "Mines", ("Test Grab 427", ART_, "{2}", "", "gy", None, 0), ("Test Sumpf 427", "Basic Land — Swamp", "", "", "lib", None, 0))
    ck(wahl427(g, "Test Grab 427") and c_["Test Grab 427"]["id"] in g["seats"][0]["z"]["hand"], "Travel Through Caradhras: Karte aus dem Friedhof gewählt", [x[2] for x in g["log"][-4:]])
    code, g, c_, p_ = votum427("Travel Through Caradhras", "Sorcery", "Redhorn", ("Test Sumpf 427", "Basic Land — Swamp", "", "", "lib", None, 0))
    ck(wahl427(g, "Test Sumpf 427") and c_["Test Sumpf 427"]["id"] in g["seats"][0]["z"]["bf"] and c_["Test Sumpf 427"]["tap"], "Travel Through Caradhras: Standardland gewählt", [x[2] for x in g["log"][-4:]])
    code, g, c_ = tisch427(("Expropriate", "Sorcery", "{7}{U}{U}", "", "gy", None, 0), ("Test Schwach 427", ART_, "{1}", "", "bf", None, 1), ("Test Stark 427", KREA_, "{5}", "", "bf", "6/6", 1))
    M.ot_tfe(g, 0, c_["Expropriate"], "Ausl geld.", player=1, evo=1)
    M.ot_tfe(g, 0, c_["Expropriate"], "Ausl geld.", player=1, evo=1)
    a_ = wahl427(g, "Test Schwach 427")
    b_ = wahl427(g, "Test Schwach 427")
    ck(a_ and c_["Test Schwach 427"]["o"] == 0 and c_["Test Schwach 427"]["id"] in g["seats"][0]["z"]["bf"], "Expropriate: gewählte Karte wechselt", [x[2] for x in g["log"][-3:]])
    ck(b_ and wahl427(g, "Test Stark 427") and c_["Test Stark 427"]["o"] == 0, "Expropriate: ist die Karte schon weg, wird neu gefragt", [x[2] for x in g["log"][-3:]])
    code, g, c_, p_ = votum427("Elrond of the White Council", "Legendary Creature — Elf Noble", "fellowship", ("Test Klein 427", KREA_, "{1}", "", "bf", "1/1", 0), ("Test Groß 427", KREA_, "{5}", "", "bf", "6/6", 0), sitz=1)
    fr427_ = wahl427(g, "Test Groß 427")
    y_ = c_["Test Groß 427"]
    ck(fr427_ and y_["o"] == 1 and y_.get("nichtown") and y_["cnt"] == 1, "Elrond: eigene Kreatur selbst ausgesucht, Marke für aid", (y_["o"], y_["cnt"], [x[2] for x in g["log"][-5:]]))
    y_["etb"] = -5
    ck(not any(x["id"] == y_["id"] for x in M.ot_bot_safe_attackers(g, 1, 0)), "Elrond: übernommene Kreatur greift den Besitzer nicht an", "")
    M.ot_move(g, 1, y_, "bf", "gy")
    ck(not y_.get("nichtown"), "Elrond: Verbot endet beim Zonenwechsel", "")
    code, g, c_, p_ = votum427("Sail into the West", "Instant", "return", ("Test Eins 427", ART_, "{1}", "", "gy", None, 0), ("Test Zwei 427", ART_, "{2}", "", "gy", None, 0), ("Test Drei 427", ART_, "{3}", "", "gy", None, 0))
    g["prompts"] = []
    M.ot_tfe(g, 0, c_["Sail into the West"], "Ausl westen return.")
    ck(wahl427(g, "Test Drei 427") and wahl427(g, "Test Eins 427") and not wahl427(g, "Test Zwei 427") and {c_["Test Drei 427"]["id"], c_["Test Eins 427"]["id"]} <= set(g["seats"][0]["z"]["hand"]),
       "Sail into the West: genau bis zu zwei Karten gewählt", [x[2] for x in g["log"][-5:]])
    code, g, c_, p_ = votum427("Custodi Squire", "Creature — Spirit Cleric", "Test Ring 427", ("Test Ring 427", ART_, "{1}", "", "gy", None, 0))
    ck(p_ and c_["Test Ring 427"]["id"] in g["seats"][0]["z"]["hand"], "Custodi Squire eines Menschen: gewählte Karte auf die Hand", [x[2] for x in g["log"][-3:]])
    code, g, c_, p_ = votum427("Vault 11: Voter's Dilemma", "Enchantment — Saga", "Keine Kreatur", ("Test Bot 427", KREA_, "{1}", "", "bf", "1/1", 1))
    ck(p_ is not None, "Vault 11: Enthaltung möglich", [x[2] for x in g["log"][-3:]])
    code, g, c_ = tisch427(("Vault 11: Voter's Dilemma", "Enchantment — Saga", "{2}{W}{B}", "", "bf", None, 0))
    hd427_ = [len(s_["z"]["hand"]) for s_ in g["seats"]]
    M.ot_tfe(g, 0, c_["Vault 11: Voter's Dilemma"], "Ausl votum.")
    ck([len(s_["z"]["hand"]) for s_ in g["seats"]] == [x + 1 for x in hd427_], "Vault 11 ohne Kreaturen: jeder zieht eine Karte", [x[2] for x in g["log"][-3:]])
    code, g, c_ = tisch427(("Círdan the Shipwright", "Legendary Creature — Elf Noble", "{3}{G}{U}", "", "bf", "3/4", 1), ("Test Schiff 427", ART_, "{3}", "", "hand", None, 0))
    M.ot_votum_ziel(g, 1, c_["Círdan the Shipwright"], [[0, "s1"], [1, "s1"]], {"s1": 2}, ["s1"])
    ck(wahl427(g, "Test Schiff 427") and c_["Test Schiff 427"]["id"] in g["seats"][0]["z"]["bf"], "Círdan: ohne Stimme eine Karte aus der Hand ins Spiel", [x[2] for x in g["log"][-3:]])
    for n_, t_, ereig_, soll_ in (("Felothar, Rights and Wrongs", "Legendary Creature — Human Warrior", ("phase", {"ph": "combat"}), True), ("Coercive Portal", ART_, ("phase", {"ph": "upkeep"}), True),
                               ("Emissary Green", "Legendary Creature — Human Advisor", ("atk", {"ids": None, "to": 1, "pw": False}), True), ("Galadriel, Elven-Queen", "Legendary Creature — Elf Noble", ("phase", {"ph": "combat"}), False)):
        code, g, c_ = tisch427((n_, t_, "{4}", "", "bf", "4/4" if "Creature" in t_ else None, 0))
        g["prompts"], g["active"] = [], 0
        dt427_ = dict(ereig_[1])
        if "ids" in dt427_:
            dt427_["ids"] = [c_[n_]["id"]]
        g["evh"] = {}
        M.ot_ev(g, ereig_[0], o=0, **dt427_)
        M.ot_ev_flush(g)
        ck(any(p["kind"] == "choice" and "Abstimmung" in p["src"] for p in g["prompts"]) == soll_, f"{n_} eines Menschen: Auslöser startet die Abstimmung nur, wenn er soll", [x[2] for x in g["log"][-3:]])


# ---- Version 426: Adamant, Vivid-Länder, Nexos, Subtlety
AD426 = {"Slaying Fire": ("Slaying Fire deals 3 damage to any target.\nAdamant — If at least three red mana was spent to cast this spell, it deals 4 damage instead.", "R", "deals 4 damage"),
         "Unexplained Vision": ("Draw three cards.\nAdamant — If at least three blue mana was spent to cast this spell, scry 3.", "U", "Scry 3."),
         "Rally for the Throne": ("Create two 1/1 white Human creature tokens.\nAdamant — If at least three white mana was spent to cast this spell, you gain 1 life for each creature you control.", "W", "Ausl lebenkreatur")}
code, g = setup(["Forest"])
for n_, (tx_, f_, soll_) in AD426.items():
    with M.OT_LOCK:
        c_ = mk_(g, 1, n_, "Instant", "{2}{%s}" % f_, tx_, "hand")
    ohne_ = M.ot_x_fill(c_, tx_)
    c_["farbq"] = [f_, f_, f_]
    mit_ = M.ot_x_fill(c_, tx_)
    ck("damant" not in ohne_ + mit_ and soll_ not in ohne_ and soll_ in mit_, f"Adamant: {n_}", (ohne_, mit_))
    ck(M.ot_bot_fx_ok(g, 1, c_, mit_), f"Adamant: {n_} versteht der Computer", mit_)
    c_["farbq"] = [f_, "C", f_]
    ck(soll_ not in M.ot_x_fill(c_, tx_), f"Adamant: {n_} mit nur zwei Mana der Farbe")
with M.OT_LOCK:
    vt_ = "This land enters tapped with two charge counters on it.\n{T}: Add {U}.\n{T}, Remove a charge counter from this land: Add one mana of any color."
    v_ = mk_(g, 1, "Vivid Creek", "Land", "", vt_, "bf")
    f_ = mk_(g, 1, "Test Wald 426", "Basic Land — Forest", "", "", "bf")
    v_["cnt"] = 2
    ck(M.ot_bot_mana(g, v_) == [(1, "WUBRG")], "Vivid Creek: jede Farbe mit Marke")
    q_ = M.ot_vivid_zahlt(g, 1, "{U}{G}", [v_, f_])
    ck(v_["cnt"] == 2, "Vivid Creek: eigene Farbe kostet keine Marke", (v_["cnt"], q_))
    M.ot_vivid_zahlt(g, 1, "{R}{G}", [v_, f_])
    ck(v_["cnt"] == 1, "Vivid Creek: fremde Farbe kostet eine Marke", v_["cnt"])
    v_["cnt"] = 0
    ck(M.ot_bot_mana(g, v_) == [(1, "U")], "Vivid Creek: ohne Marken nur Blau", M.ot_bot_mana(g, v_))
    M.ot_move(g, 1, v_, "bf", "gy")
    for x_ in list(g["seats"][1]["z"]["bf"]):
        M.ot_move(g, 1, g["cards"][x_], "bf", "gy")
    for _ in range(4):
        mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "bf")
    h_ = mk_(g, 1, "Test Hydra 426", "Creature — Hydra", "{X}{G}", "This creature enters with X +1/+1 counters on it.", "hand", "0/0")
    b_ = mk_(g, 1, "Test Bär 426", "Creature — Bear", "{5}{G}", "", "hand", "6/6")
    ck(M.ot_bot_pay(g, 1, "{6}{G}", skip=h_["id"]) is None, "Nexos: ohne ihn reichen vier Wälder nicht für X = 6")
    mk_(g, 1, "Nexos", "Creature — Human Tyranid Advisor", "{1}{G}", 'Strategic Coordinator — Basic lands you control have "{T}: Add {C}{C}. Spend this mana only on costs that contain {X}."', "bf", "2/2")
    ck(len(M.ot_bot_pay(g, 1, "{6}{G}", skip=h_["id"]) or []) == 4, "Nexos: vier Wälder zahlen X = 6")
    ck(M.ot_bot_pay(g, 1, "{5}{G}", skip=b_["id"]) is None, "Nexos: nicht für Kosten ohne X")
    for _ in range(4):
        mk_(g, 1, "Island", "Basic Land — Island", "", "", "bf")
    s_ = mk_(g, 1, "Subtlety", "Creature — Elemental Incarnation", "{2}{U}{U}", "Flash\nFlying\nWhen this creature enters, choose up to one target creature spell or planeswalker spell. Its owner puts it on their choice of the top or bottom of their library.\nEvoke—Exile a blue card from your hand.", "hand", "3/3")
    t1_ = mk_(g, 0, "Test Riese 426", "Creature — Giant", "{6}{G}", "", "hand", "7/7")
    t2_ = mk_(g, 0, "Test Zauber 426", "Sorcery", "{6}{G}", "Draw three cards.", "hand")
    for x_ in (t2_, t1_):
        g["seats"][0]["z"]["hand"].remove(x_["id"])
        g["seats"][0]["z"].setdefault("st", []).append(x_["id"])
    g["stack"] = [t2_["id"], t1_["id"]]
    r_ = M.ot_bot_counter2(g, 1, t1_)
    ck(bool(r_) and r_[1]["id"] == s_["id"] and len(r_[1]["pay"]) >= 3, "Subtlety: Reaktion auf einen Kreaturenzauber", r_)
    ck(M.ot_bot_counter2(g, 1, t2_) is None, "Subtlety: nicht auf eine Hexerei")
ck("' counter from this land: Add '" in M.PAGE, "Länder mit Marken geben auch Menschen Mana")


def kampf426(tx, pt="4/4"):
    code, g = setup(["Forest"])
    with M.OT_LOCK:
        g["active"], g["phase"], g["prompts"], g["stack"], g["_botrun"] = 1, "main1", [], [], True
        mk_(g, 0, "Test Drache 426", "Creature — Dragon", "{4}{R}", "", "bf", "3/5")
        b_ = mk_(g, 1, "Test Kämpfer 426", "Creature — Bear", "{1}{G}", "", "bf", pt)
        c_ = mk_(g, 1, "Test Kampf 426", "Sorcery", "{3}{G}", tx, "hand")
        ok_ = M.ot_bot_fx_ok(g, 1, c_, tx)
        M.ot_bot_effect(g, 1, c_, tx, {})
    return ok_, g["seats"][1].get("bot_todo") or {}, b_, M.ot_bot_pt(g, b_)


for tx_, pt_ in (("Put a +1/+1 counter on target creature you control, then it fights target creature you don't control.", (5, 5)),
                 ("Put two +1/+1 counters on target creature you control. Then it fights target creature an opponent controls.", (6, 6)),
                 ("Target creature you control gets +1/+2 until end of turn. Then it fights target creature you don't control.", (5, 6)),
                 ("Target creature you control gets +2/+2 until end of turn. It fights up to one target creature you don't control.", (6, 6))):
    ok_, td_, b_, p_ = kampf426(tx_)
    ck(ok_ and td_.get("act") == "destroy" and p_ == pt_, "Zweikampf nach Marke oder Bonus: " + tx_[:60], (ok_, td_, p_))


# ---- Version 425: Opfern, Abwerfen und Exil nach eigener Wahl per Dialog
def wahl425(zeile, fuell, k=0):
    code, g = setup(["Forest"])
    with M.OT_LOCK:
        g["active"], g["phase"], g["prompts"], g["stack"] = 1, "main1", [], []
        q_ = mk_(g, 1, "Test Zwang 425", "Creature — Human", "{B}", "", "bf", "1/1")
        ys_ = fuell(g)
        M.ot_ev_flush(g)
        f_ = zeile(g, q_)
        if callable(f_):
            f_()
        M.ot_ev_flush(g)
    return code, g, q_, ys_


def paar425(g):
    return [mk_(g, 0, "Test Klein 425", "Creature — Rat", "{B}", "", "bf", "1/1"), mk_(g, 0, "Test Groß 425", "Creature — Dragon", "{5}{R}", "", "bf", "6/6")]


code, g, q_, (kl_, gr_) = wahl425(lambda g, q: M.ot_ev_makesac(g, 1, q, 0, "creature", 1), paar425)
p_ = [p for p in g["prompts"] if p["kind"] == "wipe" and p.get("pick")][-1:]
ck(bool(p_) and p_[0]["to"] == 0 and set(p_[0]["ids"]) >= {kl_["id"], gr_["id"]}, "Opfern: Dialog für den Menschen", p_)
r_ = M.ot_act(code, g["seats"][0]["client"], "answer", {"pid": p_[0]["id"], "act": "do", "sac": [gr_["id"]]}, None, None)
ck("error" not in r_ and gr_["id"] in g["seats"][0]["z"]["gy"] and kl_["id"] in g["seats"][0]["z"]["bf"], "Opfern: die gewählte Kreatur geht", r_.get("error"))
ck(not any("bitte selbst" in l[2] for l in g["log"][-6:]), "Opfern: keine Aufforderung zur Handarbeit", [l[2] for l in g["log"][-6:]])


def hand425(g):
    g["seats"][0]["z"]["hand"].clear()
    return [mk_(g, 0, f"Test Hand {n_} 425", "Sorcery", "{%d}" % n_, "", "hand") for n_ in (1, 2, 3)]


code, g, q_, ys_ = wahl425(lambda g, q: M.ot_hand_weg(g, 1, 0, 2, q["n"]), hand425)
p_ = [p for p in g["prompts"] if p["kind"] == "wipe" and p.get("zn") == "hand"][-1]
ck(M.ot_frage_sicht(g, p_, 1)["names"] == [] and len(M.ot_frage_sicht(g, p_, 0)["names"]) == 3, "Abwerfen: Mitspieler sehen die Handkarten nicht")
r_ = M.ot_act(code, g["seats"][0]["client"], "answer", {"pid": p_["id"], "act": "do", "sac": [ys_[0]["id"], ys_[2]["id"]]}, None, None)
ck("error" not in r_ and [y["id"] for y in ys_ if y["id"] in g["seats"][0]["z"]["hand"]] == [ys_[1]["id"]], "Abwerfen: genau die gewählten Karten", (r_.get("error"), g["seats"][0]["z"]["hand"]))
code, g, q_, ys_ = wahl425(lambda g, q: M.ot_hand_weg(g, 1, 0, 1, q["n"]), hand425)
p_ = [p for p in g["prompts"] if p["kind"] == "wipe" and p.get("zn") == "hand"][-1]
with M.OT_LOCK:
    M.ot_move(g, 0, ys_[0], "hand", "gy")
ck(len(M.ot_frage_sicht(g, p_, 0)["ids"]) == 2, "Abwerfen: verschwundene Karten stehen nicht mehr zur Wahl")
M.ot_act(code, g["seats"][0]["client"], "answer", {"pid": p_["id"], "act": "do"}, None, None)
ck(len([1 for y in ys_ if y["id"] in g["seats"][0]["z"]["hand"]]) == 1, "Abwerfen ohne Auswahl: der Tisch wählt", g["seats"][0]["z"]["hand"])


# ---- Version 424: Mutate für Menschen mit eigener Wahl von Ziel und Lage
for ob_, name_, pt_ in ((1, "Test Neu 424", 3), (0, "Test Bär 424", 2)):
    code, g = setup(["Forest"])
    with M.OT_LOCK:
        g["active"], g["phase"], g["prompts"], g["stack"] = 0, "main1", [], []
        b_ = mk_(g, 0, "Test Bär 424", "Creature — Bear", "{1}{G}", "Flying", "bf", "2/2")
        h_ = mk_(g, 0, "Test Mensch 424", "Creature — Human Cleric", "{1}{G}", "", "bf", "2/2")
        n_ = mk_(g, 0, "Test Neu 424", "Creature — Beast", "{3}{G}", "Mutate {1}{G}{G}\nTrample", "hand", "3/3")
        M.ot_ev_flush(g)
    r_ = M.ot_act(code, g["seats"][0]["client"], "play", {"id": n_["id"], "alt": "Mutate", "mut": h_["id"], "mutob": ob_}, None, None)
    ck("error" in r_, "Mutate: Menschen sind kein Ziel", list(r_)[:3])
    r_ = M.ot_act(code, g["seats"][0]["client"], "play", {"id": n_["id"], "alt": "Mutate", "mut": b_["id"], "mutob": ob_}, None, None)
    ck("error" not in r_, "Mutate: eigener Bär ist ein Ziel", r_.get("error"))
    with M.OT_LOCK:
        if n_["id"] in g.get("stack", []):
            M.ot_resolve(g, n_["id"], "resolve")
        M.ot_ev_flush(g)
    ck(b_["n"].startswith(name_) and M.ot_bot_pt(g, b_)[0] == pt_ and n_["id"] not in g["seats"][0]["z"]["bf"], f"Mutate: gewählte Karte liegt oben ({name_})", (b_["n"], M.ot_bot_pt(g, b_)))
    ck(M.ot_bot_has(g, b_, "Trample") and M.ot_bot_has(g, b_, "Flying"), "Mutate: Fähigkeiten beider Karten", b_["n"])
ck("id='otmutz'" in M.PAGE and "alt:'Mutate'" in M.PAGE, "Mutate: Auswahl im Kartenfenster")


# ---- Version 423: Split Decision, The Horus Heresy, Commander Spock, T'Pring, Age of Ultron, Cyberdrive Awakener
def tisch423(*karten):
    code, g = setup(["Forest", "Island", "Swamp"])
    cs = {}
    with M.OT_LOCK:
        g["seats"][1]["z"]["hand"], g["seats"][1]["z"]["cz"], g["prompts"] = [], [], []
        for n, t, m, tx, z, pt, o in karten:
            cs[n] = mk_(g, o, n, t, m, tx, z, pt)
            cs[n]["etb"] = -5
        g["phase"], g["active"] = "main1", 1
        M.ot_ev_flush(g)
    return code, g, cs


SD_ = "Will of the council — Choose target instant or sorcery spell. Starting with you, each player votes for denial or duplication. If denial gets more votes, counter the spell. If duplication gets more votes or the vote is tied, copy the spell. You may choose new targets for the copy."
for wahl_, soll_ in ((0, True), (1, False)):
    code, g, c_ = tisch423(("Split Decision", "Instant", "{1}{U}", SD_, "hand", None, 0), ("Test Zug 423", "Sorcery", "{2}{U}", "Draw two cards.", "hand", None, 1))
    with M.OT_LOCK:
        for n_, o_ in (("Test Zug 423", 1), ("Split Decision", 0)):
            y_ = c_[n_]
            g["seats"][o_]["z"]["hand"].remove(y_["id"]) if y_["id"] in g["seats"][o_]["z"]["hand"] else None
            g["seats"][o_]["z"].setdefault("st", []).append(y_["id"])
            g.setdefault("stack", []).append(y_["id"])
        M.ot_tfe(g, 0, c_["Split Decision"], "Ausl votum.")
        p_ = next((p for p in g["prompts"] if p["state"] == "open" and p["to"] == 0), None)
        ck(p_ and len(p_["opts"]) == 2, "Split Decision: der Mensch stimmt ab", p_ and p_["opts"])
        if p_:
            M.ot_ev_wahl(g, p_, wahl_)
            p_["state"] = "done"
        weg_ = c_["Test Zug 423"]["id"] not in g["stack"]
        log_ = [x[2] for x in g["log"][-5:]]
        ck(any("Ergebnis der Abstimmung" in x for x in log_), "Split Decision: Ergebnis steht im Protokoll", log_)
        ck(not weg_ or wahl_ == 0, "Split Decision: neutralisiert nur bei Mehrheit für denial", log_)
        ck(any("Kopie von Test Zug 423" in x or "neutralisiert Test Zug 423" in x for x in log_), "Split Decision: Wirkung ausgeführt", log_)
code, g, c_ = tisch423(("The Horus Heresy", "Enchantment — Saga", "{3}{U}{B}{R}", "", "bf", None, 1), ("Test Bär 423", "Creature — Bear", "{1}{G}", "", "bf", "2/2", 0), ("Test Elch 423", "Creature — Elk", "{1}{G}", "", "bf", "3/3", 1))
with M.OT_LOCK:
    M.ot_tfe(g, 1, c_["The Horus Heresy"], "Reihum zerstören.")
    p_ = next((p for p in g["prompts"] if p["state"] == "open" and p["to"] == 0), None)
    ck(p_ and any("Test Elch 423" in x for x in p_["opts"]), "The Horus Heresy: der Mensch wählt per Knopf", p_ and p_["opts"])
    if p_:
        M.ot_ev_wahl(g, p_, next(i_ for i_, x in enumerate(p_["opts"]) if "Test Elch 423" in x))
        p_["state"] = "done"
    ck(c_["Test Elch 423"]["id"] in Z(g, "gy"), "The Horus Heresy: gewählte Kreatur zerstört", [x[2] for x in g["log"][-3:]])
SP_ = "Whenever Commander Spock enters or attacks, reveal the top card of your library."
for n_, t_, m_, soll_ in (("Test Wald 423", "Land", "", "bf"), ("Test Klein 423", "Artifact", "{2}", "bf"), ("Test Teuer 423", "Artifact", "{9}", "hand")):
    code, g, c_ = tisch423(("Commander Spock", "Legendary Creature — Vulcan", "{2}{G}{W}{U}", SP_, "bf", "3/3", 1), (n_, t_, m_, "", "lib", None, 1))
    with M.OT_LOCK:
        z_ = g["seats"][1]["z"]
        z_["lib"].remove(c_[n_]["id"]); z_["lib"].append(c_[n_]["id"])
        M.ot_tfe(g, 1, c_["Commander Spock"], "Ausl spock.")
        M.ot_ev_flush(g)
        ck(c_[n_]["id"] in Z(g, soll_), f"Commander Spock: {n_} kommt nach {soll_}", [x[2] for x in g["log"][-3:]])
code, g, c_ = tisch423(("T'Pring, Never Parted", "Legendary Creature — Vulcan", "{3}{G}{U}", "", "bf", "3/3", 1), ("Test Riese 423", "Creature — Giant", "{4}{G}", "", "bf", "6/6", 1), ("Test Maus 423", "Creature — Mouse", "{G}", "", "bf", "2/2", 0))
with M.OT_LOCK:
    h_ = len(Z(g, "hand"))
    M.ot_tfe(g, 1, c_["T'Pring, Never Parted"], "Ausl tpring.")
    M.ot_ev_flush(g)
    ck(any("kämpft gegen Test Maus 423" in x[2] for x in g["log"]), "T'Pring: Kampf der stärksten Kreatur", [x[2] for x in g["log"][-4:]])
    if c_["Test Maus 423"]["id"] in g["seats"][0]["z"]["bf"]:
        M.ot_move(g, 0, c_["Test Maus 423"], "bf", "gy")
        M.ot_ev_flush(g)
    ck(len(Z(g, "hand")) == h_ + 1, "T'Pring: eine Karte für die gestorbene Kreatur", [x[2] for x in g["log"][-4:]])
code, g, c_ = tisch423(("Cyberdrive Awakener", "Artifact Creature — Construct", "{5}{U}", "Flying\nWhen this creature enters, until end of turn, each noncreature artifact you control becomes an artifact creature with base power and toughness 4/4.", "bf", "4/4", 1))
with M.OT_LOCK:
    M.ot_tfe(g, 1, c_["Cyberdrive Awakener"], "Animate my artifacts 4.")
    ck(any("kein Artefakt, das zur Kreatur" in x[2] for x in g["log"]), "Cyberdrive Awakener ohne Artefakte: Meldung", [x[2] for x in g["log"][-2:]])
code, g, c_ = tisch423(("Plea for Power", "Sorcery", "{3}{U}", "Will of the council — Starting with you, each player votes for time or knowledge. If time gets more votes, take an extra turn after this one. If knowledge gets more votes or the vote is tied, draw three cards.", "gy", None, 0))
with M.OT_LOCK:
    g["active"] = 0
    h_ = len(Z(g, "hand") if False else g["seats"][0]["z"]["hand"])
    for k_ in range(5):
        mk_(g, 0, f"Test Bib {k_}", "Sorcery", "{4}", "", "lib", None)
    ck(M.ot_mw_frage(g, 0, c_["Plea for Power"], M.ot_front(M.ot_botx(g, ["Plea for Power"])["Plea for Power"]["text"])), "Plea for Power eines Menschen: Abstimmung startet")
    p_ = next((p for p in g["prompts"] if p["state"] == "open" and p["to"] == 0), None)
    ck(p_ and len(p_["opts"]) == 2, "Plea for Power: der Mensch stimmt selbst ab", p_)
    if p_:
        M.ot_ev_wahl(g, p_, 1)
        p_["state"] = "done"
    ck(len(g["seats"][0]["z"]["hand"]) == h_ + 3, "Plea for Power: drei Karten für den Menschen", [x[2] for x in g["log"][-4:]])
code, g = setup(["Swamp"] * 26)
with M.OT_LOCK:
    g["seats"][1]["z"]["hand"], g["prompts"] = [], []
    k_ = mk_(g, 1, "Test Titan 423", "Creature — Giant", "{24}", "", "hand", "9/9")
    g["phase"], g["active"], g["tn"] = "main1", 1, g.get("tn", 0) + 2
    M.ot_ev_flush(g)
    g["seats"][1]["bot_land"] = g["tn"]
    M.ot_bot_run(g, code)
    ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["tap"]) >= 24, "Ein Zauber für 24 Mana tappt auch 24 Länder", [x[2][:120] for x in g["log"][-3:]])


# ---- Version 422: Food Chain, Silas Renn, Flame-Wreathed Phoenix, Lion's Eye Diamond
def tisch422(laender, *karten):
    code, g = setup(laender)
    cs = {}
    with M.OT_LOCK:
        g["seats"][1]["z"]["hand"], g["seats"][1]["z"]["cz"], g["prompts"] = [], [], []
        for n, t, m, tx, z, pt in karten:
            cs[n] = mk_(g, 1, n, t, m, tx, z, pt)
            cs[n]["etb"] = -5
        for k_ in range(60):
            mk_(g, 1, f"Test Bib {k_}", "Sorcery", "{4}", "", "lib", None)
        g["phase"], g["active"] = "main1", 1
        M.ot_ev_flush(g)
    return code, g, cs


code, g, c_ = tisch422(["Forest"], ("Food Chain", "Enchantment", "{2}{G}", "", "bf", None), ("Squee, the Immortal", "Legendary Creature — Goblin", "{1}{R}{R}", "", "bf", "3/2"), ("Test Riese 422", "Creature — Giant", "{6}{R}{U}", "", "hand", "8/8"), ("Test Blitz 422", "Sorcery", "{5}{R}", "", "hand", None))
with M.OT_LOCK:
    r_ = M.ot_bot_combo(g, 1)
    ck(r_ and r_[0] == "botfx" and M.OT_COMBOS[r_[1]["k"]]["k"] == "kette2", "Food Chain und Squee: Combo erkannt", r_)
    ck(M.ot_kette_wirken(g, 1) is None, "Food Chain: vor der Schleife kein Mana")
    M.ot_ko_e_kette(g, 1, c_["Food Chain"], {}, M.ot_ko_lage(g, 1))
    a_ = M.ot_kette_wirken(g, 1)
    ck(a_ and a_[1]["id"] == c_["Test Riese 422"]["id"], "Food Chain: bezahlt die Kreatur, nicht die Hexerei", a_)
    M.ot_bot_run(g, code)
    ck(g["seats"][0]["life"] <= 40 and any("Test Riese 422" in x[2] and ("spielt" in x[2] or "wirkt" in x[2]) for x in g["log"]), "Food Chain: Kreatur wird wirklich gewirkt", [x[2] for x in g["log"][-4:]])
    ck(not any("Test Blitz 422" in x[2] and ("spielt" in x[2] or "wirkt" in x[2]) for x in g["log"]), "Food Chain: das Mana gilt nicht für andere Zauber")
code, g, c_ = tisch422(["Island", "Swamp", "Island"], ("Silas Renn, Seeker Adept", "Legendary Artifact Creature — Human", "{1}{U}{B}", "Deathtouch\nWhenever Silas Renn deals combat damage to a player, choose target artifact card in your graveyard. You may cast that card this turn.", "bf", "2/2"),
                          ("Test Ring 422", "Artifact", "{2}", "", "gy", None), ("Test Koloss 422", "Artifact", "{9}", "", "gy", None))
with M.OT_LOCK:
    M.ot_tf_silas(g, 1, c_["Silas Renn, Seeker Adept"], {}, "")
    ck((g["seats"][1].get("silas") or {}).get("id") == c_["Test Ring 422"]["id"], "Silas Renn wählt das bezahlbare Artefakt", g["seats"][1].get("silas"))
    M.ot_silas_wirken(g, 1)
    ck(c_["Test Ring 422"]["id"] in Z(g, "gy"), "Silas Renn: erst in der zweiten Hauptphase")
    g["phase"] = "main2"
    M.ot_silas_wirken(g, 1)
    ck(c_["Test Ring 422"]["id"] not in Z(g, "gy") and sum(1 for x in Z(g, "bf") if g["cards"][x]["tap"]) >= 2, "Silas Renn: Artefakt aus dem Friedhof bezahlt gewirkt", [x[2] for x in g["log"][-3:]])
code, g, c_ = tisch422(["Mountain"], ("Flame-Wreathed Phoenix", "Creature — Phoenix", "{2}{R}{R}", "Flying\nTribute 2\nWhen this creature enters, if tribute wasn't paid, it gains haste and \"When this creature dies, return it to its owner's hand.\"", "bf", "3/3"))
with M.OT_LOCK:
    c_ = c_["Flame-Wreathed Phoenix"]
    M.ot_tf_phoenix(g, 1, c_, {}, "")
    ck(M.ot_bot_has(g, c_, "Haste") and c_.get("phoenix"), "Flame-Wreathed Phoenix: Eile ohne Tribut", [x[2] for x in g["log"][-3:]])
    M.ot_move(g, 1, c_, "bf", "gy")
    M.ot_ev_flush(g)
    ck(c_["id"] in g["seats"][1]["z"]["hand"], "Flame-Wreathed Phoenix kehrt auf die Hand zurück", [x[2] for x in g["log"][-3:]])
code, g, c_ = tisch422(["Mountain", "Mountain"], ("Lion's Eye Diamond", "Artifact", "{0}", "", "bf", None))
with M.OT_LOCK:
    s_ = g["seats"][1]
    s_["z"]["cz"] = []
    k_ = mk_(g, 1, "Test Anführer 422", "Legendary Creature — Dragon", "{3}{R}{R}", "", "cz", "5/5")
    k_["cmd"] = True
    M.ot_ev_flush(g)
    r_ = M.ot_led(g, 1)
    ck(r_ and r_[1]["id"] == k_["id"] and c_["Lion's Eye Diamond"]["id"] in Z(g, "gy"), "Lion's Eye Diamond: drei Mana für den Commander", r_)


# ---- Version 421: Faerie Mastermind und Smothering Tithe: die abgekürzte Schleife löst nicht noch einmal aus
code, g = setup(["Island", "Island", "Island"])
with M.OT_LOCK:
    f_ = mk_(g, 1, "Faerie Mastermind", "Creature — Faerie Rogue", "{1}{U}", "Flash\nFlying\nWhenever an opponent draws their second card each turn, you draw a card.\n{3}{U}: Each player draws a card.", "bf", "2/1")
    mk_(g, 1, "Smothering Tithe", "Enchantment", "{3}{W}", "Whenever an opponent draws a card, that player may pay {2}. If the player doesn't, you create a Treasure token.", "bf", None)
    mk_(g, 1, "Thassa's Oracle", "Creature — Merfolk Wizard", "{U}{U}", "", "hand", "1/3")
    while len(Z(g, "lib")) > 20:
        g["seats"][1]["z"]["ex"].append(g["seats"][1]["z"]["lib"].pop())
    while len(g["seats"][0]["z"]["lib"]) < 25:
        mk_(g, 0, "Test Bib 421", "Sorcery", "{4}", "", "lib", None)
    g["active"], g["phase"], g["prompts"] = 1, "main1", []
    M.ot_ev_flush(g)
    n_, m_, tok_ = len(Z(g, "lib")), len(g["seats"][0]["z"]["lib"]), sum(1 for x in Z(g, "bf") if g["cards"][x]["tok"])
    e_ = next(e for e in M.OT_COMBOS if e["k"] == "mastermind")
    M.ot_ko_e_allezieh(g, 1, f_, e_, M.ot_ko_lage(g, 1))
    M.ot_ev_flush(g)
    ck(not g["seats"][1].get("drew_empty") and not Z(g, "lib"), "Faerie Mastermind: der Computer zieht nicht aus der leeren Bibliothek")
    ck(not [p for p in g["prompts"] if p["state"] == "open"] and sum(1 for x in Z(g, "bf") if g["cards"][x]["tok"]) == tok_, "Smothering Tithe: keine Fragen nach der abgekürzten Schleife", len(g["prompts"]))
    ck(len(g["seats"][0]["z"]["lib"]) == m_ - n_ and not g["seats"][0].get("drew_empty"), "Gegner zieht mit und hat noch Karten", len(g["seats"][0]["z"]["lib"]))
    ck(not g.get("_drawfx"), "Ziehauslöser danach wieder an")
    ck(M.ot_ko_zieh_alle(g, 1, {"Thassa's Oracle": {"hand": [1]}}) , "Schleife erlaubt ohne Ziehstrafe")
    mk_(g, 0, "Orcish Bowmasters", "Creature — Orc Archer", "{1}{B}", "", "bf", "1/1")
    ck(not M.ot_ko_zieh_alle(g, 1, {"Thassa's Oracle": {"hand": [1]}}), "Keine Ziehschleife gegen Orcish Bowmasters")


# ---- Version 420: Tribut, Mutalith Vortex Beast, Glint-Horn Buccaneer, Methods of the Mighty
def rein420(g, code, c):
    """Kreatur des Computers aus der Hand ins Spiel bringen und ihren Auslöser verrechnen lassen."""
    s = g["seats"][1]
    g["active"], g["phase"], c["etb"], g["prompts"] = 1, "main1", g["tn"], []
    s["z"]["hand"] = [c["id"]]
    for f in ("bot_todo", "bot_todoq", "bot_passed"):
        s.pop(f, None)
    for x in s["z"]["bf"]:
        g["cards"][x]["tap"] = True
    M.ot_move(g, 1, c, "hand", "bf")
    M.ot_ev_flush(g)
    M.ot_bot_run(g, code)
    M.ot_ev_flush(g)


def trib420(n, pt, trib, fx, wahl):
    """Tribut-Kreatur des Computers kommt ins Spiel, der Mensch zahlt (0) oder nicht (1)."""
    code, g = setup(["Mountain"])
    with M.OT_LOCK:
        c = mk_(g, 1, n, "Creature — Beast", "{4}{G}", f"Tribute {trib} (As this creature enters, an opponent of your choice may put {trib} +1/+1 counters on it.){chr(10)}When this creature enters, if tribute wasn't paid, {fx}", "hand", pt)
        z = mk_(g, 0, "Test Ziel 420", "Creature — Bear", "{1}{G}", "", "bf", "2/2")
        M.ot_ev_flush(g)
        rein420(g, code, c)
        p = next((p for p in g["prompts"] if p["state"] == "open" and p["kind"] == "choice"), None)
        ck(p and p["to"] == 0 and len(p["opts"]) == 2, f"{n}: Frage an den Gegner", [x[2] for x in g["log"][-3:]])
        if p:
            M.ot_ev_wahl(g, p, wahl)
            p["state"] = "done"
            M.ot_ev_flush(g)
    return g, c, z


g, c_, z_ = trib420("Snake of the Golden Grove", "4/4", 3, "you gain 4 life.", 0)
ck(c_["cnt"] == 3 and g["seats"][1]["life"] == 40, "Tribut bezahlt: 3 Marken, keine Wirkung", (c_["cnt"], g["seats"][1]["life"]))
g, c_, z_ = trib420("Snake of the Golden Grove", "4/4", 3, "you gain 4 life.", 1)
ck(c_["cnt"] == 0 and g["seats"][1]["life"] == 44, "Tribut nicht bezahlt: Wirkung", (c_["cnt"], g["seats"][1]["life"]))
g, c_, z_ = trib420("Pharagax Giant", "3/3", 2, "this creature deals 5 damage to each opponent.", 1)
ck(g["seats"][0]["life"] == 35, "Pharagax Giant: 5 Schaden nur ohne Tribut", g["seats"][0]["life"])
g, c_, z_ = trib420("Pharagax Giant", "3/3", 2, "this creature deals 5 damage to each opponent.", 0)
ck(g["seats"][0]["life"] == 40 and c_["cnt"] == 2, "Pharagax Giant: mit Tribut kein Schaden", g["seats"][0]["life"])
g, c_, z_ = trib420("Fanatic of Xenagos", "3/3", 1, "it gets +1/+1 and gains haste until end of turn.", 1)
ck(M.ot_bot_pt(g, c_) == (4, 4) and M.ot_bot_has(g, c_, "Haste"), "Fanatic of Xenagos: +1/+1 und Eile", M.ot_bot_pt(g, c_))
g, c_, z_ = trib420("Siren of the Fanged Coast", "1/1", 3, "gain control of target creature.", 1)
ck(z_["id"] in g["seats"][1]["z"]["bf"], "Siren of the Fanged Coast: Kontrolle über eine Kreatur", [x[2] for x in g["log"][-3:]])
g, c_, z_ = trib420("Nessian Wilds Ravager", "6/6", 6, "you may have this creature fight another target creature.", 1)
ck(z_["id"] in g["seats"][0]["z"]["gy"] or any("kämpft gegen Test Ziel 420" in x[2] for x in g["log"][-4:]), "Nessian Wilds Ravager: Zweikampf", [x[2] for x in g["log"][-3:]])
code, g = setup(["Mountain"])
with M.OT_LOCK:
    c_ = mk_(g, 1, "Mutalith Vortex Beast", "Creature — Mutant Beast", "{4}{U}{R}", "Trample\nWarp Vortex — When this creature enters, flip a coin for each opponent you have. For each flip you win, draw a card. For each flip you lose, this creature deals 3 damage to that player.", "hand", "6/6")
    for k_ in range(3):
        mk_(g, 1, f"Test Bib {k_}", "Sorcery", "{4}", "", "lib", None)
    M.ot_ev_flush(g)
    h_, l_ = 1, g["seats"][0]["life"]
    rein420(g, code, c_)
    ck((len(Z(g, "hand")) - (h_ - 1), l_ - g["seats"][0]["life"]) in ((1, 0), (0, 3)), "Mutalith Vortex Beast: Karte oder 3 Schaden", [x[2] for x in g["log"][-3:]])
    e_ = mk_(g, 1, "Methods of the Mighty", "Instant", "{3}{W}", "Choose one or more —\n• Destroy target artifact.\n• Destroy target tapped creature.\n• Put a +1/+1 counter on each creature you control.", "hand", None)
    ck(not M.ot_leerlauf(g, 1, e_), "Methods of the Mighty: mit eigener Kreatur erlaubt")
    for x_ in list(Z(g, "bf")):
        if "Creature" in g["cards"][x_]["t"]:
            M.ot_move(g, 1, g["cards"][x_], "bf", "gy")
    for x_ in list(g["seats"][0]["z"]["bf"]):
        g["cards"][x_]["tap"] = False
    ck(M.ot_leerlauf(g, 1, e_) and M.ot_nocast(g, 1, e_), "Methods of the Mighty: ohne Wirkung nicht wirken")
code, g = setup(["Mountain", "Mountain", "Island"])
with M.OT_LOCK:
    c_ = {n: mk_(g, 1, n, a, m, "", z, pt) for n, a, m, z, pt in (("Malcolm, Keen-Eyed Navigator", "Legendary Creature — Siren Pirate", "{2}{U}", "bf", "2/2"), ("Glint-Horn Buccaneer", "Creature — Minotaur Pirate", "{1}{R}{R}", "bf", "2/4"), ("Test Karte 420", "Sorcery", "{9}", "hand", None))}
    for k_ in range(60):
        mk_(g, 1, f"Test Bib {k_}", "Sorcery", "{4}", "", "lib", None)
    g["phase"], g["active"] = "main1", 1
    ang_ = {"atk": [{"id": c_["Glint-Horn Buccaneer"]["id"], "n": "Glint-Horn Buccaneer", "p": 2}], "to": 0, "total": 2}
    M.ot_ko_angriff(g, 1, ang_)
    ck(not g.get("stack"), "Glint-Horn Buccaneer: gegen einen Gegner keine Schleife")
    alt_ = M.ot_ko_gegner
    M.ot_ko_gegner = lambda g, j: [0, 0]
    try:
        M.ot_ko_angriff(g, 1, ang_)
    finally:
        M.ot_ko_gegner = alt_
    ck(any("kündigt eine Schleife an" in x[2] for x in g["log"][-6:]), "Glint-Horn Buccaneer und Malcolm: Schleife im Angriff", [x[2] for x in g["log"][-3:]])
    ck(not any(M.OT_COMBOS[r_[1].get("k", 0)]["k"] == "glinthorn" for r_ in [M.ot_bot_combo(g, 1)] if r_ and r_[0] == "botfx"), "Glint-Horn Buccaneer: nicht in der Hauptphase")


# ---- Version 419: weitere Turnier-Combos
K419 = lambda k: next(e for e in M.OT_COMBOS if e["k"] == k)


def lage419(*karten):
    """Frischer Tisch mit diesen Karten: (Name, Art, Kosten, Zone, Stärke)."""
    code, g = setup(["Mountain", "Forest", "Island", "Swamp", "Mountain", "Forest", "Mountain", "Forest"])
    with M.OT_LOCK:
        cs = {}
        for n, t, m, z, pt in karten:
            cs[n] = mk_(g, 1, n, t, m, "", z, pt)
            cs[n]["etb"] = -5
        for k_ in range(60):
            mk_(g, 1, f"Test Bib {k_}", "Sorcery", "{4}", "", "lib", None)
        g["phase"], g["active"] = "main1", 1
        g["seats"][1].pop("bot_land", None)
        g["seats"][1]["z"]["hand"] = [x for x in g["seats"][1]["z"]["hand"] if g["cards"][x]["n"] in cs]
    return code, g, cs


code, g, c_ = lage419(("Ob Nixilis, Captive Kingpin", "Legendary Creature — Demon", "{2}{B}{R}", "bf", "4/3"), ("Agatha's Soul Cauldron", "Legendary Artifact", "{2}", "bf", None), ("Walking Ballista", "Artifact Creature — Construct", "{X}{X}", "gy", "0/0"))
with M.OT_LOCK:
    r_ = M.ot_bot_combo(g, 1)
    ck(r_ and r_[0] == "botfx" and M.OT_COMBOS[r_[1]["k"]]["k"] == "obballista", "Ob Nixilis und Walking Ballista: Combo erkannt", r_)
    M.OT_KO_ERG["obballista"](g, 1, c_["Ob Nixilis, Captive Kingpin"], K419("obballista"), M.ot_ko_lage(g, 1))
    ck(g["seats"][0]["life"] <= 0 and c_["Walking Ballista"]["id"] in g["seats"][1]["z"]["ex"], "Ob Nixilis: Schaden bis zum Sieg", g["seats"][0]["life"])
code, g, c_ = lage419(("Ob Nixilis, Captive Kingpin", "Legendary Creature — Demon", "{2}{B}{R}", "bf", "4/3"), ("Prosper, Tome-Bound", "Legendary Creature — Tiefling", "{2}{B}{R}", "bf", "1/4"), ("Reckless Fireweaver", "Creature — Human", "{1}{R}", "bf", "1/3"), ("Sensei's Divining Top", "Artifact", "{1}", "hand", None))
with M.OT_LOCK:
    r_ = M.ot_bot_combo(g, 1)
    ck(r_ and r_[0] == "botfx" and M.OT_COMBOS[r_[1]["k"]]["k"] == "topfeuer", "Sensei's Divining Top mit Prosper: Combo erkannt", r_)
    n_ = len(g["seats"][1]["z"]["hand"])
    M.OT_KO_ERG["topfeuer"](g, 1, c_["Prosper, Tome-Bound"], K419("topfeuer"), M.ot_ko_lage(g, 1))
    ck(g["seats"][0]["life"] == 0 and len(g["seats"][1]["z"]["hand"]) == n_ + 40, "Sensei's Divining Top: je Schaden eine Karte", (g["seats"][0]["life"], len(g["seats"][1]["z"]["hand"]) - n_))
code, g, c_ = lage419(("Malcolm, Keen-Eyed Navigator", "Legendary Creature — Siren Pirate", "{2}{U}", "bf", "2/2"), ("Weftstalker Ardent", "Creature — Drix Artificer", "{2}{R}", "bf", "2/3"), ("Trickery Charm", "Instant", "{U}", "hand", None), ("Test Stein 419", "Artifact", "{1}", "hand", None))
with M.OT_LOCK:
    r_ = M.ot_bot_combo(g, 1)
    ck(r_ and r_[0] == "play" and r_[1]["id"] == c_["Trickery Charm"]["id"], "Malcolm und Weftstalker Ardent: Combo erkannt", r_)
    M.OT_KO_ERG["ardent"](g, 1, c_["Malcolm, Keen-Eyed Navigator"], K419("ardent"), M.ot_ko_lage(g, 1))
    ck(g["seats"][0]["life"] <= 0 and c_["Test Stein 419"]["id"] in g["seats"][1]["z"]["bf"], "Weftstalker Ardent: Artefakt gewirkt, Gegner besiegt", g["seats"][0]["life"])
code, g, c_ = lage419(("Lumra, Bellow of the Woods", "Legendary Creature — Elemental Bear", "{4}{G}{G}", "bf", "6/6"), ("Springheart Nantuko", "Enchantment Creature — Insect Monk", "{1}{G}", "bf", "1/1"), ("Zuran Orb", "Artifact", "{0}", "bf", None), ("Lotus Cobra", "Creature — Snake", "{1}{G}", "bf", "2/1"), ("Test Wald 419", "Land", "", "hand", None))
with M.OT_LOCK:
    r_ = M.ot_bot_combo(g, 1)
    ck(not (r_ and r_[0] == "botfx" and M.OT_COMBOS[r_[1]["k"]]["k"] == "lumra"), "Lumra: Springheart Nantuko muss an Lumra liegen")
    c_["Springheart Nantuko"]["att"] = c_["Lumra, Bellow of the Woods"]["id"]
    r_ = M.ot_bot_combo(g, 1)
    ck(r_ and r_[0] == "botfx" and M.OT_COMBOS[r_[1]["k"]]["k"] == "lumra", "Lumra und Springheart Nantuko: Combo erkannt", (r_, g["seats"][1].get("bot_land"), g["tn"], [ot for ot in [M.ot_ko_passt(g, 1, K419("lumra"), M.ot_ko_lage(g, 1))]], len(M.ot_ko_laender(g, 1)), M.ot_bot_pay(g, 1, "{1}{G}", 0, pool=True)))
    l_ = g["seats"][1]["life"]
    M.OT_KO_ERG["lumra"](g, 1, c_["Lumra, Bellow of the Woods"], K419("lumra"), M.ot_ko_lage(g, 1))
    ck(g["seats"][1]["life"] == l_ + 1000 and sum(1 for x in g["seats"][1]["z"]["bf"] if "Insect" in g["cards"][x]["n"]) >= 20 and g["seats"][1]["pool"].get("G") == 99, "Lumra: Leben, Insekten und Mana")
code, g, c_ = lage419(("Lumra, Bellow of the Woods", "Legendary Creature — Elemental Bear", "{4}{G}{G}", "bf", "6/6"), ("Springheart Nantuko", "Enchantment Creature — Insect Monk", "{1}{G}", "hand", "1/1"), ("Zuran Orb", "Artifact", "{0}", "bf", None), ("Lotus Cobra", "Creature — Snake", "{1}{G}", "bf", "2/1"), ("Test Wald 419", "Land", "", "hand", None))
with M.OT_LOCK:
    r_ = M.ot_bot_combo(g, 1)
    ck(r_ and r_[0] == "play" and r_[1]["id"] == c_["Springheart Nantuko"]["id"], "Springheart Nantuko wird an Lumra gewirkt", r_)
    l_ = g["seats"][1]["life"]
    M.ot_ko_weiter(g, 1, (M.ot_move(g, 1, c_["Springheart Nantuko"], "hand", "bf"), c_["Springheart Nantuko"])[1], {"k": next(i for i, e in enumerate(M.OT_COMBOS) if e["k"] == "lumra2"), "s": 0})
    ck(c_["Springheart Nantuko"]["att"] == c_["Lumra, Bellow of the Woods"]["id"] and g["seats"][1]["life"] == l_ + 1000, "Springheart Nantuko liegt an Lumra, die Schleife läuft", (c_["Springheart Nantuko"]["att"], g["seats"][1]["life"]))
    e_ = mk_(g, 1, "Trickery Charm", "Instant", "{U}", "", "hand", None)
    ck(not M.ot_ko_halten(g, 1, e_), "Trickery Charm: ohne Partnerkarten im Deck nicht zurückhalten")
code, g, c_ = lage419(("Agatha's Soul Cauldron", "Legendary Artifact", "{2}", "bf", None), ("Incubation Druid", "Creature — Elf Druid", "{1}{G}", "bf", "0/2"), ("Devoted Druid", "Creature — Elf Druid", "{1}{G}", "gy", "0/2"), ("Exsanguinate", "Sorcery", "{X}{B}{B}", "hand", None))
with M.OT_LOCK:
    r_ = M.ot_bot_combo(g, 1)
    ck(r_ and r_[0] == "botfx" and M.OT_COMBOS[r_[1]["k"]]["k"] == "adapt", "Incubation Druid und Devoted Druid: Combo erkannt", r_)
code, g, c_ = lage419(("Clock of Omens", "Artifact", "{4}", "bf", None), ("Staff of Domination", "Artifact", "{3}", "bf", None), ("Test Riese 419", "Artifact Creature — Golem", "{9}", "bf", "9/9"))
with M.OT_LOCK:
    st_ = mk_(g, 1, "Test Stahl 419", "Artifact", "{3}", "You may have this artifact enter as a copy of any artifact on the battlefield.", "hand", None)
    M.ot_move(g, 1, st_, "hand", "bf")
    ck(st_["n"] == "Staff of Domination", "Sculpting Steel wählt das fehlende Combo-Teil statt der größten Kreatur", st_["n"])


# ---- Version 418: bezahlte Farben, Suchen als Ereignis, verzögertes Abwerfen, Einzelkarten
code, g = setup(["Mountain", "Mountain", "Forest", "Forest", "Island"])
with M.OT_LOCK:
    s_ = g["seats"][1]
    for x_ in s_["z"]["bf"]:
        g["cards"][x_]["tap"] = True

    def rein_(c_):
        g["active"], g["phase"], c_["etb"] = 1, "main1", g["tn"]
        g["prompts"], s_["z"]["hand"] = [], [c_["id"]]
        for f_ in ("bot_todo", "bot_todoq", "bot_passed"):
            s_.pop(f_, None)
        for y_ in s_["z"]["bf"]:
            g["cards"][y_]["tap"] = True
        M.ot_move(g, 1, c_, "hand", "bf")
        M.ot_ev_flush(g)
        M.ot_bot_run(g, code)
        M.ot_ev_flush(g)

    ck(M.ot_farb_geht(["R", "R", "G", "G", "U"], "RRGG") and not M.ot_farb_geht(["R", "G", "G", "U"], "RR") and M.ot_farb_geht(["RG", "RG", "G"], "RRG"), "Bezahlte Farben: Zuordnung")
    v_ = mk_(g, 1, "Vibrance", "Creature — Elemental Incarnation", "{3}{R/G}{R/G}", "When this creature enters, if {R}{R} was spent to cast it, this creature deals 3 damage to any target.\nWhen this creature enters, if {G}{G} was spent to cast it, search your library for a land card, reveal it, put it into your hand, then shuffle. You gain 2 life.", "hand", "4/4")
    v_["farbq"] = ["R", "R", "G", "U", "U"]
    M.ot_ev_flush(g)
    a0_, b0_ = g["seats"][0]["life"], s_["life"]
    rein_(v_)
    ck(g["seats"][0]["life"] == a0_ - 3 and s_["life"] == b0_, "Vibrance: {R}{R} bezahlt, {G}{G} nicht", (g["seats"][0]["life"], s_["life"], [x[2] for x in g["log"][-4:]]))
    n_ = mk_(g, 1, "Ob Nixilis, Captive Kingpin", "Legendary Creature — Demon", "{2}{B}{R}", "Flying, trample\nWhenever one or more opponents each lose exactly 1 life, put a +1/+1 counter on Ob Nixilis. Exile the top card of your library. Until your next end step, you may play that card.", "bf", "4/3")
    M.ot_ev_flush(g)
    x0_ = len(s_["z"]["ex"])
    M.ot_lose(g["seats"][0], 1)
    M.ot_ev_flush(g)
    ck(n_["cnt"] == 1 and len(s_["z"]["ex"]) == x0_ + 1 and g["cards"][s_["z"]["ex"][-1]].get("imp"), "Ob Nixilis: genau 1 Leben", (n_["cnt"], [x[2] for x in g["log"][-3:]]))
    M.ot_lose(g["seats"][0], 2)
    M.ot_ev_flush(g)
    ck(n_["cnt"] == 1, "Ob Nixilis: 2 Leben lösen nicht aus", n_["cnt"])
    w_ = mk_(g, 1, "Wan Shi Tong, Librarian", "Legendary Creature — Bird Spirit", "{X}{U}{U}", "Flash\nFlying, vigilance\nWhenever an opponent searches their library, put a +1/+1 counter on Wan Shi Tong and draw a card.", "bf", "1/1")
    M.ot_ev_flush(g)
    h_ = len(s_["z"]["hand"])
    M.ot_touch(g, f"{g['seats'][0]['name']} durchsucht die Bibliothek.", 0)
    M.ot_touch(g, f"{g['seats'][0]['name']} durchsucht die Bibliothek.", 0)
    M.ot_ev_flush(g)
    ck(w_["cnt"] == 1 and len(s_["z"]["hand"]) == h_ + 1, "Wan Shi Tong: Gegner sucht, einmal je Suche", (w_["cnt"], len(s_["z"]["hand"]) - h_))
code, g = setup(["Mountain", "Forest", "Island"])
with M.OT_LOCK:
    s_ = g["seats"][1]
    k_ = mk_(g, 1, "Casey Jones, Vigilante", "Legendary Creature — Human Berserker", "{1}{R}{R}", "When Casey Jones enters, draw three cards. At the beginning of your next upkeep, discard three cards at random.", "hand", "3/2")
    M.ot_ev_flush(g)
    h_ = len(s_["z"]["hand"])
    rein_(k_)
    ck(any("Casey Jones" in x[2] and "zieht 3" in x[2] for x in g["log"]) and g["abspaeter"][0]["n"] == 3, "Casey Jones: drei ziehen, drei später abwerfen", (h_, len(s_["z"]["hand"]), g.get("abspaeter")))
    h_ = len(s_["z"]["hand"])
    g["tn"] = g["abspaeter"][0]["tn"]
    M.ot_abspaeter(g, 1)
    ck(len(s_["z"]["hand"]) == h_, "Casey Jones: noch nicht im selben Zug")
    g["tn"] += 2
    M.ot_abspaeter(g, 1)
    ck(len(s_["z"]["hand"]) == h_ - 3 and not g["abspaeter"], "Casey Jones: Abwerfen im nächsten Versorgungssegment")
code, g = setup(["Mountain", "Forest", "Island"])
with M.OT_LOCK:
    s_ = g["seats"][1]
    sh_ = mk_(g, 1, "Clone Shell", "Artifact Creature — Shapeshifter", "{5}", "Imprint — When this creature enters, look at the top four cards of your library, exile one face down, then put the rest on the bottom of your library in any order.\nWhen this creature dies, turn the exiled card face up. If it's a creature card, put it onto the battlefield under your control.", "hand", "2/2")
    for q_ in range(4):
        mk_(g, 1, f"Test Oben {q_}", "Creature — Bear" if q_ == 1 else "Sorcery", "{4}{G}", "", "lib", "5/5" if q_ == 1 else None)
    rein_(sh_)
    ck(sh_.get("schale") and g["cards"][sh_["schale"]]["n"] == "Test Oben 1" and g["cards"][sh_["schale"]]["fd"], "Clone Shell: Kreatur verdeckt im Exil", (sh_.get("schale"), [x[2] for x in g["log"][-3:]]))
    M.ot_move(g, 1, sh_, "bf", "gy")
    M.ot_ev_flush(g)
    ck(any(g["cards"][x]["n"] == "Test Oben 1" and not g["cards"][x]["fd"] for x in s_["z"]["bf"]), "Clone Shell: Kreatur kommt beim Tod ins Spiel", [x[2] for x in g["log"][-3:]])
code, g = setup(["Mountain", "Forest", "Island"])
with M.OT_LOCK:
    s_ = g["seats"][1]
    a_ = mk_(g, 1, "Test Aura 418", "Enchantment — Aura", "{2}{W}", "Enchant creature\nEnchanted creature gets +3/+3.", "lib", None)
    am_ = mk_(g, 1, "Auratouched Mage", "Creature — Human Wizard", "{5}{W}", "When this creature enters, search your library for an Aura card that could enchant it. If this creature is still on the battlefield, put that Aura card onto the battlefield attached to it. Otherwise, reveal the Aura card and put it into your hand. Then shuffle.", "hand", "3/3")
    rein_(am_)
    ck(a_["id"] in s_["z"]["bf"] and a_.get("att") == am_["id"] and M.ot_bot_pt(g, am_) == (6, 6), "Auratouched Mage holt eine Aura", (a_.get("att"), M.ot_bot_pt(g, am_), [x[2] for x in g["log"][-3:]]))
code, g = setup(["Mountain", "Forest", "Island"])
with M.OT_LOCK:
    s_ = g["seats"][1]
    mk_(g, 1, "Divine Visitation", "Enchantment", "{3}{W}{W}", "If one or more creature tokens would be created under your control, that many 4/4 white Angel creature tokens with flying and vigilance are created instead.", "bf", None)
    M.ot_tfe(g, 1, am_, "Create two 1/1 white Soldier creature tokens.")
    M.ot_ev_flush(g)
    e_ = [g["cards"][x] for x in s_["z"]["bf"] if g["cards"][x]["n"] == "Angel 4/4"]
    ck(len(e_) == 2 and M.ot_bot_pt(g, e_[0]) == (4, 4) and M.ot_bot_has(g, e_[0], "Flying"), "Divine Visitation: Engel statt Soldaten", (len(e_), [x[2] for x in g["log"][-3:]]))
    ph_ = mk_(g, 1, "Phial of Galadriel", "Legendary Artifact", "{3}", "If you would draw a card while you have no cards in hand, draw two cards instead.\nIf you would gain life while you have 5 or less life, you gain twice that much life instead.\n{T}: Add one mana of any color.", "bf", None)
    s_["z"]["hand"].clear()
    ck(M.ot_draw(g, 1, 1) == 2 and M.ot_draw(g, 1, 1) == 1, "Phial of Galadriel: zwei Karten ohne Handkarten")
    s_["life"] = 4
    M.ot_tfe(g, 1, ph_, "You gain 3 life.")
    ck(s_["life"] == 10, "Phial of Galadriel: doppelter Lebensgewinn", s_["life"])
    mk_(g, 1, "Gisela, Blade of Goldnight", "Legendary Creature — Angel", "{4}{R}{W}{W}", "Flying, first strike\nIf a source would deal damage to an opponent or a permanent an opponent controls, that source deals double that damage to that player or permanent instead.\nIf a source would deal damage to you or a permanent you control, prevent half that damage, rounded up.", "bf", "5/5")
    q_ = mk_(g, 0, "Test Quelle 418", "Creature — Bear", "{1}{G}", "", "bf", "5/5")
    ck(M.ot_ers_schaden(g, q_, 5, 1) == 2, "Gisela: halber Schaden, aufgerundet verhindert", M.ot_ers_schaden(g, q_, 5, 1))
    bz_ = mk_(g, 0, "Test Zauber 418", "Creature — Bear", "{1}{G}", "", "hand", "5/5")
    M.ot_move(g, 0, bz_, "hand", "st")
    M.ot_tfe(g, 1, ph_, "Ausl unterschieben.")
    ck(g["seats"][0]["z"]["lib"][-1] == bz_["id"] and bz_["id"] not in g["stack"], "Subtlety: Zauber vom Stapel auf die Bibliothek")
    g["seats"][0]["z"]["hand"].clear()
    hk_ = mk_(g, 0, "Test Handkarte 418", "Sorcery", "{4}{B}", "", "hand", None)
    M.ot_tfe(g, 1, ph_, "Ausl handraub.")
    ck(hk_["id"] in g["seats"][0]["z"]["gy"], "Deceit: Gegner wirft die gewählte Karte ab")


# ---- Version 417: Karten, die als Kopie ins Spiel kommen
code, g = setup(["Island", "Island", "Island", "Island", "Island", "Island"])
KL = "You may have this creature enter as a copy of any creature on the battlefield"
with M.OT_LOCK:
    s_ = g["seats"][1]
    c0_ = mk_(g, 1, "Test Klon 417", "Creature — Shapeshifter", "{3}{U}", KL + ".", "hand", "0/0")
    ck(M.ot_nocast(g, 1, c0_) and not M.ot_nocast(g, 0, c0_), "Klon: der Computer wartet, bis es etwas zu kopieren gibt")
    r_ = mk_(g, 0, "Test Riese 417", "Creature — Giant", "{5}{G}", "When this creature enters, you gain 3 life.", "bf", "7/7")
    mk_(g, 0, "Test Wicht 417", "Creature — Goblin", "{R}", "", "bf", "1/1")
    ck(not M.ot_nocast(g, 1, c0_), "Klon: mit einem Ziel darf er gewirkt werden")
    l_ = s_["life"]
    M.ot_move(g, 1, c0_, "hand", "bf")
    M.ot_ev_flush(g)
    ck(c0_["n"] == "Test Riese 417" and "Giant" in c0_["t"] and M.ot_bot_pt(g, c0_) == (7, 7), "Klon wird die beste Kreatur", (c0_["n"], c0_["t"]))
    M.ot_bot_run(g, code) if False else None
    ck(any("eine Kopie von Test Riese 417" in x[2] for x in g["log"]), "Klon: steht im Protokoll")
    M.ot_move(g, 1, c0_, "bf", "gy")
    ck(c0_["n"] == "Test Klon 417", "Klon ist im Friedhof wieder er selbst", c0_["n"])
    b_ = mk_(g, 1, "Test Bild 417", "Creature — Illusion", "{1}{U}", KL + ", except it's an Illusion in addition to its other types and it has \"When this creature becomes the target of a spell or ability, sacrifice it.\"", "hand", "0/0")
    M.ot_move(g, 1, b_, "hand", "bf")
    ck("Illusion" in b_["t"] and "Giant" in b_["t"] and "becomes the target" in M.ot_botx(g, [b_["n"]])[b_["n"]]["text"], "Phantasmal Image: Ausnahme gilt", (b_["n"], b_["t"]))
    e_ = mk_(g, 1, "Test Funke 417", "Creature — Illusion", "{3}{U}", "You may have this creature enter as a copy of a creature or planeswalker you control, except it enters with an additional +1/+1 counter on it if it's a creature, it enters with an additional loyalty counter on it if it's a planeswalker, and it isn't legendary.", "hand", "0/0")
    lg_ = mk_(g, 1, "Test König 417", "Legendary Creature — Human", "{7}{W}{W}", "Whenever this creature attacks, draw three cards.", "bf", "9/9")
    M.ot_move(g, 1, e_, "hand", "bf")
    ck(e_["n"].startswith("Test König 417") and "Legendary" not in e_["t"] and e_["cnt"] == 1, "Spark Double: nicht legendär, eine Marke mehr", (e_["n"], e_["t"], e_["cnt"]))
    k2_ = mk_(g, 1, "Test Klon 417", "Creature — Shapeshifter", "{3}{U}", KL + ".", "hand", "0/0")
    M.ot_move(g, 1, k2_, "hand", "bf")
    ck(not k2_["n"].startswith("Test König") or "Legendary" not in k2_["t"], "Klon kopiert die eigene legendäre Kreatur nicht (Legendenregel)", (k2_["n"], k2_["t"]))
    a_ = mk_(g, 0, "Test Ring 417", "Artifact", "{1}", "{T}: Add {C}{C}.", "bf", None)
    st_ = mk_(g, 1, "Test Stahl 417", "Artifact", "{3}", "You may have this artifact enter as a copy of any artifact on the battlefield.", "hand", None)
    M.ot_move(g, 1, st_, "hand", "bf")
    ck(st_["n"] == "Test Ring 417" and M.ot_bot_mana(g, st_) and M.ot_bot_mana(g, st_)[0][0] == 2, "Sculpting Steel kopiert den Manastein", st_["n"])
    v_ = mk_(g, 1, "Test Vesuva 417", "Land", "", "You may have this land enter tapped as a copy of any land on the battlefield.", "hand", None)
    M.ot_move(g, 1, v_, "hand", "bf")
    ck(M.ot_land_tapped(g, 1, v_)[0] and v_["n"] == "Island", "Vesuva kommt getappt als Kopie eines Landes", v_["n"])
    d_ = mk_(g, 1, "Test Doppel 417", "Creature — Shapeshifter", "{4}{U}", "You may have this creature enter as a copy of any creature card in a graveyard.", "hand", "0/0")
    tt_ = mk_(g, 0, "Test Toter 417", "Creature — Zombie", "{4}{B}", "", "gy", "5/5")
    M.ot_move(g, 1, d_, "hand", "bf")
    ck(d_["n"] == "Test Toter 417", "Body Double kopiert aus dem Friedhof", d_["n"])
    h_ = mk_(g, 0, "Test Mensch 417", "Creature — Shapeshifter", "{3}{U}", KL + ".", "hand", "0/0")
    M.ot_move(g, 0, h_, "hand", "bf")
    p_ = next((p for p in g["prompts"] if p["kind"] == "choice" and p.get("cid") == h_["id"]), None)
    ck(p_ and p_["opts"][-1] == "Nicht kopieren" and h_["n"] == "Test Mensch 417", "Menschen werden gefragt", p_ and p_["opts"])
    M.ot_tfe(g, 0, h_, "Ausl klon " + r_["id"] + ".")
    ck(h_["n"] == "Test Riese 417", "Menschen: die gewählte Kreatur wird kopiert", h_["n"])
    pm_ = mk_(g, 1, "Test Mimic 417", "Creature — Shapeshifter", "{4}{G}{U}", "You may have this creature enter as a copy of any creature on the battlefield, except it has \"At the beginning of your upkeep, if this creature isn't a token, create a token that's a copy of this creature.\"", "hand", "0/0")
    M.ot_move(g, 1, pm_, "hand", "bf")
    ck("isn't a token" in M.ot_botx(g, [pm_["n"]])[pm_["n"]]["text"] and M.ot_botx(g, [b_["n"]])[b_["n"]]["text"].count("becomes the target") == 1 and pm_["n"] != b_["n"], "Zwei Kopien derselben Karte mit verschiedenen Ausnahmen", (pm_["n"], b_["n"]))
    vor_ = len(g["seats"][1]["z"]["bf"])
    M.ot_tfe(g, 1, pm_, "Ausl mimikprog.")
    ck(len(g["seats"][1]["z"]["bf"]) == vor_ + 1 and g["cards"][g["seats"][1]["z"]["bf"][-1]]["tok"], "Progenitor Mimic erzeugt eine Spielstein-Kopie")
    ck(M.ot_kopf("Test Bär (Kopie 3)") == "Test Bär" and M.ot_kopf("Clone X (Kopie von Test Bär)") == "Test Bär" and M.ot_kopf("Fire // Ice") == "Fire", "Kopien behalten die Kartenregeln ihres Vorbilds")
    ck((M.OT_EV_KARTE.get(M.ot_kopf("Cataclysmic Gearhulk (Kopie 2)")) or ("",))[0].startswith("each player chooses"), "Kopie des Cataclysmic Gearhulk kennt ihre Wirkung")
    ca_ = mk_(g, 1, "Test Wicht 417 (Kopie)", "Creature — Goblin", "{R}", "", "bf", "1/1")
    s_.pop("bot_todo", None)
    M.ot_tfe(g, 1, ca_, "Ausl zwilling.")
    ck(g["cards"][(s_.get("bot_todo") or {"target": ca_["id"]})["target"]]["n"] == "Test Wicht 417" and s_["bot_todo"]["act"] == "destroy", "Callidus Assassin zerstört die Kreatur gleichen Namens")


# ---- Version 416: weitere Combos aus Turnierdecks
code, g = setup(["Swamp", "Swamp", "Swamp", "Island", "Forest"])
K416 = lambda k: next(e for e in M.OT_COMBOS if e["k"] == k)
L416 = lambda: M.ot_ko_lage(g, 1)
with M.OT_LOCK:
    s_ = g["seats"][1]
    sv_ = mk_(g, 1, "Time Sieve", "Artifact", "{U}{B}", "{T}, Sacrifice five artifacts: Take an extra turn after this one.", "bf", None)
    ck(not K416("sieb")["bed"](g, 1, L416()), "Time Sieve: ohne fünf Artefakt-Spielsteine nichts")
    for k_ in range(6):
        t_ = mk_(g, 1, "Clue" if k_ < 3 else "Treasure", "Token Artifact — " + ("Clue" if k_ < 3 else "Treasure"), "", "", "bf", None)
        t_["tok"] = True
    ck(K416("sieb")["bed"](g, 1, L416()), "Time Sieve: fünf Spielsteine reichen")
    M.ot_ko_e_zug(g, 1, sv_, K416("sieb"), L416())
    ck(g.get("xturns") == [1] and sv_["tap"] and sum(1 for x in Z(g, "bf") if g["cards"][x]["tok"]) == 1, "Time Sieve: fünf geopfert, Zusatzzug", (g.get("xturns"), len(Z(g, "bf"))))
    ck(any(g["cards"][x]["n"] == "Treasure" for x in Z(g, "bf") if g["cards"][x]["tok"]), "Time Sieve: Hinweise gehen vor Schätzen")
    g["xturns"] = []
    a_, b_ = mk_(g, 1, "Hullbreaker Horror", "Creature — Kraken Horror", "{5}{U}{U}", "", "bf", "7/8"), mk_(g, 1, "Sol Ring", "Artifact", "{1}", "{T}: Add {C}{C}.", "bf", None)
    ck(M.ot_ko_steine(g, L416())[0] <= 0, "Hullbreaker Horror: Sol Ring allein reicht nicht", M.ot_ko_steine(g, L416()))
    c_ = mk_(g, 1, "Ornithopter", "Artifact Creature — Thopter", "{0}", "Flying", "hand", "0/2")
    ck(M.ot_ko_steine(g, L416())[0] == 1, "Hullbreaker Horror: Sol Ring und eine Karte für {0}", M.ot_ko_steine(g, L416()))
    c_["m"] = "{U}"
    ck(M.ot_ko_steine(g, L416())[0] <= 0, "Hullbreaker Horror: farbige Kosten zählen nicht")
    for k_ in range(2):
        mk_(g, 1, "Staff of Domination", "Artifact", "{3}", "{1}: Untap this artifact.", "bf", None)
    ck(not K416("clock")["bed"](g, 1, L416()), "Clock of Omens: ohne Manastein nicht")
    v_ = mk_(g, 1, "Mana Vault", "Artifact", "{1}", "{T}: Add {C}{C}{C}.", "bf", None)
    ck(bool(K416("clock")["bed"](g, 1, L416())), "Clock of Omens: zwei Staffs und ein Manastein")
    ck(M.ot_ko_burden(55) == 10 and M.ot_ko_burden(1) == 1, "The One Ring: Runden für 55 Karten")
    n0_ = len(Z(g, "hand"))
    o_ = mk_(g, 1, "Thassa's Oracle", "Creature — Merfolk Wizard", "{U}{U}", "", "hand", "1/3")
    M.ot_ko_abwurf(g, 1, 50, "Test")
    ck(Z(g, "hand") == [o_["id"]], "Abwurf einer Schleife behält Thassa's Oracle", [g["cards"][x]["n"] for x in Z(g, "hand")])
    l_ = s_["life"]
    M.ot_ko_e_leben(g, 1, o_, {"von": "Zuran Orb"}, {})
    ck(s_["life"] == l_ + 1000, "Zuran Orb und Badgermole Cub: beliebig viel Leben")
    e_ = K416("song-bonus")
    ck(e_["mana"] == "{3}{R}", "Bonus Round, Seething Song und Reiterate: richtige Startkosten")


# ---- Version 415: weitere Ersatzeffekte für Schaden
code, g = setup(["Forest"])
with M.OT_LOCK:
    tu_ = mk_(g, 1, "Charging Tuskodon", "Creature — Dinosaur", "{3}{R}{R}", "Trample\nIf this creature would deal combat damage to a player, it deals double that damage to that player instead.", "bf", "4/4")
    a_ = mk_(g, 1, "Test Echse 415", "Creature — Lizard", "{2}{R}", "", "bf", "3/3")
    b_ = mk_(g, 1, "Test Wolf 415", "Creature — Wolf", "{1}{G}", "", "bf", "2/2")
    S415 = lambda y, n, **k: M.ot_ers_schaden(g, y, n, 0, **k)
    ck((S415(tu_, 4), S415(tu_, 4, spieler=False), S415(tu_, 4, kampf=False)) == (8, 4, 4), "Charging Tuskodon verdoppelt nur Kampfschaden an Spielern")
    f_ = mk_(g, 1, "Inquisitor's Flail", "Artifact — Equipment", "{2}", "If equipped creature would deal combat damage, it deals double that damage instead.", "bf", None)
    f_["att"] = b_["id"]
    ck((S415(b_, 2), S415(b_, 2, kampf=False), S415(a_, 3, spieler=False, opfer=b_["id"]), S415(a_, 3)) == (4, 2, 6, 3), "Inquisitor's Flail verdoppelt in beide Richtungen")
    f_["att"] = None
    o_ = mk_(g, 1, "Obosh, the Preypiercer", "Legendary Creature — Hellion Horror", "{3}{B/R}{B/R}", "If a source you control with an odd mana value would deal damage to a permanent or player, it deals double that damage to that permanent or player instead.", "bf", "3/5")
    ck((S415(a_, 3), S415(b_, 2)) == (6, 2), "Obosh verdoppelt nur bei ungeradem Manawert")
    g["seats"][1]["z"]["bf"].remove(o_["id"])
    u_ = mk_(g, 1, "Uncivil Unrest", "Enchantment", "{4}{R}", "If a creature you control with a +1/+1 counter on it would deal damage to a permanent or player, it deals double that damage instead.", "bf", None)
    vor_ = S415(b_, 2)
    b_["cnt"] = 1
    ck((vor_, S415(b_, 3)) == (2, 6), "Uncivil Unrest verdoppelt nur mit Marke", (vor_, S415(b_, 3)))
    b_["cnt"] = 0
    w_ = mk_(g, 1, "Fated Firepower", "Enchantment", "{X}{R}{R}", "If a source you control would deal damage to an opponent or a permanent an opponent controls, it deals that much damage plus an amount of damage equal to the number of fire counters on this enchantment instead.", "bf", None)
    w_["cnt"] = 2
    ck((S415(a_, 3), M.ot_ers_schaden(g, a_, 3, 1)) == (5, 3), "Fated Firepower: zwei Schaden mehr, nur gegen Gegner")
    mk_(g, 1, "Mauhúr, Uruk-hai Captain", "Legendary Creature — Orc Soldier", "{B}{R}", "If one or more +1/+1 counters would be put on an Army, Goblin, or Orc you control, that many plus one +1/+1 counters are put on it instead.", "bf", "2/2")
    k_ = mk_(g, 1, "Test Goblin 415", "Creature — Goblin", "{R}", "", "bf", "1/1")
    M.ot_ersatz(g)
    k_["cnt"], a_["cnt"] = 2, 2
    M.ot_ersatz(g)
    ck((k_["cnt"], a_["cnt"]) == (3, 2), "Mauhúr: eine Marke mehr nur für Army, Goblin und Orc", (k_["cnt"], a_["cnt"]))


# ---- Version 414: Spirit Guide gibt Mana aus der Hand
code, g = setup(["Forest", "Forest"])
SG_ = "Exile this card from your hand: Add {G}."
with M.OT_LOCK:
    g["active"], g["phase"] = 1, "main1"
    for x_ in list(Z(g, "hand")):
        g["seats"][1]["z"]["hand"].remove(x_)
    for x_ in list(Z(g, "bf")):
        g["cards"][x_]["tap"] = not ("Forest" in g["cards"][x_]["n"])
    for _ in range(3):
        mk_(g, 1, "Forest", "Basic Land — Forest", "", "{T}: Add {G}.", "bf", None)
    n_ = sum(1 for x_ in Z(g, "bf") if "Forest" in g["cards"][x_]["n"])
    s_ = mk_(g, 1, "Test Guide 414", "Creature — Ape Spirit", "{9}{G}", SG_, "hand", "2/2")
    ck(M.ot_bot_guide(g, 1, [0]) is None, "Ohne passende Karte bleibt der Guide auf der Hand")
    d_ = mk_(g, 1, "Test Riese 414", "Creature — Giant", "{%d}{G}" % n_, "", "hand", "5/5")
    r_ = M.ot_bot_guide(g, 1, [0])
    ck(bool(r_) and r_[1] == {"kind": "guide", "id": s_["id"]} and not any(g["cards"][x_].get("botspell") for x_ in Z(g, "hand")), "Der Guide hilft beim Bezahlen", (r_, n_, g["turn"]))
    f_ = M.ot_guide_tun(g, 1, {"id": s_["id"]})
    ck(f_ is None and s_["id"] in Z(g, "ex") and g["seats"][1]["pool"].get("G") == 1, "Exil und ein grünes Mana im Pool", (f_, g["seats"][1]["pool"]))
    ck(M.ot_bot_pay(g, 1, d_["m"], 0, skip=d_["id"], pool=True) is not None, "Damit ist die Karte bezahlbar")


# ---- Version 413: Kostensenkung bis zum nächsten Zug, Manakreaturen, Combos ohne Orakel
code, g = setup(["Forest", "Island"])
r_ = mk_(g, 1, "Test Ral 413", "Legendary Planeswalker — Ral", "{2}", "x", "bf", None)
z_ = mk_(g, 1, "Test Blitz 413", "Instant", "{2}{R}", "Test Blitz 413 deals 2 damage to any target.", "hand", None)
with M.OT_LOCK:
    M.ot_tfe(g, 1, r_, "Until your next turn, instant and sorcery spells you cast cost {1} less to cast.")
    ck(M.ot_cost_less(g, 1, z_) == 1 and M.ot_cost_less(g, 1, r_) == 0, "Spontanzauber kosten {1} weniger", [x[2] for x in g["log"][-2:]])
    M.ot_goad_expire(g, 1)
    ck(M.ot_cost_less(g, 1, z_) == 0, "Mit dem nächsten eigenen Zug endet das")
    d_ = mk_(g, 1, "Incubation Druid", "Creature — Elf Druid", "{1}{G}", "{T}: Add one mana of any type that a land you control could produce. If this creature has a +1/+1 counter on it, add three mana of that type instead.", "bf", "0/2")
    a_ = M.ot_bot_mana(g, d_)
    d_["cnt"] = 3
    b_ = M.ot_bot_mana(g, d_)
    ck(a_ and a_[0][0] == 1 and "G" in a_[0][1] and b_[0][0] == 3, "Incubation Druid: ein Mana, mit Marke drei", (a_, b_))
    e_ = mk_(g, 1, "Selvala, Heart of the Wilds", "Legendary Creature — Elf Scout", "{1}{G}{G}", "{G}, {T}: Add X mana in any combination of colors, where X is the greatest power among creatures you control.", "bf", "2/3")
    mk_(g, 1, "Test Riese 413", "Creature — Giant", "{5}{G}", "", "bf", "7/7")
    for x_ in Z(g, "bf"):
        if "Forest" in g["cards"][x_]["n"]:
            g["cards"][x_]["tap"] = False
    ck(M.ot_bot_mana(g, e_) == [(6, "WUBRG")], "Selvala: größte Stärke, ein Mana bezahlt", M.ot_bot_mana(g, e_))
    ck(not M.OT_KO_TITHE(g, 1), "Smothering Tithe wird gezählt")
    e413 = next(e for e in M.OT_COMBOS if e["k"] == "vilis")
    g["seats"][1]["z"]["lib"] = [mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "lib", None)["id"] for _ in range(60)] and list(dict.fromkeys(g["seats"][1]["z"]["lib"]))
    ck(e413["bed"](g, 1, M.ot_ko_lage(g, 1)), "Vilis und Sheoldred lohnen sich auch ohne Thassa's Oracle", len(g["seats"][1]["z"]["lib"]))


# ---- Version 412: Wahl beim Betreten, Modular, Springleaf Drum
def rein412(sitz, name, text, typ="Creature — Beast", pt="2/2", extra=()):
    code, g = setup(["Forest"])
    ex_ = [mk_(g, sitz, *e_) for e_ in extra]
    c_ = mk_(g, sitz, name, typ, "{3}{G}", text, "hand", pt)
    with M.OT_LOCK:
        g["active"], g["phase"] = sitz, "main1"
        for e_ in ex_:
            e_["tok"] = True
        M.ot_move(g, sitz, c_, "hand", "bf")
        M.ot_ersatz(g)
    return code, g, c_, ex_


SA_ = ("Test Spross 412", "Creature — Saproling", "", "", "bf", "1/1")
code, g, c_, ex_ = rein412(1, "Test Fresser 412", "Devour 2 (As this creature enters, you may sacrifice any number of creatures.)\nWhen this creature enters, draw a card for each creature it devoured.", extra=(SA_, SA_))
ck(c_["cnt"] == 4 and not any(e_["id"] in Z(g, "bf") for e_ in ex_), "Devour: zwei Spielsteine, vier Marken", (c_["cnt"], [x[2] for x in g["log"][-4:]]))
ck(M.ot_tfsatz(c_, "Draw a card for each creature it devoured.") == "Draw 2 cards.", "„for each creature it devoured“", M.ot_tfsatz(c_, "Draw a card for each creature it devoured."))
code, g, c_, ex_ = rein412(1, "Test Rabauke 412", "Riot (This creature enters with your choice of a +1/+1 counter or haste.)", pt="4/4")
with M.OT_LOCK:
    ck(M.ot_bot_has(g, c_, "Haste") and c_["cnt"] == 0, "Riot: Haste vor dem Angriff")
code, g, c_, ex_ = rein412(0, "Test Rabauke 412", "Riot (This creature enters with your choice of a +1/+1 counter or haste.)", pt="4/4")
p_ = next((p for p in g["prompts"] if p["state"] == "open" and p["kind"] == "choice"), None)
r_ = act(code, "answer", pid=p_["id"], w=0) if p_ else {}
ck(c_["cnt"] == 1, "Riot: der Mensch wählt", (r_.get("error"), p_ and p_["opts"]))
code, g, c_, ex_ = rein412(1, "Test Entfesselter 412", "Unleash (You may have this creature enter with a +1/+1 counter on it. It can't block as long as it has a +1/+1 counter on it.)")
with M.OT_LOCK:
    ck(c_["cnt"] == 1 and M.ot_cant_block(g, c_), "Unleash: Marke, aber kein Blocken", c_["cnt"])
code, g, c_, ex_ = rein412(1, "Test Verstärker 412", "Amplify 2 (As this creature enters, …)", extra=(("Test Artgenosse 412", "Creature — Beast", "{G}", "", "hand", "1/1"),))
ck(c_["cnt"] == 2, "Amplify zählt passende Handkarten", c_["cnt"])
code, g, c_, ex_ = rein412(1, "Test Arcbound 412", "Modular 3 (This creature enters with three +1/+1 counters on it.)", typ="Artifact Creature — Golem", pt="0/0", extra=(("Test Drache 412", "Artifact Creature — Dragon", "{4}", "Flying", "bf", "3/3"),))
with M.OT_LOCK:
    M.ot_sac(g, 1, c_, "Test"); M.ot_ev_flush(g)
ck(ex_[0]["cnt"] == 3, "Modular: Marken wandern weiter", (ex_[0]["cnt"], [x[2] for x in g["log"][-4:]]))
code, g = setup(["Forest"])
d_ = mk_(g, 1, "Test Trommel 412", "Artifact", "{1}", "{T}, Tap an untapped creature you control: Add one mana of any color.", "bf")
with M.OT_LOCK:
    for x_ in Z(g, "bf"):
        if "Creature" in g["cards"][x_]["t"]:
            g["cards"][x_]["tap"] = True
    ck(M.ot_bot_mana(g, d_) == [], "Trommel ohne Kreatur: kein Mana")
    e_ = mk_(g, 1, "Test Maus 412", "Creature — Mouse", "{G}", "", "bf", "1/1")
    ck(M.ot_bot_mana(g, d_) == [(1, "WUBRG")], "Trommel mit Kreatur: ein Mana")
    M.ot_quelle_opfer(g, 1, d_)
    ck(e_["tap"], "Die Kreatur wird dafür getappt")


# ---- Version 411: Abstimmungen
def vot411(name, text, typ="Sorcery", zone="hand"):
    code, g = setup(["Forest"])
    c_ = mk_(g, 1, name, typ, "{3}{G}", text, zone, "2/2")
    return code, g, c_


def ab411(g, c_, wahl):
    """Abstimmung starten und die Stimme des Menschen abgeben."""
    with M.OT_LOCK:
        M.ot_tfe(g, 1, c_, "Ausl votum.")
    fr_ = [p for p in g["prompts"] if p["state"] == "open" and p["kind"] == "choice"]
    r_ = [act(g["code"], "answer", pid=p["id"], w=wahl) for p in fr_]
    return fr_, r_


code, g, c_ = vot411("Tivit, Seller of Secrets", "x", "Legendary Creature — Sphinx", "bf")
fr_, r_ = ab411(g, c_, 1)
ck(len(fr_) == 1 and "Schatz" in fr_[0]["opts"][1], "Der Mensch wird gefragt", fr_ and fr_[0]["opts"])
tk_ = [g["cards"][x]["n"] for x in Z(g, "bf") if g["cards"][x]["tok"]]
ck(len(tk_) == 2 and any("Treasure" in x for x in tk_) and not g["votum"], "Je Stimme eine Wirkung", (tk_, r_[0].get("error"), [x[2] for x in g["log"][-4:]]))

code, g, c_ = vot411("Plea for Power", "Will of the council — Starting with you, each player votes for time or knowledge. If time gets more votes, take an extra turn after this one. If knowledge gets more votes or the vote is tied, draw three cards.")
with M.OT_LOCK:
    g["seats"][1]["z"]["lib"][:0] = [mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "lib", None)["id"] for _ in range(0)]
    ck(M.ot_bot_fx_plan(g, 1, c_, M.ot_botx(g, [c_["n"]])[c_["n"]]["text"]) is not None, "Der Zauberspruch ist lesbar")
h_ = len(Z(g, "hand"))
ab411(g, c_, 1)
ck(any("Computer zieht 3 Karten" in x[2] for x in g["log"]), "Gleichstand: drei Karten", (len(Z(g, "hand")) - h_, [x[2] for x in g["log"][-4:]]))

code, g, c_ = vot411("Council's Judgment", "Will of the council — Starting with you, each player votes for a nonland permanent you don't control. Exile each permanent with the most votes or tied for most votes.")
a_ = mk_(g, 0, "Test Riese 411", "Creature — Giant", "{5}{G}", "", "bf", "6/6")
b_ = mk_(g, 0, "Test Maus 411", "Creature — Mouse", "{G}", "", "bf", "1/1")
fr_, r_ = ab411(g, c_, 1)
for p_ in [p for p in g["prompts"] if p["state"] == "open"]:
    act(code, "answer", pid=p_["id"], act="accept")
ck(not {a_["id"], b_["id"]} & set(H(g, "bf")) and len(H(g, "ex")) >= 2, "Gleichstand: beide Karten gehen ins Exil", ([x[2] for x in g["log"][-5:]], [(p["kind"], p["state"]) for p in g["prompts"]]))

code, g, c_ = vot411("Trap the Trespassers", "x", "Instant")
a_ = mk_(g, 0, "Test Riese 411", "Creature — Giant", "{5}{G}", "", "bf", "6/6")
fr_, r_ = ab411(g, c_, 0)
ck(any('erhält 2 Betäubungsmarken' in x[2] for x in g['log']), "Zwei Stimmen, zwei Betäubungsmarken", (a_['tap'], a_.get('nountap'), [x[2] for x in g['log'][-4:]]))

code, g, c_ = vot411("Elrond of the White Council", "x", "Legendary Creature — Elf", "bf")
a_ = mk_(g, 0, "Test Maus 411", "Creature — Mouse", "{G}", "", "bf", "1/1")
fr_, r_ = ab411(g, c_, 0)
for p_ in [p for p in g["prompts"] if p["state"] == "open" and p["to"] == 0 and p["kind"] == "choice"]:
    act(code, "answer", pid=p_["id"], w=0)
ck(a_["id"] in Z(g, "bf"), "Fellowship: Kontrolle über die Kreatur des Abstimmenden", [x[2] for x in g["log"][-4:]])

code, g, c_ = vot411("Tivit, Seller of Secrets", "x", "Legendary Creature — Sphinx", "bf")
mk_(g, 1, "Test Broker 411", "Creature — Human", "{G}", "While voting, you may vote an additional time. (The votes can be for different choices or for the same choice.)", "bf", "1/1")
gk_ = mk_(g, 1, "Grudge Keeper", "Creature — Zombie", "{B}", "Whenever players finish voting, each opponent who voted for a choice you didn't vote for loses 2 life.", "bf", "2/1")
l_ = g["seats"][0]["life"]
with M.OT_LOCK:
    M.ot_tfe(g, 1, c_, "Ausl votum.")
bot_ = [x[1] for x in g["votum"][0]["st"]]
ck(len(bot_) == 2, "Zusätzliche Stimme", bot_)
p_ = [p for p in g["prompts"] if p["state"] == "open"][-1]
act(code, "answer", pid=p_["id"], w=0 if bot_[0] == "bribery" else 1)
with M.OT_LOCK:
    M.ot_ev_flush(g)
ck(g["seats"][0]["life"] == l_ - 2, "Grudge Keeper: andere Stimme kostet 2 Leben", (l_ - g["seats"][0]["life"], [x[2] for x in g["log"][-5:]]))

code, g, c_ = vot411("Path of the Enigma", "Target player draws four cards.\nWill of the Planeswalkers — Starting with you, each player votes for planeswalk or chaos. If planeswalk gets more votes, planeswalk. If chaos gets more votes or the vote is tied, chaos ensues.")
with M.OT_LOCK:
    ck(M.ot_bot_fx_plan(g, 1, c_, M.ot_botx(g, [c_["n"]])[c_["n"]]["text"]) is not None, "Ohne Weltenkarten zählt nur der erste Satz")
code, g, c_ = vot411("Sail into the West", "x")
ab411(g, c_, 0)
ck(not g["votum"], "Sail into the West läuft durch", [x[2] for x in g["log"][-4:]])

# Jede Möglichkeit jeder Abstimmung muss die Effektsprache verstehen
code, g, c_ = vot411("Test Sprecher 411", "x", "Creature — Human", "bf")
with M.OT_LOCK:
    un_ = [(n_, x_[0]) for n_, v_ in M.OT_VOTUM.items() for x_ in v_[1] if M.ot_bot_fx_plan(g, 1, c_, x_[2], {"player": 0, "evo": 0, "self": c_, "it": c_, "ev_": True, "probe": True}) is None]
ck(not un_, "Alle Möglichkeiten sind lesbar", un_)
with M.OT_LOCK:
    au_ = []
    for n_, v_ in M.OT_VOTUM.items():
        try:
            g["cards"][c_["id"]]["n"] = n_
            M.ot_tfe(g, 1, c_, "Ausl votum.")
            for p in [p for p in g["prompts"] if p["state"] == "open" and p["kind"] == "choice"]:
                M.ot_ev_wahl(g, p, 0); p["state"] = "done"
        except Exception as e_:
            au_.append((n_, repr(e_)))
ck(not au_, "Alle Abstimmungen laufen ohne Fehler", au_)


# ---- Version 410: Ersatzeffekte für Marken, Spielsteine und Lebensgewinn
def ers410(*karten, sitz=1):
    code, g = setup(["Forest"])
    r_ = [mk_(g, sitz, n_, t_, "{3}{G}", x_, "bf", "2/2") for n_, t_, x_ in karten]
    with M.OT_LOCK:
        M.ot_ersatz(g)
    return code, g, r_


def tok410(g, sitz=1):
    return [g["cards"][x]["n"] for x in g["seats"][sitz]["z"]["bf"] if g["cards"][x]["tok"]]


DS_ = ("Test Season 410", "Enchantment", "If an effect would create one or more tokens under your control, it creates twice that many of those tokens instead.\nIf an effect would put one or more counters on a permanent you control, it puts twice that many of those counters on that permanent instead.")
HS_ = ("Test Scales 410", "Enchantment", "If one or more +1/+1 counters would be put on a creature you control, that many plus one +1/+1 counters are put on it instead.")
BR_ = ("Test Bär 410", "Creature — Bear", "")
code, g, r_ = ers410(DS_, HS_, BR_)
with M.OT_LOCK:
    M.ot_ev_run(g, 1, r_[0], "Create two 1/1 green Saproling creature tokens.", {"player": 1, "self": r_[0], "it": r_[0]})
    ck(len(tok410(g)) == 4, "Doubling Season: vier statt zwei Spielsteine", tok410(g))
    M.ot_ev_run(g, 1, r_[2], "Put a +1/+1 counter on target creature you control.", {"player": 1, "self": r_[2], "it": r_[2], "tapziel": False})
    summe_ = sum(g["cards"][x]["cnt"] for x in Z(g, "bf"))
    ck(summe_ == 4, "Eine Marke: erst plus eins, dann verdoppelt", (summe_, [x[2] for x in g["log"][-3:]]))
    M.ot_ersatz(g)
    ck(sum(g["cards"][x]["cnt"] for x in Z(g, "bf")) == 4 and len(tok410(g)) == 4, "Danach bleibt es dabei")
    c_ = mk_(g, 1, "Test Hydra 410", "Creature — Hydra", "{G}", "This creature enters with two +1/+1 counters on it.", "hand", "0/0")
    M.ot_move(g, 1, c_, "hand", "bf"); M.ot_ersatz(g)
    ck(c_["cnt"] == 6, "Auch Marken beim Betreten", c_["cnt"])
    h_ = mk_(g, 0, "Test Gegner 410", "Creature — Bear", "{G}", "", "bf", "2/2")
    h_["cnt"] = 1; M.ot_ersatz(g)
    ck(h_["cnt"] == 1, "Kreaturen der Gegner bleiben unberührt")
r_ = act(code, "cnt", id=h_["id"], d=1)
ck(h_["cnt"] == 2, "Von Hand gelegt zählt genau einmal")

code, g, r_ = ers410(("Test Eichhorn 410", "Creature — Squirrel", "If one or more tokens would be created under your control, those tokens plus that many 1/1 green Squirrel creature tokens are created instead."),
                     ("Test Xorn 410", "Creature — Elemental", "If you would create one or more Treasure tokens, instead create those tokens plus an additional Treasure token."))
with M.OT_LOCK:
    M.ot_ev_run(g, 1, r_[1], "Create a Treasure token.", {"player": 1, "self": r_[1], "it": r_[1]})
    ck(sum("Treasure" in x for x in tok410(g)) == 2 and sum("Squirrel" in x for x in tok410(g)) >= 1, "Zusätzliche Spielsteine anderer Art", tok410(g))
    vor_ = len(tok410(g, 0))
    M.ot_ev_run(g, 0, r_[1], "Create a Treasure token.", {"player": 0, "self": r_[1], "it": r_[1]})
    ck(len(tok410(g, 0)) == vor_ + 1, "Beim Gegner nur ein Schatz", tok410(g, 0))

code, g, r_ = ers410(("Test Faithmender 410", "Creature — Rhox", "Lifelink\nIf you would gain life, you gain twice that much life instead."),
                     ("Test Remedy 410", "Enchantment", "If an opponent would gain life, that player loses that much life instead."))
with M.OT_LOCK:
    a_, b_ = g["seats"][0]["life"], g["seats"][1]["life"]
    M.ot_lose(g["seats"][1], -3); M.ot_ersatz(g)
    M.ot_lose(g["seats"][0], -2); M.ot_ersatz(g)
    ck(g["seats"][1]["life"] == b_ + 6 and g["seats"][0]["life"] == a_ - 2, "Doppeltes Leben für mich, Verlust statt Gewinn für den Gegner", (g["seats"][1]["life"] - b_, g["seats"][0]["life"] - a_))
    M.ot_lose(g["seats"][1], 4); M.ot_ersatz(g)
    ck(g["seats"][1]["life"] == b_ + 2, "Lebensverlust bleibt unverändert")
r_ = act(code, "life", d=5)
ck(g["seats"][0]["life"] == a_ + 3, "Von Hand gesetztes Leben bleibt", g["seats"][0]["life"] - a_)

code, g, r_ = ers410(("Test Furnace 410", "Enchantment", "If a source would deal damage to a permanent or player, it deals double that damage to that permanent or player instead."),
                     ("Test Tyrann 410", "Creature — Dragon", "If a source you control would deal damage to an opponent or a permanent an opponent controls, it deals double that damage instead."), BR_)
with M.OT_LOCK:
    y_ = r_[2]
    ck([M.ot_ers_schaden(g, y_, 3, 0), M.ot_ers_schaden(g, y_, 3, 1), M.ot_ers_schaden(g, y_, 3, 0, False)] == [12, 6, 12], "Schaden verdoppelt sich je Ersatzeffekt",
       [M.ot_ers_schaden(g, y_, 3, 0), M.ot_ers_schaden(g, y_, 3, 1), M.ot_ers_schaden(g, y_, 3, 0, False)])
    a_ = g["seats"][0]["life"]
    M.ot_ev_burn(g, 1, y_, 0, 2)
    ck(g["seats"][0]["life"] == a_ - 8, "Auslöser mit Schaden: 2 werden 8", a_ - g["seats"][0]["life"])
    a_ = g["seats"][0]["life"]
    M.ot_combat(g, {"id": 99, "kind": "attack", "from": 1, "to": 0, "state": "open", "atk": [{"id": y_["id"], "n": y_["n"], "p": 2, "cmd": False}], "answers": {}}, {}, None)
    ck(g["seats"][0]["life"] == a_ - 8, "Kampfschaden: 2 werden 8", (a_ - g["seats"][0]["life"], [x[2] for x in g["log"][-3:]]))


# ---- Version 409: Karten kommen mit ihren Marken ins Spiel
def rein409(text, typ="Creature — Hydra", pt="0/0", sitz=1, vorher=(), von="hand", wie=None, **mehr):
    code, g = setup(["Forest"])
    for i_, (t_, x_) in enumerate(vorher):
        mk_(g, sitz, f"Test Vorher {i_} 409", t_, "{1}{G}", x_, "bf", "3/3")
    c = mk_(g, sitz, "Test Marke 409", typ, "{2}{G}", text, von, pt)
    c.update(mehr)
    with M.OT_LOCK:
        if wie:
            Z(g, von).remove(c["id"]); g["seats"][sitz]["z"]["st"].append(c["id"]); g.setdefault("stack", []).append(c["id"]); c["wie"] = wie
            g["stack"].remove(c["id"])
            von = "st"
        M.ot_move(g, sitz, c, von, "bf")
        M.ot_ev_flush(g)
    return g, c


for sitz_ in (0, 1):
    g, c = rein409("This creature enters with two +1/+1 counters on it.", sitz=sitz_)
    ck(c["cnt"] == 2 and any("kommt mit 2 +1/+1-Marken ins Spiel." in x[2] for x in g["log"]), f"Zwei +1/+1-Marken beim Betreten (Platz {sitz_})", c)
g, c = rein409("This artifact enters with three charge counters on it.\n{T}, Remove a charge counter from this artifact: Tap target creature.", "Artifact", "")
ck(c["cnt"] == 3, "Drei Lademarken", c)
g, c = rein409("This creature enters with a shield counter on it.", pt="2/2")
ck("Schild" in (c.get("kwc") or []), "Schildmarke", c)
g, c = rein409("This creature enters with two -1/-1 counters on it.", pt="4/4")
ck(M.ot_bot_pt(g, c)[0] == 2, "Zwei -1/-1-Marken", M.ot_bot_pt(g, c))
g, c = rein409("If this creature was kicked, it enters with two +1/+1 counters on it and with flying.", pt="2/2")
ck(c["cnt"] == 0, "Ohne Kicker keine Marken")
g, c = rein409("If this creature was kicked, it enters with two +1/+1 counters on it and with flying.", pt="2/2", kicked=True)
ck(c["cnt"] == 2 and M.ot_bot_has(g, c, "Flying"), "Mit Kicker Marken und Flugfähigkeit", c)
g, c = rein409("This creature enters with a +1/+1 counter on it for each creature you control.", vorher=[("Creature — Bear", ""), ("Creature — Bear", "")])
ck(c["cnt"] in (2, 3), "Marken je Kreatur", c["cnt"])
g, c = rein409("This creature enters with a divinity counter on it if you cast it from your hand.", pt="5/5")
ck(not c.get("nc"), "Nicht gewirkt: keine Göttlichkeitsmarke")
g, c = rein409("Modular 3 (This creature enters with three +1/+1 counters on it.)", "Artifact Creature — Beast", vorher=[("Creature — Bear", "Each other creature you control enters with an additional +1/+1 counter on it.")])
ck(c["cnt"] == 4, "Modular 3 und eine zusätzliche Marke durch eine andere Karte", (c["cnt"], [x[2] for x in g["log"][-3:]]))
g, c = rein409("", "Creature — Human", "1/1", vorher=[("Creature — Bear", "Other creatures you control enter with an additional +1/+1 counter on them."), ("Creature — Bear", "Each other Warrior creature you control enters with an additional +1/+1 counter on it.")])
ck(c["cnt"] == 1, "Zusätzliche Marken nur für passende Kreaturen", c["cnt"])
g, c = rein409("Whenever another creature you control enters, this creature enters with a +1/+1 counter on it.", pt="2/2")
ck(c["cnt"] == 0, "Ausgelöste Fähigkeiten zählen nicht als eigener Eintritt")

code, g = setup([])
with M.OT_LOCK:
    gm_ = mk_(g, 1, "Test Mine 409", "Land", "", "This land enters with two mining counters on it.\n{T}, Remove a mining counter from this land: Add one mana of any color. If there are no mining counters on this land, sacrifice it.", "hand", "")
    M.ot_move(g, 1, gm_, "hand", "bf")
    ck(M.ot_bot_mana(g, gm_) == [(1, "WUBRG")], "Gemstone Mine gibt Mana, solange Marken da sind", M.ot_bot_mana(g, gm_))
    M.ot_akt_zahlen(g, 1, [gm_["id"]])
    ck(gm_["cnt"] == 1 and gm_["tap"], "… und verliert dabei eine Marke", gm_)
    gm_["tap"] = False
    M.ot_akt_zahlen(g, 1, [gm_["id"]])
    ck(gm_["id"] in Z(g, "gy"), "… ohne Marken wird das Land geopfert", M.ot_owner(g, gm_["id"]))
g, c = rein409("This creature enters tapped with three stun counters on it.", pt="4/4")
with M.OT_LOCK:
    ck([M.ot_betaeubt(c) for _ in range(4)] == [True, True, True, False], "Drei Betäubungsmarken halten drei Enttappsegmente", c)
g, c = rein409("This creature enters with X +1/+1 counters on it.", pt="0/0", xv=2)
with M.OT_LOCK:
    c["cnt"], c["etb"] = 2, g["tn"] - 1
    ck(not M.ot_bot_zero(g, c), "Hydra mit Marken lebt")
    c["cnt"] = 0
    ck(M.ot_bot_zero(g, c), "Hydra ohne Marken stirbt (Regel 704.5f)")

code, g = setup(["Forest"] * 3)
nx_ = M.ot_bot_next
def boese_(g_, j_):
    if g_["active"] == j_ and g_.get("phase") == "main1":
        raise ValueError("Test 409")
    return nx_(g_, j_)
M.ot_bot_next = boese_
try:
    import contextlib, io
    with M.OT_LOCK, contextlib.redirect_stderr(io.StringIO()):
        g["active"], g["phase"] = 1, "main1"
        M.ot_bot_run(g, code)
finally:
    M.ot_bot_next = nx_
ck(g["active"] == 0 and any("Test 409" in e_ for e_ in g["seats"][1].get("boterr", [])), "Innerer Fehler beendet nur den Zug, nicht die Partie", (g["active"], g["seats"][1].get("boterr")))


# ---- Version 408: Tutoren für Combos, weitere Combos, Kreaturen als Manaquelle
def zug408(code, g, n=30):
    M.ot_bot_run(g, code)
    for _ in range(n):
        p = next((p for p in g["prompts"] if p["state"] == "open" and (p["kind"] == "react" and p["from"] == 1 and not p["answers"].get("0") or p.get("to") == 0)), None)
        if not p or g["status"] != "play" or g["active"] != 1:
            break
        act(code, "reply", pid=p["id"], r="pass") if p["kind"] == "react" else act(code, "answer", pid=p["id"])
    return [l[2] for l in g["log"]]


def tut408(name, typ, mana, text, laender=("Swamp", "Island", "Plains", "Swamp")):
    code, g = setup(list(laender))
    g["active"], g["phase"], g["seats"][1]["bot_atk"] = 1, "main1", None
    mk_(g, 1, "Thassa's Oracle", "Creature — Merfolk Wizard", "{U}{U}", "", "hand", "1/3")
    ziel_ = mk_(g, 1, "Demonic Consultation", "Instant", "{B}", "Choose a card name.", "lib")
    c = mk_(g, 1, name, typ, mana, text, "hand")
    return code, g, ziel_, c


OBEN_ = "Search your library for a card, then shuffle and put that card on top. You lose 2 life."
code, g, ziel_, tut_ = tut408("Vampiric Tutor", "Instant", "{B}", OBEN_)
l_ = g["seats"][1]["life"]
with M.OT_LOCK:
    ck(M.ot_bot_fx_ok(g, 1, tut_, OBEN_), "Vampiric Tutor wird verstanden")
    M.ot_bot_effect(g, 1, tut_, OBEN_)
    ck(Z(g, "lib")[-1] == ziel_["id"] and g["seats"][1]["life"] == l_ - 2, "Vampiric Tutor legt das fehlende Combo-Teil oben auf", [x[2] for x in g["log"][-3:]])
    ck(not M.ot_bot_fx_ok(g, 1, tut_, OBEN_), "Kein zweiter solcher Tutor im selben Zug")
    ck(not any("Consultation" in x[2] for x in g["log"][-3:]), "Verdeckt gesucht: der Name steht nicht im Protokoll")
code, g, ziel_, tut_ = tut408("Mystical Tutor", "Instant", "{U}", "Search your library for an instant or sorcery card, reveal it, then shuffle and put that card on top.")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, tut_, "Search your library for an instant or sorcery card, reveal it, then shuffle and put that card on top.")
ck(Z(g, "lib")[-1] == ziel_["id"] and any("Demonic Consultation" in x[2] for x in g["log"][-3:]), "Mystical Tutor zeigt die Karte vor", [x[2] for x in g["log"][-3:]])

WT_ = "This artifact enters with three wish counters on it.\n{1}, {T}, Remove a wish counter from this artifact: Search your library for a card, put it into your hand, then shuffle. An opponent gains control of this artifact. Activate only during your turn."
for mit_ in (True, False):
    code, g, ziel_, w_ = tut408("Wishclaw Talisman", "Artifact", "{1}{B}", WT_)
    with M.OT_LOCK:
        if not mit_:
            for x_ in [x_ for x_ in Z(g, "lib") if g["cards"][x_]["n"] in ("Demonic Consultation", "Tainted Pact")]:
                Z(g, "lib").remove(x_)
        M.ot_move(g, 1, w_, "hand", "bf")
        w_["etb"] = g["tn"] - 1
        w_.setdefault("nc", {})["wish"] = 3
        r_ = M.ot_akt_plan(g, 1, w_, "bf")
        ck((r_ is not None) == mit_, f"Wishclaw Talisman {'holt' if mit_ else 'wartet auf'} das Combo-Teil", (r_, M.ot_akt_zeilen(g, w_)))
        if mit_:
            M.ot_ev_run(g, 1, w_, "Sonder wishclaw.", {"player": 0, "self": w_, "it": w_})
            ck(ziel_["id"] in Z(g, "hand") and w_["id"] in H(g, "bf") and w_["o"] == 0, "Wishclaw Talisman geht danach an den Gegner", ([g["cards"][x]["n"] for x in Z(g, "hand")], w_))

code, g = setup(["Forest"])
with M.OT_LOCK:
    mk_(g, 1, "Cryptolith Rite", "Enchantment", "{1}{G}", 'Creatures you control have "{T}: Add one mana of any color."', "bf")
    kl_ = mk_(g, 1, "Test Klein", "Creature — Elf", "{G}", "", "bf", "1/1")
    gr_ = mk_(g, 1, "Test Groß", "Creature — Elf", "{4}{G}", "", "bf", "5/5")
    g["active"], g["phase"], g["seats"][1]["bot_atk"] = 1, "main1", None
    ck(M.ot_bot_mana(g, kl_) == [(1, "WUBRG")] and M.ot_bot_mana(g, gr_) == [], "Cryptolith Rite: vor dem Angriff geben nur schwache Kreaturen Mana", (M.ot_bot_mana(g, kl_), M.ot_bot_mana(g, gr_)))
    g["phase"] = "main2"; g["seats"][1]["bot_atk"] = g["tn"]
    ck(M.ot_bot_mana(g, gr_) == [(1, "WUBRG")], "… danach alle")


def combo408(hand, bf, laender, lib=60, leben=None):
    code, g = setup(list(laender))
    for x in list(Z(g, "lib")):
        Z(g, "lib").remove(x)
    for i_ in range(lib):
        mk_(g, 1, f"Test Bib {i_}", "Creature — Bear", "{7}{G}{G}", "", "lib", "2/2")
    for zn_, l_ in (("hand", hand), ("bf", bf), ):
        for n_, t_, m_, x_, p_ in l_:
            c_ = mk_(g, 1, n_, t_, m_, x_, zn_, p_)
            c_["etb"] = g["tn"] - 2
    return zug408(code, g, 40), g


BALL_ = ("Walking Ballista", "Artifact Creature — Construct", "{X}{X}", "This creature enters with X +1/+1 counters on it.\nRemove a +1/+1 counter from this creature: It deals 1 damage to any target.", "0/0")
log_, g = combo408([BALL_], [("Food Chain", "Enchantment", "{2}{G}", "", ""), ("Squee, the Immortal", "Legendary Creature — Goblin", "{1}{R}{R}", "You may cast this card from your graveyard or from exile.", "3/2")], ["Mountain"] * 3)
ck(g["status"] == "done" and g.get("winner") == 1, "Food Chain, Squee und Walking Ballista gewinnen", log_[-8:])
log_, g = combo408([], [("Bolas's Citadel", "Legendary Artifact", "{3}{B}{B}{B}", "", ""), ("Sensei's Divining Top", "Artifact", "{1}", "", ""), ("Aetherflux Reservoir", "Artifact", "{4}", "", "")], ["Swamp"] * 3)
ck(g["status"] == "done" and g.get("winner") == 1, "Bolas's Citadel, Sensei's Divining Top und Aetherflux Reservoir gewinnen", log_[-8:])
ISO_ = [("Isochron Scepter", "Artifact", "{2}", "Imprint — When this artifact enters, you may exile an instant card with mana value 2 or less from your hand.\n{2}, {T}: You may copy the exiled card. If you do, you may cast the copy without paying its mana cost.", ""),
        ("Dramatic Reversal", "Instant", "{1}{U}", "Untap all nonland permanents you control.", ""), BALL_]
log_, g = combo408(ISO_, [("Sol Ring", "Artifact", "{1}", "{T}: Add {C}{C}.", ""), ("Mind Stone", "Artifact", "{2}", "{T}: Add {C}.", "")], ["Island"] * 4)
ck(g["status"] == "done" and g.get("winner") == 1, "Isochron Scepter mit Dramatic Reversal und Walking Ballista gewinnt", log_[-12:])
VIL_ = [("Vilis, Broker of Blood", "Legendary Creature — Demon", "{5}{B}{B}{B}", "Flying", "8/8"), ("Sheoldred, the Apocalypse", "Legendary Creature — Phyrexian Praetor", "{2}{B}{B}", "Deathtouch", "4/5"), ("Blood Celebrant", "Creature — Human Cleric", "{B}", "", "1/1")]
log_, g = combo408([("Thassa's Oracle", "Creature — Merfolk Wizard", "{U}{U}", "When this creature enters, look at the top X cards of your library, where X is your devotion to blue. Put up to one of them on top of your library and the rest on the bottom of your library in a random order. If X is greater than or equal to the number of cards in your library, you win the game.", "1/3")], VIL_, ["Island"] * 4)
ck(g["status"] == "done" and g.get("winner") == 1, "Vilis und Sheoldred ziehen die Bibliothek, Thassa's Oracle gewinnt", log_[-10:])


# ---- Version 407: Fähigkeitswörter und Turnierkarten
def kan407_(g, n, typ, text, zone="bf", mana="{2}", pt="2/2"):
    c = mk_(g, 1, n, typ, mana, text, zone, pt)
    return c, lambda eff, ctx=None: M.ot_ev_run(g, 1, c, eff, {"player": 0, "self": c, **(ctx or {})})


code, g = setup(["Island"] * 4)
g["status"] = "play"
with M.OT_LOCK:
    c, run407_ = kan407_(g, "Test Vivid", "Creature — Bear", "", mana="{W}{U}")
    mk_(g, 1, "Test Rot", "Creature — Bear", "{1}{R}{R}", "", "bf", "2/2")
    l_ = g["seats"][1]["life"]
    run407_("you gain life equal to the number of colors among permanents you control.")
    ck(g["seats"][1]["life"] == l_ + 3, "Vivid zählt drei Farben", g["seats"][1]["life"])
    ck(M.ot_ev_num(g, 1, c, "the number of red mana symbols in the mana costs of permanents you control", {}) == 2, "Rote Manasymbole gezählt")
    ck(M.ot_ev_cond(g, 1, c, "a permanent left the battlefield under your control this turn", {}) is False, "Revolt: noch nichts gegangen")
    opfer_ = mk_(g, 1, "Test Opfer", "Creature — Bear", "{G}", "", "bf", "1/1")
    M.ot_move(g, 1, opfer_, "bf", "gy")
    ck(M.ot_ev_cond(g, 1, c, "a permanent left the battlefield under your control this turn", {}) is True, "Revolt: eigenes Permanent gegangen", g.get("evh"))
    ck(M.ot_ev_cond(g, 0, c, "a permanent left the battlefield under your control this turn", {}) is False, "Revolt gilt nur für den Besitzer des Spielfelds")
    ck(M.ot_ev_cond(g, 1, c, "there are four or more card types among cards in your graveyard", {}) is False, "Delirium: eine Kartenart reicht nicht")
    mk_(g, 1, "Test Art", "Artifact Land", "", "", "gy"); mk_(g, 1, "Test Spruch", "Instant", "{U}", "", "gy")
    ck(M.ot_ev_cond(g, 1, c, "there are four or more card types among cards in your graveyard", {}) is True, "Delirium: vier Kartenarten")
    ring_, run407_ = kan407_(g, "The One Ring", "Legendary Artifact", "Indestructible\nWhen The One Ring enters, if you cast it, you gain protection from everything until your next turn.")
    ck(M.ot_fx_known(g, 1, ring_, "you gain protection from everything until your next turn."), "The One Ring wird verstanden")
    run407_("you gain protection from everything until your next turn.")
    ck(M.ot_schutz(g, 1) and M.ot_schadenlos(g, 1), "The One Ring schützt")
    akt_, tn_ = g["active"], g["tn"]
    g["active"], g["tn"] = 0, tn_ + 1
    ck(M.ot_schutz(g, 1), "The One Ring schützt im Zug des Gegners")
    ang_ = mk_(g, 0, "Test Angreifer", "Creature — Bear", "{1}{G}", "", "bf", "5/5")
    l_ = g["seats"][1]["life"]
    M.ot_combat(g, {"id": 9999, "kind": "attack", "state": "done", "to": 1, "from": 0, "atk": [{"id": ang_["id"], "n": ang_["n"], "p": 5, "cmd": False}], "total": 5, "pw": None}, {}, None)
    ck(g["seats"][1]["life"] == l_, "Kampfschaden gegen den Schutz verhindert", [x[2] for x in g["log"][-3:]])
    g["active"], g["tn"] = 1, tn_ + 2
    ck(not M.ot_schutz(g, 1), "Der Schutz endet mit dem eigenen nächsten Zug")
    g["active"], g["tn"] = akt_, tn_

code, g = setup(["Forest"] * 3)
with M.OT_LOCK:
    c, run407_ = kan407_(g, "Badgermole Cub", "Creature — Badger Mole", "When this creature enters, earthbend 1.\nWhenever you tap a creature for mana, add an additional {G}.", mana="{1}{G}")
    ck(run407_("earthbend 1."), "Earthbend wird ausgeführt")
    lan_ = next((g["cards"][x] for x in Z(g, "bf") if g["cards"][x].get("erdb")), None)
    ck(lan_ and "Creature" in lan_["t"] and M.ot_bot_pt(g, lan_) == (1, 1), "Land ist eine 1/1-Kreatur", lan_)
    ck(M.ot_trig_hook(g, c, "Whenever you tap a creature for mana, add an additional {G}."), "Zusatzmana wird nicht mehr als offene Aufgabe gemeldet")
    M.ot_move(g, 1, lan_, "bf", "gy")
    M.ot_ev_flush(g) if hasattr(M, "ot_ev_flush") else M.ot_ev_drain(g)
    ck(lan_["id"] in Z(g, "bf") and lan_["tap"] and "Creature" not in lan_["t"], "Earthbend: das Land kehrt getappt zurück", ([x[2] for x in g["log"][-4:]], lan_))
    vit_, run407_ = kan407_(g, "Enduring Vitality", "Enchantment Creature — Elk Glimmer", "Vigilance\nWhen Enduring Vitality dies, if it was a creature, return it to the battlefield under its owner's control. It's an enchantment.", mana="{1}{G}{G}", pt="3/3")
    for erwartet, wort in ((True, "kehrt als Verzauberung zurück"), (False, "bleibt beim zweiten Mal im Friedhof")):
        M.ot_move(g, 1, vit_, "bf", "gy")
        M.ot_ev_flush(g) if hasattr(M, "ot_ev_flush") else M.ot_ev_drain(g)
        ck((vit_["id"] in Z(g, "bf") and "Creature" not in vit_["t"]) == erwartet, f"Enduring Vitality {wort}", ([x[2] for x in g["log"][-3:]], vit_["t"]))
    et_, run407_ = kan407_(g, "Etali, Primal Conqueror // Etali, Primal Sickness", "Legendary Creature — Elder Dinosaur // Legendary Creature", "Trample\nWhen Etali enters, each player exiles cards from the top of their library until they exile a nonland card. You may cast any number of spells from among the nonland cards exiled this way without paying their mana costs.", mana="{5}{R}{R}", pt="7/7")
    for k_ in (0, 1):
        x_ = mk_(g, k_, f"Test Fund {k_}", "Creature — Bear", "{3}{G}", "", "lib", "4/4")
        g["seats"][k_]["z"]["lib"].remove(x_["id"]); g["seats"][k_]["z"]["lib"].append(x_["id"])
    run407_("each player exiles cards from the top of their library until they exile a nonland card. You may cast any number of spells from among the nonland cards exiled this way without paying their mana costs.")
    ck(sum("Test Fund" in g["cards"][x]["n"] for x in Z(g, "bf") + list(g["stack"])if not isinstance(x, dict)) == 2, "Etali wirkt die Karten beider Bibliotheken", [x[2] for x in g["log"][-6:]])
    nec_, run407_ = kan407_(g, "Necropotence", "Enchantment", "Whenever you discard a card, exile that card from your graveyard.")
    wurf_ = mk_(g, 1, "Test Wurf", "Sorcery", "{B}", "", "gy")
    run407_("exile that card from your graveyard.", {"it": wurf_})
    ck(wurf_["id"] in Z(g, "ex"), "Necropotence: abgeworfene Karte ins Exil")
    ral_, run407_ = kan407_(g, "Ral, Monsoon Mage // Ral, Leyline Prodigy", "Legendary Creature — Human Wizard // Legendary Planeswalker — Ral", "Whenever you cast an instant or sorcery spell during your turn, flip a coin. If you lose the flip, Ral deals 1 damage to you. If you win the flip, you may exile Ral. If you do, return him to the battlefield transformed under his owner's control.")
    ck(M.ot_fx_known(g, 1, ral_, "flip a coin. If you lose the flip, Ral deals 1 damage to you. If you win the flip, you may exile Ral. If you do, return him to the battlefield transformed under his owner's control."), "Ral, Monsoon Mage wird verstanden")

for mana_, erwartet in ((0, True), (2, False)):
    code, g = setup(["Island"])
    with M.OT_LOCK:
        b_ = mk_(g, 1, "Vexing Bauble", "Artifact", "{1}", "Whenever a player casts a spell, if no mana was spent to cast it, counter that spell.\n{1}, {T}, Sacrifice this artifact: Draw a card.", "bf")
        z_ = mk_(g, 0, "Test Gratis", "Sorcery", "{2}", "", "hand")
        z_["wie"] = {"src": "hand", "mana": mana_, "nr": 1}
        ck(M.ot_ev_cond(g, 1, b_, "no mana was spent to cast it", {"it": z_}) is erwartet, f"Vexing Bauble bei {mana_} ausgegebenem Mana")

code, g = setup(["Island"] * 4)
with M.OT_LOCK:
    sag_ = mk_(g, 1, "Urza's Saga", "Enchantment Land — Urza's Saga", "", "I — This Saga gains \"{T}: Add {C}.\"\nII — This Saga gains \"{2}, {T}: Create a 0/0 colorless Construct artifact creature token with 'This token gets +1/+1 for each artifact you control.'\"\nIII — Search your library for an artifact card with mana cost {0} or {1}, put it onto the battlefield, then shuffle.", "bf", "")
    ring_ = mk_(g, 1, "Sol Ring", "Artifact", "{1}", "{T}: Add {C}{C}.", "lib")
    ck(M.ot_bot_mana(g, sag_) == [], "Urza's Saga ohne Kapitelmarke gibt kein Mana")
    M.ot_saga_enter(g, sag_, 1)
    ck(M.ot_bot_mana(g, sag_) == [(1, "C")], "Kapitel I: Mana")
    M.ot_saga_lore(g, sag_, 1, 1)
    ck(any("konstrukt" in z_[3] for z_ in M.ot_akt_zeilen(g, sag_)), "Kapitel II: Konstrukt-Fähigkeit", M.ot_akt_zeilen(g, sag_))
    r_ = M.ot_akt_plan(g, 1, sag_, "bf")
    ck(r_ is not None, "Die Konstrukt-Fähigkeit lohnt sich", r_)
    M.ot_ev_run(g, 1, sag_, "Sonder konstrukt.", {"player": 1, "self": sag_, "it": sag_})
    kon_ = [g["cards"][x] for x in Z(g, "bf") if "Construct" in g["cards"][x]["t"]]
    ck(kon_ and M.ot_bot_pt(g, kon_[0]) == (1, 1), "Konstrukt zählt die eigenen Artefakte", kon_)
    M.ot_saga_lore(g, sag_, 1, 1)
    ck(ring_["id"] in Z(g, "bf") and sag_["id"] in Z(g, "gy"), "Kapitel III: Sol Ring gesucht, Saga geopfert", [x[2] for x in g["log"][-4:]])


# ---- Version 406: Combos des Computers
def ko_(hand, bf=(), laender=("Island",) * 12, lib=30, namen=None):
    """Tisch mit Combo-Teilen für den Computer; Kartentexte wie auf den Karten."""
    code, g = setup(list(laender))
    ORA = "When this creature enters, look at the top X cards of your library, where X is your devotion to blue. Put up to one of them on top of your library and the rest on the bottom of your library in a random order. If X is greater than or equal to the number of cards in your library, you win the game."
    K = {"Thassa's Oracle": ("Creature — Merfolk Wizard", "{U}{U}", ORA, "1/3"), "Demonic Consultation": ("Instant", "{B}", "Choose a card name.", ""), "Tainted Pact": ("Instant", "{1}{B}", "Exile the top card of your library.", ""),
         "Kinnan, Bonder Prodigy": ("Legendary Creature — Human Druid", "{G}{U}", "Whenever you tap a nonland permanent for mana, add one mana of any type that permanent produced.", "2/2"),
         "Basalt Monolith": ("Artifact", "{3}", "This artifact doesn't untap during your untap step.\n{T}: Add {C}{C}{C}.\n{3}: Untap this artifact.", ""), "Walking Ballista": ("Artifact Creature — Construct", "{X}{X}", "This creature enters with X +1/+1 counters on it.", "0/0"),
         "Dualcaster Mage": ("Creature — Human Wizard", "{1}{R}{R}", "Flash", "2/2"), "Twinflame": ("Sorcery", "{1}{R}", "", ""), "Test Bär": ("Creature — Bear", "{1}{G}", "", "2/2"),
         "Underworld Breach": ("Enchantment", "{1}{R}", "", ""), "Lion's Eye Diamond": ("Artifact", "{0}", "", ""), "Brain Freeze": ("Instant", "{1}{U}", "Target player mills three cards.\nStorm", ""),
         "Orcish Bowmasters": ("Creature — Orc Archer", "{1}{B}", "Flash", "1/1"), "Peer into the Abyss": ("Sorcery", "{4}{B}{B}{B}", "", "")}
    for x in list(Z(g, "lib"))[lib:]:
        Z(g, "lib").remove(x)
    c = {}
    for n, zn in [(n, "hand") for n in hand] + [(n, "bf") for n in bf]:
        t, m, tx, pt = K[n]
        c[n] = mk_(g, 1, n, t, m, tx, zn, pt)
        c[n]["etb"] = g["tn"] - 2
    return code, g, c


def zug406(code, g, n=30):
    M.ot_bot_run(g, code)
    for _ in range(n):
        p = next((p for p in g["prompts"] if p["state"] == "open" and (p["kind"] == "react" and p["from"] == 1 and not p["answers"].get("0") or p.get("to") == 0)), None)
        if not p or g["status"] != "play" or g["active"] != 1:
            break
        act(code, "reply", pid=p["id"], r="pass") if p["kind"] == "react" else act(code, "answer", pid=p["id"])
    return [l[2] for l in g["log"]]


BU = ("Island", "Swamp") * 4
code, g, c_ = ko_(["Thassa's Oracle", "Demonic Consultation"], laender=BU)
L_ = zug406(code, g)
ck(g["status"] == "done" and g["winner"] == 1 and any("Demonic Consultation" in l and "ins Exil" in l for l in L_), "Thassa's Oracle und Demonic Consultation: Sieg über den Stapel", L_[-6:])
code, g, c_ = ko_(["Thassa's Oracle"], laender=("Island",) * 4, lib=30)
ck(M.ot_bot_combo(g, 1) is None, "Thassa's Oracle allein bei voller Bibliothek ist keine Combo")
code, g, c_ = ko_(["Thassa's Oracle"], laender=("Island",) * 4, lib=2)
zug406(code, g)
ck(g["status"] == "done" and g["winner"] == 1, "Thassa's Oracle mit fast leerer Bibliothek gewinnt")
code, g, c_ = ko_(["Thassa's Oracle", "Tainted Pact"], laender=BU)
doppelt_ = len({g["cards"][x]["n"] for x in Z(g, "lib")}) < len(Z(g, "lib"))
r_ = M.ot_bot_combo(g, 1)
ck((r_ is None) == doppelt_, "Tainted Pact nur, wenn kein Name doppelt in der Bibliothek ist", r_)
# Antwortmöglichkeit: Consultation wird neutralisiert -> kein Sieg
code, g, c_ = ko_(["Thassa's Oracle", "Demonic Consultation"], laender=BU)
M.ot_bot_run(g, code)
act(code, "reply", pid=g["prompts"][-1]["id"], r="pass")
ck(g["stack"] == [c_["Demonic Consultation"]["id"]] and g["status"] == "play", "Consultation liegt mit eigenem Fenster auf dem Stapel")
with M.OT_LOCK:
    M.ot_resolve(g, g["stack"][-1], "counter")
zug406(code, g)
ck(g["status"] == "play" and len(Z(g, "lib")) >= 25, "neutralisierte Consultation: kein Sieg, Bibliothek bleibt", len(Z(g, "lib")))
# unendlich Mana und ein Ausgang
code, g, c_ = ko_(["Basalt Monolith", "Walking Ballista"], ["Kinnan, Bonder Prodigy"], laender=("Forest", "Island") * 2)
L_ = zug406(code, g)
ck(g["status"] == "done" and g["winner"] == 1 and any("beliebig viel Mana" in l for l in L_), "Kinnan, Basalt Monolith und Walking Ballista gewinnen", L_[-8:])
code, g, c_ = ko_(["Basalt Monolith", "Walking Ballista"], ["Kinnan, Bonder Prodigy"], laender=("Forest", "Island") * 2)
g["combos"] = False
L_ = zug406(code, g)
ck(g["status"] == "play" and not any("Schleife" in l for l in L_), "abgeschaltete Combos: keine Schleife")
# Schleife aufhalten: Kinnan verschwindet, während sie angekündigt ist
code, g, c_ = ko_([], ["Kinnan, Bonder Prodigy", "Basalt Monolith"], laender=("Forest", "Island") * 2)
M.ot_bot_run(g, code)
ck(bool(g["stack"]) and any("kündigt eine Schleife an" in l[2] for l in g["log"]), "die Schleife wird angekündigt und wartet auf Antworten (Regel 732.2)", [l[2] for l in g["log"][-3:]])
with M.OT_LOCK:
    M.ot_move(g, 1, c_["Kinnan, Bonder Prodigy"], "bf", "gy")
L_ = zug406(code, g)
ck(any("die Schleife findet nicht statt" in l for l in L_), "ohne Kinnan findet die Schleife nicht statt")
# Kopien mit Eile
code, g, c_ = ko_(["Dualcaster Mage", "Twinflame"], ["Test Bär"], laender=("Mountain",) * 6)
g["seats"][0]["life"], g["phase"], g["seats"][1]["bot_atk"] = 20, "main1", None
L_ = zug406(code, g)
n_ = sum(1 for x in Z(g, "bf") if g["cards"][x]["tok"] and "Dualcaster" in g["cards"][x]["n"])
ck(any("Spielstein-Kopie von Dualcaster Mage mit Eile" in l for l in [x[2] for x in g["log"]] + L_) and g["status"] == "done", "Dualcaster Mage und Twinflame: genug Kopien mit Eile", [l for l in L_ if 'Endsegment' not in l][-9:])
# Underworld Breach, Lion's Eye Diamond, Brain Freeze: mit und ohne Orakel
for ora_ in (True, False):
    code, g, c_ = ko_(["Underworld Breach", "Lion's Eye Diamond", "Brain Freeze"] + (["Thassa's Oracle"] if ora_ else []), laender=("Mountain", "Island") * 2)
    for _ in range(5):
        mk_(g, 1, "Test Futter", "Sorcery", "{9}{G}", "", "gy")
    L_ = zug406(code, g)
    ck((g["status"] == "done" and g["winner"] == 1) if ora_ else (not H(g, "lib") and any("Brain Freeze: Mensch legt" in l for l in L_)), "Breach-Schleife " + ("gewinnt mit Orakel" if ora_ else "leert die Bibliothek der Gegner"), L_[-6:])
code, g, c_ = ko_(["Peer into the Abyss"], ["Orcish Bowmasters"], laender=("Swamp",) * 8)
g["seats"][0]["life"] = 40
n_ = len(H(g, "lib"))
L_ = zug406(code, g)
ck(g["status"] == "done" or g["seats"][0]["life"] <= 20 - n_ // 2 + 1, "Peer into the Abyss mit Orcish Bowmasters", (n_, g["seats"][0]["life"]))
code, g, c_ = ko_(["Demonic Consultation", "Test Bär"], laender=BU)
g["cards"][Z(g, "lib")[0]]["n"] = "Thassa's Oracle"
ck(M.ot_ko_halten(g, 1, c_["Demonic Consultation"]) and M.ot_ko_bonus(g, 1, g["cards"][Z(g, "lib")[0]]) == 40, "Combo-Karten werden aufgehoben, die fehlende ist beim Suchen am wertvollsten")
# Manaquellen, die vom Spielfeld abhängen
code, g = setup([])
quelle_ = lambda n, t, tx, m="{0}": mk_(g, 1, n, t, m, tx, "bf")
amb_ = quelle_("Mox Amber", "Legendary Artifact", "{T}: Add one mana of any color among legendary creatures and planeswalkers you control.")
opa_ = quelle_("Mox Opal", "Legendary Artifact", "Metalcraft — {T}: Add one mana of any color. Activate only if you control three or more artifacts.")
ck(M.ot_bot_mana(g, amb_) == [] and M.ot_bot_mana(g, opa_) == [], "Mox Amber und Mox Opal ohne Voraussetzung: kein Mana", (M.ot_bot_mana(g, amb_), M.ot_bot_mana(g, opa_)))
mk_(g, 1, "Test Legende", "Legendary Creature — Elf", "{1}{G}", "", "bf", "2/2")
pet_ = quelle_("Lotus Petal", "Artifact", "{T}, Sacrifice this artifact: Add one mana of any color.")
ck(M.ot_bot_mana(g, amb_) == [(1, "G")] and M.ot_bot_mana(g, opa_) == [(1, "WUBRG")], "Mox Amber nur in den Farben der Legenden, Mox Opal ab drei Artefakten", (M.ot_bot_mana(g, amb_), M.ot_bot_mana(g, opa_)))
cra_ = quelle_("Gaea's Cradle", "Legendary Land", "{T}: Add {G} for each creature you control.", "")
mk_(g, 1, "Test Bär", "Creature — Bear", "{1}{R}", "", "bf", "2/2")
ten_ = quelle_("Bloom Tender", "Creature — Elf Druid", "Vivid — {T}: For each color among permanents you control, add one mana of that color.", "{1}{G}")
ck(M.ot_bot_mana(g, cra_) == [(3, "G")] and M.ot_bot_mana(g, ten_) == [(2, "RG")], "Gaea's Cradle zählt Kreaturen, Bloom Tender Farben", (M.ot_bot_mana(g, cra_), M.ot_bot_mana(g, ten_)))
con_ = quelle_("Mana Confluence", "Land", "{T}, Pay 1 life: Add one mana of any color.", "")
l_ = g["seats"][1]["life"]
with M.OT_LOCK:
    M.ot_ko_zahlen(g, 1, [pet_["id"], con_["id"]])
ck(pet_["id"] in Z(g, "gy") and con_["tap"] and g["seats"][1]["life"] == l_ - 1, "Lotus Petal wird geopfert, Mana Confluence kostet 1 Leben")
code, g = setup(["Island"] * 3)
dia_ = mk_(g, 1, "Mox Diamond", "Artifact", "{0}", "If this artifact would enter, you may discard a land card instead.\n{T}: Add one mana of any color.", "hand")
ck(M.ot_mox_wahl(g, 1, dia_) is None, "Mox Diamond ohne Land auf der Hand bleibt dort")
lan_ = mk_(g, 1, "Island", "Basic Land — Island", "", "({T}: Add {U}.)", "hand")
lan2_ = mk_(g, 1, "Island", "Basic Land — Island", "", "({T}: Add {U}.)", "hand")
zug406(code, g)
ck(dia_["id"] in Z(g, "bf") and any("Mox Diamond: Computer wirft Island ab" in l[2] for l in g["log"]), "Mox Diamond: ein Land wird abgeworfen", [l[2] for l in g["log"][-6:]])
code, g = setup(["Island"] * 3)
chr_ = mk_(g, 1, "Chrome Mox", "Artifact", "{0}", "Imprint — When this artifact enters, you may exile a nonartifact, nonland card from your hand.\n{T}: Add one mana of any of the exiled card's colors.", "hand")
for n_ in ("Test Rot", "Test Rot2"):
    mk_(g, 1, n_, "Creature — Bear", "{7}{R}", "", "hand", "2/2")
zug406(code, g)
ck(chr_["id"] in Z(g, "bf") and M.ot_bot_mana(g, chr_) == [(1, "R")], "Chrome Mox prägt eine rote Karte ein", [l[2] for l in g["log"][-6:]])


# ---- Version 405: Force of Will ohne Hänger, Gegenzauber-Fähigkeiten, Gemstone Caverns, Kinnan, Mobilize
def fow405(name, typ, mana, text, lands, mit=True):
    code, g = setup(list(lands))
    g["active"] = 0
    w_ = mk_(g, 0, "Test Riese", "Creature — Giant", "{6}{R}", "", "hand", "7/7")
    for _ in range(7):
        new(g, 0, "Mountain", "bf")
    c_ = mk_(g, 1, name, typ, mana, text, "hand" if "Instant" in typ else "bf", "2/2")
    o_ = mk_(g, 1, "Test Blau", "Sorcery", "{1}{U}", "", "hand") if mit else None
    r_ = act(code, "play", id=w_["id"], pay=[x for x in H(g, "bf")])
    return code, g, w_, c_, o_, r_


FOW = "You may pay 1 life and exile a blue card from your hand rather than pay this spell's mana cost.\nCounter target spell."
code, g, w_, c_, o_, r_ = fow405("Force of Will", "Instant", "{3}{U}{U}", FOW, [])
ck(w_["id"] in H(g, "gy") and c_["id"] in Z(g, "gy") and o_["id"] in Z(g, "ex") and g["seats"][1]["life"] == 39, "Force of Will: blaue Karte und 1 Leben statt Mana (Regel 118.9)", [l[2] for l in g["log"][-4:]])
ck(not any(p["state"] == "open" and p["from"] == 0 for p in g["prompts"]), "Force of Will: die Rückfrage ist beantwortet, kein Hänger")
code, g, w_, c_, o_, r_ = fow405("Force of Will", "Instant", "{3}{U}{U}", FOW, [], mit=False)
ck(w_["id"] in H(g, "bf") + g["stack"] and c_["id"] in Z(g, "hand"), "ohne zweite blaue Karte kein Gegenzauber")
code, g, w_, c_, o_, r_ = fow405("Test Wächterin", "Creature — Faerie", "{3}{U}", "{U}, Sacrifice this creature: Counter target spell.", ["Island"])
ck(w_["id"] in H(g, "gy") and c_["id"] in Z(g, "gy"), "Gegenzauber als Fähigkeit („{U}, Sacrifice …: Counter target spell.“)", [l[2] for l in g["log"][-4:]])
# Schutz vor Hängern: eine Aktion ohne Wirkung wird höchstens dreimal versucht
code, g = setup(["Island"] * 2)
alt_ = M.ot_bot_counter
M.ot_bot_counter = lambda g_, j_, p_: ("botfx", {"kind": "gibtsnicht", "id": Z(g, "bf")[0]})
try:
    g["active"] = 0
    w_ = mk_(g, 0, "Test Riese", "Creature — Giant", "{6}{R}", "", "hand", "7/7")
    act(code, "play", id=w_["id"], pay=[])
    ck(not any(p["state"] == "open" and p["kind"] == "react" and not p["answers"].get("1") for p in g["prompts"]), "Aktion ohne Wirkung: der Computer passt, statt zu hängen", g["prompts"][-1:])
finally:
    M.ot_bot_counter = alt_
code, g = setup([])
c_ = mk_(g, 1, "Gemstone Caverns", "Legendary Land", "", "If this card is in your opening hand and you're not the starting player, you may begin the game with Gemstone Caverns on the battlefield with a luck counter on it. If you do, exile a card from your hand.\n{T}: Add {C}. If Gemstone Caverns has a luck counter on it, instead add one mana of any color.", "bf")
ck(M.ot_bot_mana(g, c_) == [(1, "C")], "Gemstone Caverns ohne Glücksmarke: nur farblos", M.ot_bot_mana(g, c_))
c_["glueck"] = True
ck(M.ot_bot_mana(g, c_) == [(1, "WUBRG")], "Gemstone Caverns mit Glücksmarke: jede Farbe")
code, g = setup(["Forest", "Island"])
mk_(g, 1, "Kinnan, Bonder Prodigy", "Legendary Creature — Human Druid", "{G}{U}", "Whenever you tap a nonland permanent for mana, add one mana of any type that permanent produced.", "bf", "2/2")
r_ = mk_(g, 1, "Test Monolith", "Artifact", "{3}", "{T}: Add {C}{C}{C}.", "bf")
b_ = M.ot_mana_boni(g, 1)
ck(M.ot_mana_plus(g, 1, r_, 3, b_) == 4 and M.ot_mana_plus(g, 1, g["cards"][Z(g, "bf")[0]], 1, b_) == 1, "Kinnan: ein Mana mehr nur aus bleibenden Karten, die keine Länder sind", b_)
code, g = setup(["Plains"] * 2)
g["seats"][1]["bot_atk"] = 0
mk_(g, 1, "Test Mobil", "Creature — Human", "{1}{W}", "Mobilize 2 (Whenever this creature attacks, create two tapped and attacking 1/1 red Warrior creature tokens. Sacrifice them at the beginning of the next end step.)", "bf", "3/3")
run(g, code)
p_ = [p for p in g["prompts"] if p["kind"] == "attack"][-1]
ck(sum(1 for x in p_["atk"] if x.get("drop")) == 2 and len(p_["atk"]) == 3, "Mobilize: die Krieger sind nicht als Angreifer erklärt (Regel 508.4)", p_["atk"])

code, g = setup(["Island"])
c_ = mk_(g, 1, "Gemstone Caverns", "Legendary Land", "", "{T}: Add {C}. If Gemstone Caverns has a luck counter on it, instead add one mana of any color.", "hand")
o_ = mk_(g, 1, "Test Ballast", "Sorcery", "{1}{U}", "", "hand")
g["start"] = 0
with M.OT_LOCK:
    M.ot_begin(g)
ck(c_["id"] in Z(g, "bf") and c_.get("glueck") and o_["id"] in Z(g, "ex"), "Gemstone Caverns beginnt auf dem Spielfeld, eine Karte geht ins Exil")


# ---- Version 404: Kampfschaden nach Regel, Tod der Kreaturen von Menschen, Wirkungen für Menschen
def lage404(**k):
    code, g = setup(["Plains", "Island", "Swamp", "Mountain", "Forest"] * 2)
    g["tn"] = g.get("tn", 0) + 5
    g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g["tn"]
    for s_ in g["seats"]:
        s_["z"]["hand"].clear()
        s_["z"]["cz"].clear()
        s_["z"]["bf"].clear()
    g["active"], g["phase"] = 0, "main1"
    return code, g


def log404(g, a_):
    return [str(l[2]) for l in g["log"][a_:]]


def offen404(g, art):
    return [p_ for p_ in g["prompts"] if p_["kind"] == art and p_["state"] == "open"]


def angriff404(code, g, *ks):
    with M.OT_LOCK:
        g["active"] = 1
        M.ot_prompt(g, kind="attack", **{"from": 1}, to=0, atk=[{"id": c["id"], "n": c["n"], "p": M.ot_bot_pt(g, c)[0], "cmd": False} for c in ks])
    return g["prompts"][-1]


def drive404(g, code):
    zu_ = []
    for _ in range(40):
        for p_ in g["prompts"]:
            if p_["state"] == "open" and p_["kind"] in ("wirkung", "feld", "suche", "ziele"):
                p_["state"] = "halt"
                zu_.append(p_)
        t_ = [p_ for p_ in g["prompts"] if p_["state"] == "open" and p_.get("to") == 0]
        if not t_:
            break
        act(code, "answer", pid=t_[0]["id"])
    for p_ in zu_:
        p_["state"] = "open"


def kampf404(a, b, zwei=None, leben=40):
    """Computer greift mit a an, der Mensch blockt mit b (Text, Stärke/Widerstand)."""
    code, g = lage404()
    x_ = mk_(g, 1, "Test Angreifer 404 " + str(abs(hash(a)) % 9999), "Creature — Beast", "{2}{R}", a[0], "bf", a[1])
    ys_ = [mk_(g, 0, "Test Blocker 404 " + str(abs(hash(q)) % 9999), "Creature — Wall", "{2}{G}", q[0], "bf", q[1]) for q in (b, zwei) if q]
    p_ = angriff404(code, g, x_)
    r_ = act(code, "answer", pid=p_["id"], act="take", blocks={x_["id"]: ",".join(y["id"] for y in ys_)})
    drive404(g, code)
    ck(not r_.get("error") and p_["state"] == "done", "Kampf verrechnet", r_.get("error"))
    return code, g, x_, ys_, p_


tot404 = lambda g, c: c["id"] in g["seats"][c["o"]]["z"]["gy"]
# 1. Normans Fall: 3/3 blockt 4/4
code, g, x_, ys_, p_ = kampf404(("", "4/4"), ("", "3/3"))
ck(tot404(g, ys_[0]) and not tot404(g, x_), "3/3 stirbt beim Blocken einer 4/4 von selbst", p_["fights"])
ck([q["id"] for q in p_.get("tot") or []] == [ys_[0]["id"]], "Die Zweikampf-Meldung nennt die gestorbene Kreatur", p_.get("tot"))
r_ = act(code, "lebt", id=ys_[0]["id"])
ck(not r_.get("error") and ys_[0]["id"] in H(g, "bf") and ys_[0]["id"] not in H(g, "gy") and not p_["tot"], "„Hat doch überlebt“ holt sie zurück", r_.get("error"))
ck("error" in act(code, "lebt", id=ys_[0]["id"]) and H(g, "bf").count(ys_[0]["id"]) == 1, "Zurückholen geht nur einmal")
code, g, x_, ys_, p_ = kampf404(("", "2/2"), ("", "3/3"))
ck(not tot404(g, ys_[0]) and tot404(g, x_), "Überlebende bleiben liegen")
code, g, x_, ys_, p_ = kampf404(("", "9/9"), ("Indestructible", "3/3"))
ck(not tot404(g, ys_[0]), "Unzerstörbar überlebt")
code, g, x_, ys_, p_ = kampf404(("Deathtouch", "1/1"), ("", "3/8"))
ck(tot404(g, ys_[0]) and tot404(g, x_), "Deathtouch tötet auch die Kreatur des Menschen")
# 2. First Strike, Double Strike, Trample, Lifelink
code, g, x_, ys_, p_ = kampf404(("First strike", "3/2"), ("", "3/3"))
ck(tot404(g, ys_[0]) and not tot404(g, x_), "First Strike: Blocker stirbt, bevor er zuschlägt", p_["fights"])
code, g, x_, ys_, p_ = kampf404(("First strike", "3/2"), ("First strike", "3/3"))
ck(tot404(g, ys_[0]) and tot404(g, x_), "Beide mit First Strike sterben")
code, g, x_, ys_, p_ = kampf404(("First strike", "2/2"), ("", "3/3"))
ck(not tot404(g, ys_[0]) and tot404(g, x_), "First Strike ohne tödlichen Schaden: Blocker schlägt zurück")
code, g, x_, ys_, p_ = kampf404(("Double strike", "2/2"), ("", "3/4"))
ck(tot404(g, ys_[0]) and tot404(g, x_) and p_["fights"][0]["ap"] == 4, "Double Strike macht zweimal Schaden", p_["fights"])
code, g, x_, ys_, p_ = kampf404(("Trample", "7/7"), ("", "3/3"))
ck(tot404(g, ys_[0]) and g["seats"][0]["life"] == 36, "Trample: 4 Schaden gehen durch", g["seats"][0]["life"])
code, g, x_, ys_, p_ = kampf404(("Trample, deathtouch", "7/7"), ("", "3/3"))
ck(tot404(g, ys_[0]) and g["seats"][0]["life"] == 34, "Trample mit Deathtouch: 1 reicht je Blocker", g["seats"][0]["life"])
code, g, x_, ys_, p_ = kampf404(("Trample", "7/7"), ("", "3/3"), ("", "2/2"))
ck(all(tot404(g, y) for y in ys_) and g["seats"][0]["life"] == 38, "Trample gegen zwei Blocker", (g["seats"][0]["life"], p_["fights"]))
code, g, x_, ys_, p_ = kampf404(("", "7/7"), ("", "3/3"))
ck(g["seats"][0]["life"] == 40, "Ohne Trample kommt nichts durch")
code, g, x_, ys_, p_ = kampf404(("Lifelink", "2/2"), ("Lifelink", "3/3"))
ck((g["seats"][0]["life"], g["seats"][1]["life"]) == (43, 42), "Lifelink für beide Seiten", [s_["life"] for s_ in g["seats"]])
code, g = lage404()
x_ = mk_(g, 1, "Test Doppel 404", "Creature — Beast", "{2}{R}", "Double strike", "bf", "3/3")
p_ = angriff404(code, g, x_)
ck(M.ot_view(g, g["seats"][0]["client"])["prompts"][-1].get("dop") == [x_["id"]], "Angriffsmeldung nennt Double Strike")
act(code, "answer", pid=p_["id"], act="take", blocks={})
drive404(g, code)
ck(g["seats"][0]["life"] == 34, "Ungeblockt trifft Double Strike doppelt", g["seats"][0]["life"])
# Commander des Menschen
code, g = lage404()
x_ = mk_(g, 1, "Test Riese 404", "Creature — Giant", "{2}{R}", "", "bf", "8/8")
c_ = mk_(g, 0, "Test Chef 404", "Legendary Creature — Human", "{2}{G}", "", "bf", "3/3")
c_["cmd"] = True
p_ = angriff404(code, g, x_)
act(code, "answer", pid=p_["id"], act="take", blocks={x_["id"]: c_["id"]})
drive404(g, code)
ck(c_["id"] in H(g, "cz") and p_["tot"][0]["cmd"], "Gefallener Commander geht in die Kommandozone", p_.get("tot"))
# alte Kämpfe wirken nicht nach
code, g, x_, ys_, p_ = kampf404(("", "4/4"), ("", "3/3"))
act(code, "lebt", id=ys_[0]["id"])
act(code, "life", n=-1)
ck(ys_[0]["id"] in H(g, "bf"), "Zurückgeholte Kreatur stirbt nicht noch einmal")

# 3. Widerstandskraft 0
code, g = lage404()
c_ = mk_(g, 0, "Test Null 404", "Creature — Tyranid", "{X}{G}", "Ravenous", "bf", "0/0")
c_["etb"] = g["tn"] - 1
d_ = mk_(g, 0, "Test Zaehler 404", "Creature — Ooze", "{X}{G}", "This creature gets +1/+1 for each land you control.", "bf", "0/0")
d_["etb"] = g["tn"] - 1
e_ = mk_(g, 0, "Test Welk 404", "Creature — Elf", "{G}", "", "bf", "2/2")
e_["cnt"] = -2
f_ = mk_(g, 0, "Test Marke 404", "Creature — Elf", "{G}", "", "bf", "0/0")
f_["cnt"], f_["etb"] = 1, g["tn"] - 1
with M.OT_LOCK:
    M.ot_zustand(g)
ck(c_["id"] in H(g, "gy") and e_["id"] in H(g, "gy"), "0/0 ohne Marken und 2/2 mit zwei −1/−1 sterben", H(g, "gy"))
ck(d_["id"] in H(g, "bf") and f_["id"] in H(g, "bf"), "Unklare Werte und Marken bleiben liegen", H(g, "bf"))

# 4. Wirkungen für Menschen
def wirkung404(karte, vor=None, **k):
    code, g = lage404()
    m_ = vor(g) if vor else None
    y_ = mk_(g, 0, *karte[:4], "hand", karte[4] if len(karte) > 4 else "")
    r_ = act(code, "play", id=y_["id"], to="bf", **k)
    drive404(g, code)
    f_ = offen404(g, "wirkung")
    return code, g, y_, (f_[0] if f_ else None), m_


feind404 = lambda g: [mk_(g, 1, "Test Feind 404", "Creature — Ogre", "{3}{R}", "", "bf", "3/3"), mk_(g, 0, "Test Freund 404", "Creature — Elf", "{G}", "", "bf", "2/2")]
code, g, y_, p_, m_ = wirkung404(("Test Tor 404", "Land", "", "This land enters tapped.\nWhen this land enters, you gain 1 life.\n{T}: Add {G} or {U}."))
ck(g["seats"][0]["life"] == 41 and p_ is None, "Land mit Lebensgewinn (Thornwood Falls) geschieht von selbst", (g["seats"][0]["life"], p_))
code, g, y_, p_, m_ = wirkung404(("Test Exo 404", "Creature — Tyranid", "{X}{G}", "When this creature enters, it deals X damage to each player and each other creature.", "4/4"), feind404, xw=3)
ck(p_ and p_["schritte"][0]["n"] == y_.get("xv"), "Exocrine: X aus dem Ausspielen", (p_, y_.get("xv")))
if p_:
    n_ = y_["xv"]
    act(code, "answer", pid=p_["id"], act="do")
    ck([s_["life"] for s_ in g["seats"]] == [40 - n_] * len(g["seats"]), "Exocrine trifft alle Spieler", [s_["life"] for s_ in g["seats"]])
    ck(tot404(g, m_[0]) and tot404(g, m_[1]) and y_["id"] in H(g, "bf") if n_ >= 3 else True, "und alle anderen Kreaturen")
code, g, y_, p_, m_ = wirkung404(("Test Loc 404", "Creature — Tyranid", "{3}{G}", "When this creature enters, it fights up to one target creature you don't control. If that creature would die this turn, exile it instead.", "5/5"), feind404)
ck(p_ and p_["schritte"][0]["art"] == "kampf" and [w["id"] for w in p_["schritte"][0]["wahl"]] == [m_[0]["id"]], "Mawloc bietet nur fremde Kreaturen an", p_)
if p_:
    ck("error" in act(code, "answer", pid=p_["id"], act="do", ziele=[m_[1]["id"]]) and p_["state"] == "open", "Eigenes Ziel wird abgelehnt")
    act(code, "answer", pid=p_["id"], act="do", ziele=[m_[0]["id"]])
    ck(m_[0]["id"] in g["seats"][1]["z"]["ex"] and y_["id"] in H(g, "bf"), "Kampf: Gegner ins Exil, Mawloc überlebt", log404(g, -5))
def friedhof404(g):
    return [mk_(g, 1, f"Test Leiche 404 {q}", t_, "{1}", "", "gy", "1/1") for q, t_ in enumerate(("Creature — Rat", "Creature — Rat", "Sorcery"))]
code, g, y_, p_, m_ = wirkung404(("Test Malan 404", "Creature — Tyranid", "{3}{B}", "When this creature enters, exile target player's graveyard. Put a +1/+1 counter on this creature for each creature card exiled this way.", "3/3"), friedhof404)
ck(p_ and p_["schritte"][0]["art"] == "friedhof" and p_["schritte"][0]["marken"], "Malanthrope: Friedhof wählen", p_)
if p_:
    ck("error" in act(code, "answer", pid=p_["id"], act="do"), "Ohne Ziel kommt ein Hinweis")
    act(code, "answer", pid=p_["id"], act="do", ziele=["p1"])
    ck(not g["seats"][1]["z"]["gy"] and y_["cnt"] == 2, "Friedhof im Exil, je Kreaturenkarte eine Marke", (g["seats"][1]["z"]["gy"], y_["cnt"]))
code, g, y_, p_, m_ = wirkung404(("Test Zieher 404", "Creature — Bird", "{3}{U}", "When this creature enters, draw a card.", "2/2"))
h_ = len(H(g, "hand"))
ck(p_ and p_["schritte"][0]["art"] == "fest", "Karte ziehen wird angeboten", p_)
if p_:
    act(code, "answer", pid=p_["id"], act="do")
    ck(len(H(g, "hand")) == h_ + 1, "Ausführen zieht eine Karte")
code, g, y_, p_, m_ = wirkung404(("Test Selbst 404", "Creature — Bird", "{3}{U}", "When this creature enters, draw a card.", "2/2"))
if p_:
    h_ = len(H(g, "hand"))
    act(code, "answer", pid=p_["id"], act="decline")
    ck(len(H(g, "hand")) == h_ and p_["state"] == "done", "„Selbst machen“ ändert nichts")
code, g, y_, p_, m_ = wirkung404(("Test Leer 404", "Creature — Bird", "{3}{U}", "Flying", "2/2"))
ck(p_ is None, "Ohne Auslöser keine Frage")
# Marken verdoppeln
code, g = lage404()
c_ = mk_(g, 0, "Test Krieg 404", "Enchantment — Saga", "{1}{G}", "", "bf")
t_ = mk_(g, 0, "Test Tyra 404", "Creature — Tyranid", "{G}", "", "bf", "2/2")
t_["cnt"] = 3
with M.OT_LOCK:
    ck(M.ot_mw_frage(g, 0, c_, "Double the number of each kind of counter on target creature you control."), "Verdoppeln wird angeboten")
p_ = offen404(g, "wirkung")[0]
act(code, "answer", pid=p_["id"], act="do", ziele=[t_["id"]])
ck(t_["cnt"] == 6, "Marken verdoppelt", t_["cnt"])
# unbekannte Sätze bleiben beim Spieler
with M.OT_LOCK:
    s1_, r1_ = M.ot_mw_plan(g, 0, c_, "You gain 2 life. Scry 2, then sing a song.")
ck(len(s1_) == 1 and "sing a song" in r1_, "Unbekannte Sätze werden als Rest genannt", (s1_, r1_))

# 5. Computer
code, g = lage404()
c_ = mk_(g, 1, "Test Skelett 404", "Creature — Skeleton", "{1}{B}", "{1}{B}: Return this card from your graveyard to the battlefield tapped.", "bf", "1/1")
for _ in range(4):
    mk_(g, 1, "Swamp", "Basic Land — Swamp", "", "{T}: Add {B}.", "bf")
g["active"] = 1
a_ = len(g["log"])
with M.OT_LOCK:
    ck(M.ot_bot_akt(g, 1) is None, "Skelett auf dem Spielfeld: keine Rückkehr aktiviert")
code, g = lage404()
c_ = mk_(g, 1, "Test Ob 404", "Legendary Creature — Demon", "{3}{B}{B}", "Landfall — Whenever a land you control enters, you may have target player lose 3 life. If you do, put three +1/+1 counters on this creature.", "bf", "3/3")
l_ = mk_(g, 1, "Swamp", "Basic Land — Swamp", "", "{T}: Add {B}.", "bf")
with M.OT_LOCK:
    M.ot_landfall(g, 1, l_)
    M.ot_ev_flush(g)
drive404(g, code)
ck(g["seats"][0]["life"] == 37 and c_["cnt"] == 3, "Ob Nixilis: Landfall kostet 3 Leben und bringt drei Marken", (g["seats"][0]["life"], c_["cnt"], log404(g, -4)))
code, g = lage404()
c_ = mk_(g, 0, "Test Woe 404", "Creature — Goat", "{2}{B}", "Escape—{3}{B}{B}, Exile four other cards from your graveyard. (You may cast this card from your graveyard for its escape cost.)\nThis creature escapes with two +1/+1 counters on it.", "gy", "3/2")
ex_ = [mk_(g, 0, f"Test Rest 404 {q}", "Sorcery", "{B}", "", "gy") for q in range(4)]
r_ = act(code, "play", id=c_["id"], to="bf", alt="Escape", exil=[y["id"] for y in ex_])
drive404(g, code)
ck(not r_.get("error") and c_["id"] in H(g, "bf") and c_["cnt"] == 2, "Escape bringt zwei Marken mit", (r_.get("error"), c_["cnt"], log404(g, -4)))
with M.OT_LOCK:
    s1_, r1_ = M.ot_mw_plan(g, 0, c_, "This spell can't be countered.\nDraw two cards.\nFlashback {3}{U} (You may cast this card from your graveyard for its flashback cost.)")
    s2_, r2_ = M.ot_mw_plan(g, 0, c_, "You may put a +1/+1 counter on a creature.")
ck([x["satz"] for x in s1_] == ["Draw two cards."] and not r1_, "Schlüsselwort-Zeilen zählen nicht als Wirkung", (s1_, r1_))
ck(not s2_ and r2_, "Eigene Wahl trifft der Spieler", (s2_, r2_))
code, g, y_, p_, m_ = wirkung404(("Test Zug 404", "Creature — Bird", "{3}{U}", "When this creature enters, draw a card.", "2/2"))
ck(p_ and "abwarten" not in (act(code, "pass").get("error") or ""), "Ein offenes eigenes Angebot hält den Zug nicht auf")


# ---- Version 403: Vermerke aus Normans Partie (Menace, gewählter Typ, Suche, Modi und Ziele, X)
def lage403(**k):
    code, g = setup(["Plains", "Island", "Swamp", "Mountain", "Forest"] * 2)
    g["tn"] = g.get("tn", 0) + 5
    g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g["tn"]
    for s_ in g["seats"]:
        s_["z"]["hand"].clear()
        s_["z"]["cz"].clear()
        s_["z"]["bf"].clear()
    g["active"], g["phase"] = 0, "main1"
    return code, g


def drive403(g, code):
    """Wie drive, aber die eigenen Rückfragen (Typ, Suche, Ziele) bleiben für die Prüfung offen."""
    zu_ = [p_ for p_ in g["prompts"] if p_["state"] == "open" and p_["kind"] in ("feld", "suche", "ziele")]
    for _ in range(30):
        for p_ in g["prompts"]:
            if p_["state"] == "open" and p_["kind"] in ("feld", "suche", "ziele"):
                p_["state"] = "halt"
                zu_.append(p_)
        t_ = [p_ for p_ in g["prompts"] if p_["state"] == "open" and p_.get("to") == 0]
        if not t_:
            break
        act(code, "answer", pid=t_[0]["id"])
    for p_ in zu_:
        if p_["state"] == "halt":
            p_["state"] = "open"


def log403(g, a_):
    return [str(l[2]) for l in g["log"][a_:]]


def offen403(g, art):
    return [p_ for p_ in g["prompts"] if p_["kind"] == art and p_["state"] == "open"]


def wirke403(code, g, karte, **k):
    y_ = mk_(g, 0, *karte, "hand")
    r_ = act(code, "play", id=y_["id"], to="bf", **k)
    drive403(g, code)
    return y_, r_


def angriff403(code, g, *ks):
    with M.OT_LOCK:
        g["active"] = 1
        M.ot_prompt(g, kind="attack", **{"from": 1}, to=0, atk=[{"id": c["id"], "n": c["n"], "p": M.ot_bot_pt(g, c)[0], "cmd": False} for c in ks])
    return g["prompts"][-1]


BAER403 = ("Test Baer 403", "Creature — Bear", "{1}{G}", "", "2/2")
# 1. Menace
code, g = lage403()
sp_ = mk_(g, 1, "Test Splinter 403", "Creature — Rat", "{1}{B}", "Menace", "bf", "2/2")
b1_ = mk_(g, 0, BAER403[0], BAER403[1], BAER403[2], "", "bf", "2/2")
p_ = angriff403(code, g, sp_)
q_ = M.ot_view(g, g["seats"][0]["client"])["prompts"][-1]
ck(q_["men"] == [sp_["id"]] and q_["blk"][sp_["id"]] == [b1_["id"]], "Menace steht in der Angriffsmeldung", q_)
r_ = act(code, "answer", pid=p_["id"], act="take", blocks={sp_["id"]: b1_["id"]})
ck("Menace" in (r_.get("error") or "") and p_["state"] == "open", "Ein Blocker gegen Menace wird abgelehnt", r_.get("error"))
b2_ = mk_(g, 0, BAER403[0], BAER403[1], BAER403[2], "", "bf", "2/2")
r_ = act(code, "answer", pid=p_["id"], act="take", blocks={sp_["id"]: b1_["id"] + "," + b1_["id"]})
ck("nur einen Angreifer" in (r_.get("error") or ""), "Dieselbe Kreatur zählt nicht doppelt", r_.get("error"))
r_ = act(code, "answer", pid=p_["id"], act="take", blocks={sp_["id"]: b1_["id"] + "," + b2_["id"]})
drive403(g, code)
ck(not r_.get("error") and p_["state"] == "done" and len(p_["fights"]) == 2 and sp_["id"] in Z(g, "gy") and g["seats"][0]["life"] == 40, "Zwei Blocker gegen Menace: Angreifer stirbt, kein Schaden", (r_.get("error"), p_, Z(g, "gy")))
ck([f_["ap"] for f_ in p_["fights"]] == [2, 0], "Angreifer teilt seinen Schaden auf", p_["fights"])
# 3/3 mit Menace stirbt erst durch beide zusammen
code, g = lage403()
sp_ = mk_(g, 1, "Test Hai 403", "Creature — Shark", "{2}{B}", "Menace", "bf", "3/3")
bs_ = [mk_(g, 0, BAER403[0], BAER403[1], BAER403[2], "", "bf", "2/2") for _ in range(2)]
p_ = angriff403(code, g, sp_)
act(code, "answer", pid=p_["id"], act="take", blocks={sp_["id"]: ",".join(b["id"] for b in bs_)})
drive403(g, code)
ck(sp_["id"] in Z(g, "gy") and [f_["ap"] for f_ in p_["fights"]] == [2, 1], "Schaden beider Blocker zählt zusammen", p_["fights"])
# Flugfähigkeit
code, g = lage403()
fl_ = mk_(g, 1, "Test Drache 403", "Creature — Dragon", "{4}{R}", "Flying", "bf", "4/4")
b1_ = mk_(g, 0, BAER403[0], BAER403[1], BAER403[2], "", "bf", "2/2")
b2_ = mk_(g, 0, "Test Spinne 403", "Creature — Spider", "{2}{G}", "Reach", "bf", "1/5")
p_ = angriff403(code, g, fl_)
q_ = M.ot_view(g, g["seats"][0]["client"])["prompts"][-1]
ck(q_["blk"][fl_["id"]] == [b2_["id"]] and "error" in act(code, "answer", pid=p_["id"], act="take", blocks={fl_["id"]: b1_["id"]}), "Flieger: nur Reichweite darf blocken", q_["blk"])
ck(not act(code, "answer", pid=p_["id"], act="take", blocks={fl_["id"]: b2_["id"]}).get("error"), "Spinne blockt den Flieger")

# 2. Kreaturentyp
IKONE = ("Test Ikone 403", "Artifact", "{3}", "As this artifact enters, choose a creature type.\nCreatures you control of the chosen type get +1/+1.")
code, g = lage403()
ty_ = mk_(g, 0, "Test Tyranid 403", "Creature — Tyranid", "{1}{G}", "", "bf", "2/2")
ba_ = mk_(g, 0, BAER403[0], BAER403[1], BAER403[2], "", "bf", "2/2")
y_, r_ = wirke403(code, g, IKONE)
f_ = offen403(g, "feld")
ck(len(f_) == 1 and f_[0]["art"] == "typ" and "Tyranid" in f_[0]["opts"], "Icon of Ancestry fragt nach dem Kreaturentyp", f_)
ck("error" in act(code, "answer", pid=f_[0]["id"], act="do", w="123") and f_[0]["state"] == "open", "Ungültiger Typ wird abgelehnt")
act(code, "answer", pid=f_[0]["id"], act="do", w="tyranid")
ck(y_.get("chosen") == "Tyranid" and M.ot_bot_pt(g, ty_) == (3, 3) and M.ot_bot_pt(g, ba_) == (2, 2), "Nur der gewählte Typ bekommt +1/+1", (y_.get("chosen"), M.ot_bot_pt(g, ty_)))
sicht_ = next(x for x in M.ot_view(g, g["seats"][0]["client"])["seats"][0]["bf"] if x["id"] == ty_["id"])
ck(sicht_["pt"] == [3, 3], "Der Tisch zeigt die Stärke mit Bonus", sicht_.get("pt"))
act(code, "feld", id=y_["id"])
f_ = offen403(g, "feld")
act(code, "answer", pid=f_[0]["id"], act="do", w="Bear")
ck(M.ot_bot_pt(g, ba_) == (3, 3) and M.ot_bot_pt(g, ty_) == (2, 2), "Wahl lässt sich nachholen und ändern")
code, g = lage403()
wirke403(code, g, ("Test Stein 403", "Artifact", "{2}", "As this artifact enters, choose a color.\n{T}: Add one mana of the chosen color."))
f_ = offen403(g, "feld")
act(code, "answer", pid=f_[0]["id"], act="do", w="Blau")
ck(next(g["cards"][x] for x in g["seats"][0]["z"]["bf"]).get("chc") == "U", "Farbwahl beim Ausspielen")

# 3. Suche
RX_ = M.ot_such_regeln
ck(RX_("Search your library for up to two basic land cards, reveal those cards, put one onto the battlefield tapped and the other into your hand, then shuffle.") ==
   [{"was": "up to two basic land cards", "n": 2, "ziel": "bf", "tap": True, "ziel2": "hand", "tap2": False, "zeig": True, "satz": "Search your library for up to two basic land cards, reveal those cards, put one onto the battlefield tapped and the other into your hand, then shuffle."}], "Cultivate gelesen",
   RX_("Search your library for up to two basic land cards, reveal those cards, put one onto the battlefield tapped and the other into your hand, then shuffle."))
ck([(r["ziel"], r["n"]) for r in RX_("Search your library for a card, then shuffle and put that card on top.")] == [("top", 1)], "Vampiric Tutor gelesen")
ck(not RX_("Investigate. (Search your library for a card.)"), "Erinnerungstext zählt nicht")
K403 = lambda t_, m_="": {"n": "x", "t": t_, "m": m_, "fd": False, "cnt": 0}
for d_, ty_, m_, soll_ in (("a basic Forest, Plains, or Island card", "Land — Forest Island", "", False), ("a basic Forest, Plains, or Island card", "Basic Land — Plains", "", True),
                           ("a Forest or Plains card", "Land — Forest Island", "", True), ("a basic land card or a Desert card", "Land — Desert", "", True), ("a basic land card", "Land", "", False),
                           ("a Rebel permanent card with mana value 3 or less", "Creature — Rebel", "{3}{W}", False), ("a Rebel permanent card with mana value 3 or less", "Creature — Rebel", "{2}{W}", True),
                           ("a nonland permanent card", "Land", "", False), ("instant or sorcery cards", "Instant", "{U}", True), ("a Swampbeast card", "Basic Land — Swamp", "", False),
                           ("a card with the same name as that card", "Instant", "{U}", None)):
    ck(M.ot_such_typ(d_, K403(ty_, m_)) is soll_, f"Suche: {d_} / {ty_} {m_}", M.ot_such_typ(d_, K403(ty_, m_)))
FARSEEK = ("Test Farseek 403", "Sorcery", "{1}{G}", "Search your library for a Plains, Island, Swamp, or Mountain card, put it onto the battlefield tapped, then shuffle.")
code, g = lage403()
insel_ = mk_(g, 0, "Test Insel 403", "Basic Land — Island", "", "", "lib")
wald_ = mk_(g, 0, "Test Wald 403", "Basic Land — Forest", "", "", "lib")
wirke403(code, g, FARSEEK)
f_ = offen403(g, "suche")
ck(len(f_) == 1, "Farseek bietet die Suche an", f_)
r_ = act(code, "search", pid=f_[0]["id"])
pk_ = {x["id"]: x["passt"] for x in r_["peek"]}
ck(pk_[insel_["id"]] and not pk_[wald_["id"]] and r_["such"]["id"] == f_[0]["id"], "Nur passende Länder sind wählbar", (pk_[insel_["id"]], pk_[wald_["id"]]))
ck("passt nicht" in (act(code, "answer", pid=f_[0]["id"], act="do", ids=[wald_["id"]]).get("error") or "") and wald_["id"] in g["seats"][0]["z"]["lib"], "Wald ist für Farseek nicht erlaubt")
ck("höchstens" in (act(code, "answer", pid=f_[0]["id"], act="do", ids=[insel_["id"], wald_["id"]]).get("error") or ""), "Nicht mehr als eine Karte")
a_ = len(g["log"])
act(code, "answer", pid=f_[0]["id"], act="do", ids=[insel_["id"]])
ck(insel_["id"] in g["seats"][0]["z"]["bf"] and insel_["tap"] and any("mischt die Bibliothek" in l for l in log403(g, a_)) and not offen403(g, "suche"), "Farseek: Land getappt ins Spiel, gemischt", log403(g, a_))
# Cultivate: erste Karte ins Spiel, zweite auf die Hand
code, g = lage403()
ls_ = [mk_(g, 0, f"Test Insel{k} 403", "Basic Land — Island", "", "", "lib") for k in range(2)]
wirke403(code, g, ("Test Anbau 403", "Sorcery", "{2}{G}", "Search your library for up to two basic land cards, reveal those cards, put one onto the battlefield tapped and the other into your hand, then shuffle."))
act(code, "answer", pid=offen403(g, "suche")[0]["id"], act="do", ids=[y["id"] for y in ls_])
ck(ls_[0]["id"] in g["seats"][0]["z"]["bf"] and ls_[0]["tap"] and ls_[1]["id"] in g["seats"][0]["z"]["hand"], "Cultivate: ein Land ins Spiel, eins auf die Hand")
# Tutor nach oben
code, g = lage403()
z_ = mk_(g, 0, "Test Ziel 403", "Sorcery", "{G}", "", "lib")
z_2 = g["seats"][0]["z"]["lib"]
z_2.remove(z_["id"]); z_2.insert(0, z_["id"])
wirke403(code, g, ("Test Rat 403", "Sorcery", "{B}", "Search your library for a card, then shuffle and put that card on top."))
act(code, "answer", pid=offen403(g, "suche")[0]["id"], act="do", ids=[z_["id"]])
ck(g["seats"][0]["z"]["lib"][-1] == z_["id"], "Tutor: Karte liegt nach dem Mischen oben")
# Betreten-Auslöser und Fähigkeit
code, g = lage403()
wirke403(code, g, ("Test Sucher 403", "Creature — Elf", "{2}{G}", "When this creature enters, you may search your library for a basic land card, put that card onto the battlefield tapped, then shuffle.", "2/1")[:4])
ck(len(offen403(g, "suche")) == 1, "Betreten-Auslöser bietet die Suche an", g["prompts"][-3:])
code, g = lage403()
fe_ = mk_(g, 0, "Test Fetch 403", "Land", "", "{T}, Sacrifice this land: Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.", "bf")
act(code, "abil", id=fe_["id"], art="act", text="{T}, Sacrifice this land: Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.")
drive403(g, code)
ck(len(offen403(g, "suche")) == 1, "Fetchland: angesagte Fähigkeit bietet die Suche an", g["prompts"][-3:])

# 4. Hull Breach
HULL = ("Test Hull 403", "Sorcery", "{R}{G}", "Choose one —\n• Destroy target artifact.\n• Destroy target enchantment.\n• Destroy target artifact and target enchantment.")
code, g = lage403()
ar_ = mk_(g, 1, "Test Ring 403", "Artifact", "{1}", "", "bf")
ve_ = mk_(g, 1, "Test Segen 403", "Enchantment", "{1}{W}", "", "bf")
a_ = len(g["log"])
y_, r_ = wirke403(code, g, HULL, modi=[2], ziele=[ar_["id"], ve_["id"]])
f_ = offen403(g, "ziele")
ck(len(f_) == 1 and [(x["id"], x["act"]) for x in f_[0]["was"]] == [(ar_["id"], "destroy"), (ve_["id"], "destroy")], "Hull Breach: beide Ziele als Wirkung angeboten", f_)
ck(any("Destroy target artifact and target enchantment." in l and "700.2a" in l for l in log403(g, a_)) and "modi" not in y_, "Gewählter Modus steht im Protokoll", log403(g, a_))
for x in f_[0]["was"]:
    act(code, "target", id=x["id"], act=x["act"], src="Test Hull 403")
act(code, "answer", pid=f_[0]["id"], act="do")
drive403(g, code)
ck(ar_["id"] in Z(g, "gy") and ve_["id"] in Z(g, "gy") and not offen403(g, "ziele"), "Hull Breach zerstört Artefakt und Verzauberung", Z(g, "gy"))
code, g = lage403()
ar_ = mk_(g, 1, "Test Ring 403", "Artifact", "{1}", "", "bf")
ve_ = mk_(g, 1, "Test Segen 403", "Enchantment", "{1}{W}", "", "bf")
wirke403(code, g, HULL, modi=[1], ziele=[ar_["id"], ve_["id"]])
ck([x["id"] for x in offen403(g, "ziele")[0]["was"]] == [ve_["id"]], "Modus 2 trifft nur die Verzauberung")
code, g = lage403()
ba_ = mk_(g, 1, BAER403[0], BAER403[1], BAER403[2], "", "bf", "2/2")
wirke403(code, g, ("Test Welle 403", "Instant", "{U}", "Return target creature to its owner's hand."), ziele=[ba_["id"]])
ck([(x["id"], x["act"]) for x in offen403(g, "ziele")[0]["was"]] == [(ba_["id"], "hand")], "Zurück auf die Hand")
wirke403(code, g, ("Test Kaefig 403", "Instant", "{W}", "Exile target creature until this leaves the battlefield."), ziele=[ba_["id"]])
ck(len(offen403(g, "ziele")) == 1, "Befristetes Exil bleibt Handarbeit")

# 5. X und Ravenous
code, g = lage403()
for _ in range(3):
    mk_(g, 0, "Test Karte 403", "Sorcery", "{G}", "", "lib")
SPORO = ("Test Spore 403", "Creature — Tyranid", "{X}{X}{G}", "Ravenous (This creature enters with X +1/+1 counters on it. If X is 5 or more, draw a card when it enters.)\nDefender")
y_, r_ = wirke403(code, g, SPORO, xw=3)
ck(y_["cnt"] == 3 and not g["seats"][0]["z"]["hand"], "Ravenous mit X = 3: drei Marken", y_["cnt"])
y_, r_ = wirke403(code, g, SPORO, xw=5)
ck(y_["cnt"] == 5 and len(g["seats"][0]["z"]["hand"]) == 1, "Ravenous mit X = 5: fünf Marken und eine Karte", (y_["cnt"], len(g["seats"][0]["z"]["hand"])))
y_, r_ = wirke403(code, g, SPORO)
ck(y_["cnt"] == 0, "Ohne Angabe von X bleibt alles Handarbeit")
code, g = lage403()
mk_(g, 0, "Test Insel 403", "Basic Land — Island", "", "", "lib")
wirke403(code, g, FARSEEK)
r_ = act(code, "search", pid=offen403(g, "suche")[0]["id"])
ck("such" in r_ and "peek" in r_, "Suche: Antwort trägt die Regel auch nach dem Zug der Computer", sorted(r_))


# ---- Version 402: zweite Hälften und offene Einzelkarten
def lage402(bf_=(), hand_=(), gy_=(), lib_=(), foe_=(), laender_=10):
    code, g = setup((["Plains", "Island", "Swamp", "Mountain", "Forest"] * 2)[:laender_])
    g["tn"] = g.get("tn", 0) + 5
    g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g["tn"]
    for s_ in g["seats"]:
        s_["z"]["hand"].clear()
        s_["z"]["cz"].clear()
    r_ = []
    for i_, z_, l_ in ((1, "bf", bf_), (1, "hand", hand_), (1, "gy", gy_), (1, "lib", lib_), (0, "bf", foe_)):
        r_ += [mk_(g, i_, q_[0], q_[1], q_[2], q_[3], z_, *q_[4:]) for q_ in l_]
    with M.OT_LOCK:
        M.ot_ev_flush(g)
    return code, g, r_


def lauf402(code, g):
    a_ = len(g["log"])
    with M.OT_LOCK:
        M.ot_bot_run(g, code)
    drive(g, code)
    return [str(l[2]) for l in g["log"][a_:]]


B402 = ("Test Baer 402", "Creature — Bear", "{1}{G}", "", "2/2")
R402 = ("Test Riese 402", "Creature — Giant", "{5}{R}", "", "6/6")


def stapel402(g, code, name_, typ_, mana_, text_, ziele_=()):
    """Der Mensch wirkt einen Zauber mit angesagten Zielen; der Computer antwortet."""
    a_ = len(g["log"])
    g["active"], g["phase"] = 0, "main1"
    y_ = mk_(g, 0, name_, typ_, mana_, text_, "hand")
    r_ = act(code, "play", id=y_["id"], to="bf", ziele=list(ziele_))
    drive(g, code)
    return y_, [str(l[2]) for l in g["log"][a_:]]


# zweite Hälften
code, g, r_ = lage402([], [("Assure // Assemble", "Instant // Instant", "{G/W}{G/W} // {4}{G}{W}", "Target creature gets +2/+2 until end of turn.\n//\nCreate three 2/2 green and white Elf Knight creature tokens with vigilance.")])
L = lauf402(code, g)
ck(sum("Elf Knight" in g["cards"][x]["n"] for x in Z(g, "bf")) == 3 and r_[0]["id"] in Z(g, "gy") and any("zweite Hälfte von Assure" in l for l in L), "Assemble: zweite Hälfte aus der Hand, danach Friedhof", L)
code, g, r_ = lage402([], gy_=[("Spring // Mind", "Sorcery // Instant", "{2}{G} // {4}{U}{U}", "Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.\n//\nAftermath (Cast this spell only from your graveyard. Then exile it.)\nDraw two cards.")], lib_=[R402] * 6)
n_ = len(Z(g, "hand"))
L = lauf402(code, g)
ck(len(Z(g, "hand")) == n_ + 2 and r_[0]["id"] in Z(g, "ex") and not r_[0].get("imp"), "Mind: Aftermath aus dem Friedhof, danach Exil", (len(Z(g, "hand")), L))
code, g, r_ = lage402([], [("Spring // Mind", "Instant // Instant", "{14}{G} // {4}{U}{U}", "Investigate.\n//\nAftermath\nDraw two cards.")], lib_=[R402] * 6)
lauf402(code, g)
ck(r_[0]["id"] in Z(g, "hand"), "Aftermath geht nicht aus der Hand")

def halb402(name_, kosten_, text_, gy_=False, bf_=(B402,), foe_=(R402,), hand_=(), lib_=(R402,) * 12, fgy_=0, fhand_=0, laender_=10):
    """Der Computer kann nur die zweite Hälfte bezahlen oder sinnvoll wirken."""
    k_ = ("Leer402 // " + name_, "Sorcery // Sorcery", "{15}{G} // " + kosten_, "Investigate.\n//\n" + ("Aftermath\n" if gy_ else "") + text_)
    code, g, r_ = lage402(bf_, [k_][gy_:] + list(hand_), gy_=[k_][:gy_], lib_=lib_, foe_=foe_, laender_=laender_)
    for n_, z_ in ((fgy_, "gy"), (fhand_, "hand"), (12, "lib")):
        for _ in range(n_):
            mk_(g, 0, "Test Ork 402", "Creature — Orc", "{2}{R}", "", z_)
    return code, g, r_, next(g["cards"][x] for z_ in ("hand", "gy") for x in Z(g, z_) if g["cards"][x]["n"].startswith("Leer402"))


code, g, r_, k_ = halb402("Consume", "{2}{W}{B}", "x")
l_ = g["seats"][1]["life"]
L = lauf402(code, g)
ck(r_[-1]["id"] in H(g, "gy") and g["seats"][1]["life"] == l_ + 6 and k_["id"] in Z(g, "gy"), "Consume: stärkste Kreatur opfern, Leben gewinnen", L)
code, g, r_, k_ = halb402("Finality", "{4}{B}{G}", "x", foe_=[("Test Troll 402", "Creature — Troll", "{4}{G}", "", "6/4")] * 2)
L = lauf402(code, g)
ck(r_[-1]["id"] in H(g, "gy") and r_[-2]["id"] in H(g, "gy") and any("zwei +1/+1-Marken auf Test Baer" in l for l in L), "Finality: −4/−4 für alle", L)
code, g, r_, k_ = halb402("Killer", "{2}{R}{R}", "x", foe_=[("Test Ork 402", "Creature — Orc", "{2}{R}", "", "5/3"), ("Test Orkin 402", "Creature — Orc", "{2}{R}", "", "4/2")])
L = lauf402(code, g)
ck(r_[-1]["id"] in H(g, "gy") and r_[-2]["id"] in H(g, "gy") and r_[0]["id"] in Z(g, "bf"), "Killer trifft den ganzen Kreaturentyp", L)
code, g, r_, k_ = halb402("Ago", "{3}{U}", "x", foe_=[("Test Wal 402", "Creature — Whale", "{7}{U}", "Flying", "9/9")])
L = lauf402(code, g)
ck(any("geht oben auf die Bibliothek von Mensch" in l for l in L) and r_[-1]["id"] not in H(g, "bf"), "Ago: oben auf die Bibliothek", L)
code, g, r_, k_ = halb402("Memory", "{4}{U}{U}", "x", gy_=True, lib_=(R402,) * 25)
L = lauf402(code, g)
ck(any("Computer zieht 7 Karten" in l for l in L) and len(H(g, "hand")) in (7, 8) and k_["id"] in Z(g, "ex"), "Memory: alle mischen und ziehen sieben", (len(Z(g, "hand")), len(H(g, "hand")), L))
code, g, r_, k_ = halb402("Seek", "{W}{B}", "x")
l_ = g["seats"][1]["life"]
L = lauf402(code, g)
ck(g["seats"][1]["life"] > l_ and any("aus der Bibliothek von Mensch geht ins Exil" in l for l in L), "Seek: Karte ins Exil, Leben gewinnen", L)
code, g, r_, k_ = halb402("Take", "{2}{U}", "x")
r_[0]["cnt"] = 3
n_ = len(Z(g, "hand"))
L = lauf402(code, g)
ck(any("Take: 3 +1/+1-Marken von" in l for l in L) and any("Computer zieht 3 Karten" in l for l in L), "Take: Marken weg, Karten ziehen", L)
code, g, r_, k_ = halb402("Fall", "{B}{R}", "x", fhand_=3)
L = lauf402(code, g)
ck(len(H(g, "gy")) == 2, "Fall: zwei Karten zufällig abwerfen", L)
code, g, r_, k_ = halb402("Revenge", "{4}{W}{B}", "x")
a_, b_ = g["seats"][1]["life"], g["seats"][0]["life"]
L = lauf402(code, g)
ck(g["seats"][1]["life"] == 2 * a_ and g["seats"][0]["life"] == b_ - (b_ + 1) // 2, "Revenge: Leben verdoppeln und halbieren", L)
code, g, r_, k_ = halb402("Trouble", "{2}{R}", "x", fhand_=5)
b_ = g["seats"][0]["life"]
L = lauf402(code, g)
ck(g["seats"][0]["life"] == b_ - 5, "Trouble: Schaden je Handkarte", L)
code, g, r_, k_ = halb402("Loathing", "{1}{B}", "x")
a_, b_ = g["seats"][1]["life"], g["seats"][0]["life"]
L = lauf402(code, g)
ck((g["seats"][1]["life"], g["seats"][0]["life"]) == (a_ - 2, b_ - 2), "Loathing: jeder verliert zwei Leben", L)
code, g, r_, k_ = halb402("Return", "{3}{B}", "x", gy_=True, fgy_=1)
L = lauf402(code, g)
ck(len(H(g, "ex")) == 1 and any("Zombie" in g["cards"][x]["n"] for x in Z(g, "bf")) and k_["id"] in Z(g, "ex"), "Return: Karte ins Exil, Zombie ins Spiel", L)
code, g, r_, k_ = halb402("Riches", "{5}{U}{U}", "x", gy_=True, foe_=[R402, ("Test Ork 402", "Creature — Orc", "{2}{R}", "", "3/3")])
with M.OT_LOCK:
    M.ot_bot_run(g, code)
for _ in range(6):
    fr_ = [p for p in g["prompts"] if p["state"] == "open" and p["kind"] == "choice" and p["to"] == 0]
    if fr_:
        break
    p_ = next((p for p in g["prompts"] if p["state"] == "open"), None)
    if p_:
        act(code, "reply", pid=p_["id"], r="pass")
act(code, "answer", pid=fr_[0]["id"], w=1)
ck(r_[-1]["id"] in Z(g, "bf") and r_[-2]["id"] in H(g, "bf"), "Riches: der Mensch wählt die Kreatur", [l[2] for l in g["log"][-6:]])
code, g, r_, k_ = halb402("Simple", "{1}{G}{W}", "x", foe_=[("Test Schwert 402", "Artifact — Equipment", "{2}", ""), ("Test Schild 402", "Artifact — Equipment", "{2}", ""), ("Test Ding 402", "Artifact", "{2}", "")])
L = lauf402(code, g)
ck(len(H(g, "gy")) == 2 and r_[-1]["id"] in H(g, "bf"), "Simple: Auren und Ausrüstungen", L)
code, g, r_, k_ = halb402("Believe", "{4}{G}", "x", gy_=True)
L = lauf402(code, g)
ck(sum(g["cards"][x]["n"] == "Test Riese 402" for x in Z(g, "bf")) == 1, "Believe: Kreatur von oben ins Spiel", L)
code, g, r_, k_ = halb402("Dispersal", "{3}{U}{B}", "x", fhand_=1)
L = lauf402(code, g)
ck(r_[-1]["id"] not in H(g, "bf"), "Dispersal: teuerste Karte auf die Hand", L)
code, g, r_, k_ = halb402("Release", "{4}{R}{W}", "x", bf_=(), foe_=[R402, ("Test Ding 402", "Artifact", "{2}", ""), ("Test Zeug 402", "Enchantment", "{3}", ""), ("Plains", "Basic Land — Plains", "", "")])
L = lauf402(code, g)
ck(len(H(g, "gy")) == 4, "Release: je eine Karte jeder Art opfern", (len(H(g, "gy")), L))
code, g, r_, k_ = halb402("Carnage", "{2}{B}{R}", "x", fhand_=3)
b_ = g["seats"][0]["life"]
L = lauf402(code, g)
ck(g["seats"][0]["life"] == b_ - 3, "Carnage: drei Schaden und abwerfen", L)
code, g, r_, k_ = halb402("Done", "{3}{U}", "x")
g["seats"][1]["bot_atk"] = 0
L = lauf402(code, g)
ck(any("Done: Test Riese 402 getappt" in l for l in L), "Done: Blocker tappen", L)
code, g, r_, k_ = halb402("Finish", "{2}{B}", "As an additional cost to cast this spell, sacrifice a creature.\nDestroy target creature.", gy_=True, bf_=(B402, ("Test Kobold 402", "Creature — Kobold", "{R}", "", "1/1")))
L = lauf402(code, g)
ck(r_[-1]["id"] in H(g, "gy") and r_[1]["id"] in Z(g, "gy") and r_[0]["id"] in Z(g, "bf") and k_["id"] in Z(g, "ex"), "Finish: Kreatur als Zusatzkosten geopfert", L)
code, g, r_, k_ = halb402("Ribbons", "{X}{B}{B}", "Each opponent loses X life.", gy_=True)
b_ = g["seats"][0]["life"]
L = lauf402(code, g)
ck(g["seats"][0]["life"] == b_ - 8 and k_["id"] in Z(g, "ex"), "Ribbons: X = 8 aus zehn Ländern", (g["seats"][0]["life"], L))

TE402 = ("Trial // Error", "Instant // Instant", "{W}{U} // {U}{B}", "Return all creatures blocking or blocked by target creature to their owner's hand.\n//\nCounter target multicolored spell.")
for mana_, soll_ in (("{3}{R}{G}", "gy"), ("{4}{R}", "bf")):
    code, g, r_ = lage402([], [TE402])
    y_, L = stapel402(g, code, "Test Drache 402", "Creature — Dragon", mana_, "")
    ck(y_["id"] in H(g, soll_), f"Error gegen {mana_}: {soll_}", L)

OE402 = ("Odds // Ends", "Instant // Instant", "{U}{R} // {3}{R}{W}", "Flip a coin. If it comes up heads, counter target instant or sorcery spell. If it comes up tails, copy that spell and you may choose new targets for the copy.\n//\nTarget player sacrifices two attacking creatures of their choice.")
alt_ = M.secrets.randbelow
for kopf_ in (1, 0):
    code, g, r_ = lage402([], [OE402], lib_=[R402] * 6)
    n0_, n1_ = len(H(g, "hand")), len(Z(g, "hand"))
    M.secrets.randbelow = lambda n, k=kopf_: k
    try:
        y_, L = stapel402(g, code, "Test Wissen 402", "Sorcery", "{4}{U}", "Draw three cards.")
    finally:
        M.secrets.randbelow = alt_
    ck(any("neutralisiert Test Wissen" in l for l in L) if kopf_ else len(Z(g, "hand")) == n1_ - 1 + 3, f"Odds: {'Kopf neutralisiert' if kopf_ else 'Zahl kopiert'}", L)

code, g, r_ = lage402([], [OE402], foe_=[R402, ("Test Ork 402", "Creature — Orc", "{2}{R}", "", "3/3"), B402])
g["active"], g["phase"] = 0, "main1"
for y_ in r_[1:]:
    y_["etb"] = 0
act(code, "attack", target=1, atk=[{"id": y_["id"], "p": int(M.ot_bot_pt(g, y_)[0])} for y_ in r_[1:]])
L = [str(l[2]) for l in g["log"][-8:]]
for _ in range(8):
    fr_ = [p for p in g["prompts"] if p["state"] == "open" and p["kind"] == "choice" and p["to"] == 0]
    if fr_:
        act(code, "answer", pid=fr_[0]["id"], w=len(fr_[0]["do"]) - 1)
    else:
        drive(g, code)
ck(len([1 for y_ in r_[1:] if y_["id"] in H(g, "gy")]) == 2 and r_[1]["id"] in H(g, "bf"), "Ends: der Mensch opfert zwei Angreifer eigener Wahl", [l[2] for l in g["log"][-14:]])

code, g, r_ = lage402([B402], [TE402], foe_=[R402])
p_ = M.ot_prompt(g, kind="attack", **{"from": 1}, to=0, atk=[{"id": r_[0]["id"], "n": r_[0]["n"], "p": 2, "cmd": False}], pairs={r_[0]["id"]: r_[2]["id"]}, blocked=[r_[0]["id"]], total=2)
p_["state"] = "blocked"
g["phase"] = "combat"
L = lauf402(code, g)
ck(r_[2]["id"] in H(g, "hand") and r_[0]["id"] in Z(g, "bf"), "Trial: der Blocker geht vor dem Schaden auf die Hand", L)

# Psychic Trance
PT402 = ("Psychic Trance", "Instant", "{2}{U}{U}", 'Until end of turn, Wizards you control gain "{T}: Counter target spell."')
code, g, r_ = lage402([("Test Magier 402", "Creature — Human Wizard", "{1}{U}", "", "1/1"), ("Test Lehrling 402", "Creature — Human Wizard", "{U}", "", "1/2")], [PT402])
g["cards"][Z(g, "bf")[0]]
for x_ in Z(g, "bf"):
    if "Island" in g["cards"][x_]["n"]:
        g["cards"][x_]["tap"] = False
y_, L = stapel402(g, code, "Test Drache 402", "Creature — Dragon", "{5}{R}", "")
z_, L2 = stapel402(g, code, "Test Wurm 402", "Creature — Wurm", "{5}{G}", "")
L2.append(g["seats"][1].get("boterr"))
ck(y_["id"] in H(g, "gy") and z_["id"] in H(g, "gy") and r_[0]["tap"] and r_[1]["tap"], "Psychic Trance: zwei Zauberer neutralisieren zwei Zauber", L + L2)

# Gatta and Luzzu
code, g, r_ = lage402([B402], [("Gatta and Luzzu", "Legendary Creature — Human Soldier", "{2}{W}", "Flash\nWhen Gatta and Luzzu enters, choose target creature you control. If damage would be dealt to that creature this turn, prevent that damage and put that many +1/+1 counters on it.", "3/3")])
L = lauf402(code, g)
ck(any("wird in diesem Zug zu +1/+1-Marken" in l for l in L) and not any("selbst ausführen" in l for l in L), "Gatta and Luzzu wählen eine eigene Kreatur", L)
r_[0]["eot"] = {"p": 0, "t": 0, "kw": [], "wandel": "Gatta and Luzzu"}
f_ = [{"a": r_[1]["id"], "b": r_[0]["id"], "ap": 5, "bp": 2}]
with M.OT_LOCK:
    M.ot_wandel_kampf(g, f_)
    tot_ = M.ot_ev_kill(g, 1, r_[1], [r_[0]], 9, "9 Schaden")
ck(r_[0]["cnt"] == 14 and f_[0]["ap"] == 0 and f_[0]["bp"] == 2 and not tot_, "Gatta and Luzzu: Schaden wird zu Marken", (r_[0]["cnt"], f_))

# Risky Move
RM402 = ("Risky Move", "Enchantment", "{3}{R}{R}{R}", "At the beginning of each player's upkeep, that player gains control of this enchantment.\nWhen you gain control of this enchantment from another player, choose a creature you control and an opponent. Flip a coin. If you lose the flip, that opponent gains control of that creature.")
for w_ in (0, 1):
    code, g, r_ = lage402([B402], foe_=[RM402])
    M.secrets.randbelow = lambda n, k=w_: k
    try:
        with M.OT_LOCK:
            g["active"] = 1
            M.ot_riskant(g)
    finally:
        M.secrets.randbelow = alt_
    ck(r_[1]["id"] in Z(g, "bf") and (r_[0]["id"] in Z(g, "bf")) == bool(w_), f"Risky Move wandert, Münzwurf {w_}", [l[2] for l in g["log"][-4:]])

# Grell Philosopher
GP402 = ("Grell Philosopher", "Creature — Horror Wizard", "{2}{U}", "Aberrant Tinkering — When this creature enters and at the beginning of your upkeep, each Horror you control gains all activated abilities of target artifact an opponent controls until end of turn. You may spend blue mana as though it were mana of any color to activate those abilities.", "1/4")
code, g, r_ = lage402([("Test Grauen 402", "Creature — Horror", "{1}{U}", "", "2/2")], [GP402], foe_=[("Test Buch 402", "Artifact", "{4}", "{1}{R}, {T}: Draw a card."), ("Test Stein 402", "Artifact", "{2}", "{T}: Add {C}.")], lib_=[R402] * 6)
L = lauf402(code, g)
ck(any("die aktivierten Fähigkeiten von Test Buch 402" in l for l in L), "Grell Philosopher sucht das nützliche Artefakt", L)
code, g, r_ = lage402([("Test Grauen 402", "Creature — Horror", "{1}{U}", "", "2/2")], foe_=[("Test Buch 402", "Artifact", "{4}", "{1}{R}, {T}: Draw a card.")], lib_=[R402] * 6, laender_=2)
with M.OT_LOCK:
    M.ot_tfe(g, 1, r_[0], "Ausl grell.")
n_ = len(Z(g, "hand"))
ck("{1}{U/R}, {T}: Draw a card." in M.ot_lines(g, r_[0]), "Horror bekommt die Fähigkeit, blaues Mana zählt als rotes", M.ot_lines(g, r_[0]))
L = lauf402(code, g)
ck(len(Z(g, "hand")) == n_ + 1 and r_[0]["tap"], "Horror nutzt die Fähigkeit mit Plains und Island", L)

# Widespread Panic
WP402 = ("Widespread Panic", "Enchantment", "{2}{R}", "Whenever a spell or ability causes its controller to shuffle their library, that player puts a card from their hand on top of their library.")
code, g, r_ = lage402([WP402], [R402], lib_=[B402] * 4)
with M.OT_LOCK:
    M.ot_mischen(g, g["seats"][1]["z"]["lib"], 1)
    M.ot_ev_flush(g)
ck(Z(g, "lib")[-1] == r_[1]["id"], "Widespread Panic: Handkarte oben auf die Bibliothek", [l[2] for l in g["log"][-3:]])

# Psychic Battle
PB402 = ("Psychic Battle", "Enchantment", "{3}{U}{U}", "Whenever a player chooses one or more targets, each player reveals the top card of their library. The player who reveals the card with the greatest mana value may change the target or targets.")
for oben_, soll_ in ((R402, "ab"), (B402, "bleibt")):
    code, g, r_ = lage402([PB402, B402], lib_=[oben_], foe_=[R402])
    mk_(g, 0, "Test Wurm 402", "Creature — Wurm", "{3}{G}", "", "lib")
    y_, L = stapel402(g, code, "Test Mord 402", "Instant", "{1}{B}", "Destroy target creature.", [r_[1]["id"]])
    ck(any("ändert das Ziel von Test Mord 402 auf Test Riese 402" in l for l in L) == (soll_ == "ab"), f"Psychic Battle: Ziel {soll_}", L)

# Space Beleren
SB402 = ("Space Beleren", "Legendary Planeswalker — Jace", "{2}{W}{U}", "Space sculptor (Space Beleren divides the battlefield into alpha, beta, and gamma sectors.)\n+1: Creatures in each sector can be blocked this turn only by creatures in the same sector.\n−1: Put a +1/+1 counter on each creature in the sector of your choice.\n−5: Destroy all creatures in the sector of your choice.")
code, g, r_ = lage402([SB402, B402], foe_=[R402])
r_[0]["cnt"] = 3
a_ = len(g["log"])
with M.OT_LOCK:
    M.ot_bot_run(g, code)
fr_ = [p for p in g["prompts"] if p["state"] == "open" and p["kind"] == "choice" and p["to"] == 0]
ck(len(fr_) == 1 and fr_[0]["opts"] == ["Alpha", "Beta", "Gamma"] and "sektor" not in r_[1], "Space Beleren: der Gegner wählt zuerst seinen Sektor", fr_)
act(code, "answer", pid=fr_[0]["id"], w=1)
drive(g, code)
L = [str(l[2]) for l in g["log"][a_:]]
ck(r_[2]["sektor"] == 1 and r_[1].get("sektor") in (0, 2) and r_[1]["cnt"] == 1 and r_[2]["cnt"] == 0 and r_[0]["cnt"] == 2, "Space Beleren: −1 stärkt den eigenen Sektor", (r_[1].get("sektor"), L))
with M.OT_LOCK:
    M.OT_SONDER["sekblock"][1](g, 1, r_[0], None, {})
    ck(not M.ot_evade_ok(g, r_[2], r_[1]), "Space Beleren: Blocken nur im selben Sektor")
    M.OT_SONDER["sektod"][1](g, 1, r_[0], None, {})
ck(r_[2]["id"] in H(g, "gy") and r_[1]["id"] in Z(g, "bf"), "Space Beleren: −5 zerstört den Sektor des Gegners")


# ---- Version 401: letzte Einzelfälle
def lage401(bf_=(), hand_=(), gy_=(), lib_=(), foe_=(), laender_=10):
    code, g = setup((["Plains", "Island", "Swamp", "Mountain", "Forest"] * 2)[:laender_])
    g["tn"] = g.get("tn", 0) + 5
    g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g["tn"]
    for s_ in g["seats"]:
        s_["z"]["hand"].clear()
        s_["z"]["cz"].clear()
    r_ = []
    for i_, z_, l_ in ((1, "bf", bf_), (1, "hand", hand_), (1, "gy", gy_), (1, "lib", lib_), (0, "bf", foe_)):
        r_ += [mk_(g, i_, q_[0], q_[1], q_[2], q_[3], z_, *q_[4:]) for q_ in l_]
    with M.OT_LOCK:
        M.ot_ev_flush(g)
    return code, g, r_


def lauf401(code, g):
    a_ = len(g["log"])
    with M.OT_LOCK:
        M.ot_bot_run(g, code)
    drive(g, code)
    return [str(l[2]) for l in g["log"][a_:]]


B401 = ("Test Baer 399", "Creature — Bear", "{1}{G}", "", "2/2")
code, g, r_ = lage401([B401, ("Test Akku 401", "Artifact", "{2}", "{T}, Remove a charge counter from this artifact: Draw a card.")],
                      [("Filigree Vector", "Artifact Creature — Phyrexian Construct", "{3}{W}", "When this creature enters, put a +1/+1 counter on each of any number of target creatures and a charge counter on each of any number of target artifacts.", "1/1")])
L = lauf401(code, g)
ck(r_[0]["cnt"] == 1 and any("Charge-Marke für Test Akku 401" in l for l in L), "Filigree Vector: Marken auf eigene Kreaturen und Artefakte", L)

code, g, r_ = lage401([B401, B401], [("Venerated Loxodon", "Creature — Elephant Cleric", "{4}{W}", "Convoke\nWhen this creature enters, put a +1/+1 counter on each creature that convoked it.", "4/4")], laender_=3)
L = lauf401(code, g)
ck(r_[2]["id"] in Z(g, "bf") and [r_[0]["cnt"], r_[1]["cnt"]] == [1, 1], "Venerated Loxodon: Marken auf die einberufenen Kreaturen", L)

ZR401 = "Whenever a spell or ability an opponent controls destroys a noncreature permanent you control, you may destroy target permanent that opponent controls."
code, g, r_ = lage401([("Karmic Justice", "Enchantment", "{2}{W}", ZR401), ("Test Kiste 401", "Artifact", "{1}", ""), B401], foe_=[("Test Zeug 401", "Artifact", "{6}", "")])
for y_, soll_ in ((r_[2], 0), (r_[1], 1)):
    a_ = len(g["log"])
    with M.OT_LOCK:
        v_ = dict(y_)
        M.ot_move(g, 1, y_, "bf", "gy")
        M.ot_zerst(g, 1, [v_], 0, "Test")
        M.ot_ev_flush(g)
    g["active"], g["phase"] = 1, "main1"
    lauf401(code, g)
    ck(sum("Karmic Justice" in str(l[2]) and "zielt" in str(l[2]) for l in g["log"][a_:]) == soll_, f"Karmic Justice: {y_['n']}", [l[2] for l in g["log"][a_:]])

AB401 = ("Aboleth Spawn", "Creature — Fish Horror", "{2}{U}", "Flash\nWard {2}\nProbing Telepathy — Whenever a creature entering under an opponent's control causes a triggered ability of that creature to trigger, you may copy that ability. You may choose new targets for the copy.", "2/3")
code, g, r_ = lage401([AB401], lib_=[B401] * 3)
n_ = len(Z(g, "hand"))
y_ = mk_(g, 0, "Test Seher 401", "Creature — Elf", "{2}{G}", "When this creature enters, draw a card.", "hand", "1/1")
with M.OT_LOCK:
    M.ot_move(g, 0, y_, "hand", "bf")
    M.ot_ev_flush(g)
ck(len(Z(g, "hand")) == n_ + 1, "Aboleth Spawn kopiert „When this creature enters“ des Gegners", [l[2] for l in g["log"][-4:]])

SQ401 = ("Selfless Squire", "Creature — Human Soldier", "{3}{W}", "Flash\nWhen this creature enters, prevent all damage that would be dealt to you this turn.\nWhenever damage that would be dealt to you is prevented, put that many +1/+1 counters on this creature.", "1/1")
code, g, r_ = lage401([], [SQ401])
L = lauf401(code, g)
ck(any("wird in diesem Zug verhindert" in l for l in L) and not any("selbst ausführen" in l for l in L), "Selfless Squire: Schaden wird verhindert", L)
with M.OT_LOCK:
    M.ot_ev(g, "verh", o=1, n=5)
    M.ot_ev_flush(g)
ck(r_[0]["cnt"] == 5, "Selfless Squire: Marken in Höhe des verhinderten Schadens", r_[0]["cnt"])

code, g, r_ = lage401([("Netherese Puzzle-Ward", "Enchantment", "{3}{U}", "Focus Beam — At the beginning of your upkeep, roll a d4. Scry X, where X is the result.\nPerfect Illumination — Whenever you roll a die's highest natural result, draw a card.")], lib_=[B401] * 3)
n_ = len(Z(g, "hand"))
for hoch_ in (False, True):
    with M.OT_LOCK:
        M.ot_ev(g, "dice", o=1, n=4, hoch=hoch_)
        M.ot_ev_flush(g)
    ck(len(Z(g, "hand")) == n_ + hoch_, f"Netherese Puzzle-Ward: höchster Wurf {hoch_}")

code, g, r_ = lage401([("Ghost Ark", "Artifact — Vehicle", "{4}", "Flying\nRepair Barge — Whenever this Vehicle becomes crewed, each artifact creature card in your graveyard gains unearth {3} until end of turn.\nCrew 2", "3/4"), B401],
                      gy_=[("Test Robot 401", "Artifact Creature — Robot", "{5}", "", "5/5")])
with M.OT_LOCK:
    M.ot_ev(g, "crew", o=1, c=dict(r_[0]), mit=[dict(r_[1])])
    M.ot_ev_flush(g)
ck(r_[2]["id"] in Z(g, "bf") and M.ot_bot_has(g, r_[2], "Haste"), "Ghost Ark: Unearth {3} für eine Artefaktkreatur", [l[2] for l in g["log"][-5:]])

HI401 = "Creature tokens you control get +1/+1.\nWhen Hildibrand Manderville dies, you may cast it from your graveyard as an Adventure until the end of your next turn.\n//\nCreate a 2/2 black Zombie creature token."
code, g, r_ = lage401([("Hildibrand Manderville // Gentleman's Rise", "Legendary Creature — Human Detective // Instant — Adventure", "{1}{W} // {2}{B}", HI401, "2/2")])
with M.OT_LOCK:
    M.ot_move(g, 1, r_[0], "bf", "gy")
    M.ot_ev_flush(g)
ck(r_[0]["id"] in Z(g, "ex") and any("Zombie" in g["cards"][x]["n"] for x in Z(g, "bf")), "Hildibrand: Abenteuer aus dem Friedhof", [l[2] for l in g["log"][-5:]])

SF401 = ("Stoic Farmer", "Creature — Dwarf Peasant", "{3}{W}", "When this creature enters, search your library for a basic Plains card and reveal it. If an opponent controls more lands than you, put it onto the battlefield tapped. Otherwise, put it into your hand. Then shuffle.", "2/2")
for mehr_ in (0, 9):
    code, g, r_ = lage401([], [SF401], lib_=[("Plains", "Basic Land — Plains", "", "")], foe_=[("Test Land 401", "Land", "", "")] * mehr_, laender_=5)
    vor_ = len([1 for x in Z(g, "bf") if "Land" in g["cards"][x]["t"]])
    L = lauf401(code, g)
    ck(len([1 for x in Z(g, "bf") if "Land" in g["cards"][x]["t"]]) == vor_ + bool(mehr_), f"Stoic Farmer: Gegner hat {mehr_} Länder", L)

code, g, r_ = lage401([("Gisela, the Broken Blade", "Legendary Creature — Angel Horror", "{2}{W}{W}", "Flying, first strike, lifelink\nAt the beginning of your end step, if you both own and control Gisela and a creature named Bruna, the Fading Light, exile them, then meld them into Brisela, Voice of Nightmares.", "4/3"),
                       ("Bruna, the Fading Light", "Legendary Creature — Angel Horror", "{5}{W}{W}", "Flying, vigilance", "5/7")])
L = lauf401(code, g)
ck(r_[0]["n"].startswith("Brisela") and M.ot_bot_pt(g, r_[0]) == (9, 10) and r_[1]["id"] not in Z(g, "bf"), "Gisela und Bruna verschmelzen zu Brisela", (r_[0]["n"], M.ot_bot_pt(g, r_[0]), L))
with M.OT_LOCK:
    M.ot_move(g, 1, r_[0], "bf", "gy")
    M.ot_ev_flush(g)
ck(r_[0]["n"].startswith("Gisela") and all(r_[i_]["id"] in Z(g, "gy") for i_ in (0, 1)), "… und liegen danach beide im Friedhof", Z(g, "gy"))

LE401 = ("Leori, Sparktouched Hunter", "Legendary Creature — Elemental Cat", "{U}{R}{W}", "Flying, vigilance\nWhenever Leori deals combat damage to a player, choose a planeswalker type. Until end of turn, whenever you activate an ability of a planeswalker of that type, copy that ability. You may choose new targets for the copies.", "3/3")
code, g, r_ = lage401([LE401, ("Test Jace 401", "Legendary Planeswalker — Jace", "{3}", "+1: Draw a card.")], lib_=[B401] * 5)
r_[1]["cnt"] = 3
with M.OT_LOCK:
    ck(M.ot_leori_wartet(g, 1) and M.ot_bot_pw(g, 1) is None, "Leori: Planeswalker warten auf den Kampf")
    M.ot_bot_effect(g, 1, r_[0], M.OT_DMGSELF.search(LE401[3].split("\n")[1]).group(2))
n_ = len(Z(g, "hand"))
g["phase"] = "main2"
L = lauf401(code, g)
ck(sum(l == "Test Jace 401: Computer zieht 1 Karte." for l in L) == 2 and any("kopiert die Fähigkeit von Test Jace 401" in l for l in L), "Leori: Fähigkeit wird kopiert", (len(Z(g, "hand")) - n_, L))


# ---- Version 399: Mutate und Räume
def lage399(bf_=(), hand_=(), gy_=(), lib_=(), foe_=(), laender_=10):
    code, g = setup((["Plains", "Island", "Swamp", "Mountain", "Forest"] * 2)[:laender_])
    g["tn"] = g.get("tn", 0) + 5
    g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g["tn"]
    for s_ in g["seats"]:
        s_["z"]["hand"].clear()
        s_["z"]["cz"].clear()
    r_ = []
    for i_, z_, l_ in ((1, "bf", bf_), (1, "hand", hand_), (1, "gy", gy_), (1, "lib", lib_), (0, "bf", foe_)):
        r_ += [mk_(g, i_, q_[0], q_[1], q_[2], q_[3], z_, *q_[4:]) for q_ in l_]
    with M.OT_LOCK:
        M.ot_ev_flush(g)
    return code, g, r_


def lauf399(code, g):
    a_ = len(g["log"])
    with M.OT_LOCK:
        M.ot_bot_run(g, code)
    drive(g, code)
    return [str(l[2]) for l in g["log"][a_:]]


GEM399 = ("Test Gemrazer 399", "Creature — Beast", "{12}{G}{G}", "Mutate {1}{G}{G}\nReach, trample\nWhenever this creature mutates, destroy target artifact or enchantment an opponent controls.", "4/4")
BAT399 = ("Test Baer 399", "Creature — Bear", "{1}{G}", "Flying", "2/2")
CAT399 = ("Test Cubwarden 399", "Creature — Cat", "{12}{W}{W}", "Mutate {2}{W}{W}\nLifelink\nWhenever this creature mutates, create two 1/1 white Cat creature tokens with lifelink.", "3/5")
code, g, r_ = lage399([BAT399], [GEM399], foe_=[("Test Ding 399", "Artifact", "{3}", "")])
L = lauf399(code, g)
b_ = r_[0]
ck(b_["n"] == "Test Gemrazer 399 (verschmolzen: Test Baer 399)" and b_["mut"] == [r_[1]["id"]] and M.ot_bot_pt(g, b_)[0] == 4, "Mutate: verschmilzt, stärkere Karte liegt oben", (b_["n"], L))
ck(M.ot_bot_has(g, b_, "Flying") and M.ot_bot_has(g, b_, "Trample"), "Mutate: alle Fähigkeiten beider Karten")
ck(r_[2]["id"] in g["seats"][0]["z"]["gy"], "Mutate-Auslöser zerstört das Artefakt", L)
ck(sum(r_[1]["id"] in z_ for z_ in g["seats"][1]["z"].values()) == 0, "die verschmolzene Karte liegt in keiner Zone")
c_ = mk_(g, 1, *CAT399[:4], "hand", CAT399[4])
g["tn"] += 2
g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g["tn"]
g["phase"], g["active"] = "main1", 1
for x_ in Z(g, "bf"):
    g["cards"][x_]["tap"] = False
L = lauf399(code, g)
ck(b_.get("mutn") == 2 and sum("Cat" in g["cards"][x_]["n"] and g["cards"][x_]["tok"] for x_ in Z(g, "bf")) == 2, "zweites Mutate: Auslöser und Zähler", (b_["n"], L))
with M.OT_LOCK:
    M.ot_move(g, 1, b_, "bf", "gy")
    M.ot_ev_flush(g)
ck(all(x_["id"] in Z(g, "gy") for x_ in (b_, r_[1], c_)) and b_["n"] == "Test Baer 399" and not b_.get("mut"), "stirbt die Kreatur, gehen alle Karten in den Friedhof", (b_["n"], Z(g, "gy")))
code, g, r_ = lage399([("Test Mensch 399", "Creature — Human Soldier", "{W}", "", "2/2")], [GEM399])
L = lauf399(code, g)
ck(r_[1]["id"] in Z(g, "hand"), "Mutate nicht auf Menschen", L)

RAUM399 = ("Test Werk 399 // Test Hof 399", "Enchantment — Room // Enchantment — Room", "{2}{R} // {4}{R}",
           "When you unlock this door, this Room deals 4 damage to target creature an opponent controls.\n//\nAt the beginning of your end step, this Room deals 1 damage to each opponent.")
code, g, r_ = lage399([], [RAUM399], foe_=[BAT399])
L = lauf399(code, g)
c_ = r_[0]
ck(r_[1]["id"] in g["seats"][0]["z"]["gy"], "Raum: Auslöser der gewirkten Tür ausgeführt", L)
ck(c_.get("tueren") == 2 and c_["n"].endswith("(beide Türen)") and any("öffnet die zweite Tür" in l for l in L), "Raum: zweite Tür für {4}{R} geöffnet", L)
ck("end step" in g["botx"][c_["n"]]["text"] and "unlock" not in g["botx"][c_["n"]]["text"], "Raum: beide Hälften gelten, benutzter Auslöser nicht mehr", g["botx"][c_["n"]])
ck(sum(g["cards"][x_]["tap"] for x_ in Z(g, "bf") if x_ != c_["id"]) == 8, "Raum: 3 + 5 Mana bezahlt")
code, g, r_ = lage399([("Test Waechter 399", "Enchantment Creature — Spirit", "{1}{W}", "Eerie — Whenever an enchantment you control enters and whenever you fully unlock a Room, put a +1/+1 counter on this creature.", "1/1"), RAUM399], laender_=10)
L = lauf399(code, g)
ck(r_[0].get("cnt") == 1, "Eerie: Raum ganz geöffnet", (r_[0].get("cnt"), L))
r = M.card_texts({"names": [M.json.dumps([r_[1]["n"]])], "code": [code]})["cards"]
ck(r.get(r_[1]["n"], {}).get("text"), "Kartentext der geöffneten Karte für die Seite")

c_ = mk_(g, 1, "Test Geheim 399", "Creature — Elf", "{1}{G}", "", "bf", "2/2")
c_["fd"] = True
with M.OT_LOCK:
    M.ot_touch(g, "Test Quelle: Test Geheim 399 bekommt 1 +1/+1-Marke.", 1)
ck(g["log"][-1][2] == "Test Quelle: eine verdeckte Karte bekommt 1 +1/+1-Marke.", "verdeckte Karte steht nicht mit Namen im Protokoll", g["log"][-1])


# ---- Version 398: seltene Auslöser (Einzelwirkungen und neue Ereignisse)
def lage398(karten_, foe_=(), hand_=(), gy_=(), lib_=(), aktiv_=1, phase_="main1", laender_=10):
    """Tisch mit echten Kartentexten als Testkarten: [(Name, Typ, Kosten, Text, P/T)]."""
    code, g = setup((["Plains", "Island", "Swamp", "Mountain", "Forest"] * 2)[:laender_])
    g["active"], g["phase"] = aktiv_, phase_
    g["tn"] = g.get("tn", 0) + 5
    g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g["tn"]
    for s_ in g["seats"]:
        s_["z"]["hand"].clear()
    r_ = []
    for i_, z_, l_ in ((1, "bf", karten_), (0, "bf", foe_), (1, "hand", hand_), (1, "gy", gy_), (1, "lib", lib_)):
        r_ += [mk_(g, i_, q_[0], q_[1], q_[2], q_[3], z_, *q_[4:]) for q_ in l_]
    with M.OT_LOCK:
        M.ot_ev_flush(g)
    return code, g, r_


def los398(g, kind=None, **d):
    """Ereignis auslösen und abarbeiten; Rückgabe: neue Protokollzeilen."""
    a_ = len(g["log"])
    with M.OT_LOCK:
        if kind:
            M.ot_ev(g, kind, **d)
        M.ot_ev_flush(g)
    return [str(l[2]) for l in g["log"][a_:]]


def bei398(g, i, name):
    return [g["cards"][x] for x in g["seats"][i]["z"]["bf"] if name in g["cards"][x]["n"]]


B398 = ("Test Baer 398", "Creature — Bear", "{1}{G}", "", "2/2")
def vers398(g, c):
    """Versorgungssegment: Auslöser der Karte wie beim Zugbeginn ausführen."""
    a_ = len(g["log"])
    with M.OT_LOCK:
        for m_ in M.OT_UPKEEP.finditer(M.ot_botx(g, [c["n"]])[c["n"]]["text"]):
            M.ot_bot_effect(g, c["o"], c, m_.group(1))
        M.ot_ev_flush(g)
    return [str(l[2]) for l in g["log"][a_:]]


R398 = ("Test Riese 398", "Creature — Giant", "{5}{G}", "", "6/6")

# Bedingungen mit „and at least“
code, g, r_ = lage398([("Test Medic 398", "Creature — Human Soldier", "{2}{W}", "Whenever this creature and at least two other creatures attack, draw a card.", "3/3"), B398, B398])
n_ = len(Z(g, "hand"))
L = los398(g, "atk", o=1, to=0, pw=None, ids=[k["id"] for k in r_], p_={"kind": "attack", "state": "open", "from": 1, "to": 0, "atk": [{"id": k["id"], "p": 2} for k in r_]})
ck(len(Z(g, "hand")) == n_ + 1, "„and at least two other creatures attack“ löst bei drei Angreifern aus", L)
L = los398(g, "atk", o=1, to=0, pw=None, ids=[r_[0]["id"]], p_={"kind": "attack", "state": "open", "from": 1, "to": 0, "atk": [{"id": r_[0]["id"], "p": 2}]})
ck(len(Z(g, "hand")) == n_ + 1, "… allein nicht", L)

# aufgedeckt
code, g, r_ = lage398([("Test Plans 398", "Enchantment", "{G}{U}", "Whenever a permanent you control is turned face up, draw a card."), B398])
r_[1]["fd"] = True
los398(g); n_ = len(Z(g, "hand")); r_[1]["fd"] = False
L = los398(g)
ck(len(Z(g, "hand")) == n_ + 1, "Secret Plans: Aufdecken einer eigenen Karte zieht eine Karte", L)

# Marken-Zustand
code, g, r_ = lage398([("Test Reaktor 398", "Artifact", "{4}", "Indestructible\nWhen this artifact has twenty or more charge counters on it, you win the game.")])
r_[0]["nc"] = {"charge": 19}; los398(g)
ck(g["status"] == "play" and not g["seats"][0]["conceded"], "Darksteel Reactor: mit 19 Marken noch nichts")
r_[0]["nc"]["charge"] = 20; L = los398(g)
ck(any("gewinnt die Partie" in t for t in L), "… mit 20 Marken gewonnen", L)
code, g, r_ = lage398([("Test Uhr 398", "Artifact", "{2}{U}", "When the twelfth hour counter is put on Test Uhr 398, draw seven cards.")], lib_=[B398] * 9)
r_[0]["nc"] = {"hour": 12}; n_ = len(Z(g, "hand")); L = los398(g); los398(g)
ck(len(Z(g, "hand")) == n_ + 7, "Midnight Clock: zwölfte Marke, genau einmal", (L, len(Z(g, "hand"))))

# Zeitmarken im Exil
code, g, r_ = lage398([], lib_=[B398] * 3)
y = mk_(g, 1, "Test Chronik 398", "Creature — Avatar", "{3}{U}{U}", "Suspend X—{X}{3}{U}\nWhenever a time counter is removed from this card while it's exiled, draw a card.", "ex", "4/4")
y["nc"] = {"time": 3}; n_ = len(Z(g, "hand"))
with M.OT_LOCK:
    M.ot_zeitmarken(g, 1)
ck(y["nc"]["time"] == 2 and len(Z(g, "hand")) == n_ + 1, "Aeon Chronicler: Karte für jede entfernte Zeitmarke")

# Fluch
code, g, r_ = lage398([("Test Fluch 398", "Enchantment — Aura Curse", "{1}{G}", "Enchant player\nWhenever enchanted player is attacked, create a Gold token. Each opponent attacking that player does the same.")])
r_[0]["attp"] = 0
L = los398(g, "atk", o=1, to=0, pw=None, ids=[], p_={"kind": "attack", "state": "open", "from": 1, "to": 0, "atk": []})
ck(len(bei398(g, 1, "Gold")) == 1, "Curse of Opulence: Angriff auf den verfluchten Spieler bringt Gold", L)

# expend
code, g, r_ = lage398([("Test Habicht 398", "Creature — Bird", "{2}{R}", "Whenever you expend 4, draw a card.", "2/2")])
los398(g); n_ = len(Z(g, "hand"))
for i_, x_ in enumerate([x for x in Z(g, "bf") if "Land" in g["cards"][x]["t"]][:6]):
    g["cards"][x_]["tap"] = True
    L = los398(g)
    ck(len(Z(g, "hand")) == n_ + (1 if i_ >= 3 else 0), f"Expend 4: nach {i_ + 1} Mana", L)

# Einzelwirkungen
def text398(name_, sitz_=1):
    return M.OT_TF_KARTE[name_][0][1]


def wirke398(g, c, satz_, **k_):
    a_ = len(g["log"])
    with M.OT_LOCK:
        M.ot_bot_effect(g, c["o"], c, satz_, {"player": 0, "defp": 0, "evo": 1, "self": c, "it": c, "ev_": True, **k_})
        M.ot_ev_flush(g)
    return [str(l[2]) for l in g["log"][a_:]]


code, g, r_ = lage398([("Archfiend of Depravity", "Creature — Demon", "{3}{B}{B}", "Flying\nAt the beginning of each opponent's end step, that player chooses up to two creatures they control, then sacrifices the rest.", "5/4")], foe_=[B398, B398, B398, R398])
L = los398(g, "phase", o=0, ph="end")
ck(any("Mensch" in t and "2" in t and "opfern" in t for t in L), "Archfiend of Depravity: der Mensch muss auf zwei Kreaturen herunter", L)

code, g, r_ = lage398([("Descendants' Path", "Enchantment", "{2}{G}", "At the beginning of your upkeep, reveal the top card of your library. If it's a creature card that shares a creature type with a creature you control, you may cast it without paying its mana cost. If you don't cast it, put it on the bottom of your library."), B398], lib_=[B398])
g["seats"][1]["z"]["lib"].remove(r_[-1]["id"]); g["seats"][1]["z"]["lib"].append(r_[-1]["id"])
L = vers398(g, r_[0])
ck(r_[-1]["id"] in Z(g, "bf"), "Descendants' Path: Bär wird umsonst gewirkt", L)

code, g, r_ = lage398([("Brooding Saurian", "Creature — Dinosaur", "{2}{G}{G}", "At the beginning of each end step, each player gains control of all nontoken permanents they own.", "4/4"), R398])
g["seats"][1]["z"]["bf"].remove(r_[1]["id"]); g["seats"][0]["z"]["bf"].append(r_[1]["id"]); r_[1].update(o=0, own=1)
L = los398(g, "phase", o=1, ph="end")
ck(r_[1]["id"] in Z(g, "bf") and r_[1]["o"] == 1, "Brooding Saurian: die übernommene Kreatur kehrt zum Besitzer zurück", L)

code, g, r_ = lage398([("Out of Time", "Enchantment", "{1}{W}{W}", "When this enchantment enters, untap all creatures, then phase them out until this enchantment leaves the battlefield. Put a time counter on this enchantment for each creature phased out this way.\nVanishing"), B398], foe_=[R398])
L = wirke398(g, r_[0], "Ausl auszeit.")
ck(r_[1]["id"] not in Z(g, "bf") and r_[2]["id"] not in g["seats"][0]["z"]["bf"] and r_[0]["van"] == 2, "Out of Time: alle Kreaturen phasen aus, zwei Zeitmarken", L)
with M.OT_LOCK:
    M.ot_move(g, 1, r_[0], "bf", "gy"); M.ot_ev_flush(g)
ck(r_[1]["id"] in Z(g, "bf") and r_[2]["id"] in g["seats"][0]["z"]["bf"], "… und kommen zurück, wenn die Verzauberung geht")

code, g, r_ = lage398([("Xathrid Demon", "Creature — Demon", "{3}{B}{B}{B}", "Flying, trample\nAt the beginning of your upkeep, sacrifice a creature other than this creature, then each opponent loses life equal to the sacrificed creature's power. If you can't sacrifice a creature, tap this creature and you lose 7 life.", "7/7"), B398])
l_ = [s_["life"] for s_ in g["seats"]]; vers398(g, r_[0])
ck(g["seats"][0]["life"] == l_[0] - 2 and r_[1]["id"] not in Z(g, "bf"), "Xathrid Demon: Bär geopfert, Gegner verliert 2")
L = vers398(g, r_[0])
ck(g["seats"][1]["life"] == l_[1] - 7 and r_[0]["tap"], "… ohne andere Kreatur: getappt und 7 Leben weniger", L)

code, g, r_ = lage398([("Zada, Hedron Grinder", "Legendary Creature — Goblin Ally", "{3}{R}", "Whenever you cast an instant or sorcery spell that targets only Zada, copy that spell for each other creature you control that the spell could target. Each copy targets a different one of those creatures.", "3/3"), B398, B398])
q_ = mk_(g, 1, "Test Wuchs 398", "Instant", "{G}", "Target creature gets +3/+3 until end of turn.", "gy")
L = wirke398(g, r_[0], "Ausl zada.", it=q_)
ck([M.ot_bot_pt(g, k)[0] for k in r_[1:]] == [5, 5], "Zada: Zauber für jede andere eigene Kreatur kopiert", L)

code, g, r_ = lage398([("Tempting Contract", "Artifact", "{4}", "At the beginning of your upkeep, each opponent may create a Treasure token. For each opponent who does, you create a Treasure token.")])
L = vers398(g, r_[0])
p_ = next((p for p in g["prompts"] if p["kind"] == "choice" and p["state"] == "open"), None)
ck(p_ and p_["to"] == 0 and len(p_["opts"]) == 2, "Tempting Contract: der Mensch wird gefragt", (L, g["prompts"]))

code, g, r_ = lage398([("Verrak, Warped Sengir", "Legendary Creature — Vampire", "{2}{B}{B}", "Whenever you activate an ability that isn't a mana ability, if life was paid to activate it, you may pay that much life again. If you do, copy that ability.", "4/4")])
c_ = g["cards"][r_[0]["id"]]; l_ = g["seats"][1]["life"]
with M.OT_LOCK:
    ck(M.ot_tfkopie(g, 1, c_, {"opf": [], "weg": None, "teile": [["leben", 2]]}) == 1 and g["seats"][1]["life"] == l_ - 2, "Verrak: Leben noch einmal gezahlt, Fähigkeit kopiert")
    ck(M.ot_tfkopie(g, 1, c_, {"opf": [], "weg": None, "teile": []}) == 0, "… ohne Lebenskosten nicht")

# Kommandozone
code, g, r_ = lage398([])
y = mk_(g, 1, "Edgar Markov", "Legendary Creature — Vampire Knight", "{3}{R}{W}{B}", "Eminence — Whenever you cast another Vampire spell, if Edgar is in the command zone or on the battlefield, create a 1/1 black Vampire creature token.\nFirst strike, haste\nWhenever Edgar Markov attacks, put a +1/+1 counter on each Vampire you control.", "cz", "4/4")
v_ = mk_(g, 1, "Test Vampir 398", "Creature — Vampire", "{B}", "", "hand", "1/1")
L = los398(g, "cast", o=1, c=v_, prev=[], zone="hand")
ck(len(bei398(g, 1, "Vampire")) == 1, "Edgar Markov: Eminence aus der Kommandozone", L)
L = los398(g, "cast", o=1, c=mk_(g, 1, *B398[:4], "hand", "2/2"), prev=[], zone="hand")
ck(len(bei398(g, 1, "Vampire")) == 1, "… nur für Vampire", L)

code, g, r_ = lage398([])
y = mk_(g, 1, "Oloro, Ageless Ascetic", "Legendary Creature — Giant Soldier", "{3}{W}{U}{B}", "At the beginning of your upkeep, you gain 2 life.\nAt the beginning of your upkeep, if Oloro is in the command zone, you gain 2 life.", "cz", "4/5")
l_ = g["seats"][1]["life"]; L = los398(g, "phase", o=1, ph="upkeep")
ck(g["seats"][1]["life"] == l_ + 2, "Oloro: 2 Leben aus der Kommandozone", (g["seats"][1]["life"] - l_, L))

# jede Einzelwirkung läuft ohne Fehler durch
f_ = []
for n_, l_ in sorted(M.OT_TF_KARTE.items()):
    for a_, b_ in l_:
        code, g, r_ = lage398([(n_, "Legendary Creature — Dragon Warrior", "{3}{R}", "Flying", "4/4"), B398, R398], foe_=[B398, R398], hand_=[B398, R398], gy_=[B398], lib_=[B398, R398] * 6)
        g["react"] = False
        for it_ in (r_[0], r_[1], r_[3]):
            try:
                wirke398(g, r_[0], b_, it=it_, n=3, atkp={"kind": "attack", "state": "open", "from": 1, "to": 0, "atk": [{"id": r_[0]["id"], "p": 4}]})
            except Exception as e_:
                f_.append((n_, b_, repr(e_)))
ck(not f_ and len(M.OT_TF_KARTE) > 140, f"Alle {len(M.OT_TF_KARTE)} neuen Karten laufen ohne Fehler durch", f_[:4])

code, g, r_ = lage398([("Bounty of the Luxa", "Enchantment", "{2}{G}{U}", "")])
g["seats"][1]["pool"].update({"G": 2, "U": 1})
g["phase"] = "main1"
with M.OT_LOCK:
    M.ot_set_phase(g, "combat")
ck(not any(g["seats"][1]["pool"].values()), "Mana im Vorrat des Computers verfällt beim Phasenwechsel (Regel 500.5)")

code, g, r_ = lage398([("Test Walker 398", "Legendary Planeswalker — Jace", "{2}{U}", ""), B398])
r_[0]["cnt"] = 5
los398(g)
fn_ = M.ot_bot_fx_plan(g, 1, r_[1], "Move all counters from target nonland permanent you control onto another target nonland permanent you control.", {"player": 1})
with M.OT_LOCK:
    for f_ in (fn_ if isinstance(fn_, list) else [fn_] if callable(fn_) else []):
        f_()
ck(r_[0]["cnt"] == 5 and not r_[1].get("cnt"), "Loyalitätsmarken werden nicht als +1/+1-Marken verschoben")


# ---- Version 397: Fähigkeiten als Reaktion, im Kampf und im Zug der Gegner
def akt397(name_, text_, typ_="Creature — Bear", laender_=10, bf_=(), gy_=(), hand_=(), foe_=(), foehand_=(), phase_="main2", pt_="1/1", zone_="bf", vor_=None, sitz_=1, kost_="{1}{G}"):
    code, g = setup((["Plains", "Island", "Swamp", "Mountain", "Forest"] * 2)[:laender_])
    g["active"], g["phase"] = 1, phase_
    g["tn"] = g.get("tn", 0) + 5
    g["seats"][1]["bot_land"] = g["tn"]
    if phase_ == "main1":
        g["seats"][1].pop("bot_atk", None)
    for s_ in g["seats"]:
        s_["z"]["hand"].clear()
    y_ = mk_(g, sitz_, name_, typ_, kost_, text_, zone_, pt_ if "Creature" in typ_ else "")
    for i_, z_, l_ in ((1, "bf", bf_), (1, "gy", gy_), (1, "hand", hand_), (0, "bf", foe_), (0, "hand", foehand_)):
        for q_ in l_:
            mk_(g, i_, q_[0], q_[1], q_[2], q_[3], z_, *q_[4:])
    if vor_:
        with M.OT_LOCK:
            vor_(g, y_)
    return g, y_, *noch397(g)


def noch397(g):
    a_ = len(g["log"])
    with M.OT_LOCK:
        z_ = M.ot_bot_akt(g, 1)
        if z_:
            M.ot_akt_tun(g, 1, z_[1])
            M.ot_ev_flush(g)
    return z_, [str(l[2]) for l in g["log"][a_:]]


from_ = lambda k: {"from": k}


def tisch397(name_, text_, typ_="Artifact", pt_="", laender_=10, bf_=(), gy_=(), foe_=(), fgy_=(), aktiv_=0, phase_="main1", kost_="{2}{W}"):
    code, g = setup((["Plains", "Island", "Swamp", "Mountain", "Forest"] * 2)[:laender_])
    g["active"], g["phase"] = aktiv_, phase_
    g["tn"] = g.get("tn", 0) + 5
    g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g["tn"]
    for s_ in g["seats"]:
        s_["z"]["hand"].clear()
    y_ = mk_(g, 1, name_, typ_, kost_, text_, "bf", pt_)
    r_ = []
    for i_, z_, l_ in ((1, "bf", bf_), (1, "gy", gy_), (0, "bf", foe_), (0, "gy", fgy_)):
        r_ += [mk_(g, i_, q_[0], q_[1], q_[2], q_[3], z_, *q_[4:]) for q_ in l_]
    return code, g, y_, r_


def tun397(g, step_):
    """Schritt des Computers ausführen; Rückgabe: Protokollzeilen."""
    a_ = len(g["log"])
    with M.OT_LOCK:
        if step_ and step_[0] == "botfx":
            M.ot_akt_tun(g, 1, step_[1])
        M.ot_ev_flush(g)
    return [str(l[2]) for l in g["log"][a_:]]


def zauber397(g, name_, text_, ziel_=None, typ_="Instant", kost_="{1}{B}"):
    """Gegnerischer Zauber auf dem Stapel mit angesagtem Ziel -> Schritt des Computers als Antwort."""
    q_ = mk_(g, 0, name_, typ_, kost_, text_, "gy")
    g["seats"][0]["z"]["gy"].remove(q_["id"])
    g.setdefault("stack", []).append(q_["id"])
    if ziel_:
        q_["ziele"] = [{"id": ziel_["id"], "z": "bf"}]
    with M.OT_LOCK:
        p_ = M.ot_prompt(g, kind="react", stack=q_["id"], answers={}, **from_(0))
        return q_, M.ot_bot_next(g, 1)


def griff397(g, ks_, state_="open", paare_=None, von_=0):
    with M.OT_LOCK:
        p_ = M.ot_prompt(g, kind="attack", to=1 - von_, atk=[{"id": k["id"], "n": k["n"], "p": M.ot_bot_pt(g, k)[0], "cmd": False} for k in ks_], total=0, pw=None, pwn=None, **from_(von_))
        for k in ks_:
            k["tap"], k["atkd"] = True, g["tn"]
        g["phase"] = "combat"
        if state_ == "blocked":
            p_["state"], p_["pairs"], p_["blocked"] = "blocked", {a["id"]: b["id"] for a, b in (paare_ or [])}, [a["id"] for a, b in (paare_ or [])]
    return p_


bei397 = lambda g, k, n: [g["cards"][x] for x in g["seats"][k]["z"]["bf"] if g["cards"][x]["n"].startswith(n)]
R397 = ("Test Riese 397", "Creature — Giant", "{5}{G}", "", "8/8")
B397 = ("Test Baer 397", "Creature — Bear", "{1}{G}", "", "2/2")
S397 = ("Test Geist 397", "Creature — Spirit", "{3}{W}", "", "3/3")
ist = lambda st_, y: bool(st_) and st_[0] == "botfx" and st_[1].get("id") == y["id"]

TOD = "Destroy target creature."
ZORN = "Destroy all creatures."
KESSEL = "{T}: Choose any number of target creatures. Each of those creatures gains persist until end of turn. (When it dies, if it had no -1/-1 counters on it, return it to the battlefield under its owner's control with a -1/-1 counter on it.)"
code, g, y, (r_, s_) = tisch397("Test Kessel 397", KESSEL, bf_=[R397, S397])
q_, st_ = zauber397(g, "Test Zorn 397", ZORN, typ_="Sorcery")
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and y["tap"] and r_["eot"].get("beitod") and s_["eot"].get("beitod"), "Cauldron of Souls: Antwort auf Massenentfernung", L)
with M.OT_LOCK:
    M.ot_move(g, 1, r_, "bf", "gy"); M.ot_ev_flush(g)
ck(r_["id"] in Z(g, "bf") and r_["cnt"] == -1, "… die Kreatur kommt mit einer -1/-1-Marke zurück", [str(l[2]) for l in g["log"][-3:]])
with M.OT_LOCK:
    M.ot_move(g, 1, r_, "bf", "gy"); M.ot_ev_flush(g)
ck(r_["id"] in Z(g, "gy"), "… aber nur einmal")
ck(q_.get("botprot"), "… eine Antwort je Zauber")

code, g, y, (r_,) = tisch397("Test Walküre 397", "Flying, vigilance\n{T}: When target creature other than this creature dies this turn, return that card to the battlefield under your control.", "Creature — Angel", "4/5", bf_=[R397])
q_, st_ = zauber397(g, "Test Mord 397", TOD, r_)
L = tun397(g, st_) if ist(st_, y) else [st_]
with M.OT_LOCK:
    M.ot_move(g, 1, r_, "bf", "gy"); M.ot_ev_flush(g)
ck(ist(st_, y) and r_["id"] in Z(g, "bf") and not r_["cnt"], "Adarkar Valkyrie: rettet das Ziel", L)

code, g, y, (r_,) = tisch397("Test Sand 397", "{T}: Add {C}.\n{2}, {T}: Exile target creature you control.\n{4}, {T}, Sacrifice this land: Return each creature card exiled with this land to the battlefield under its owner's control.", "Land — Desert", bf_=[R397], kost_="")
q_, st_ = zauber397(g, "Test Mord 397", TOD, r_)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and r_["id"] in Z(g, "ex"), "Endless Sands: ins Exil gerettet", L)
g["prompts"], g["stack"] = [], []
g["active"], g["phase"], g["tn"] = 1, "main2", g["tn"] + 1
for x in Z(g, "bf"):
    g["cards"][x]["tap"] = False
z_, L = noch397(g)
ck(z_ and r_["id"] in Z(g, "bf") and y["id"] in Z(g, "gy"), "… und im eigenen Zug zurückgeholt", (z_, L))

for nm_, tx_, karte_ in (("Decoction Module", "{4}, {T}: Return target creature you control to its owner's hand.", R397), ("Spectral Shepherd", "{1}{U}: Return target Spirit you control to its owner's hand.", S397)):
    code, g, y, (r_,) = tisch397("Test Modul 397", tx_, bf_=[karte_])
    q_, st_ = zauber397(g, "Test Mord 397", TOD, r_)
    L = tun397(g, st_) if ist(st_, y) else [st_]
    ck(ist(st_, y) and r_["id"] in Z(g, "hand"), nm_ + ": auf die Hand gerettet", L)
code, g, y, (r_,) = tisch397("Test Modul 397", "{1}{U}: Return target Spirit you control to its owner's hand.", bf_=[R397])
q_, st_ = zauber397(g, "Test Mord 397", TOD, r_)
ck(st_ and st_[0] == "reply", "Spectral Shepherd: Riese ist kein Geist", st_)

code, g, y, (r_,) = tisch397("Test Heiligtum 397", "{T}: Add {C}.\n{2}, {T}: Return target commander you own from the battlefield to your hand. Activate only during your turn.", "Land", bf_=[R397], kost_="")
r_["cmd"] = True
q_, st_ = zauber397(g, "Test Mord 397", TOD, r_)
ck(st_ and st_[0] == "reply", "Sanctum of Eternity: nicht im Zug des Gegners", st_)
g["prompts"], g["stack"], g["active"] = [], [], 1
q_, st_ = zauber397(g, "Test Mord 397", TOD, r_)
ck(ist(st_, y), "… im eigenen Zug schon", st_)

code, g, y, (r_,) = tisch397("Test Retter 397", "Vigilance\n{T}, Sacrifice this creature: Target permanent you control gains protection from each of your opponents until end of turn.", "Creature — Kor", "2/2", bf_=[R397])
q_, st_ = zauber397(g, "Test Mord 397", TOD, r_)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and M.ot_ziel_weg(g, q_, 0) and y["id"] in Z(g, "gy"), "Cliffside Rescuer: Zauber hat kein Ziel mehr", L)

code, g, y, (r_,) = tisch397("Eight-and-a-Half-Tails", "{1}{W}: Target permanent you control gains protection from white until end of turn.\n{1}: Target spell or permanent becomes white until end of turn.", "Legendary Creature — Fox Cleric", "2/2", bf_=[R397])
q_, st_ = zauber397(g, "Test Mord 397", TOD, r_)
ck(st_ and st_[0] == "reply", "Eight-and-a-Half-Tails: hilft nicht gegen Schwarz", st_)
g["prompts"], g["stack"] = [], []
q_, st_ = zauber397(g, "Test Licht 397", "Exile target creature.", r_, kost_="{W}")
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and M.ot_ziel_weg(g, q_, 0), "… gegen Weiß schon", L)

code, g, y, (r_, e_) = tisch397("Zack Fair", "Zack Fair enters with a +1/+1 counter on it.\n{1}, Sacrifice Zack Fair: Target creature you control gains indestructible until end of turn. Put Zack Fair's counters on that creature and attach an Equipment that was attached to Zack Fair to that creature.", "Legendary Creature — Human Soldier", "0/1", bf_=[R397, ("Test Schwert 397", "Artifact — Equipment", "{2}", "Equipped creature gets +1/+1.\nEquip {2}")])
y["cnt"], e_["att"] = 1, y["id"]
q_, st_ = zauber397(g, "Test Zorn 397", ZORN, typ_="Sorcery")
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and M.ot_bot_has(g, r_, "Indestructible") and r_["cnt"] == 1 and e_["att"] == r_["id"], "Zack Fair: unzerstörbar, Marke und Ausrüstung", L)

code, g, y, (r_,) = tisch397("Test Flackern 397", "Enchant creature\n{2}{W}{W}: Exile enchanted creature and all Auras attached to it. At the beginning of the next end step, return that card to the battlefield under its owner's control. If you do, return the other cards exiled this way to the battlefield under their owners' control attached to that creature.", "Enchantment — Aura", bf_=[R397])
y["att"] = r_["id"]
q_, st_ = zauber397(g, "Test Mord 397", TOD, r_)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and r_["id"] in Z(g, "ex") and y["id"] in Z(g, "ex"), "Flickerform: Kreatur und Aura im Exil", L)
g["prompts"], g["stack"] = [], []
M.ot_act(code, g["seats"][0]["client"], "phase", {"p": "end"}, g["seats"][0]["uid"], None)
ck(r_["id"] in Z(g, "bf") and y["id"] in Z(g, "bf") and y.get("att") == r_["id"], "… beide kommen zurück, Aura liegt wieder an", ([str(l[2]) for l in g["log"][-4:]], y.get("att")))

code, g, y, (r_,) = tisch397("Test Spieß 397", "{U/P}: Change a target of target spell or ability to this creature.", "Artifact Creature — Phyrexian Horror", "0/4", laender_=0, bf_=[R397], kost_="{2}")
q_, st_ = zauber397(g, "Test Mord 397", TOD, r_)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and q_["ziele"][0]["id"] == y["id"] and g["seats"][1]["life"] == 38, "Spellskite: Ziel umgelenkt, 2 Leben statt Blau", L)

# Angriff auf den Computer
LAB = "{T}: Add {C}.\n{4}, {T}: Remove target attacking or blocking creature from combat."
code, g, y, (r_,) = tisch397("Test Labyrinth 397", LAB, "Land", foe_=[R397], kost_="")
p_ = griff397(g, [r_])
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and p_["atk"][0]["p"] == 0 and r_["id"] in H(g, "bf"), "Labyrinth of Skophos: Angreifer aus dem Kampf", L)
code, g, y, (r_,) = tisch397("Test Labyrinth 397", LAB, "Land", foe_=[B397], kost_="")
griff397(g, [r_])
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
ck(st_ and st_[0] == "answer", "… nicht gegen einen kleinen Bären", st_)

code, g, y, (r_,) = tisch397("Test Irrgarten 397", "{T}: Add {C}.\n{4}, {T}: Exile target attacking creature an opponent controls. At the beginning of the next end step, return it to the battlefield tapped under its owner's control.", "Land", foe_=[R397], kost_="")
griff397(g, [r_])
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and r_["id"] in H(g, "ex"), "Mystifying Maze: Angreifer im Exil", L)
g["prompts"] = []
M.ot_act(code, g["seats"][0]["client"], "phase", {"p": "end"}, g["seats"][0]["uid"], None)
ck(r_["id"] in H(g, "bf") and r_["tap"], "… im Endsegment getappt zurück")

for nm_, tx_, art_ in (("Soul Snare", "{W}, Sacrifice this enchantment: Exile target creature that's attacking you or a planeswalker you control.", "exile"),
                       ("Spurnmage Advocate", "{T}: Return two target cards from an opponent's graveyard to their hand. Destroy target attacking creature.", "destroy")):
    code, g, y, (r_, *_g) = tisch397(nm_, tx_, "Enchantment" if art_ == "exile" else "Creature — Human", "" if art_ == "exile" else "1/1", foe_=[R397], fgy_=[B397, S397, B397], kost_="{W}")
    griff397(g, [r_])
    with M.OT_LOCK:
        st_ = M.ot_bot_next(g, 1)
    L = tun397(g, st_) if ist(st_, y) else [st_]
    ck(ist(st_, y) and (g["seats"][1].get("bot_todo") or {}).get("act") == art_ and len(H(g, "gy")) == (3 if art_ == "exile" else 1), nm_ + ": Angreifer als Ziel", L)

code, g, y, (r_,) = tisch397("Test Zauberer 397", "{T}: Target creature other than this creature has base power and toughness 0/2 until end of turn.", "Creature — Human Wizard", "1/1", foe_=[R397])
p_ = griff397(g, [r_])
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and M.ot_bot_pt(g, r_) == (0, 2) and p_["atk"][0]["p"] == 0, "Serendib Sorcerer: Angreifer ist 0/2", (L, M.ot_bot_pt(g, r_)))

code, g, y, (r_,) = tisch397("Test Qualle 397", "Defender, flying\n{T}: Put this creature and each creature it's blocking on top of their owners' libraries, then those players shuffle.", "Creature — Jellyfish", "0/3", foe_=[R397])
p_ = griff397(g, [r_], "blocked", [(r_, y)])
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and r_["id"] in H(g, "lib") and y["id"] in Z(g, "lib"), "Gomazoa: beide in die Bibliotheken", L)

# eigener Angriff
code, g, y, (r_, s_) = tisch397("Test Hexe 397", "Fear\n{2}{U}{B}: Each unblocked creature has base power and toughness 4/1 until end of turn.", "Creature — Merfolk", "1/1", bf_=[B397, B397], aktiv_=1)
p_ = griff397(g, [r_, s_, y], "blocked", [], von_=1)
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and [a["p"] for a in p_["atk"]] == [4, 4, 4], "Inkfathom Witch: ungeblockte Angreifer 4/1", (L, p_["atk"]))
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
ck(st_ and st_[0] == "combat", "… danach wird der Kampf verrechnet", st_)

code, g, y, (r_, w_) = tisch397("Test Aufklärung 397", "{0}: Remove target attacking creature you control from combat and untap it.", "Enchantment", bf_=[S397], foe_=[R397], aktiv_=1)
p_ = griff397(g, [r_], "blocked", [(r_, w_)], von_=1)
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and not r_["tap"] and not p_["blocked"] and p_["atk"][0]["p"] == 0, "Reconnaissance: Angreifer gerettet", L)
p_["state"] = "done"
r_["tap"] = True
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and not r_["tap"], "… nach dem Kampf enttappt", L)

code, g, y, (r_, w_) = tisch397("Test Werfer 397", "Equipped creature gets +1/+1.\nWhenever equipped creature attacks, you get {E}{E}.\nPay {E}{E}: Choose target creature that's blocking equipped creature. Flip a coin. If you win the flip, exile the chosen creature. Otherwise, this Equipment deals 1 damage to it.\nEquip {2}", "Artifact — Equipment", bf_=[S397], foe_=[("Test Wicht 397", "Creature — Goblin", "{4}{R}", "", "5/1")], aktiv_=1)
y["att"], g["seats"][1]["energy"] = r_["id"], 2
p_ = griff397(g, [r_], "blocked", [(r_, w_)], von_=1)
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and not g["seats"][1]["energy"] and w_["id"] not in H(g, "bf"), "Plasma Caster: Blocker weg (Exil oder 1 Schaden)", L)

code, g, y, (r_, w_) = tisch397("Test Kaust 397", "{T}: Turn target face-down attacking creature you control face up.", "Legendary Creature — Dryad", "2/2", bf_=[R397], foe_=[B397], aktiv_=1)
r_["fd"], r_["fdk"] = True, "manifest"
p_ = griff397(g, [r_], "blocked", [], von_=1)
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and not r_["fd"] and p_["atk"][0]["p"] == 8, "Kaust: verdeckter Angreifer wird zum 8/8", L)

# Zug des Gegners
code, g, y, (e_, r_) = tisch397("Test Basandra 397", "Flying\n{R}: Target creature attacks this turn if able.", "Legendary Creature — Angel", "4/4", bf_=[R397], foe_=[B397])
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and (r_.get("mussan") or {}).get("tn") == g["tn"], "Basandra: treibt den Bären in die Blocker", L)
with M.OT_LOCK:
    ck(M.ot_bot_next(g, 1) is None, "… einmal je Zug")

code, g, y, (r_,) = tisch397("Test Eskorte 397", "Flash\n{1}{W}, {T}, Remove a charge counter from this creature: Destroy target creature that dealt damage to you this turn.", "Creature — Spirit Detective", "3/3", foe_=[R397], phase_="main2")
y["nc"] = {"charge": 4}
with M.OT_LOCK:
    ck(M.ot_bot_next(g, 1) is None, "Otherworldly Escort: ohne Schaden kein Ziel")
    M.ot_ev(g, "dmg", o=0, c=dict(r_), pt=(8, 8), n=8, to=1, tgt=None, combat=True); M.ot_ev_flush(g)
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and y["nc"]["charge"] == 3 and (g["seats"][1].get("bot_todo") or {}).get("target") == r_["id"], "… nach dem Schaden schon", L)

code, g, y, _ = tisch397("Test Troi 397", "Vigilance\n{T}: Target opponent whose turn it is may cast a spell from their hand without paying its mana cost. If they do, you copy that spell. You may choose new targets for the copy. If they don't, you draw a card.", "Legendary Creature — Human", "2/2")
n_ = len(Z(g, "hand"))
mk_(g, 1, "Test Baer 397", "Creature — Bear", "{1}{G}", "", "lib", "2/2")
for _i in range(6):
    mk_(g, 1, "Test Baer 397", "Creature — Bear", "{1}{G}", "", "lib", "2/2")
with M.OT_LOCK:
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and len(Z(g, "hand")) == n_ + 1, "Cmdr. Troi: Gegner ohne Handkarten, Computer zieht", L)

# nicht verlieren können
code, g, y, _ = tisch397("Platinum Angel", "Flying\nYou can't lose the game and your opponents can't win the game.", "Artifact Creature — Angel", "4/4")
g["seats"][1]["life"] = -3
with M.OT_LOCK:
    M.ot_check_end(g, {})
ck(g["status"] == "play" and not g["seats"][1]["conceded"], "Platinum Angel: bei -3 Leben noch im Spiel", [str(l[2]) for l in g["log"][-2:]])
with M.OT_LOCK:
    M.ot_move(g, 1, y, "bf", "gy"); M.ot_check_end(g, {})
ck(g["seats"][1]["conceded"], "… ohne den Engel ausgeschieden")

g, y, z_, L = akt397("Test Buch 397", "{W}{W}{W}, {T}, Exile this artifact: Put an enlightened counter on target Angel. It gains \"You can't lose the game and your opponents can't win the game.\"", "Legendary Artifact", bf_=[("Test Engel 397", "Creature — Angel", "{3}{W}{W}", "Flying", "4/4")], laender_=0,
                     vor_=lambda g, y: [mk_(g, 1, "Plains", "Basic Land — Plains", "", "({T}: Add {W}.)", "bf") for _ in range(4)])
ck(z_ and M.ot_nieverl(g, 1) == "alles", "The Book of Exalted Deeds: Engel mit Erleuchtungsmarke", (z_, L))

code, g, y, _ = tisch397("Test Maschine 397", "{4}, {T}: Copy target permanent spell you control. (The copy becomes a token.)", aktiv_=1)
q_ = mk_(g, 1, "Test Riese 397", "Creature — Giant", "{5}{G}", "", "gy", "8/8")
g["seats"][1]["z"]["gy"].remove(q_["id"]); g["stack"] = [q_["id"]]
with M.OT_LOCK:
    M.ot_prompt(g, kind="react", stack=q_["id"], answers={}, **from_(1))
    st_ = M.ot_bot_next(g, 1)
L = tun397(g, st_) if ist(st_, y) else [st_]
ck(ist(st_, y) and sum(1 for k in bei397(g, 1, "Test Riese") if k["tok"]) == 1, "Lithoform Engine: Spielstein-Kopie des eigenen Kreaturenzaubers", L)


# ---- Version 396: Einzelfälle aktivierter Fähigkeiten
def akt396(name_, text_, typ_="Creature — Bear", laender_=10, bf_=(), gy_=(), hand_=(), foe_=(), foehand_=(), phase_="main2", pt_="1/1", zone_="bf", vor_=None, sitz_=1, kost_="{1}{G}"):
    code, g = setup((["Plains", "Island", "Swamp", "Mountain", "Forest"] * 2)[:laender_])
    g["active"], g["phase"] = 1, phase_
    g["tn"] = g.get("tn", 0) + 5
    g["seats"][1]["bot_land"] = g["tn"]
    if phase_ == "main1":
        g["seats"][1].pop("bot_atk", None)
    for s_ in g["seats"]:
        s_["z"]["hand"].clear()
    y_ = mk_(g, sitz_, name_, typ_, kost_, text_, zone_, pt_ if "Creature" in typ_ else "")
    for i_, z_, l_ in ((1, "bf", bf_), (1, "gy", gy_), (1, "hand", hand_), (0, "bf", foe_), (0, "hand", foehand_)):
        for q_ in l_:
            mk_(g, i_, q_[0], q_[1], q_[2], q_[3], z_, *q_[4:])
    if vor_:
        with M.OT_LOCK:
            vor_(g, y_)
    return g, y_, *noch396(g)


def noch396(g):
    a_ = len(g["log"])
    with M.OT_LOCK:
        z_ = M.ot_bot_akt(g, 1)
        if z_:
            M.ot_akt_tun(g, 1, z_[1])
            M.ot_ev_flush(g)
    return z_, [str(l[2]) for l in g["log"][a_:]]


def zug396(g, wer_):
    """Zug beenden, bis wer_ am Zug ist (nur Enttapp- und Rundenwechsel, ohne Computerzüge)."""
    with M.OT_LOCK:
        M.ot_ev_flush(g)


R396 = ("Test Riese 396", "Creature — Giant", "{5}{G}", "", "8/8")
B396 = ("Test Baer 396", "Creature — Bear", "{1}{G}", "", "2/2")
D396 = ("Test Drache 396", "Creature — Dragon", "{4}{R}{R}", "Flying", "7/7")
bei = lambda g, k, n: [g["cards"][x] for x in g["seats"][k]["z"]["bf"] if g["cards"][x]["n"].startswith(n)]

g, y, z_, L = akt396("Test Zeitkiste 396", "You may choose not to untap Test Zeitkiste 396 during your untap step.\n{1}{W}, {T}: Untap another target nonland permanent, then it phases out. It can't phase in for as long as Test Zeitkiste 396 remains tapped. When Test Zeitkiste 396 becomes untapped or leaves the battlefield, that permanent phases in. Activate only as a sorcery.", "Artifact", foe_=[D396])
ck(z_ and not bei(g, 0, "Test Drache") and y.get("haelt"), "The Pandorica: Drache phast aus", (z_, L))
with M.OT_LOCK:
    M.ot_phase_in(g, 0); M.ot_ev_flush(g)
ck(not bei(g, 0, "Test Drache"), "… und bleibt weg, solange die Karte getappt ist")
with M.OT_LOCK:
    M.ot_move(g, 1, y, "bf", "gy"); M.ot_ev_flush(g)
ck(bei(g, 0, "Test Drache") and not bei(g, 0, "Test Drache")[0].get("phased"), "… verlässt sie das Spielfeld, phast er wieder ein", [str(l[2]) for l in g["log"][-3:]])

g, y, z_, L = akt396("Test Stange 396", "{3}{W}, {T}: For as long as this artifact remains tapped, another target permanent loses all abilities and can't attack or block.", "Artifact", foe_=[D396])
d_ = bei(g, 0, "Test Drache")[0]
ck(z_ and d_.get("starr") and not M.ot_bot_has(g, d_, "Flying") and M.ot_cant_block(g, d_), "Immovable Rod: keine Fähigkeiten, kein Blocken", (z_, L))
with M.OT_LOCK:
    y["tap"] = False; M.ot_ev_flush(g)
ck(not d_.get("starr") and M.ot_bot_has(g, d_, "Flying"), "… bis die Karte enttappt")

g, y, z_, L = akt396("Test Zwilling 396", "{2}{U}: Tap another target creature and put a stun counter on it. This creature becomes a copy of that creature for as long as that creature remains tapped. Activate only as a sorcery.", foe_=[D396])
ck(z_ and y["n"].startswith("Test Drache 396") and bei(g, 0, "Test Drache")[0]["tap"], "Zygon Infiltrator: Kopie des getappten Drachen", (z_, L))
with M.OT_LOCK:
    bei(g, 0, "Test Drache")[0]["tap"] = False; M.ot_ev_flush(g)
ck(y["n"] == "Test Zwilling 396", "… nur solange dieser getappt bleibt", y["n"])

g, y, z_, L = akt396("Test Wandler 396", "Changeling\n{2}{U}: Target Shapeshifter becomes a copy of target creature until your next turn.", "Creature — Shapeshifter", foe_=[D396])
ck(z_ and y["n"].startswith("Test Drache 396"), "Shapesharer: Kopie", (z_, L))
with M.OT_LOCK:
    M.ot_ev_formoff(y, True)
ck(y["n"].startswith("Test Drache 396"), "… hält über das Zugende hinaus", y["n"])
with M.OT_LOCK:
    M.ot_ev_formnext(g, 1)
ck(y["n"] == "Test Wandler 396", "… und endet mit dem nächsten eigenen Zug", y["n"])

g, y, z_, L = akt396("Test Beichte 396", "{T}: Target legendary creature card in your graveyard gains escape until end of turn. The escape cost is equal to its mana cost plus exile three other cards from your graveyard.", "Artifact", gy_=[("Test Gott 396", "Legendary Creature — God", "{6}", "", "9/9"), B396, B396, B396])
ck(bei(g, 1, "Test Gott") and len(g["seats"][1]["z"]["ex"]) == 3 and any(l.startswith("Computer wirkt Test Gott 396 für {6} (bezahlt mit") for l in L), "Confession Dial: Escape bezahlt, drei Karten im Exil", L)

g, y, z_, L = akt396("Test Hellkite 396", "{X}: Destroy each nonland permanent with mana value X whose controller was dealt combat damage by this creature this turn. Activate only once each turn.", foe_=[D396],
                     vor_=lambda g, y: g.update(evh={"tn": g["tn"], "l": [{"k": "dmg", "o": 1, "n": y["n"], "t": "", "id": y["id"], "src": "", "dst": "", "to": 0, "own": 1, "tok": False, "mod": None, "tgt": None, "z": 5}]}))
ck(z_ and any("X = 6." in l for l in L), "Steel Hellkite: X passt zum Drachen", L)
g, y, z_, L = akt396("Test Hellkite 396", "{X}: Destroy each nonland permanent with mana value X whose controller was dealt combat damage by this creature this turn. Activate only once each turn.", foe_=[D396])
ck(not z_, "Steel Hellkite: ohne Kampfschaden nicht", L)

g, y, z_, L = akt396("Test Sydri 396", "{U}: Target noncreature artifact becomes an artifact creature with power and toughness each equal to its mana value until end of turn.", "Creature — Human", bf_=[("Test Block 396", "Artifact", "{5}", "")], phase_="main1")
ck(z_ and "Creature" in bei(g, 1, "Test Block")[0]["t"] and M.ot_bot_pt(g, bei(g, 1, "Test Block")[0]) == (5, 5), "Sydri: Artefakt wird 5/5", (z_, L))

g, y, z_, L = akt396("Test Fass 396", "At the beginning of your upkeep, put a plague counter on this artifact.\n{1}{B}{G}: Put a plague counter on this artifact or remove a plague counter from it.", "Artifact", bf_=[R396], vor_=lambda g, y: y.update(nc={"plague": 2}))
ck(z_ and y["nc"]["plague"] == 1, "Plague Boiler: eigene Karten schützen, Marke weg", (z_, L))
g, y, z_, L = akt396("Test Fass 396", "At the beginning of your upkeep, put a plague counter on this artifact.\n{1}{B}{G}: Put a plague counter on this artifact or remove a plague counter from it.", "Artifact", foe_=[D396, R396], vor_=lambda g, y: y.update(nc={"plague": 2}))
ck(z_ and y["nc"]["plague"] == 3, "Plague Boiler: Gegner hat mehr, Marke dazu", (z_, L))

g, y, z_, L = akt396("Test Dschinn 396", "{T}: Exchange control of two target nonlegendary creatures. You can't activate this ability during combat.", bf_=[B396], foe_=[R396])
ck(bei(g, 1, "Test Riese") and bei(g, 0, "Test Baer"), "Djinn of Infinite Deceits: Tausch", L)
g, y, z_, L = akt396("Test Dschinn 396", "{T}: Exchange control of two target nonlegendary creatures. You can't activate this ability during combat.", bf_=[R396], foe_=[B396])
ck(not z_, "… aber nicht zum eigenen Nachteil", L)

g, y, z_, L = akt396("Test Schläferin 396", "{3}: Test Schläferin 396's controller loses 2 life and you draw a card. Any player may activate this ability.", sitz_=0, laender_=4)
z2_, L2 = noch396(g)
ck(bool(M.OT_SONDER["xantcha"][0](g, 1, y, None) > 0), "Xantcha: fremde Karte lohnt sich")
g, y, z_, L = akt396("Oft-Nabbed Goat", "{1}: Draw a card. Gain control of this creature and put a -1/-1 counter on it. Only your opponents may activate this ability and only as a sorcery.", sitz_=0, pt_="4/5")
ck(z_ and y["o"] == 1 and y["cnt"] == -1 and len(Z(g, "hand")) == 1, "Oft-Nabbed Goat: fremde Ziege aktiviert, bezahlt und übernommen", (z_, L))
z_, L = noch396(g)
ck(not z_, "… die eigene Ziege nicht", L)

g, y, z_, L = akt396("Dauthi Voidwalker", "Shadow\nIf a card would be put into an opponent's graveyard from anywhere, instead exile it with a void counter on it.\n{T}, Sacrifice this creature: Choose an exiled card an opponent owns with a void counter on it. You may play it this turn without paying its mana cost.", "Creature — Dauthi Rogue",
                     foe_=[R396], vor_=lambda g, y: M.ot_move(g, 0, bei(g, 0, "Test Riese")[0], "bf", "gy"))
ck(z_ and bei(g, 1, "Test Riese") and y["id"] in Z(g, "gy"), "Dauthi Voidwalker: Void-Marke statt Friedhof, dann kostenlos gespielt", L)

g, y, z_, L = akt396("Test Schweißer 396", "{T}: Choose target artifact a player controls and target artifact card in that player's graveyard. If both targets are still legal as this ability resolves, that player simultaneously sacrifices the artifact and returns the artifact card to the battlefield.",
                     bf_=[("Test Tand 396", "Artifact", "{0}", "")], gy_=[("Test Koloss 396", "Artifact Creature — Golem", "{11}", "", "11/11")])
ck(bei(g, 1, "Test Koloss") and not bei(g, 1, "Test Tand"), "Goblin Welder: Tand gegen Koloss", L)

g, y, z_, L = akt396("Test Blutzoll 396", "{1}{B}, {T}: Rather than pay the mana cost of the next spell you cast this turn, you may pay life equal to that spell's mana value.", hand_=[("Test Titan 396", "Creature — Giant", "{9}", "", "9/9")], laender_=5)
ck(bei(g, 1, "Test Titan") and g["seats"][1]["life"] == 31 and any("für 9 Leben statt der Manakosten" in l for l in L), "Marshland Bloodcaster: Leben statt Mana", (g["seats"][1]["life"], L))

g, y, z_, L = akt396("Test Skaab 396", "{3}, {T}, Sacrifice another Zombie: Create two tokens that are copies of the sacrificed creature.", "Creature — Zombie", bf_=[("Test Zombie 396", "Creature — Zombie", "{3}{B}", "", "4/4")])
ck(len(bei(g, 1, "Test Zombie")) == 2, "Cleaver Skaab: zwei Kopien des Opfers", (z_, L))

g, y, z_, L = akt396("Test Medkit 396", "{1}, {T}: Choose one that hasn't been chosen —\n• Stimpak — Draw a card.\n• Fancy Lads Snack Cakes — Create a Food token.\n• RadAway — Target player loses all rad counters. Sacrifice this artifact.", "Artifact")
for _ in range(2):
    y["tap"] = False; g["tn"] += 2
    z_, L = noch396(g)
ck(y["id"] in Z(g, "gy") and len(Z(g, "hand")) == 1 and bei(g, 1, "Food"), "Survivor's Med Kit: jede Wahl einmal, am Ende geopfert", ([str(l[2]) for l in g["log"][-9:]]))

g, y, z_, L = akt396("Test Prozessor 396", "As this artifact enters, pay any amount of life.\n{4}, {T}: Create an X/X black Phyrexian Minion creature token, where X is the life paid as this artifact entered.", "Artifact", vor_=lambda g, y: y.update(bezahlt=7))
ck(any(M.ot_bot_pt(g, q) == (7, 7) for q in bei(g, 1, "Phyrexian Minion")), "Phyrexian Processor: 7/7", L)

g, y, z_, L = akt396("Test Wächter 396", "{1}{W}: Creatures you control with defender can attack this turn as though they didn't have defender.", bf_=[("Test Mauer 396", "Creature — Wall", "{1}{W}", "Defender", "4/6")], phase_="main1")
ck(z_ and not M.s_wach_(g, 1), "Wakestone Gargoyle: Mauern dürfen angreifen", (z_, L))
g["tn"] += 1
ck(M.s_wach_(g, 1), "… nur in diesem Zug")

g, y, z_, L = akt396("Test Fächer 396", "{T}: The next spell you cast this turn has convoke.", "Artifact", bf_=[B396] * 3, hand_=[R396], laender_=5)
ck(z_ and sum(1 for q in bei(g, 1, "Test Baer") if q["tap"]) == 1 and M.ot_cost_less(g, 1, g["cards"][Z(g, "hand")[0]]) == 1, "Wand of the Worldsoul: eine Kreatur hilft bezahlen", L)

g, y, z_, L = akt396("Stuffy Doll", "Indestructible\nAs this creature enters, choose a player.\nWhenever this creature is dealt damage, it deals that much damage to the chosen player.\n{T}: This creature deals 1 damage to itself.", "Artifact Creature — Construct", pt_="0/1")
ck(z_ and g["seats"][0]["life"] == 39 and g["seats"][1]["life"] == 40, "Stuffy Doll: Schaden beim Gegner", L)

g, y, z_, L = akt396("Aether Refinery", "If you would get one or more {E} (energy counters), you get twice that many {E} instead.\n{T}: You get {E}, then you may pay one or more {E}. If you do, create an X/X black Aetherborn creature token, where X is the amount of {E} paid this way.", "Artifact", vor_=lambda g, y: g["seats"][1].update(energy=3))
ck(any(M.ot_bot_pt(g, q) == (5, 5) for q in bei(g, 1, "Aetherborn")) and not g["seats"][1]["energy"], "Aether Refinery: verdoppelte Energie, Spielstein 5/5", L)

g, y, z_, L = akt396("Test Kadenz 396", "{X}{R}: This turn, creatures can't block unless their controller pays {X} for each blocking creature they control.", "Enchantment", bf_=[R396], foe_=[B396], phase_="main1")
ck(z_ and M.ot_cant_block(g, bei(g, 0, "Test Baer")[0]), "War Cadence: Gegner ohne Mana kann nicht blocken", L)

g, y, z_, L = akt396("Test Umkehrer 396", "{T}: Reverse the game's turn order.", "Artifact")
ck(not z_, "Ohne Nutzen: bekannt, aber nicht aktiviert", L)

g, y, z_, L = akt396("Test Mehrer 396", "{T}: Proliferate.", "Artifact")
ck(not z_, "Vermehren ohne Marken: nicht aktiviert", L)
g, y, z_, L = akt396("Test Mehrer 396", "{T}: Proliferate.", "Artifact", vor_=lambda g, y: g["seats"][0].update(poison=4))
ck(z_ and g["seats"][0]["poison"] == 5, "Vermehren: Giftmarke des Gegners", L)


# ---- Version 395: Schatz wird beim Bezahlen eines Auslösers verbraucht
code, g = setup(["Plains"] * 2 + ["Mountain"] * 6)
s_ = g["seats"][1]
s_["z"]["hand"].clear()
for x in s_["z"]["bf"]:
    g["cards"][x]["etb"] = -5
e_ = mk_(g, 1, "Digsite Engineer", "Creature — Dwarf Artificer", "{2}{R}", 'Whenever you cast an artifact spell, you may pay {2}. If you do, create a 0/0 colorless Construct artifact creature token with "This token gets +1/+1 for each artifact you control."', "bf", "3/3")
e_["etb"] = -5
M.ot_make_token(g, 1, "Treasure", "Token Artifact — Treasure", text="{T}, Sacrifice this token: Add one mana of any color.")
b_ = mk_(g, 1, "Test Kugel 395", "Artifact Creature — Myr Construct", "{7}", "When this creature enters, create four 1/1 colorless Myr artifact creature tokens.", "hand", "4/7")
try:
    with M.OT_LOCK:
        M.ot_bot_run(g, code)
    drive(g, code)
    fehl_ = None
except KeyError as x:
    fehl_ = x
N_ = [g["cards"][x]["n"] for x in s_["z"]["bf"]]
ck(fehl_ is None and "Treasure" not in N_ and "Test Kugel 395" in N_, "Auslöser mit einem Schatz bezahlt: kein Abbruch", (fehl_, N_, [l[2] for l in g["log"][-6:]]))
ck(sum("Myr" in n for n in N_) == 4, "danach kommen die vier Myr-Spielsteine", N_)


# ---- Version 394: Probe mit enttappten Ländern lässt das X anderer Karten in Ruhe
code, g = setup(["Island"])
s_ = g["seats"][1]
for x in list(s_["z"]["hand"]) + list(s_["z"]["bf"]):
    for k_ in ("hand", "bf"):
        if x in s_["z"][k_]: s_["z"][k_].remove(x)
W_ = [mk_(g, 1, "Test Ebene 394", "Basic Land — Plains", "", "{T}: Add {W}.", "bf") for _ in range(5)]
W_ += [mk_(g, 1, "Test Insel 394", "Basic Land — Island", "", "{T}: Add {U}.", "bf") for _ in range(6)]
for x in W_: x["tap"] = False
for x in W_[5:]: x["tap"] = True
x_ = mk_(g, 1, "Test Crescendo 394", "Instant", "{X}{W}{W}", "Create X 1/1 green and white Citizen creature tokens.", "hand")
e_ = mk_(g, 1, "Test Suche 394", "Instant", "{2}{W}", "Draw two cards, then discard two cards. Untap up to three lands.", "hand")
r_ = M.ot_bot_cast(g, 1, [0])
bs_ = x_.get("botspell") or {}
ck(r_ and r_[1]["id"] == x_["id"] and x_.get("xv") == 3 and "X = 3 " in bs_.get("xlog", "") and len(r_[1]["pay"]) == 5, "X bleibt, was bezahlt ist, auch mit einem Enttapp-Zauber auf der Hand", (r_, x_, bs_))
x_["xv"] = 2; x_.pop("botspell", None); vor_ = dict(x_)
M.ot_bot_cast(g, 1, [0], dry=True)
ck(dict(x_) == vor_ and "probe" not in s_, "Probe lässt gemerkte Werte unverändert", (x_, vor_))
s_["probe"] = True
ck(M.ot_bot_cast(g, 1, [0], dry=True) is None, "Keine Probe in der Probe", "")
s_.pop("probe")
import time as zeit_
rh_ = [mk_(g, k, "Test Rat 394", "Creature — Human", "{2}{U}", "At the beginning of combat on your turn, draw a card.", "bf") for k in (0, 1) for _ in range(90)]
fl_ = mk_(g, 1, "Test Flamme 394", "Sorcery", "{X}{W}", "Put X +1/+1 counters on target creature you control. It deals damage equal to its power to each other creature.", "hand")
t0_ = zeit_.time()
M.ot_bot_xpick(g, 1, fl_, "Put X +1/+1 counters on target creature you control. It deals damage equal to its power to each other creature.", 0, fl_["id"])
ck(zeit_.time() - t0_ < 8, "Nova Flame bleibt auch bei 180 Kreaturen schnell", zeit_.time() - t0_)
print("Zeit", round(zeit_.time() - t0_, 2))


# ---- Version 393: weitere Wirkungen aktivierter Fähigkeiten
def akt391(name_, text_, typ_="Creature — Bear", laender_=6, bf_=(), gy_=(), phase_="main2", hand_=(), pt_="1/1", life_=40, foe_=()):
    code, g = setup(["Plains", "Island", "Swamp", "Mountain", "Forest", "Forest"][:laender_])
    g["active"], g["phase"] = 1, phase_
    g["tn"] = g.get("tn", 0) + 5
    for s_ in g["seats"]:
        s_["z"]["hand"].clear()
    g["seats"][1]["life"] = life_
    y_ = mk_(g, 1, name_, typ_, "{1}{G}", text_, "bf", pt_)
    for n_, t_, p_ in bf_:
        mk_(g, 1, n_, t_, "{1}{G}", "", "bf", p_)
    for n_, t_, p_ in foe_:
        mk_(g, 0, n_, t_, "{4}{G}", "", "bf", p_)
    for n_ in gy_:
        mk_(g, 1, n_, "Creature — Giant", "{5}{G}", "", "gy", "6/6")
    for n_ in hand_:
        mk_(g, 1, n_, "Sorcery", "{9}{G}", "Test.", "hand")
    a_ = len(g["log"])
    with M.OT_LOCK:
        z_ = M.ot_bot_akt(g, 1)
        if z_:
            M.ot_akt_tun(g, 1, z_[1])
            M.ot_ev_flush(g)
    return g, y_, z_, [str(l[2]) for l in g["log"][a_:]]


def nochmal392(g):
    a_ = len(g["log"])
    with M.OT_LOCK:
        z_ = M.ot_bot_akt(g, 1)
        if z_:
            M.ot_akt_tun(g, 1, z_[1])
            M.ot_ev_flush(g)
    return z_, [str(l[2]) for l in g["log"][a_:]]


g, y, z_, L = akt391("Test Lähmer 393", "{1}, {T}: Tap target creature an opponent controls. Put a stun counter on it.", foe_=[("Test Riese 393", "Creature — Giant", "6/6")])
f_ = next(g["cards"][x] for x in g["seats"][0]["z"]["bf"] if g["cards"][x]["n"] == "Test Riese 393")
ck(z_ and not y.get("nountap") and f_.get("nountap"), "Betäubungsmarke auf dem getappten Ziel, nicht auf der Quelle", (z_, L))
g, y, z_, L = akt391("Test Prophet 393", "{4}: Scry 1, then reveal the top card of your library. If it's a land card, put it onto the battlefield tapped. Otherwise, draw a card.")
ck(z_ and (len(Z(g, "hand")) == 1 or any("getappt aufs Spielfeld" in l for l in L)), "Thrasios: Land aufs Spielfeld oder Karte ziehen", (z_, L))
g, y, z_, L = akt391("Test Landschaft 393", "{T}: Add {C}.\n{2}, {T}, Sacrifice this land: Search your library for up to two basic land cards that share a land type, put them onto the battlefield tapped, then shuffle.", "Land", pt_="")
neu_ = [l.split(" legt ")[1].split(" aus ")[0] for l in L if "getappt aufs Spielfeld" in l]
ck(z_ and len(neu_) == 2 and neu_[0] == neu_[1], "Myriad Landscape: zwei Länder mit gemeinsamem Typ", (z_, L))
g, y, z_, L = akt391("Test Baum 393", "Defender\n{T}: Exchange target opponent's life total with this creature's toughness.", "Creature — Plant", pt_="0/13")
ck(z_ and g["seats"][0]["life"] == 13 and M.ot_bot_pt(g, y) == (0, 40), "Tree of Perdition: Leben gegen Widerstandskraft", (z_, L, y))
g, y, z_, L = akt391("Test Stein 393", "{5}, {T}, Sacrifice this artifact: Destroy each nonland permanent without a fate counter on it, then remove all fate counters from all permanents.", "Artifact", pt_="", foe_=[("Test Riese 393", "Creature — Giant", "6/6"), ("Test Drache 393", "Creature — Dragon", "7/7")])
bw_ = g["seats"][1].get("bot_wipe") or {}
f_ = [g["cards"][x] for x in g["seats"][0]["z"]["bf"] if g["cards"][x]["n"] == "Test Riese 393"][0]
ck(z_ and y["id"] in Z(g, "gy") and bw_.get("what") == ["nofate"] and M.ot_wipe_hit(f_, ["nofate"], g) and not M.ot_wipe_hit(dict(f_, nc={"fate": 1}), ["nofate"], g), "Oblivion Stone räumt den Tisch, wenn es sich lohnt", (z_, L, bw_))
g, y, z_, L = akt391("Test Stein 393", "{5}, {T}, Sacrifice this artifact: Destroy each nonland permanent without a fate counter on it, then remove all fate counters from all permanents.", "Artifact", pt_="", bf_=[("Test Riese 393", "Creature — Giant", "6/6")])
ck(not z_, "Oblivion Stone: nicht, wenn nur eigene Karten getroffen würden", z_)
g, y, z_, L = akt391("Test Nichts 393", "", foe_=[("Test Fund 393", "Artifact", "")])
k_ = mk_(g, 1, "Test Boseiju 393", "Legendary Land", "", "{T}: Add {G}.\nChannel — {1}{G}, Discard this card: Destroy target artifact, enchantment, or nonbasic land an opponent controls. That player may search their library for a land card with a basic land type, put it onto the battlefield, then shuffle. This ability costs {1} less to activate for each legendary creature you control.", "hand")
z_, L = nochmal392(g)
td_ = g["seats"][1].get("bot_todo") or {}
ck(z_ and k_["id"] in Z(g, "gy") and td_.get("act") == "destroy" and "basic land type" in td_.get("note", "") and not any("Computer sucht" in l for l in L), "Boseiju: zerstören, der Beherrscher darf ein Land suchen", (z_, L, td_))
g, y, z_, L = akt391("Test Nichts 393", "")
k_ = mk_(g, 1, "Test Krallentor 393", "Land — Gate", "", "{T}: Add {C}.\n{4}: Put this card from your hand onto the battlefield.", "hand")
z_, L = nochmal392(g)
ck(z_ and k_["id"] in Z(g, "bf"), "Von der Hand aufs Spielfeld", (z_, L))
g, y, z_, L = akt391("Test Nichts 393", "", foe_=[])
k_ = mk_(g, 1, "Test Derevi 393", "Legendary Creature — Bird Wizard", "{G}{W}{U}", "Flying\n{1}{G}{W}{U}: Put Test Derevi 393 onto the battlefield from the command zone.", "cz", "2/3")
z_, L = nochmal392(g)
ck(z_ and k_["id"] in Z(g, "bf"), "Derevi: aus der Kommandozone aufs Spielfeld", (z_, L))
g, y, z_, L = akt391("Test Felder 393", "{2}{R}, {T}: Create a token that's a copy of target creature card in your graveyard, except it's an artifact in addition to its other types. It gains haste. Sacrifice it at the beginning of the next end step.", gy_=["Test Koloss 393"], phase_="main1")
ck(z_ and any(g["cards"][x]["tok"] and "Artifact" in g["cards"][x]["t"] and M.ot_bot_has(g, g["cards"][x], "Haste") for x in Z(g, "bf")), "Feldon: Kopie einer Kreaturenkarte im Friedhof", (z_, L))
g, y, z_, L = akt391("Test Stab 393", "{4}, {T}: Target opponent exiles cards from the top of their library until they exile an instant or sorcery card. You may cast that card without paying its mana cost. Then put the exiled cards that weren't cast this way on the bottom of that library in a random order.", "Artifact", pt_="")
ck(z_ and any("deckt" in l and "auf, zuletzt" in l for l in L) and not g["seats"][0]["z"]["ex"], "Chaos Wand: Karten des Gegners aufdecken, Rest unter die Bibliothek", (z_, L))
g, y, z_, L = akt391("Test Buch 393", "{3}, {T}: Exile cards from the top of your library until you exile a nonland card. You may cast that card without paying its mana cost.", "Artifact", pt_="")
ck(z_ and any("deckt" in l for l in L), "Sarevok's Tome: bis zur ersten Nichtland-Karte", (z_, L))
g, y, z_, L = akt391("Test Nin 393", "{X}{U}{R}, {T}: Test Nin 393 deals X damage to target creature. That creature's controller draws X cards.", "Legendary Creature — Wizard", foe_=[("Test Riese 393", "Creature — Giant", "2/2")])
ck(not any("Computer zieht" in l for l in L), "Nin: nicht der Computer zieht die Karten", (z_, L))
g, y, z_, L = akt391("Test Boss 393", "{T}: Create X 1/1 red Goblin creature tokens, where X is the number of Goblins you control.", "Creature — Goblin")
ck(z_ and sum(g["cards"][x]["tok"] for x in Z(g, "bf")) == 1, "Krenko: X wird ausgezählt", (z_, L))
g, y, z_, L = akt391("Test Brücke 393", "{T}: Add {G}.\n{G}, {T}: You may play the exiled card without paying its mana cost if creatures you control have total power 10 or greater.", "Land", pt_="", bf_=[("Test Riese 393", "Creature — Giant", "10/10")])
ck(not z_, "Hideaway: ohne versteckte Karte nichts", z_)
k_ = mk_(g, 1, "Test Schatz 393", "Creature — Beast", "{6}{G}", "", "ex", "7/7")
k_["fd"], k_["hid"] = True, y["id"]
z_, L = nochmal392(g)
ck(z_ and k_["id"] in Z(g, "bf") and not k_["fd"], "Mosswort Bridge: versteckte Karte ins Spiel bei Gesamtstärke 10", (z_, L))
g, y, z_, L = akt391("Test Bottich 393", "{3}, {T}: Create a token that's a copy of a card exiled with this artifact. It gains haste. Exile it at the beginning of the next end step.", "Artifact", pt_="")
ck(not z_, "Mimic Vat: leer keine Kopie", z_)
k_ = mk_(g, 1, "Test Schatz 393", "Creature — Beast", "{6}{G}", "", "ex", "7/7")
M.ot_ev_link(g, y, [k_["id"]], False)
z_, L = nochmal392(g)
ck(z_ and any(g["cards"][x]["tok"] and g["cards"][x]["n"].startswith("Test Schatz") for x in Z(g, "bf")), "Mimic Vat: Kopie der Karte im Exil", (z_, L))
g, y, z_, L = akt391("Test Karte 393", "{1}, {T}: Scry 1. Put a landmark counter on this artifact. Then if there are three or more landmark counters on it, remove those counters, transform this artifact, and create three Treasure tokens.", "Artifact", pt_="")
ck(z_ and (y.get("nc") or {}).get("landmark") == 1, "Treasure Map: Landmark-Marke", (z_, L))
g, y, z_, L = akt391("Test Tor 393", "{1}: This land becomes a 2/2 creature with all creature types until end of turn. It's still a land.", "Land", pt_="", phase_="main1", foe_=[])
ck(z_ and "Creature" in y["t"] and M.ot_bot_pt(g, y) == (2, 2), "Mutavault: 2/2 Kreatur ohne genannten Typ", (z_, L, y["t"]))
g, y, z_, L = akt391("Test Lonis 393", "{T}: Target opponent reveals the top three cards of their library. You may put a nonland permanent card with mana value 3 or less from among them onto the battlefield under your control. That player puts the rest on the bottom of their library in a random order.")
ck(z_ and any("Mensch deckt 3 Karten auf" in l for l in L) and not g["seats"][0]["z"]["ex"], "Lonis: Karten des Gegners aufdecken", (z_, L))
g, y, z_, L = akt391("Test Geralf 393", "{2}{U}, {T}: Each player mills three cards. Exile up to two creature cards put into graveyards this way. Create an X/X blue Zombie creature token, where X is the total power of the cards exiled this way.")
ck(z_ and sum("Friedhof (noch" in l or "legt 3 Karten" in l for l in L) >= 2, "Stitcher Geralf: alle legen drei Karten ab", (z_, L))
g, y, z_, L = akt391("Test Tasigur 393", "{2}{G/U}{G/U}: Mill two cards, then return a nonland card of an opponent's choice from your graveyard to your hand.", gy_=["Test Koloss 393"])
ck(z_ and any("nonland card of an opponent's choice" in l for l in L) and not any("Gegner wählt" in l for l in L), "Im Protokoll steht der Kartentext, nicht die Kurzform", (z_, L))
g, y, z_, L = akt391("Test Opferer 393", "Sacrifice a creature: Draw cards equal to the sacrificed creature's power, then discard three cards.", "Enchantment", pt_="", bf_=[("Test Riese 393", "Creature — Giant", "4/4")])
ck(not z_, "Greater Good: kein Opfer für eine einzige Karte", (z_, L))


# ---- Version 392: Fahrzeuge, Raumschiffe, belebte Länder, Friedhofsfähigkeiten, Level
g, y, z_, L = akt391("Test Wagen 392", "Trample\nWhenever this Vehicle becomes crewed, you gain 2 life.\nCrew 2", "Artifact — Vehicle", 0, bf_=[("Test Fahrer 392", "Creature — Human", "1/3"), ("Test Pilot 392", "Creature — Human", "1/2"), ("Test Riese 392", "Creature — Giant", "6/6")], phase_="main1", pt_="5/5")
ck(z_ and "Creature" in y["t"] and not y["tap"] and sum(g["cards"][x]["tap"] for x in Z(g, "bf")) == 2 and g["seats"][1]["life"] == 42, "Crew: zwei schwache Kreaturen bemannen das Fahrzeug, Auslöser läuft", (z_, L, y))
ck(M.ot_bot_pt(g, y) == (5, 5) and any(q["id"] == y["id"] for q in M.ot_bot_attackers(g, 1)), "Bemanntes Fahrzeug kann angreifen")
g, y, z_, L = akt391("Test Karren 392", "Crew 4", "Artifact — Vehicle", 0, bf_=[("Test Riese 392", "Creature — Giant", "6/6")], phase_="main1", pt_="3/3")
ck(not z_, "Crew: keine starke Kreatur für ein schwaches Fahrzeug", z_)
g, y, z_, L = akt391("Test Schiff 392", "Station (Tap another creature you control: Put charge counters equal to its power on this Spacecraft. Station only as a sorcery. It's an artifact creature at 6+.)\n6+ | Flying\nWhenever this Spacecraft attacks, draw a card.", "Artifact — Spacecraft", 0, bf_=[("Test Techniker 392", "Creature — Human", "4/1")], pt_="7/7")
ck(z_ and M.ot_ladung(y) == 4 and "Creature" not in y["t"] and not M.ot_bot_has(g, y, "Flying") and not any("attacks" in l for l in M.ot_lines(g, y)), "Station: 4 Charge-Marken, Fähigkeiten ab 6 gelten noch nicht", (z_, L))
mk_(g, 1, "Test Ingenieur 392", "Creature — Human", "{2}", "", "bf", "3/1")
z_, L = nochmal392(g)
ck(z_ and M.ot_ladung(y) == 7 and "Creature" in y["t"] and M.ot_bot_has(g, y, "Flying") and M.ot_bot_pt(g, y) == (7, 7), "Station: ab 6 Marken eine fliegende 7/7-Kreatur, Marken erhöhen die Stärke nicht", (L, y, M.ot_bot_pt(g, y)))
y["cnt"] += 1
ck(M.ot_bot_pt(g, y) == (8, 8) and M.ot_ladung(y) == 7, "Station: +1/+1-Marken zählen getrennt von Charge-Marken", y)
g, y, z_, L = akt391("Test Sumpfland 392", "{T}: Add {B}.\n{1}{B}: Until end of turn, this land becomes a 3/2 blue and black Elemental creature with flying. It's still a land.", "Land", 4, phase_="main1", pt_="")
ck(z_ and "Creature" in y["t"] and not y["tap"] and M.ot_bot_pt(g, y) == (3, 2) and M.ot_bot_has(g, y, "Flying"), "Land wird zur Kreatur und bezahlt sich nicht selbst", (z_, L, y))
g, y, z_, L = akt391("Test Nichts 392", "", gy_=[])
u_ = mk_(g, 1, "Test Wiederkehrer 392", "Creature — Zombie", "{2}{B}", "Unearth {2}{B}", "gy", "4/4")
z_, L = nochmal392(g)
ck(z_ and u_["id"] in Z(g, "bf") and M.ot_bot_has(g, u_, "Haste") and any("Unearth {2}{B}" in l for l in L), "Unearth: zurück mit Haste", (z_, L))
ck(repr(u_["id"]) in str([v_ for k_, v_ in g.items() if k_ not in ("cards", "seats", "log")]), "Unearth: Exil im nächsten Endsegment ist vorgemerkt", {k_: v_ for k_, v_ in g.items() if k_ not in ("cards", "seats", "log")})
with M.OT_LOCK:
    M.ot_move(g, 1, u_, "bf", "gy")
ck(u_["id"] in Z(g, "ex"), "Unearth: verlässt es das Spielfeld, geht es ins Exil (Regel 702.84a)", [str(l[2]) for l in g["log"][-3:]])
g, y, z_, L = akt391("Test Nichts 392", "", phase_="main1")
u_ = mk_(g, 1, "Test Zugabe 392", "Creature — Elemental", "{2}{R}", "Encore {3}{R}", "gy", "3/3")
z_, L = nochmal392(g)
ck(z_ and u_["id"] in Z(g, "ex") and sum(1 for x in Z(g, "bf") if g["cards"][x]["tok"] and M.ot_bot_has(g, g["cards"][x], "Haste")) == 1, "Encore: eine Kopie je Gegner mit Haste", (z_, L))
g, y, z_, L = akt391("Test Nichts 392", "")
u_ = mk_(g, 1, "Test Mumie 392", "Creature — Human", "{2}{W}", "Eternalize {4}{W}", "gy", "1/1")
z_, L = nochmal392(g)
ck(z_ and any(g["cards"][x]["tok"] and M.ot_bot_pt(g, g["cards"][x]) == (4, 4) for x in Z(g, "bf")), "Eternalize: 4/4-Kopie", (z_, L))
g, y, z_, L = akt391("Test Schüler 392", "Level up {1}\nLEVEL 1-2\n3/3\nFlying\nLEVEL 3+\n6/6\nFlying, trample", pt_="1/1")
ck(z_ and M.ot_bot_pt(g, y) == (3, 3) and M.ot_bot_has(g, y, "Flying"), "Level up: Stufe 1 ist eine fliegende 3/3", (L, y))
z_, L = nochmal392(g); z_, L = nochmal392(g)
ck(M.ot_bot_pt(g, y) == (6, 6) and M.ot_bot_has(g, y, "trample") and nochmal392(g)[0] is None, "Level up: ab Stufe 3 eine 6/6, dann Schluss", (L, y))
g, y, z_, L = akt391("Test Nichts 392", "", foe_=[("Test Feind 392", "Artifact", "")])
k_ = mk_(g, 1, "Test Kanal 392", "Legendary Land", "", "{T}: Add {G}.\nChannel — {1}{G}, Discard this card: Destroy target artifact an opponent controls.", "hand")
z_, L = nochmal392(g)
ck(z_ and k_["id"] in Z(g, "gy") and (g["seats"][1].get("bot_todo") or {}).get("act") == "destroy", "Channel aus der Hand", (z_, L))
g, y, z_, L = akt391("Test Klinge 392", "Equipped creature gets +2/+2.\nReconfigure {1}", "Artifact Creature — Equipment Cat", bf_=[("Test Held 392", "Creature — Human", "4/4")], phase_="main1", pt_="1/1")
h_ = next(g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Held 392")
ck(z_ and y["att"] == h_["id"] and "Creature" not in y["t"] and M.ot_bot_pt(g, h_) == (6, 6), "Reconfigure: angelegt und keine Kreatur mehr", (z_, L, y))
with M.OT_LOCK:
    M.ot_move(g, 1, h_, "bf", "gy"); M.ot_schwellen(g, 1)
ck("Creature" in y["t"] and not y.get("att"), "Reconfigure: ohne Träger wieder eine Kreatur", y)


# ---- Version 391: aktivierte Fähigkeiten des Computers
g, y, z_, L = akt391("Test Zieher 391", "{2}, {T}: Draw a card.")
ck(z_ and y["tap"] and len(Z(g, "hand")) == 1 and any("Computer aktiviert Test Zieher 391: {2}, {T}: Draw a card. (bezahlt mit" in l for l in L), "Aktivierte Fähigkeit: Mana und Tappen bezahlt, Karte gezogen", (z_, L))
g, y, z_, L = akt391("Test Opferer 391", "{1}, Sacrifice another creature: Draw two cards.", bf_=[("Test Kleiner 391", "Creature — Bear", "1/1"), ("Test Grosser 391", "Creature — Bear", "7/7")])
ck(z_ and len(Z(g, "hand")) == 2 and any("opfert Test Kleiner 391" in l for l in L), "Opferkosten: die schwächste Kreatur", (z_, L))
g, y, z_, L = akt391("Test Weiser 391", "{1}, Sacrifice another creature: Scry 1.", bf_=[("Test Grosser 391", "Creature — Bear", "7/7")])
ck(not z_, "Kein Opfer für eine kleine Wirkung", z_)
g, y, z_, L = akt391("Test Mörder 391", "{T}, Sacrifice this creature: Destroy target creature.", foe_=[("Test Feind 391", "Creature — Dragon", "9/9")])
ck(z_ and y["id"] in Z(g, "gy") and (g["seats"][1].get("bot_todo") or {}).get("act") == "destroy", "Opfer der Karte selbst: Ziel wird gewählt", (z_, L))
g, y, z_, L = akt391("Test Schläfer 391", "{T}: Draw a card. Activate only during your upkeep.")
ck(not z_, "Falscher Zeitpunkt: nicht aktiviert", z_)
g, y, z_, L = akt391("Test Neuling 391", "{T}: Draw a card.")
y["tap"] = False; y["etb"] = g["tn"]; g["seats"][1].pop("bot_akt", None)
with M.OT_LOCK:
    ck(M.ot_bot_akt(g, 1) is None, "Einsatzverzögerung: {T} erst im nächsten Zug (Regel 302.6)")
g, y, z_, L = akt391("Test Blut 391", "Pay 5 life: Draw a card.", life_=14)
ck(not z_, "Leben wird knapp: nicht aktiviert", z_)
g, y, z_, L = akt391("Test Totem 391", "{T}: Draw a card.")
mk_(g, 0, "Cursed Totem", "Artifact", "{2}", "Activated abilities of creatures can't be activated.", "bf")
y["tap"] = False; g["seats"][1].pop("bot_akt", None)
with M.OT_LOCK:
    ck(M.ot_bot_akt(g, 1) is None, "Cursed Totem sperrt die Fähigkeit")
g, y, z_, L = akt391("Test Hydra 391", "{X}{G}: Put X +1/+1 counters on this creature. Activate only once.")
ck(z_ and z_[1]["x"] == 5 and y["cnt"] == 5, "{X}: das ganze übrige Mana", (z_, y))
g["tn"] += 1
for x in Z(g, "bf"):
    g["cards"][x]["tap"] = False
with M.OT_LOCK:
    ck(M.ot_bot_akt(g, 1) is None, "„Activate only once“ gilt für die ganze Partie")
g, y, z_, L = akt391("Test Koloss 391", "{3}{G}{G}: Monstrosity 3.\nWhen this creature becomes monstrous, you gain 7 life.")
ck(z_ and y["cnt"] == 3 and g["seats"][1]["life"] == 47, "Monstrosity mit Auslöser", (z_, L, y))
g, y, z_, L = akt391("Test Schmaus 391", "{1}, Sacrifice another creature: You gain life equal to the sacrificed creature's toughness. Draw a card.", bf_=[("Test Braten 391", "Creature — Bear", "0/3")])
ck(z_ and g["seats"][1]["life"] == 43, "Werte der geopferten Kreatur", (z_, L))
g, y, z_, L = akt391("Test Gruft 391", "{2}{B}, Exile this card from your graveyard: Draw a card.")
ck(not z_, "Friedhofsfähigkeit nicht vom Spielfeld aus", z_)
M.ot_move(g, 1, y, "bf", "gy")
with M.OT_LOCK:
    z_ = M.ot_bot_akt(g, 1)
    z_ and M.ot_akt_tun(g, 1, z_[1])
ck(z_ and y["id"] in Z(g, "ex") and len(Z(g, "hand")) == 1, "Friedhofsfähigkeit: Karte ins Exil, Karte gezogen", z_)
g, y, z_, L = akt391("Test Lehrling 391", "(Gain the next level as a sorcery to add its ability.)\nWhen this Class enters, you gain 1 life.\n{1}{W}: Level 2\nWhen this Class becomes level 2, draw a card.\nWhenever you gain life, draw a card.\n{4}{W}: Level 3\nWhenever you draw a card, you gain 9 life.", "Enchantment — Class")
ck(z_ and y.get("lvl") == 2 and len(Z(g, "hand")) == 1 and g["seats"][1]["life"] == 40, "Class: Stufe 2 bezahlt, Stufe 3 gilt noch nicht", (z_, L, y))
ck(any("Whenever you gain life" in l for l in M.ot_lines(g, y)) and not any("Whenever you draw" in l for l in M.ot_lines(g, y)), "Class: nur erreichte Stufen", M.ot_lines(g, y))
code, g = setup(["Island"] * 6)
g["active"], g["phase"], g["tn"] = 1, "main2", g["tn"] + 5
for s_ in g["seats"]:
    s_["z"]["hand"].clear()
y = mk_(g, 1, "Test Tüftler 391", "Creature — Human", "{1}{U}", "{T}: Draw a card.", "bf", "0/1")
br_ = mk_(g, 1, "Battlemage's Bracers", "Artifact — Equipment", "{2}{R}", "", "bf"); br_["att"] = y["id"]
with M.OT_LOCK:
    z_ = M.ot_bot_akt(g, 1); M.ot_akt_tun(g, 1, z_[1])
ck(len(Z(g, "hand")) == 2, "Battlemage's Bracers: Fähigkeit für {1} kopiert", [str(l[2]) for l in g["log"][-5:]])


# ---- Version 390: Kontrollwechsel ist kein Betreten
code, g = setup(["Swamp"] * 4)
g["active"] = 1
ch_ = mk_(g, 0, "Test Beisser 390", "Creature — Beast", "{2}{B}{B}", "When this creature enters, destroy target creature an opponent controls.", "bf", "2/2")
zi_ = mk_(g, 0, "Test Ziel 390", "Creature — Beast", "{2}{B}{B}", "", "bf", "2/2")
ch_["etb"] = zi_["etb"] = -5
with M.OT_LOCK:
    M.ot_ev_steal(g, 1, ch_, dict(ch_))
    n_ = M.ot_bot_next(g, 1)
ck(ch_["o"] == 1 and not (n_ and n_[0] == "botfx" and n_[1].get("kind") == "etb"), "Übernommene Kreatur löst nicht noch einmal beim Betreten aus", n_)
g["seats"][1]["bot_todo"] = {"spell": "", "target": ch_["id"], "act": "destroy", "name": "Test Beisser 390"}
with M.OT_LOCK:
    n_ = M.ot_bot_next(g, 1)
ck(not (n_ and n_[0] == "target"), "Ziel gehört inzwischen dem Computer: keine Zielansage", n_)
mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "bf")
pg_ = mk_(g, 1, "Preston Garvey, Minuteman", "Legendary Creature — Human Soldier", "{2}{R}{G}{W}", "", "bf", "4/4")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, pg_, "Create a green Aura enchantment token named Settlement attached to up to one target land you control. It has enchant land and \"Enchanted land has '{T}: Add one mana of any color.'\"")
se_ = next(g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"] == "Settlement")
ck(M.ot_bot_mana(g, se_) == [] and (1, "WUBRG") in M.ot_bot_mana(g, g["cards"][se_["att"]]), "Settlement: nur das Land gibt Mana, nicht die Aura", M.ot_bot_mana(g, se_))
a_ = mk_(g, 1, "Test Leer 390", "Creature — Bear", "{1}{U}", "", "bf", "2/2")
b_ = mk_(g, 0, "Test Flug 390", "Creature — Bird", "{3}{U}", "Flying\nThis creature can't be countered by anything at all.", "bf", "9/9")
for x in list(Z(g, "bf")):
    if x != a_["id"]:
        Z(g, "bf").remove(x)
for x in list(g["seats"][0]["z"]["bf"]):
    if x != b_["id"]:
        g["seats"][0]["z"]["bf"].remove(x)
ew1_, ew2_ = (mk_(g, 1, "Exchange of Words", "Enchantment", "{1}{U}{U}", "", "bf") for _ in range(2))
with M.OT_LOCK:
    for e_ in (ew1_, ew2_):
        M.ot_bot_effect(g, 1, e_, "Choose two target creatures. For as long as this enchantment remains on the battlefield, exchange the text boxes of those creatures.")
    n1_ = (a_["n"], b_["n"], M.ot_bot_has(g, b_, "Flying"))
    M.ot_move(g, 1, ew1_, "bf", "gy"); M.ot_move(g, 1, ew2_, "bf", "gy")
ck(n1_ == ("Test Leer 390 [Test Leer 390]", "Test Flug 390 [Test Flug 390]", True) and (a_["n"], b_["n"]) == ("Test Leer 390", "Test Flug 390") and "orig" not in b_, "Zweimal Exchange of Words: Texte zurückgetauscht, danach alles wie vorher", (n1_, a_, b_))


# ---- Version 389: seltene Karten
code, g = setup(["Forest"] * 6)
g["active"] = 1
P1 = lambda: [l_[2] for l_ in g["log"][-8:]]
ge_ = mk_(g, 0, "Test Riese 389", "Legendary Creature — Giant", "{5}{R}{R}", "Flying", "bf", "7/7"); ge_["cnt"] = 1
im_ = mk_(g, 1, "Imprisoned in the Moon", "Enchantment — Aura", "{2}{U}", "Enchant creature, land, or planeswalker\nEnchanted permanent is a colorless land with \"{T}: Add {C}\" and loses all other card types and abilities.", "bf")
with M.OT_LOCK:
    ck(M.ot_bot_aura_target(g, 1, im_, g["botx"][im_["n"]]["text"]) == ge_["id"], "Imprisoned in the Moon: Ziel ist die gefährlichste fremde Karte")
    im_["att"] = ge_["id"]; M.ot_aura_an(g, im_)
ck(ge_["t"] == "Legendary Land" and M.ot_bot_mana(g, ge_) == [(1, "C")] and not M.ot_bot_has(g, ge_, "Flying"), "Imprisoned in the Moon: nur noch ein farbloses Land", (ge_, M.ot_bot_mana(g, ge_)))
with M.OT_LOCK:
    M.ot_move(g, 1, im_, "bf", "gy")
ck(ge_["n"] == "Test Riese 389" and "Creature" in ge_["t"] and M.ot_bot_pt(g, ge_) == (8, 8) and "orig" not in ge_, "Imprisoned in the Moon weg: Karte ist wieder sie selbst", ge_)
so_ = mk_(g, 1, "Song of the Dryads", "Enchantment — Aura", "{2}{G}", "Enchant permanent\nEnchanted permanent is a colorless Forest land.", "bf")
with M.OT_LOCK:
    so_["att"] = ge_["id"]; M.ot_aura_an(g, so_)
ck(ge_["t"] == "Legendary Land — Forest" and M.ot_bot_mana(g, ge_) == [(1, "G")], "Song of the Dryads: farbloser Wald", (ge_["t"], M.ot_bot_mana(g, ge_)))
with M.OT_LOCK:
    M.ot_move(g, 0, ge_, "bf", "gy")
ck(ge_["n"] == "Test Riese 389" and "Creature" in ge_["t"], "Song of the Dryads: im Friedhof wieder eine Kreaturenkarte", ge_)

# Harold and Bob, Settlement
hb_ = mk_(g, 1, "Harold and Bob, First Numens", "Legendary Creature — Treefolk Mutant", "{2}{G}", "Reach, vigilance\nWhen Harold and Bob dies, if it was a creature, return it to the battlefield. It's an Aura enchantment with enchant Forest you control and \"Enchanted Forest has '{T}: Add three mana of any one color. You get two rad counters.'\" Harold and Bob loses all other abilities.", "bf", "2/3")
with M.OT_LOCK:
    M.ot_move(g, 1, hb_, "bf", "gy"); M.ot_ev_flush(g)
wa_ = g["cards"].get(hb_.get("att"))
ck(hb_["id"] in Z(g, "bf") and "Aura" in hb_["t"] and wa_ and (3, "WUBRG") in M.ot_bot_mana(g, wa_), "Harold and Bob: kehrt als Aura zurück, Wald gibt drei Mana", (hb_, P1()))
with M.OT_LOCK:
    M.ot_move(g, 1, hb_, "bf", "gy"); M.ot_ev_flush(g)
ck(hb_["id"] in Z(g, "gy") and hb_["n"] == "Harold and Bob, First Numens" and (3, "WUBRG") not in M.ot_bot_mana(g, wa_), "Harold and Bob: als Aura kommt er nicht noch einmal wieder", hb_)
pg_ = mk_(g, 1, "Preston Garvey, Minuteman", "Legendary Creature — Human Soldier", "{2}{R}{G}{W}", "", "bf", "4/4")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, pg_, "Create a green Aura enchantment token named Settlement attached to up to one target land you control. It has enchant land and \"Enchanted land has '{T}: Add one mana of any color.'\"")
ck(any(g["cards"][x]["n"] == "Settlement" and g["cards"][x].get("att") for x in Z(g, "bf")) and any((1, "WUBRG") in M.ot_bot_mana(g, g["cards"][x]) for x in Z(g, "bf")), "Preston Garvey: Settlement gibt Mana jeder Farbe", P1())

# Exchange of Words
code, g = setup(["Island"] * 4)
g["active"] = 1
a_ = mk_(g, 1, "Test Leer 389", "Creature — Bear", "{1}{U}", "", "bf", "2/2")
b_ = mk_(g, 0, "Test Text 389", "Creature — Bird", "{3}{U}", "Flying\nWhenever this creature attacks, draw a card.", "bf", "3/3")
ew_ = mk_(g, 1, "Exchange of Words", "Enchantment", "{1}{U}{U}", "", "bf")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, ew_, "Choose two target creatures. For as long as this enchantment remains on the battlefield, exchange the text boxes of those creatures.")
ck(M.ot_bot_has(g, a_, "Flying") and not M.ot_bot_has(g, b_, "Flying") and M.ot_bot_pt(g, a_) == (2, 2), "Exchange of Words: Textfelder getauscht", (a_["n"], b_["n"], P1()))
with M.OT_LOCK:
    M.ot_move(g, 1, ew_, "bf", "gy")
ck(M.ot_bot_has(g, b_, "Flying") and not M.ot_bot_has(g, a_, "Flying") and a_["n"] == "Test Leer 389", "Exchange of Words weg: alles wie vorher", (a_, b_))

# Merker für Zauber: Yidris, Crackling Spellslinger, Soprano
yi_ = mk_(g, 1, "Yidris, Maelstrom Wielder", "Legendary Creature — Ogre Wizard", "{U}{B}{R}{G}", "", "bf", "5/4")
cs_ = mk_(g, 1, "Crackling Spellslinger", "Creature — Human Wizard", "{3}{R}{R}", "", "bf", "3/3"); cs_["wz"] = "hand"
sb_ = mk_(g, 1, "Spellbinding Soprano", "Creature — Human Bard", "{1}{R}", "", "bf", "2/1")
zz_ = mk_(g, 1, "Test Zug 389", "Sorcery", "{5}{U}", "Draw a card.", "hand")
mk_(g, 1, "Test Klein 389", "Creature — Bear", "{1}{G}", "", "lib", "2/2")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, yi_, "As you cast spells from your hand this turn, they gain cascade.")
    M.ot_bot_effect(g, 1, cs_, "If you cast it, the next instant or sorcery spell you cast this turn has storm.")
    M.ot_bot_effect(g, 1, sb_, "Instant and sorcery spells you cast this turn cost {1} less to cast.")
    ck(M.ot_cost_less(g, 1, zz_) == 1, "Spellbinding Soprano: Hexerei {1} billiger", M.ot_cost_less(g, 1, zz_))
    M.ot_spell_cast(g); M.ot_spell_cast(g); M.ot_spell_cast(g)
    M.ot_cast_kw(g, 1, zz_, "hand", "Draw a card.")
ck(zz_.get("storm") == 2 and any(g["cards"][x]["n"] == "Test Klein 389" for x in Z(g, "bf")), "Yidris und Crackling Spellslinger: Cascade und Storm", (zz_, P1()))
with M.OT_LOCK:
    zz_.pop("storm"); g["seats"][1]["handkask"] = -1; M.ot_cast_kw(g, 1, zz_, "hand", "Draw a card.")
ck("storm" not in zz_, "Crackling Spellslinger: nur der nächste Zauber hat Storm", zz_)

# Hugh
code, g = setup(["Island"] * 7)
g["active"] = 1
hu_ = mk_(g, 1, "Hugh, First of Many", "Legendary Artifact Creature — Borg", "{1}{W}{U}{B}", "Artifact spells you cast have replicate {2}{U}. (Whenever you cast an artifact spell, copy it for each time you paid its replicate cost. Each copy becomes a token.)", "bf", "3/3")
ar_ = mk_(g, 1, "Test Ding 389", "Artifact Creature — Golem", "{3}", "", "hand", "3/3")
with M.OT_LOCK:
    ck(M.ot_bot_triggers(g, hu_)[1] == [], "Hugh: keine Meldung mehr", M.ot_bot_triggers(g, hu_))
    M.ot_cast_kw(g, 1, ar_, "hand", "")
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Ding 389") == 2, "Hugh: zweimal Replicate mit sechs Mana", P1())

# Diabolic Servitude
code, g = setup(["Swamp"] * 4)
g["active"] = 1
DS_ = "When this enchantment enters, return target creature card from your graveyard to the battlefield.\nWhen the creature put onto the battlefield with this enchantment dies, exile it and return this enchantment to its owner's hand.\nWhen this enchantment leaves the battlefield, exile the creature put onto the battlefield with this enchantment."
ds_ = mk_(g, 1, "Diabolic Servitude", "Enchantment", "{3}{B}", DS_, "bf")
g1_ = mk_(g, 1, "Test Zombie 389", "Creature — Zombie", "{4}{B}", "", "gy", "5/5")
with M.OT_LOCK:
    ck(M.ot_bot_triggers(g, ds_)[1] == [], "Diabolic Servitude: keine Meldung", M.ot_bot_triggers(g, ds_))
    M.ot_bot_effect(g, 1, ds_, M.ot_bot_triggers(g, ds_)[0][0])
    ck(g1_["id"] in Z(g, "bf"), "Diabolic Servitude: Kreatur zurück", P1())
    M.ot_ev_flush(g); M.ot_move(g, 1, g1_, "bf", "gy"); M.ot_ev_flush(g)
ck(g1_["id"] in Z(g, "ex") and ds_["id"] in Z(g, "hand"), "Diabolic Servitude: Kreatur stirbt, Exil und Verzauberung auf die Hand", P1())
g2_ = mk_(g, 1, "Test Ghul 389", "Creature — Zombie", "{4}{B}", "", "gy", "5/5")
with M.OT_LOCK:
    M.ot_move(g, 1, ds_, "hand", "bf"); M.ot_ev_flush(g)
    M.ot_bot_effect(g, 1, ds_, M.ot_bot_triggers(g, ds_)[0][0]); M.ot_ev_flush(g)
    M.ot_move(g, 1, ds_, "bf", "gy"); M.ot_ev_flush(g)
ck(g2_["id"] in Z(g, "ex") and ds_["id"] in Z(g, "gy"), "Diabolic Servitude geht: Kreatur ins Exil", P1())

# Nihiloor, Best of Both Worlds, Cybership, Foretold Soldier, Weeping Angel
code, g = setup(["Island"] * 4)
g["active"] = 1
gr_ = mk_(g, 1, "Test Gross 389", "Creature — Giant", "{4}{U}", "", "bf", "4/4")
op_ = mk_(g, 0, "Test Beute 389", "Creature — Elf", "{3}{G}", "", "bf", "3/3")
o2_ = mk_(g, 0, "Test Zu Stark 389", "Creature — Wurm", "{6}{G}", "", "bf", "9/9")
nh_ = mk_(g, 1, "Nihiloor", "Legendary Creature — Horror", "{2}{W}{U}{B}", "", "bf", "3/5")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, nh_, "For each opponent, tap up to one untapped creature you control. When you do, gain control of target creature that player controls with power less than or equal to the tapped creature's power for as long as you control Nihiloor.")
ck(op_["o"] == 1 and o2_["o"] == 0 and nh_["tap"] and not gr_["tap"], "Nihiloor: übernimmt mit der kleinsten passenden Kreatur", P1())
with M.OT_LOCK:
    M.ot_move(g, 1, nh_, "bf", "gy")
ck(op_["o"] == 0, "Nihiloor weg: Kreatur geht zurück", P1())
bb_ = mk_(g, 1, "The Best of Both Worlds", "Enchantment — Saga", "{4}{W}{U}", "", "bf")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, bb_, "Assimilate target nonartifact creature an opponent controls.")
ck(o2_["o"] == 1 and o2_["cnt"] == 1 and o2_["t"] == "Artifact Creature — Borg", "Best of Both Worlds I: assimiliert", (o2_, P1()))
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, bb_, "Exile the Borg assimilated with this Saga, then return it to the battlefield under its owner's control.")
ck(o2_["id"] in g["seats"][0]["z"]["bf"] and o2_["t"] == "Creature — Wurm" and o2_["cnt"] == 0, "Best of Both Worlds III: zurück zum Besitzer", (o2_, P1()))
cy_ = mk_(g, 1, "Cybership", "Artifact — Vehicle", "{6}", "", "bf", "4/4")
for i_ in range(3):
    mk_(g, 0, f"Test Lib 389 {i_}", "Sorcery", "{9}", "", "lib")
n_ = len(g["seats"][0]["z"]["lib"])
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, cy_, "Put the top two cards of that player's library onto the battlefield face down under your control. They're 2/2 Cyberman artifact creatures.", {"player": 0, "it": cy_})
vd_ = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["fd"]]
ck(len(vd_) == 2 and all(M.ot_bot_pt(g, y) == (2, 2) and y["own"] == 0 for y in vd_) and len(g["seats"][0]["z"]["lib"]) == n_ - 2, "Cybership: zwei verdeckte 2/2", P1())
fs_ = mk_(g, 1, "The Foretold Soldier", "Creature — Alien Zombie Soldier", "{2}{G}{G}", "Foretell {1}{G}", "bf", "6/6")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, fs_, "Exile it face down. It becomes foretold.")
ck(fs_["id"] in Z(g, "ex") and fs_["foretold"] == g["tn"] and fs_["fd"], "The Foretold Soldier: verdeckt vorhergesagt", fs_)
WA_ = "Flash\nFirst strike, vigilance\nWhenever an opponent casts a creature spell, this creature isn't a creature until end of turn.\nIf this creature would deal combat damage to a creature, prevent that damage and that creature's owner shuffles it into their library."
we_ = mk_(g, 1, "Weeping Angel", "Artifact Creature — Alien Angel", "{1}{U}{B}", WA_, "bf", "2/2")
bl_ = mk_(g, 0, "Test Block 389", "Creature — Wall", "{3}", "", "bf", "0/9")
with M.OT_LOCK:
    pa_ = M.ot_prompt(g, kind="attack", **{"from": 1}, to=0, atk=[{"id": we_["id"], "n": we_["n"], "p": 2, "cmd": False}], total=2, pw=None, pwn=None)
    pa_["pairs"], pa_["blocked"] = {we_["id"]: bl_["id"]}, [we_["id"]]
    M.ot_combat(g, pa_, {}, None)
ck(bl_["id"] in g["seats"][0]["z"]["lib"], "Weeping Angel: Blocker wird in die Bibliothek gemischt", P1())
el_ = mk_(g, 0, "Test Elf 389", "Creature — Elf", "{G}", "", "hand", "1/1")
with M.OT_LOCK:
    ck(M.ot_bot_triggers(g, we_)[1] == [], "Weeping Angel: keine Meldung", M.ot_bot_triggers(g, we_))
    M.ot_ev_flush(g); M.ot_move(g, 0, el_, "hand", "st"); M.ot_cast_triggers(g, 0, el_); M.ot_ev_flush(g)
ck("Creature" not in we_["t"], "Weeping Angel: bis Zugende keine Kreatur", (we_["t"], P1()))

# Shredder, Mirri, Archon, Sidar, Impulsive Maneuvers
sh_ = mk_(g, 1, "Shredder, Shadow Master", "Legendary Creature — Human Ninja", "{3}{B}{B}", "Whenever Shredder attacks a player, for each other opponent, create a token that's a copy of Shredder tapped and attacking that player, except it isn't legendary. Sacrifice those tokens at end of combat.", "bf", "4/4")
with M.OT_LOCK:
    ck(M.ot_bot_triggers(g, sh_)[1] == [] and M.ot_fx_known(g, 1, sh_, "schattenkopien."), "Shredder: Auslöser bekannt", M.ot_bot_triggers(g, sh_))
mi_ = mk_(g, 0, "Mirri, Weatherlight Duelist", "Legendary Creature — Cat Warrior", "{1}{G}{W}", "First strike\nWhenever Mirri attacks, each opponent can't block with more than one creature this combat.\nAs long as Mirri is tapped, no more than one creature can attack you each combat.", "bf", "3/2")
ck(not M.ot_ein_angreifer(g, 0), "Mirri ungetappt: freier Angriff")
mi_["tap"] = True
with M.OT_LOCK:
    g["seats"][1]["bot_atk"] = None
    for c_ in (gr_, sh_):
        c_["tap"] = False; c_["etb"] = g["tn"] - 1
    at_ = M.ot_bot_attack(g, 1, [0])
ck(M.ot_ein_angreifer(g, 0) and (at_ is None or len(at_[1]["atk"]) == 1), "Mirri getappt: höchstens ein Angreifer", at_)
ar_ = mk_(g, 0, "Archon of Coronation", "Creature — Archon", "{4}{W}{W}", "Flying\nWhen this creature enters, you become the monarch.\nAs long as you're the monarch, damage doesn't cause you to lose life.", "bf", "5/5")
g["monarch"] = 0
l0_ = g["seats"][0]["life"]
with M.OT_LOCK:
    pa_ = M.ot_prompt(g, kind="attack", **{"from": 1}, to=0, atk=[{"id": gr_["id"], "n": gr_["n"], "p": 4, "cmd": False}], total=4, pw=None, pwn=None)
    M.ot_combat(g, pa_, {}, None)
ck(g["seats"][0]["life"] == l0_ and g["monarch"] == 1, "Archon of Coronation: kein Lebensverlust, Krone wechselt trotzdem", (g["seats"][0]["life"], P1()))
sk_ = mk_(g, 1, "Sidar Kondo of Jamuraa", "Legendary Creature — Human Knight", "{2}{G}{W}", "Flanking\nCreatures your opponents control without flying or reach can't block creatures with power 2 or less.", "bf", "2/5")
ck(not M.ot_evade_ok(g, mi_, sk_) and M.ot_evade_ok(g, ar_, sk_) and M.ot_evade_ok(g, mi_, gr_), "Sidar Kondo: kleine Kreaturen nur mit Flying oder Reach blockbar")
with M.OT_LOCK:
    im2_ = mk_(g, 1, "Impulsive Maneuvers", "Enchantment", "{2}{R}{R}", "", "bf")
    pa_ = {"atk": [{"id": gr_["id"], "n": gr_["n"], "p": 4}]}
    M.ot_bot_effect(g, 1, im2_, "Flip a coin. If you win the flip, the next time that creature would deal combat damage this turn, it deals double that damage instead. If you lose the flip, the next time that creature would deal combat damage this turn, prevent that damage.", {"player": 0, "it": gr_, "atkp": pa_})
ck(pa_["atk"][0]["p"] in (0, 8), "Impulsive Maneuvers: doppelter oder kein Schaden", pa_)

# Desdemona, Hojo, Glorious Purpose, Loki
code, g = setup(["Plains"] * 3 + ["Mountain"] * 3)
g["active"] = 1
de_ = mk_(g, 1, "Desdemona, Freedom's Edge", "Legendary Creature — Human Rogue", "{2}{R}{W}", "", "bf", "3/3")
es_ = mk_(g, 1, "Test Flucht 389", "Creature — Human", "{1}{W}", "", "gy", "2/2")
for i_ in range(2):
    mk_(g, 1, f"Test Rest 389 {i_}", "Sorcery", "{9}{B}", "", "gy")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, de_, "Target creature card in your graveyard that's an artifact or that has mana value 3 or less gains escape until end of turn. The escape cost is equal to its mana cost plus exile two other cards from your graveyard.")
    we2_ = [w_ for w_ in M.ot_bot_ways(g, 1, set()) if w_["c"]["id"] == es_["id"]]
ck(we2_ and we2_[0]["args"].get("alt") == "Escape", "Desdemona: Kreatur aus dem Friedhof mit Escape wirkbar", (we2_, P1()))
ho_ = mk_(g, 1, "Professor Hojo", "Legendary Creature — Human Scientist", "{1}{G}", "The first activated ability you activate during your turn that targets a creature you control costs {2} less to activate.\nWhenever one or more creatures you control become the target of an activated ability, draw a card. This ability triggers only once each turn.", "bf", "2/2")
eq_ = mk_(g, 1, "Test Schwert 389", "Artifact — Equipment", "{2}", "Equipped creature gets +2/+2.\nEquip {4}", "bf")
for i_ in range(3):
    mk_(g, 1, f"Test Bib 389 {i_}", "Sorcery", "{9}{B}", "", "lib")
with M.OT_LOCK:
    st_ = M.ot_bot_equip(g, 1)
    ck(st_ and len(st_[1]["pay"]) == 2, "Professor Hojo: Ausrüsten {2} billiger", st_)
    h_ = len(Z(g, "hand"))
    M.ot_ev(g, "akziel", o=1, c=dict(de_)); M.ot_ev_flush(g); M.ot_ev(g, "akziel", o=1, c=dict(de_)); M.ot_ev_flush(g)
ck(len(Z(g, "hand")) == h_ + 1, "Professor Hojo: eine Karte, nur einmal je Zug", P1())
gp_ = mk_(g, 1, "Glorious Purpose", "Enchantment — Plan", "{1}{U}", "Whenever a creature you control connives, put a +1/+1 counter on that creature and a plan counter on this enchantment.\nWhen the sixth plan counter is put on this enchantment, sacrifice it. If you do, exile the top four cards of your library.", "bf")
for i_ in range(4):
    mk_(g, 1, f"Test Plan 389 {i_}", "Creature — Bear" if i_ % 2 else "Basic Land — Island", "{3}{G}" if i_ % 2 else "", "", "lib", "2/2")
gp_["nc"] = {"plan": 4}
with M.OT_LOCK:
    ck(M.ot_bot_triggers(g, gp_)[1] == [], "Glorious Purpose: keine Meldung", M.ot_bot_triggers(g, gp_))
    for _ in range(2):
        M.ot_ev(g, "connive", o=1, c=de_); M.ot_ev_flush(g)
nn_ = lambda zn: sorted(g["cards"][x]["n"] for x in Z(g, zn) if g["cards"][x]["n"].startswith("Test Plan 389"))
ck(de_["cnt"] == 2 and gp_["id"] in Z(g, "gy") and len(nn_("bf")) == 2 and len(nn_("hand")) == 2, "Glorious Purpose: sechste Planmarke, zwei gewirkt, zwei auf die Hand", (de_["cnt"], nn_("bf"), nn_("hand"), P1()))
lo_ = mk_(g, 1, "Lady Loki, Agent of Chaos", "Legendary Creature — God Sorcerer Villain", "{5}{R}", "Whenever you cast your first instant, sorcery, or Villain spell each turn, exile it, then exile cards from the top of your library until you exile a nonland card. Lady Loki deals damage to each opponent equal to the difference between that spell's mana value and that nonland card's mana value. You may cast that card without paying its mana cost.", "bf", "6/6")
mk_(g, 1, "Test Loki 389", "Creature — Giant", "{6}{G}", "", "lib", "7/7")
sp_ = mk_(g, 1, "Test Funke 389", "Instant", "{R}", "Draw a card.", "hand")
l0_ = g["seats"][0]["life"]
with M.OT_LOCK:
    ck(M.ot_bot_triggers(g, lo_)[1] == [], "Lady Loki: keine Meldung", M.ot_bot_triggers(g, lo_))
    M.ot_ev_flush(g); M.ot_move(g, 1, sp_, "hand", "st"); M.ot_cast_triggers(g, 1, sp_); M.ot_ev_flush(g)
ck(sp_["id"] in Z(g, "ex") and any(g["cards"][x]["n"] == "Test Loki 389" for x in Z(g, "bf")) and g["seats"][0]["life"] == l0_ - 6 and not g.get("stack"), "Lady Loki: Zauber ersetzt, 6 Schaden", (g["seats"][0]["life"], P1()))

# Gegenzauber: Dash Hopes, Sound the Trumpets, Thassa's Intervention; X-Kreaturen
code, g = setup(["Island"] * 7)
g["active"] = 1
dh_ = mk_(g, 1, "Dash Hopes", "Instant", "{B}{B}", "When you cast this spell, any player may pay 5 life. If a player does, counter Dash Hopes.\nCounter target spell.", "hand")
st_ = mk_(g, 1, "Sound the Trumpets", "Instant", "{1}{U}{U}", "Counter target spell. If that spell's mana value was 2 or less, recruit.", "hand")
ti_ = mk_(g, 1, "Thassa's Intervention", "Instant", "{X}{U}{U}", "Choose one —\n• Look at the top X cards of your library. Put up to two of them into your hand and the rest on the bottom of your library in a random order.\n• Counter target spell unless its controller pays twice {X}.", "hand")
tx_ = lambda c_: g["botx"][c_["n"]]["text"]
with M.OT_LOCK:
    ck((M.ot_counter_parse(g, 1, dh_, tx_(dh_)) or {}).get("kostt") == "pay 5 life", "Dash Hopes: Gegenzauber gegen 5 Leben")
    ck((M.ot_counter_parse(g, 1, st_, tx_(st_)) or {}).get("rest") == "Recruit klein.", "Sound the Trumpets: Gegenzauber mit Recruit", M.ot_counter_parse(g, 1, st_, tx_(st_)))
    ti_["xv"] = 3
    ck((M.ot_counter_modal(g, 1, ti_, tx_(ti_)) or {}).get("zahl") == "{6}", "Thassa's Intervention: doppeltes X", M.ot_counter_modal(g, 1, ti_, tx_(ti_)))
    n_ = len(Z(g, "bf"))
    mk_(g, 1, "Test Bib2 389", "Sorcery", "{9}{B}", "", "lib")
    M.ot_bot_effect(g, 1, mk_(g, 1, "Test Recruit 389", "Enchantment", "{U}", "", "bf"), "Recruit.")
ck(any(g["cards"][x]["n"] == "Human Soldier 1/1" for x in Z(g, "bf")), "Recruit: Human Soldier", P1())
for x in list(Z(g, "hand")):
    with M.OT_LOCK:
        M.ot_move(g, 1, g["cards"][x], "hand", "ex")
hy_ = mk_(g, 1, "Test Hydra 389", "Creature — Hydra", "{X}{U}{U}", "This creature enters with X +1/+1 counters on it.", "hand", "0/0")
mk_(g, 1, "Unbound Flourishing", "Enchantment", "{2}{G}", "Whenever you cast a permanent spell with a mana cost that contains {X}, double the value of X.\nWhenever you cast an instant or sorcery spell or activate an ability, if that spell's mana cost or that ability's activation cost contains {X}, copy that spell or ability. You may choose new targets for the copy.", "bf")
with M.OT_LOCK:
    r_ = M.ot_bot_cast_(g, 1, [0])
    ck(r_ and r_[1]["id"] == hy_["id"] and hy_["xv"] == 5, "X-Kreatur: X = 5 mit sieben Ländern", (r_, hy_.get("xv")))
    M.ot_move(g, 1, hy_, "hand", "st"); hy_["dest"] = "bf"; M.ot_resolve(g, hy_["id"])
ck(hy_["cnt"] == 10 and M.ot_bot_pt(g, hy_) == (10, 10), "Unbound Flourishing verdoppelt X: zehn Marken", (hy_, P1()))
ck([c_ for c_, _ in M.ot_ev_lines(g, next(g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"] == "Unbound Flourishing"))] == [["you cast an instant or sorcery spell with {X} in its mana cost"]], "Unbound Flourishing: X-Zauber werden kopiert")
ow_ = mk_(g, 1, "Owlin Spiralmancer", "Creature — Bird Wizard", "{3}{U}", "Flying\nWhenever you cast your first spell with {X} in its mana cost each turn, you may copy it. You may choose new targets for the copy.", "bf", "2/3")
hz_ = mk_(g, 1, "Test Hydra2 389", "Creature — Hydra", "{X}{U}", "This creature enters with X +1/+1 counters on it.", "hand", "0/0"); hz_["xv"] = 3
with M.OT_LOCK:
    ck(M.ot_bot_triggers(g, ow_)[1] == [], "Owlin Spiralmancer: keine Meldung", M.ot_bot_triggers(g, ow_))
    M.ot_ev_flush(g); M.ot_move(g, 1, hz_, "hand", "st"); M.ot_cast_triggers(g, 1, hz_); M.ot_ev_flush(g)
ck([g["cards"][x]["cnt"] for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Hydra2 389"] == [3], "Owlin Spiralmancer: Kopie mit demselben X", P1())


# ---- Version 388: Wertungszahl
ck("eloText(e)" in M.PAGE and "elohint" in M.PAGE, "Wertung: Spalte und Erklärung in der Statistik")


# ---- Version 387: Deckliste am Handy
ck("body.mob #mydecks tr:first-child{display:none}" in M.PAGE and "td.dkz::before" in M.PAGE, "Deckliste am Handy: keine leere Kopfzeile, Kartenzahl beschriftet")


# ---- Version 386: Protokoll fasst gleiche Zeilen zusammen, The Horus Heresy
code, g = setup(["Island"] * 30)
g["active"] = 1
for i_ in range(20):
    mk_(g, 1, "Pegasus 1/1", "Token Creature — Pegasus", "", "Flying", "bf", "1/1")
go_ = mk_(g, 1, "Goldnight Commander", "Creature — Human", "{3}{W}", "", "bf", "2/2")
n_ = len(g["log"])
with M.OT_LOCK:
    for i_ in range(20):
        M.ot_bot_effect(g, 1, go_, "Creatures you control get +1/+1 until end of turn.")
neu_ = [l_[2] for l_ in g["log"][n_:]]
ck(len(neu_) <= 3 and any("20× Pegasus 1/1" in x_ and x_.endswith("(20×)") for x_ in neu_), "Protokoll: 20 Auslöser auf 20 Spielsteine in höchstens drei Zeilen", neu_[:4])
ck(M.ot_bot_pt(g, go_)[0] == 22, "Protokoll gekürzt, Wirkung vollständig", M.ot_bot_pt(g, go_))
hh_ = mk_(g, 1, "The Horus Heresy", "Enchantment — Saga", "{3}{U}{B}{R}", "", "bf")
bg_ = mk_(g, 1, "Test Beute 386", "Creature — Bear", "{1}{G}", "", "bf", "2/2"); bg_["own"] = 0
op_ = mk_(g, 0, "Test Opfer 386", "Creature — Giant", "{7}", "", "bf", "9/9")
for i_ in range(5):
    mk_(g, 1, f"Test Zieh 386 {i_}", "Sorcery", "{9}{B}", "Draw a card.", "lib")
h_, n_ = len(Z(g, "hand")), len(g["log"])
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, hh_, "Draw a card for each creature you control but don't own.")
ck(len(Z(g, "hand")) == h_ + 1, "The Horus Heresy II: eine Karte je fremde Kreatur", [l_[2] for l_ in g["log"][n_:]])
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, hh_, "Starting with you, each player chooses a creature. Destroy each creature chosen this way.")
ck(op_["id"] in g["seats"][0]["z"]["gy"], "The Horus Heresy III: gewählte Kreatur zerstört", [l_[2] for l_ in g["log"][n_:]])


# ---- Version 385: Auren und offene Karten
code, g = setup(["Island"] * 30)
g["active"] = 1
DM_ = "Enchant creature\nEnchanted creature is an Insect artifact creature with base power and toughness 0/1 and has indestructible, and it loses all other abilities, card types, and creature types."
SI_ = "Enchant creature\nEnchanted creature gets +2/+2 and is goaded. (It attacks each combat if able and attacks a player other than you if able.)\nWhenever enchanted creature attacks, you create a Treasure token."
eig_ = mk_(g, 1, "Test Eigen 385", "Creature — Bear", "{1}{G}", "", "bf", "2/2")
dra_ = mk_(g, 0, "Test Drache 385", "Creature — Dragon", "{5}{R}", "Flying, trample\nThis creature can't be blocked.", "bf", "6/6")
mu_ = mk_(g, 1, "Darksteel Mutation", "Enchantment — Aura", "{1}{W}", DM_, "bf")
with M.OT_LOCK:
    ck(M.ot_bot_aura_target(g, 1, mu_, DM_) == dra_["id"], "Darksteel Mutation zielt auf die Kreatur des Gegners")
    mu_["att"] = dra_["id"]; M.ot_aura_an(g, mu_)
    ck(M.ot_bot_pt(g, dra_) == (0, 1) and not M.ot_bot_has(g, dra_, "Flying") and M.ot_bot_has(g, dra_, "Indestructible"), "Aura: 0/1, kein Fliegen, unzerstörbar", M.ot_bot_pt(g, dra_))
    ck(M.ot_ev_lines(g, dict(dra_)) == [] and not M.ot_bot_noblock(g, dra_), "Aura: keine Auslöser, blockbar")
    M.ot_move(g, 1, mu_, "bf", "gy")
    ck(M.ot_bot_pt(g, dra_) == (6, 6) and M.ot_bot_has(g, dra_, "Flying"), "Aura weg: Fähigkeiten zurück", M.ot_bot_pt(g, dra_))
    im_ = mk_(g, 1, "Shiny Impetus", "Enchantment — Aura", "{2}{R}", SI_, "bf")
    im_["att"] = dra_["id"]; M.ot_aura_an(g, im_)
    M.ot_goad_expire(g, 1)
    ck(dra_.get("goad") == [1] and M.ot_bot_pt(g, dra_) == (8, 8), "Shiny Impetus: bleibt über den Zug hinaus angestachelt", dra_.get("goad"))
    M.ot_move(g, 1, im_, "bf", "gy")
    ck(not dra_.get("goad"), "Shiny Impetus weg: nicht mehr angestachelt")
def lauf385(name_, text_, typ_="Enchantment", **kw_):
    c_ = mk_(g, 1, name_, typ_, "{3}", text_, "bf")
    n_ = len(g["log"])
    with M.OT_LOCK:
        M.ot_bot_effect(g, 1, c_, text_, {"player": 0, "it": c_, **kw_} if kw_ else None)
    drive(g, code)
    return c_, " | ".join(l_[2] for l_ in g["log"][n_:])
Z(g, "lib").extend(mk_(g, 1, f"Test Oben {i_}", "Sorcery", "{9}{B}", "Draw a card.", "lib")["id"] for i_ in ())
for i_ in (1, 2, 3):
    mk_(g, 1, f"Test Oben {i_}", "Sorcery", "{9}{B}", "Draw a card.", "lib")
c_, tx_ = lauf385("Furious Rise", "Exile the top card of your library. You may play that card until you exile another card with this enchantment.")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, c_, "Exile the top card of your library. You may play that card until you exile another card with this enchantment.")
wu_ = [g["cards"][x_]["n"] for x_ in Z(g, "ex") if (g["cards"][x_].get("imp") or {}).get("wut")]
ck(len(wu_) == 1 and "selbst" not in tx_, "Furious Rise: nur die letzte Karte ist spielbar", (wu_, tx_))
mk_(g, 1, "Test Weissager 385", "Sorcery", "{2}{U}", "Draw two cards.\nForetell {U}", "gy")
c_, tx_ = lauf385("Niko Defies Destiny", "Return target card with foretell from your graveyard to your hand.", "Enchantment — Saga")
ck(any(g["cards"][x_]["n"] == "Test Weissager 385" for x_ in Z(g, "hand") + Z(g, "ex") + Z(g, "gy")) and "auf die Hand" in tx_, "Niko III: Karte mit Foretell zurück", tx_)
mk_(g, 1, "Test Raumschiff 385", "Artifact — Spacecraft", "{7}", "", "hand")
c_, tx_ = lauf385("Unification", "You may put a Spacecraft card from your hand or graveyard onto the battlefield.", "Enchantment — Saga")
ck(any(g["cards"][x_]["n"] == "Test Raumschiff 385" for x_ in Z(g, "bf")), "Unification II: Raumschiff aufs Feld", tx_)
c_, tx_ = lauf385("Digsite Engineer", "You may pay {2}. If you do, create a 0/0 colorless Construct artifact creature token with \"This token gets +1/+1 for each artifact you control.\"", "Creature — Dwarf")
ck("selbst" not in tx_, "Digsite Engineer: verstanden", tx_)
c_, tx_ = lauf385("Witch of the Moors", "Each opponent sacrifices a creature of their choice and you return up to one target creature card from your graveyard to your hand.", "Creature — Human Warlock")
ck("Bitte selbst" not in tx_, "Witch of the Moors: verstanden", tx_)
mk_(g, 0, "Test Blitz 385", "Instant", "{R}", "You gain 3 life.", "lib")
c_, tx_ = lauf385("Dazzling Sphinx", "That player exiles cards from the top of their library until they exile an instant or sorcery card. You may cast that card without paying its mana cost. Then that player puts the exiled cards that weren't cast this way on the bottom of their library in a random order.", "Creature — Sphinx", tough=1)
ck("Test Blitz 385" in tx_ and "selbst" not in tx_, "Dazzling Sphinx: Zauber des Gegners gewirkt", tx_)
mk_(g, 1, "Test Riese 385", "Creature — Giant", "{8}", "", "hand", "8/8")
c_, tx_ = lauf385("Master of Predicaments", "Choose a card in your hand. That player guesses whether the card's mana value is greater than 4. If the player guessed wrong, you may cast the card without paying its mana cost.", "Creature — Sphinx", tough=1)
ck("rät (per Zufall)" in tx_ and ("falsch" in tx_) == ("ohne Manakosten" in tx_), "Master of Predicaments: geraten und gewirkt", tx_)
kr_ = [x_ for x_ in Z(g, "bf") if "Creature" in g["cards"][x_]["t"]]
c_, tx_ = lauf385("Day of the Dragons", "exile all creatures you control. Then create that many 5/5 red Dragon creature tokens with flying.")
ck(sum(1 for x_ in Z(g, "bf") if g["cards"][x_]["n"] == "Dragon 5/5") == len(kr_), "Day of the Dragons: ebenso viele Drachen", tx_)
for i_ in range(12):
    mk_(g, 1, f"Test Nachschub {i_}", "Sorcery", "{9}{B}", "Draw a card.", "lib")
with M.OT_LOCK:
    t_ = M.ot_alt_text("Draw X cards, where X is the greatest power among creatures you controlled as you cast this spell. If this spell was cast from exile, you gain twice X life.\nForetell {4}{G}", {"foretold": True})
    lb_ = mk_(g, 1, "Lifestream's Blessing", "Instant", "{4}{G}{G}", t_, "gy")
    l0_, n_ = g["seats"][1]["life"], len(g["log"])
    M.ot_bot_effect(g, 1, lb_, t_.split("\n")[0])
ck(g["seats"][1]["life"] == l0_ + 10, "Lifestream's Blessing aus dem Exil: Karten und doppelt Leben", (g["seats"][1]["life"], l0_, " | ".join(l_[2] for l_ in g["log"][n_:])))


# ---- Version 384: Decks vergleichen, auf 100 kürzen, Kartenpakete, Tauschliste
con_ = M.db(); con_.row_factory = M.sqlite3.Row
nm_ = [r_[0] for r_ in con_.execute("SELECT name FROM cards WHERE commander_legal = 1 AND type_line NOT LIKE '%Land%' AND name NOT LIKE '%//%' ORDER BY type_line LIKE '%Creature%' DESC, name LIMIT 110")]
UID_ = 990384
ck(len(nm_) >= 50, 'genug Karten für den Test', len(nm_))
l1_, l2_ = nm_[:30], nm_[20:45]
for n_, l_ in (("Prüfdeck A", l1_), ("Prüfdeck B", l2_)):
    M.deck_save({"name": [n_], "commander": [""], "list": ["\n".join("1 " + x for x in l_)]}, UID_)
ids_ = {d_["name"]: d_["id"] for d_ in M.deck_list(con_, UID_)}
r_ = M.deck_vergleich(con_, ids_["Prüfdeck A"], ids_["Prüfdeck B"], UID_)
ck(len(r_["beide"]) == len(set(l1_) & set(l2_)) and len(r_["nur_a"]) == len(set(l1_) - set(l2_)) and len(r_["nur_b"]) == len(set(l2_) - set(l1_)), "Deckvergleich: gemeinsame und eigene Karten")
ck("error" in M.deck_vergleich(con_, ids_["Prüfdeck A"], ids_["Prüfdeck B"], UID_ + 1), "Deckvergleich nur mit eigenen Decks")
k_ = M.deck_kuerzen(con_, "\n".join("1 " + x for x in nm_) + "\n70 Forest", nm_[0])
ck(k_["total"] == len(nm_) + 70 and k_["weg"] == k_["total"] - 100, "Kürzen: Zahl der überzähligen Karten", (k_["total"], k_["weg"]))
ck(all(x_["g"] for x_ in k_["karten"]) and nm_[0] not in [x_["n"] for x_ in k_["karten"]] and any(x_["n"] == "Forest" for x_ in k_["karten"]), "Kürzen: Begründungen, Commander bleibt, zu viele Länder")
ck(sum(x_["cut"] for x_ in k_["karten"] if x_["land"]) == min(k_["weg"], 70 - 37) and k_["karten"][0]["n"] == "Forest", "Kürzen: zuerst überzählige Standardländer", k_["karten"][0])
ck([x_["p"] for x_ in k_["karten"]] == sorted((x_["p"] for x_ in k_["karten"]), reverse=True), "Kürzen: nach Dringlichkeit geordnet")
k_ = M.deck_kuerzen(con_, "\n".join("1 " + x for x in nm_[:30]) + "\n30 Forest", "")
ck(k_["weg"] == 0 and not any(x_["land"] for x_ in k_["karten"]), "Kürzen: bei 30 Ländern kein Land im Vorschlag")
p_ = lambda op_, **kw: M.pakete(con_, UID_, {a_: [b_] for a_, b_ in kw.items()}, op_)
ck("error" in p_("save", name="", cards="Sol Ring") and "error" in p_("save", name="Leer", cards=""), "Paket ohne Namen oder Karten: Fehler")
ck(p_("save", name="Ramp", cards="Sol Ring\nArcane Signet")["pakete"] == [{"name": "Ramp", "cards": ["Sol Ring", "Arcane Signet"]}], "Paket gespeichert")
ck(M.pakete(con_, UID_ + 1)["pakete"] == [] and p_("delete", name="Ramp")["pakete"] == [], "Paket nur für den Besitzer, löschen")
M.collection_table(con_)
con_.execute("DELETE FROM collection WHERE owner = ?", (UID_,))
for n_, q_ in ((nm_[0], 3), (nm_[25], 4), (nm_[47], 1), ("Forest", 50)):
    con_.execute("INSERT INTO collection(owner, name, qty, updated_at) VALUES(?,?,?,'')", (UID_, n_, q_))
con_.commit()
M.wish_add(con_, UID_, "2 " + nm_[48])
t_ = M.tauschliste(con_, UID_)
ck({x_["n"]: x_["q"] for x_ in t_["hab"]} == {nm_[0]: 2, nm_[25]: 2}, "Tauschliste: nur wirklich Überzähliges, keine Standardländer", t_["hab"])
ck([(x_["n"], x_["q"]) for x_ in t_["such"]] == [(nm_[48], 2)], "Tauschliste: Suche aus der Wunschliste", t_["such"])
for i_ in ids_.values():
    con_.execute("DELETE FROM decks WHERE id = ? AND owner = ?", (i_, UID_))
for t2_ in ("collection", "wishlist"):
    con_.execute(f"DELETE FROM {t2_} WHERE owner = ?", (UID_,))
con_.commit(); con_.close()


# ---- Version 383: Zurücknehmen, Zuschauen, offene Tische, Zuguhr, Aufzeichnung
import time
def at383(code, op, client=None, **a):
    return M.ot_act_tisch(code, client or HUMAN, op, a, 0, M.db)
code, g = table()
g["active"] = 0
M.OT_UNDO.clear()
l0_, n0_ = g["seats"][0]["life"], len(g["seats"][0]["z"]["lib"])
r_ = at383(code, "undo")
ck("keinen Schritt" in r_.get("error", ""), "Zurücknehmen ohne Schritt: Hinweis", r_.get("error"))
at383(code, "life", d=-5); at383(code, "draw", n=1)
g = M.OT[code]
ck(g["seats"][0]["life"] == l0_ - 5 and len(g["seats"][0]["z"]["hand"]) == 1, "zwei Aktionen ausgeführt")
v_ = g["ver"]
r_ = at383(code, "undo"); g = M.OT[code]
ck(len(g["seats"][0]["z"]["hand"]) == 0 and len(g["seats"][0]["z"]["lib"]) == n0_ and g["seats"][0]["life"] == l0_ - 5, "Ziehen zurückgenommen, Rest bleibt")
ck(g["ver"] > v_ and r_["ver"] == g["ver"] and g["seats"][0]["client"] == HUMAN and g["seats"][0].get("deckdata"), "Stand läuft weiter, Deck und Platz bleiben")
at383(code, "undo"); g = M.OT[code]
ck(g["seats"][0]["life"] == l0_ and not M.ot_view(g, HUMAN)["undo"], "zweites Zurücknehmen: Leben wieder da, nichts mehr übrig")
at383(code, "chat", text="Hallo")
ck(not M.ot_view(g, HUMAN)["undo"], "Chat zählt nicht als Schritt")
# mit einem zweiten Menschen: Zustimmung nötig
M.OT[code]["seats"][1].update(bot=False, client="b" * 32, seen=time.time())
at383(code, "life", d=-3)
at383(code, "undo"); g = M.OT[code]
ck(g["seats"][0]["life"] == l0_ - 3 and g["undoq"]["offen"] == [1], "Zustimmung des Mitspielers nötig", g.get("undoq"))
at383(code, "undo_ok", client="b" * 32, ja=False); g = M.OT[code]
ck(g["seats"][0]["life"] == l0_ - 3 and not g.get("undoq") and "abgelehnt" in g["log"][-1][2], "abgelehnt: nichts ändert sich")
at383(code, "undo"); at383(code, "undo_ok", client="b" * 32, ja=True); g = M.OT[code]
ck(g["seats"][0]["life"] == l0_, "zugestimmt: Schritt zurückgenommen")
# Zuschauen und Liste
z_ = M.ot_get(code, "c" * 32, 0, wait=False)
ck(z_["me"] is None and all(not s_["hand"] for s_ in z_["seats"]) and z_["seher"] == 1, "Zuschauer sieht keine Handkarten und wird gezählt", z_.get("seher"))
g["seats"][0]["seen"] = time.time()
ck(not any(t_["code"] == code for t_ in M.ot_liste("c" * 32)["tische"]), "Tisch steht ohne Freigabe nicht in der Liste")
g["offen"] = True
ck(any(t_["code"] == code for t_ in M.ot_liste("c" * 32)["tische"]), "freigegebener Tisch steht in der Liste")
# Zuguhr
g["zt"] = time.time() - 100; j_ = g["zk"][0]
with M.OT_LOCK:
    g["tn"] += 1; g["active"] = 1 - j_
    M.ot_touch(g)
ck(99 <= g["seats"][j_]["zeit"] <= 103 and M.ot_view(g, HUMAN)["zugs"] <= 1, "Bedenkzeit dem richtigen Spieler gutgeschrieben", g["seats"][j_].get("zeit"))
# Aufzeichnung
for k_ in range(6):
    at383(code, "life", d=-1)
at383(code, "end", winner=1); g = M.OT[code]
ck(g["status"] == "done" and g.get("film") and code not in M.OT_FILM, "Aufzeichnung gespeichert", g.get("film"))
fl_ = M.ot_filme(0)["filme"]; f_ = M.ot_film(0, g["film"])
ck(fl_[0]["id"] == g["film"] and len(f_["b"]) >= 6 and f_["meta"]["winner"] == 1 and "uid" not in f_["meta"]["p"][0], "Aufzeichnung lesbar", len(f_.get("b", [])))
ck("error" in M.ot_film(77, g["film"]), "fremde Benutzer sehen die Aufzeichnung nicht")
at383(code, "wertung", spass=4); at383(code, "wertung", karte="Gibt es nicht")
ck(M.ot_film(0, g["film"])["wert"]["0"] == {"spass": 4, "karte": ""}, "Bewertung gespeichert", M.ot_film(0, g["film"])["wert"])
e_ = M.ot_einblick(0, g["seats"][0]["deck"]["name"])
ck(e_["n"] >= 1 and isinstance(e_["karten"], list), "Karten-Einblick", e_["n"])


# ---- Version 382: Kopierschleife (Venser)
code, g = setup(["Island"] * 4)
g["active"] = 1
TXV_ = "When Venser enters, choose one —\n• Copy target instant or sorcery spell an opponent controls twice. You may choose new targets for the copies.\n• Create two tokens that are copies of target permanent an opponent controls. They gain haste. At the beginning of the next end step, sacrifice them."
mk_(g, 0, "Venser, Fervent Forger", "Legendary Creature — Human Sorcerer", "{4}{R}", TXV_, "bf", "5/3")
v_ = mk_(g, 1, "Venser, Fervent Forger", "Legendary Creature — Human Sorcerer", "{4}{R}", TXV_, "bf", "5/3")
v_["etb"] = g.get("tn", 0)
baer_ = mk_(g, 0, "Test Kopierbär 382", "Creature — Bear", "{1}{G}", "", "bf", "2/2")
import time
t0_ = time.time()
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, v_, TXV_.split("enters, ")[1])
drive(g, code)
tk_ = [g["cards"][x_]["n"] for x_ in Z(g, "bf") if g["cards"][x_]["tok"]]
ck(tk_ == ["Test Kopierbär 382"] * 2 and time.time() - t0_ < 5, "Venser kopiert keine Legende, keine Endlosschleife", (len(tk_), tk_[:4], round(time.time() - t0_, 1)))


# ---- Version 382: Suspend zählt herunter, neue Ereignisse und Einzelkarten
code, g = setup(["Island"] * 4)
g["active"] = 1
s1_, s0_ = g["seats"][1], g["seats"][0]
def bf382(k_, name_, typ_="Creature — Bear", text_="", pt_="3/3", mana_="{2}{U}"):
    return mk_(g, k_, name_, typ_, mana_, text_, "bf", pt_ if "Creature" in typ_ else "")
def lauf382(name_, text_, typ_="Creature — Bear", c_=None, **kw_):
    c_ = c_ or bf382(1, name_, typ_, text_)
    n_ = len(g["log"])
    with M.OT_LOCK:
        M.ot_ev_run(g, 1, c_, text_, {"player": 0, "it": c_, **kw_})
    drive(g, code)
    return c_, " | ".join(l_[2] for l_ in g["log"][n_:])
# Suspend
zeit_ = mk_(g, 1, "Test Zeitbär 382", "Creature — Bear", "{5}", "Suspend 3—{G}", "ex", "5/5")
zeit_["nc"] = {"time": 2}
with M.OT_LOCK:
    M.ot_zeitmarken(g, 1)
ck(zeit_["nc"].get("time") == 1 and zeit_["id"] in Z(g, "ex"), "Suspend: eine Zeitmarke weniger", zeit_.get("nc"))
with M.OT_LOCK:
    M.ot_zeitmarken(g, 0)
ck(zeit_["nc"].get("time") == 1, "Suspend: nur in der eigenen Versorgung")
with M.OT_LOCK:
    M.ot_zeitmarken(g, 1)
drive(g, code)
ck(zeit_["id"] in Z(g, "bf") and "Haste" in ((zeit_.get("eot") or {}).get("kw") or []), "Suspend: letzte Marke, Kreatur kommt mit Eile", (Z(g, "ex"), zeit_.get("eot")))
mz_ = mk_(g, 0, "Test Menschzeit 382", "Creature — Bear", "{5}", "Suspend 3—{G}", "ex", "5/5")
mz_["nc"] = {"time": 1}
with M.OT_LOCK:
    M.ot_zeitmarken(g, 0)
ck(mz_["id"] in H(g, "ex") and "darf die Karte jetzt ohne Manakosten wirken" in g["log"][-1][2], "Suspend: Mensch bekommt eine Ansage")
# Ereignisse: Bedingung erkannt und Wirkung ausgeführt
def feuer382(name_, text_, typ_, kind_, **ev_):
    c_ = bf382(1, name_, typ_, text_)
    n_ = len(g["log"])
    with M.OT_LOCK:
        M.ot_ev(g, kind_, **{k_: (v_(c_) if callable(v_) else v_) for k_, v_ in ev_.items()})
        M.ot_ev_flush(g)
    drive(g, code)
    return c_, " | ".join(l_[2] for l_ in g["log"][n_:])
L0_ = s1_["life"]
opf_ = bf382(0, "Test Opfer 382")
c_, tx_ = feuer382("Test Gauner 382", "Whenever you commit a crime, you gain 3 life.", "Enchantment", "target", by=1, o=0, c=dict(opf_))
ck(s1_["life"] == L0_ + 3, "Verbrechen: fremde Karte als Ziel", (L0_, s1_["life"], tx_))
with M.OT_LOCK:
    M.ot_ev(g, "target", by=1, o=1, c=dict(c_)); M.ot_ev_flush(g)
drive(g, code)
ck(s1_["life"] == L0_ + 3, "Verbrechen: eigene Karte zählt nicht")
c_, tx_ = feuer382("Test Verschwörer 382", "Whenever a creature you control connives, you gain 1 life.", "Enchantment", "connive", o=1, c=lambda c_: dict(zeit_))
ck(s1_["life"] == L0_ + 4, "Konspirieren als Ereignis", tx_)
c_, tx_ = feuer382("Test Kräfte 382", "Whenever you win a clash, you gain 1 life.", "Enchantment", "clash", o=1)
ck(s1_["life"] == L0_ + 5, "Kräftemessen gewonnen", tx_)
hist_ = bf382(1, "Test Geschichte 382", "Enchantment", "Whenever you cast a historic spell, you gain 1 life.")
ck(M.ot_bot_triggers(g, hist_)[1] == [], "historischer Zauber wird nicht mehr zum Selbst-Ausführen gemeldet", M.ot_bot_triggers(g, hist_)[1])
# Jace: bis zum nächsten eigenen Zug
with M.OT_LOCK:
    j_ = bf382(1, "Jace, Architect of Thought", "Legendary Planeswalker — Jace", "+1: Until your next turn, whenever a creature an opponent controls attacks, it gets -1/-0 until end of turn.")
    M.ot_ev_run(g, 1, j_, "Until your next turn, whenever a creature an opponent controls attacks, it gets -1/-0 until end of turn.", {"player": 1})
ck([x_ for x_ in g.get("evtmp") or [] if x_.get("bis")], "Jace: Auslöser bis zum nächsten eigenen Zug gemerkt")
# Palace Jailer
gross_ = bf382(0, "Test Riese 382", "Creature — Giant", "", "9/9", "{7}")
c_, tx_ = lauf382("Palace Jailer", "Exile target creature an opponent controls until an opponent becomes the monarch.")
ck(gross_["id"] in H(g, "ex"), "Palace Jailer: Kreatur im Exil", tx_)
with M.OT_LOCK:
    M.ot_monarch_set(g, 1)
ck(gross_["id"] in H(g, "ex"), "Palace Jailer: bleibt, solange ich Monarch bin")
with M.OT_LOCK:
    M.ot_monarch_set(g, 0)
drive(g, code)
ck(gross_["id"] in H(g, "bf"), "Palace Jailer: Gegner wird Monarch, Kreatur kehrt zurück")
# Replicating Ring
r_ = bf382(1, "Replicating Ring", "Snow Artifact", "")
r_["nc"] = {"night": 7}
lauf382("Replicating Ring", "Put a night counter on this artifact. Then if it has eight or more night counters on it, remove all of them and create eight colorless snow artifact tokens named Replicated Ring with \"{T}: Add one mana of any color.\"", c_=r_)
ck(sum(1 for x_ in Z(g, "bf") if g["cards"][x_]["n"] == "Replicated Ring") == 8 and not r_["nc"].get("night"), "Replicating Ring: acht Kopien", r_["nc"])
# Leihe: Kontrolle bis zum Ende des nächsten eigenen Zuges
ding_ = bf382(0, "Test Ding 382", "Artifact", "{T}: Add {C}.")
c_, tx_ = lauf382("Treasure Nabber", "Gain control of that artifact until the end of your next turn.", it=ding_)
ck(ding_["id"] in Z(g, "bf"), "Treasure Nabber übernimmt das Artefakt", tx_)
with M.OT_LOCK:
    M.ot_leihe_ende(g)
ck(ding_["id"] in Z(g, "bf"), "Leihe: am Ende dieses Zuges noch nicht zurück")
with M.OT_LOCK:
    g["tn"] = g.get("tn", 0) + 2
    M.ot_leihe_ende(g)
ck(ding_["id"] in H(g, "bf") and ding_["o"] == 0, "Leihe: am Ende des nächsten eigenen Zuges zurück", ding_["o"])
# Borg Queen
g["seats"][0]["z"]["lib"][:] = []
beute_ = mk_(g, 0, "Test Beute 382", "Creature — Elf", "{3}", "", "lib", "2/2")
mk_(g, 0, "Test Hexe 382", "Sorcery", "{2}", "Draw a card.", "lib")
c_, tx_ = lauf382("The Borg Queen", "Target opponent exiles cards from the top of their library until they exile a creature card. Assimilate that card.")
ck(beute_["id"] in Z(g, "bf") and beute_["t"] == "Artifact Creature — Borg" and beute_["cnt"] == 1, "Borg Queen assimiliert", (tx_, beute_["t"]))
# Oath of Druids: aktiver Computer hat weniger Kreaturen
for i_ in range(16):
    mk_(g, 1, f"Test Füller {i_} 382", "Sorcery", "{2}", "", "lib")
wurm_ = mk_(g, 1, "Test Wurm 382", "Creature — Wurm", "{8}", "", "lib", "9/9")
for x_ in [x_ for x_ in Z(g, "bf") if "Creature" in g["cards"][x_]["t"]]:
    Z(g, "bf").remove(x_)
c_, tx_ = lauf382("Oath of Druids", "That player chooses target player who controls more creatures than they do and is their opponent. The first player may reveal cards from the top of their library until they reveal a creature card.", "Enchantment", player=1)
ck(wurm_["id"] in Z(g, "bf"), "Oath of Druids bringt die Kreatur", tx_)
c_, tx_ = lauf382("Oath of Druids", "That player chooses target player who controls more creatures than they do and is their opponent. The first player may reveal cards from the top of their library until they reveal a creature card.", "Enchantment", player=1)
# Jace stärken, Fluch der Trägheit, Epochrasite
for _ in (1, 2):
    lauf382("Plan for All Outcomes", "Empower Jace 1.", "Enchantment")
jt_ = [g["cards"][x_] for x_ in Z(g, "bf") if g["cards"][x_]["tok"] and "Jace" in g["cards"][x_]["t"]]
ck(len(jt_) == 1 and jt_[0]["cnt"] == 2, "Empower Jace: ein Spielstein mit zwei Marken", [(x_["n"], x_["cnt"]) for x_ in jt_])
ep_ = mk_(g, 1, "Epochrasite", "Artifact Creature — Construct", "{2}", "", "gy", "1/1")
lauf382("Epochrasite", "Exile it with three time counters on it and it gains suspend.", c_=ep_)
ck(ep_["id"] in Z(g, "ex") and ep_["nc"]["time"] == 3, "Epochrasite geht mit drei Zeitmarken ins Exil", ep_.get("nc"))
ck("body.mob #f .sgrp input[size" in M.PAGE, "Suche am Handy: von/bis nebeneinander")


# ---- Version 380: Kartenanzeige ruft keine Funktion auf, die es dort nicht gibt
i_ = M.PAGE.index("function otCard(")
teil_ = M.PAGE[i_:M.PAGE.index(chr(10) + "function ", i_ + 20)]
ck("bis Zugende" in teil_, "Kartenanzeige zeigt Wirkungen bis Zugende")
ck(not M.re.search(r"(?<![A-Za-z0-9_$.])tr[(]", teil_), "Kartenanzeige ohne die nicht vorhandene Funktion tr()")


# ---- Version 379: Zugverlauf in einheitlichem Format, Fehler in einem Text blockieren den Zug nicht
code, g = setup(["Plains"] * 4)
g["active"] = 1
for i_ in range(8):
    mk_(g, 0, f"Test Vorrat {i_} 379", "Creature — Bear", "{1}{G}", "", "lib", "2/2")
sh_ = mk_(g, 1, "Smuggler's Share", "Enchantment", "{2}{W}", "At the beginning of each end step, draw a card for each opponent who drew two or more cards this turn, then create a Treasure token for each opponent who had two or more lands enter the battlefield under their control this turn.", "bf", "")
for i_ in range(4):
    mk_(g, 1, f"Test Buch {i_} 379", "Creature — Bear", "{1}{G}", "", "lib", "2/2")
sm_ = "draw a card for each opponent who drew two or more cards this turn, then create a Treasure token for each opponent who had two or more lands enter the battlefield under their control this turn."
def sm379():
    h_, t_ = len(Z(g, "hand")), sum(1 for x_ in Z(g, "bf") if g["cards"][x_]["n"] == "Treasure")
    with M.OT_LOCK:
        M.ot_ev_run(g, 1, sh_, sm_, {"player": 1, "it": sh_})
    return len(Z(g, "hand")) - h_, sum(1 for x_ in Z(g, "bf") if g["cards"][x_]["n"] == "Treasure") - t_
ck(sm379() == (0, 0), "Smuggler's Share: ohne Anlass nichts")
with M.OT_LOCK:
    M.ot_draw(g, 0, 2)
    for i_ in range(2):
        l_ = mk_(g, 0, f"Test Acker {i_} 379", "Land", "", "", "hand", "")
        M.ot_move(g, 0, l_, "hand", "bf")
erg_ = sm379()
ck(erg_ == (1, 1), "Smuggler's Share: eine Karte und ein Schatz", erg_)
hs_ = M.ot_ev_hist(g, "move")
ck(hs_ and all(e_["c"]["n"] == e_["n"] and "o" in e_["c"] for e_ in hs_), "Zugverlauf liefert immer die Karte mit")
import os as os379
alt_, os379.environ["CDB_STRENG"] = os379.environ.get("CDB_STRENG"), ""
fx_, M.ot_bot_effect = M.ot_bot_effect, lambda *a_, **k_: {}["c"]
try:
    n_ = len(g["log"])
    with M.OT_LOCK:
        r_ = M.ot_ev_run(g, 1, sh_, "Draw a card.", {"player": 1, "it": sh_})
    ck(r_ is False and "Bitte selbst" in " ".join(l_[2] for l_ in g["log"][n_:]), "Fehler im Text wird gemeldet statt den Zug zu blockieren", r_)
finally:
    M.ot_bot_effect = fx_
    os379.environ["CDB_STRENG"] = alt_ or ""


# ---- Version 378: Bedingungen, unter denen ein Land getappt ins Spiel kommt
code, g = setup([])
def tapp378(text_, bf_=(), hand_=(), life_=40, runde_=5):
    s_ = g["seats"][1]
    for z_ in ("bf", "hand"):
        s_["z"][z_][:] = []
    s_["life"] = life_
    g["turn"] = runde_
    for i_, (t_, m_) in enumerate(bf_):
        mk_(g, 1, f"Test Feld {i_} 378", t_, m_, "", "bf", "2/2" if "Creature" in t_ else "")
    for i_, t_ in enumerate(hand_):
        mk_(g, 1, f"Test Hand {i_} 378", t_, "{1}", "", "hand", "2/2")
    tapp378.n += 1
    c_ = mk_(g, 1, f"Test Land {tapp378.n} 378", "Land", "", text_, "bf", "")
    with M.OT_LOCK:
        return M.ot_land_tapped(g, 1, c_)[0]
tapp378.n = 0
u_ = "This land enters tapped unless you control "
ins_ = ("Land — Island Swamp", "")
for text_, nein_, ja_ in (
        (u_ + "three or more other Islands.", {"bf_": [ins_]}, {"bf_": [ins_] * 3}),
        (u_ + "a basic land.", {"bf_": [ins_]}, {"bf_": [("Basic Land — Forest", "")]}),
        (u_ + "a legendary creature.", {"bf_": [("Creature — Elf", "{G}")]}, {"bf_": [("Legendary Creature — Elf", "{R}")]}),
        (u_ + "a legendary green creature.", {"bf_": [("Legendary Creature — Elf", "{R}")]}, {"bf_": [("Legendary Creature — Elf", "{G}")]}),
        (u_ + "a planeswalker.", {}, {"bf_": [("Legendary Planeswalker — Jace", "{U}")]}),
        (u_ + "a Mount or Vehicle.", {}, {"bf_": [("Artifact — Vehicle", "{2}")]}),
        ("This land enters tapped unless a player has 13 or less life.", {}, {"life_": 13}),
        ("This land enters tapped unless it's your first, second, or third turn of the game.", {"runde_": 4}, {"runde_": 3}),
        ("As this land enters, you may reveal a Goblin card from your hand. If you don't, this land enters tapped.", {"hand_": ["Creature — Elf"]}, {"hand_": ["Creature — Goblin"]}),
        ("As this land enters, you may reveal a Dragon card from your hand. This land enters tapped unless you revealed a Dragon card this way or you control a Dragon.", {}, {"bf_": [("Creature — Dragon", "{5}")]})):
    ck(tapp378(text_, **nein_) and not tapp378(text_, **ja_), "Land getappt: " + text_[18:70])
ck(tapp378("This land enters tapped unless you have two or more opponents."), "Bond-Land mit nur einem Gegner getappt")
ck(tapp378("This land enters tapped unless your opponents control eight or more lands."), "Turbulent-Land getappt")


# ---- Version 377: Karten aus dem Exil nur dann mit Mana beliebiger Farbe, wenn der Text es erlaubt; Brainstorm-Bilanz
code, g = setup(["Mountain"] * 6)
g["active"] = 1
def exil377(name_, text_):
    c_ = mk_(g, 1, name_, "Creature — Spirit", "{2}{R}", text_, "bf", "2/2")
    y_ = mk_(g, 1, "Test Weißer " + name_, "Creature — Giant", "{4}{W}{W}", "", "ex", "6/6")
    with M.OT_LOCK:
        for f_ in [M.ot_trs_explay(g, 1, c_, M.re.fullmatch(r"exspiel (eot|next|forever)(?: :: (.+))?", "exspiel eot"), {"exd": [y_["id"]], "it": y_})]:
            f_()
    return y_
y_ = exil377("Test Klinge 377", "Whenever this creature attacks, exile the top card of your library. You may play that card this turn.")
ck(not y_["imp"]["any"] and M.ot_bot_pay(g, 1, y_["m"]) is None, "ohne Erlaubnis keine Farbfreiheit", y_["imp"])
y_ = exil377("Test Dieb 377", "Whenever this creature attacks, exile the top card of your library. You may play that card this turn, and you may spend mana as though it were mana of any color to cast that spell.")
ck(y_["imp"]["any"], "mit Erlaubnis Mana jeder Farbe", y_["imp"])
y_ = exil377("Test Meister 377", "You may play it for as long as it remains exiled. Mana of any type can be spent to cast a spell this way.")
ck(y_["imp"]["any"], "Mana of any type can be spent", y_["imp"])
for i_ in range(6):
    mk_(g, 1, f"Test Buch {i_} 377", "Creature — Bear", "{1}{G}", "", "lib", "2/2")
bs_ = mk_(g, 1, "Brainstorm", "Instant", "{U}", "Draw three cards, then put two cards from your hand on top of your library in any order.", "gy")
n_, h_ = len(Z(g, "lib")), len(Z(g, "hand"))
with M.OT_LOCK:
    for f_ in M.ot_bot_fx_plan(g, 1, bs_, "Draw three cards, then put two cards from your hand on top of your library in any order.") or []:
        f_()
ck(len(Z(g, "lib")) == n_ - 1 and len(Z(g, "hand")) == h_ + 1, "Brainstorm: netto eine Karte", (n_, len(Z(g, "lib")), h_, len(Z(g, "hand"))))


# ---- Version 376: weitere Karten, bekannte Texte ohne Ziel, tödlich verletzte Kreaturen
code, g = setup(["Island"] * 4)
g["active"] = 1
s1_, s0_ = g["seats"][1], g["seats"][0]
def lauf376(name_, text_, typ_="Creature — Bear", it_=None, c_=None, **kw_):
    c_ = c_ or mk_(g, 1, name_, typ_, "{2}{U}", text_, "bf", "3/3")
    n_ = len(g["log"])
    with M.OT_LOCK:
        M.ot_ev_run(g, 1, c_, text_, {"player": 0, "it": it_ or c_, **kw_})
    drive(g, code)
    return c_, " | ".join(l_[2] for l_ in g["log"][n_:])
g["seats"][0]["z"]["lib"][:] = []
for i_, (n_, t_, m_) in enumerate((("Test Unten 376", "Creature — Elf", "{1}"), ("Test Beute 376", "Creature — Giant", "{5}"), ("Test Hexe 376", "Sorcery", "{2}"), ("Test Wald 376", "Land", ""))):
    mk_(g, 0, n_, t_, m_, "Draw a card." if t_ == "Sorcery" else "", "lib", "5/5" if "Creature" in t_ else "")
g["seats"][0]["z"]["lib"].sort(key=lambda x_: ["Test Unten 376", "Test Beute 376", "Test Hexe 376", "Test Wald 376"].index(g["cards"][x_]["n"]))
c_, tx_ = lauf376("Curse of Unbinding", "That player reveals cards from the top of their library until they reveal a creature card. Put that card onto the battlefield under your control. That player puts the rest of the revealed cards into their graveyard.", "Enchantment — Aura Curse")
ck("Test Beute 376" in [g["cards"][x_]["n"] for x_ in Z(g, "bf")] and len(H(g, "gy")) == 2 and len(H(g, "lib")) == 1, "Curse of Unbinding holt die erste Kreatur", (tx_, len(H(g, "gy"))))
s0_["life"], s1_["life"] = 33, 12
lauf376("Arbiter of Knollridge", "Each player's life total becomes the highest life total among all players.")
ck(s1_["life"] == 33 and s0_["life"] == 33, "Arbiter of Knollridge", (s0_["life"], s1_["life"]))
c_, tx_ = lauf376("Court Hussar", "Sacrifice it unless {W} was spent to cast it.")
ck(c_["id"] not in Z(g, "bf"), "Court Hussar ohne Weiß geopfert", tx_)
c_, tx_ = lauf376("Azorius Herald", "Sacrifice it unless {U} was spent to cast it.")
ck(c_["id"] in Z(g, "bf"), "Azorius Herald mit Inseln bleibt", tx_)
with M.OT_LOCK:
    dr_ = mk_(g, 1, "Test Rückholer 376", "Creature — Dragon", "{4}", "", "bf", "4/4")
    n_ = len(g["log"])
    M.ot_bot_effect(g, 1, dr_, "You may return target Dragon permanent card from your graveyard to the battlefield.")
    tx_ = " | ".join(l_[2] for l_ in g["log"][n_:])
ck("Bitte selbst" not in tx_ and "kein lohnendes Ziel" in tx_, "bekannter Text ohne Ziel wird nicht zum Selbst-Ausführen gemeldet", tx_)
with M.OT_LOCK:
    op_ = mk_(g, 0, "Test Sterbender 376", "Artifact Creature — Golem", "{3}", "", "bf", "2/2")
    g["phase"], g["kampftot"] = "combat", {"tn": g.get("tn", 0), "ids": [op_["id"]]}
    ck(not M.ot_ev_steal(g, 1, op_, dr_), "tödlich verletzte Kreatur wird nicht gestohlen")
    g["kampftot"] = {"tn": g.get("tn", 0), "ids": []}
    ck(M.ot_ev_steal(g, 1, op_, dr_) is not False, "gesunde Kreatur wird gestohlen")


# ---- Version 375: offene Auslöser, dritte Etappe
code, g = setup(["Island"] * 4)
g["active"] = 1
s1_, s0_ = g["seats"][1], g["seats"][0]
def lauf375(name_, text_, typ_="Creature — Bear", it_=None, c_=None, **kw_):
    c_ = c_ or mk_(g, 1, name_, typ_, "{2}{U}", text_, "bf", "3/3")
    with M.OT_LOCK:
        M.ot_ev_run(g, 1, c_, text_, {"player": 0, "it": it_ or c_, **kw_})
    drive(g, code)
    return c_
def namen375(k_, zn_="bf"):
    return [g["cards"][x_]["n"] for x_ in g["seats"][k_]["z"][zn_]]
lauf375("Farid, Enterprising Salvager", "Create a colorless artifact token named Scrap.")
ck("Scrap" in namen375(1), "Farid: Spielstein Scrap", namen375(1))
lauf375("Setzer, Wandering Gambler", "Create The Blackjack, a legendary 3/3 colorless Vehicle artifact token with flying and crew 2.")
ck("The Blackjack" in namen375(1), "Setzer: The Blackjack")
k1_ = mk_(g, 0, "Test Vorbild 375", "Creature — Elf", "{1}", "", "bf", "2/1")
k2_ = mk_(g, 0, "Test Vorbild zwei 375", "Creature — Elf", "{1}", "", "bf", "2/2")
tx_ = "Create a token that's a copy of that creature except it's an artifact in addition to its other types. Then exile all other tokens created with this creature."
fa_ = lauf375("Faerie Artisans", tx_, it_=k1_)
ck("Test Vorbild 375" in namen375(1), "Faerie Artisans: erste Kopie", namen375(1))
lauf375("", tx_, it_=k2_, c_=fa_)
ck("Test Vorbild zwei 375" in namen375(1) and "Test Vorbild 375" not in namen375(1), "Faerie Artisans: nur die neueste Kopie bleibt", namen375(1))
ye_ = mk_(g, 1, "Test Gefallener 375", "Creature — Ox", "{3}", "", "gy", "3/3")
lauf375("Yedora, Grave Gardener", "You may return it to the battlefield face down under its owner's control. It's a Forest land.", it_=ye_)
ck(ye_["id"] in Z(g, "bf") and ye_["n"] == "Forest", "Yedora: Kreatur kehrt als Wald zurück", ye_["n"])
with M.OT_LOCK:
    M.ot_move(g, 1, ye_, "bf", "gy")
ck(ye_["n"] == "Test Gefallener 375", "Yedora: im Friedhof wieder die Kreatur", ye_["n"])
lauf375("The Rani", "Create a red Aura enchantment token named Mark of the Rani attached to another target creature. That token has enchant creature and \"Enchanted creature gets +2/+2 and is goaded.\"")
ck("Mark of the Rani" in namen375(1), "The Rani: Aura-Spielstein", namen375(1))
ta_ = lauf375("Tanazir Quandrix", "You may have the base power and toughness of other creatures you control become equal to Tanazir Quandrix's power and toughness until end of turn.")
n_ = len(s1_["z"]["bf"])
lauf375("Zara, Renegade Recruiter", "Look at defending player's hand. You may put a creature card from it onto the battlefield under your control tapped and attacking that player or a planeswalker they control.")
ck(len(s1_["z"]["bf"]) == n_ + 1, "Zara: der Computer verzichtet")
with M.OT_LOCK:
    co_ = mk_(g, 1, "Spell Snuff T375", "Instant", "{1}{U}{U}", "", "hand")
    for t_ in ("Counter target spell.\nFateful hour — If you have 5 or less life, draw a card.", "Devoid\nCounter target spell unless its controller pays {1}. You create a 1/1 colorless Eldrazi Scion creature token. It has \"Sacrifice this token: Add {C}.\"",
               "Discard any number of cards. Counter target spell unless its controller pays {3} for each card discarded this way."):
        ck(M.ot_counter_parse(g, 1, co_, t_), "Gegenzauber verstanden: " + t_[:40])
    q_ = mk_(g, 0, "Test Quelle 375", "Artifact", "{2}", "{T}: Draw a card.", "bf")
    fa2_ = M.ot_abil_neu(g, 0, q_, "act", "Draw a card.")
    st_ = len(g["stack"])
lauf375("Green Slime", "Counter target activated or triggered ability from an artifact or enchantment source. If a permanent's ability is countered this way, destroy that permanent.")
ck(len(g["stack"]) < st_ and (q_["id"] not in H(g, "bf") or q_["id"] in str(g["prompts"]) + str(s1_.get("bot_todo")) + str(s1_.get("bot_todoq"))), "Green Slime neutralisiert die Fähigkeit und zerstört die Quelle", (len(g["stack"]), g["log"][-3:]))
with M.OT_LOCK:
    ka_ = mk_(g, 1, "Calamity of the Titans", "Sorcery", "{4}{C}{C}", "As an additional cost to cast this spell, reveal a colorless creature card from your hand.\nExile each creature and planeswalker with mana value less than the revealed card's mana value.", "hand")
    mk_(g, 1, "Test Titan 375", "Creature — Eldrazi", "{10}", "", "hand", "10/10")
    for i_ in range(6):
        mk_(g, 0, f"Test Riese {i_}375", "Creature — Giant", "{5}", "", "bf", "7/7")
    for x_ in list(s1_["z"]["bf"]):
        if "Creature" in g["cards"][x_]["t"]:
            M.ot_move(g, 1, g["cards"][x_], "bf", "gy")
    ck(M.ot_bot_fx_plan(g, 1, ka_, M.ot_botx(g, [ka_["n"]])[ka_["n"]]["text"]), "Calamity of the Titans lohnt sich")


# ---- Version 374: offene Auslöser, zweite Etappe
code, g = setup(["Island"] * 4)
g["active"] = 1
s1_, s0_ = g["seats"][1], g["seats"][0]
for nm_, (an_, neu_) in M.OT_EV_KARTE.items():
    with M.OT_LOCK:
        c_ = mk_(g, 1, nm_, "Creature — Bear", "{2}{U}", "", "bf", "3/3")
        ck(M.ot_ev_text.__code__.co_argcount == 5 and an_ == an_.lower(), "Tabelle klein geschrieben: " + nm_)
def lauf374(name_, text_, typ_="Creature — Bear", player_=0, it_=None, c_=None, **kw_):
    c_ = c_ or mk_(g, 1, name_, typ_, "{2}{U}", text_, "bf", "3/3")
    with M.OT_LOCK:
        M.ot_ev_run(g, 1, c_, text_, {"player": player_, "it": it_ or c_, **kw_})
    drive(g, code)
    return c_
e0_ = s1_.get("energy", 0)
lauf374("Aurora Shifter", "You get that many {E}.", n=2)
ck(s1_.get("energy", 0) == e0_ + 2, "Aurora Shifter: zwei Energie", s1_.get("energy"))
s1_["energy"] = 2
c_ = lauf374("Liberty Prime, Recharged", "Sacrifice it unless you pay {E}{E}.")
ck(s1_["energy"] == 0 and c_["id"] in Z(g, "bf"), "Liberty Prime bezahlt Energie")
lauf374("", "Sacrifice it unless you pay {E}{E}.", c_=c_)
ck(c_["id"] not in Z(g, "bf"), "Liberty Prime ohne Energie geopfert")
pl_ = mk_(g, 1, "Plains", "Basic Land — Plains", "", "", "bf")
c_ = lauf374("Karoo", "Sacrifice it unless you return an untapped Plains you control to its owner's hand.", "Land")
ck(pl_["id"] in Z(g, "hand") and c_["id"] in Z(g, "bf"), "Karoo nimmt eine Ebene zurück")
fr_ = mk_(g, 0, "Test Toter 374", "Creature — Ox", "{6}", "", "gy", "7/7")
au_ = mk_(g, 1, "Animate Dead", "Enchantment — Aura", "{1}{B}", "Enchant creature card in a graveyard", "bf")
lauf374("", "If it's on the battlefield, it loses \"enchant creature card in a graveyard\" and gains \"enchant creature put onto the battlefield with this Aura.\" Return enchanted creature card to the battlefield under your control and attach this Aura to it. When this Aura leaves the battlefield, that creature's controller sacrifices it.", c_=au_)
ck(fr_["id"] in Z(g, "bf") and au_["id"] in Z(g, "bf") and au_.get("att") == fr_["id"], "Animate Dead holt die Kreatur und bleibt angelegt", (au_.get("att"), g["log"][-4:]))
with M.OT_LOCK:
    M.ot_move(g, 1, au_, "bf", "gy")
ck(fr_["id"] in H(g, "gy"), "Animate Dead weg: Kreatur geopfert", [k_ for s_ in g["seats"] for k_, v_ in s_["z"].items() if fr_["id"] in v_])
x_ = mk_(g, 1, "Test Tausch 374", "Creature — Wall", "{1}", "", "bf", "1/8")
c_ = lauf374("Inversion Behemoth", "Switch the power and toughness of each of any number of target creatures until end of turn.")
with M.OT_LOCK:
    ck(M.ot_bot_pt(g, x_) == (8, 1), "Stärke und Widerstandskraft getauscht", M.ot_bot_pt(g, x_))
    for ln_, w_ in (("Creatures you control have melee.", "a creature you control attacks"), ("Artifact creatures you control have afflict 3.", "an artifact creature you control becomes blocked"),
                    ("Sliver creatures you control have afflict 2.", "a Sliver creature you control becomes blocked"), ("Enchanted creature gets +10/+10 and has trample and annihilator 2.", "enchanted creature attacks"),
                    ("Equipped creature has menace and mobilize 2.", "equipped creature attacks")):
        r_ = M.ot_ev_geben({"n": "Test Geber"}, ln_)
        ck(r_ and r_[0][0] == [w_] and M.ot_ev_rules(w_), "verliehen: " + ln_, r_)


# ---- Version 373: offene Auslöser, erste Etappe
code, g = setup(["Island"] * 4)
g["active"] = 1
def wirk373(name_, text_, typ_="Creature — Bear", player_=0, it_=None, **kw_):
    c_ = mk_(g, 1, name_, typ_, "{2}{U}", text_, "bf", "3/3")
    cx_ = {"player": player_, "it": it_ or c_, **kw_}
    n_ = len(g["log"])
    with M.OT_LOCK:
        ck(M.ot_bot_fx_plan(g, 1, c_, text_, dict(cx_, probe=True)) is not None, "verstanden: " + name_)
        M.ot_ev_run(g, 1, c_, text_, cx_)
    drive(g, code)
    return c_, " | ".join(l_[2] for l_ in g["log"][n_:])
s1_, s0_ = g["seats"][1], g["seats"][0]
s1_["pool"].update({k_: 0 for k_ in "WUBRGC"})
c_, tx_ = wirk373("Test Mana 373", "add four mana in any combination of colors.")
ck(sum(s1_["pool"].values()) == 4, "vier Mana im Pool", (s1_["pool"], tx_))
for i_ in range(5):
    mk_(g, 0, f"Test Lib {i_}373", "Creature — Ox", "{%d}" % (i_ + 1), "", "lib", "2/2")
c_, tx_ = wirk373("Test Dieb 373", "look at the top three cards of that player's library, exile one of them face down, then put the rest into their graveyard. You may cast that card for as long as it remains exiled, and you may spend mana as though it were mana of any color to cast that spell.")
ck(len(H(g, "gy")) == 2 and any((g["cards"][x_].get("imp") or {}).get("o") == 1 for x_ in Z(g, "ex")), "Thief of Sanity: eine ins Exil, spielbar, zwei in den Friedhof", (len(H(g, "gy")), tx_))
hk_ = mk_(g, 0, "Test Handkreatur 373", "Creature — Ox", "{9}", "", "hand", "9/9")
c_, tx_ = wirk373("Test Valki 373", "each opponent reveals their hand. For each opponent, exile a creature card they revealed this way until Test Valki 373 leaves the battlefield.")
ck(hk_["id"] in H(g, "ex"), "Valki: Handkarte im Exil", tx_)
act(code, "chat", text="x")
with M.OT_LOCK:
    M.ot_move(g, 1, c_, "bf", "gy")
ck(hk_["id"] in H(g, "hand"), "Valki weg: Karte zurück auf der Hand", [k_ for k_, v_ in s0_["z"].items() if hk_["id"] in v_])
n0_ = len(H(g, "gy"))
c_, tx_ = wirk373("Test Ausdauer 373", "up to one target player puts all the cards from their graveyard on the bottom of their library in a random order.")
ck(n0_ < 3 or not H(g, "gy"), "Endurance leert den Friedhof", (n0_, tx_))
zi_ = mk_(g, 0, "Test Ziel 373", "Creature — Ox", "{5}", "Flying", "bf", "6/6")
c_, tx_ = wirk373("Test Marodeur 373", "target creature defending player controls loses all abilities and has base power and toughness 0/1 until end of turn.")
with M.OT_LOCK:
    ck(M.ot_bot_pt(g, zi_) == (0, 1) and not M.ot_bot_has(g, zi_, "Flying"), "Warkite Marauder: 0/1 ohne Fähigkeiten", (M.ot_bot_pt(g, zi_), tx_))
l0_ = s0_["life"]
c_, tx_ = wirk373("Test Gast 373", "target opponent loses life equal to its power.")
ck(s0_["life"] == l0_ - 3, "Lebensverlust in Höhe der Stärke", s0_["life"] - l0_)
for t_, w_ in (("Vessel of Endless Rest", "put target card from a graveyard on the bottom of its owner's library."), ("Power Pack", "exile target instant or sorcery card from your graveyard chosen at random. At the beginning of your next upkeep, you may cast that card without paying its mana cost. If that spell would be put into a graveyard, exile it instead.")):
    with M.OT_LOCK:
        c_ = mk_(g, 1, t_ + " T373", "Artifact", "{3}", w_, "bf")
        ck(M.ot_bot_fx_plan(g, 1, c_, w_, {"player": 0, "it": c_, "probe": True}) is not None, "verstanden: " + t_)


# ---- Version 372: Zauber für den Kampf im Zug des Gegners
def kampf372(name_, kost_, text_, gy_=(), hand_=(), staerke_=9, laender_=12):
    code, g = setup(["Swamp", "Island", "Mountain", "Forest"] * (laender_ // 4))
    g["active"] = 0
    z_ = mk_(g, 1, name_, "Instant", kost_, text_, "hand")
    ys_ = [mk_(g, 1, n_, "Creature — Giant", "{4}{B}", t_, zn_, "5/5") for zn_, l_ in (("gy", gy_), ("hand", hand_)) for n_, t_ in l_]
    a_ = mk_(g, 0, "Test Angreifer 372", "Creature — Dragon", "{5}{R}", "", "bf", f"{staerke_}/{staerke_}")
    n_ = len(g["log"])
    act(code, "attack", target=1, atk=[{"id": a_["id"], "p": staerke_}])
    return code, g, z_, ys_, a_, n_
code, g, z_, ys_, a_, n0_ = kampf372("Test Wecken 372", "{X}{B}{B}", "Cast this spell only during combat on an opponent's turn.\nReturn X target creature cards from your graveyard to the battlefield. Sacrifice those creatures at the beginning of the next end step.", gy_=[("Test Toter A372", ""), ("Test Toter B372", "")])
drive(g, code)
tx_ = " | ".join(l_[2] for l_ in g["log"][n0_:])
ck(z_["id"] in Z(g, "gy") and tx_.count("kommt bis zum nächsten Endsegment aufs Spielfeld") == 2, "Wake the Dead holt zwei Blocker", tx_[:500])
act(code, "pass", force=True)
ck(all(y_["id"] in Z(g, "gy") for y_ in ys_), "danach geopfert", [y_["id"] in Z(g, "bf") for y_ in ys_])
code, g, z_, ys_, a_, n0_ = kampf372("Test Kessel 372", "{4}{B}{R}", "Cast this spell only during combat.\nReturn target creature card from your graveyard to the battlefield. That creature gains haste. Return it to your hand at the beginning of the next end step.\nYou may put a creature card from your hand onto the battlefield. That creature gains haste. Its controller sacrifices it at the beginning of the next end step.",
    gy_=[("Test Toter C372", "")], hand_=[("Test Gast 372", "When this creature enters, you gain 3 life.")], staerke_=4 + 3)
drive(g, code)
ck(all(y_["id"] in Z(g, "bf") + Z(g, "gy") for y_ in ys_) and z_["id"] in Z(g, "gy"), "Cauldron Dance bringt beide ins Spiel", [l_[2] for l_ in g["log"][n0_:]][:8])
lebt_ = ys_[0]["id"] in Z(g, "bf")
act(code, "pass", force=True)
ck((not lebt_ or ys_[0]["id"] in Z(g, "hand") + Z(g, "bf") + Z(g, "st")) and ys_[1]["id"] in Z(g, "gy"), "eine zurück auf die Hand, eine geopfert", (lebt_, [k_ for y_ in ys_ for k_ in ("hand", "gy", "bf", "ex") if y_["id"] in Z(g, k_)]))
code, g, z_, ys_, a_, n0_ = kampf372("Test Koeder 372", "{2}{R}", "Cast this spell only during combat on an opponent's turn.\nPrevent all combat damage that would be dealt to you and planeswalkers you control this turn. Untap all attacking creatures and goad them. After this phase, there is an additional combat phase.", staerke_=12)
l0_ = g["seats"][1]["life"]
drive(g, code)
ck(g["seats"][1]["life"] == l0_ and not a_["tap"] and a_.get("goad") == [1] and (g["seats"][0].get("xcombat") or {}).get("n") == 1, "Take the Bait: kein Schaden, gereizt, zweiter Kampf", (g["seats"][1]["life"] - l0_, a_["tap"], a_.get("goad")))
code, g, z_, ys_, a_, n0_ = kampf372("Test Zeitstopp 372", "{4}{U}{U}", "End the turn.", staerke_=15)
l0_, t0_ = g["seats"][1]["life"], g["tn"]
drive(g, code)
tx_ = " | ".join(l_[2] for l_ in g["log"][n0_:])
ck("Der Zug endet sofort" in tx_ and g["tn"] > t0_ and g["seats"][1]["life"] > l0_ - 15, "Time Stop beendet den Zug, kein Kampfschaden", tx_[:500])
code, g = setup(["Island"] * 6)
g["active"] = 0
z_ = mk_(g, 1, "Test Zeitstopp B372", "Instant", "{4}{U}{U}", "End the turn.", "hand")
gr_ = mk_(g, 0, "Test Riesenzauber 372", "Sorcery", "{7}{G}", "You gain 1 life.", "hand")
t0_ = g["tn"]
act(code, "play", id=gr_["id"], pay=[])
drive(g, code)
ck(gr_["id"] in g["seats"][0]["z"]["ex"] and g["tn"] > t0_ and not g["stack"], "Time Stop gegen einen starken Zauber: ins Exil", ([k_ for k_, v_ in g["seats"][0]["z"].items() if gr_["id"] in v_], [l_[2] for l_ in g["log"][-6:]]))


# ---- Version 371: Regeneration
code, g = setup(["Swamp"] * 3)
g["active"] = 0
sk_ = mk_(g, 1, "Test Skelett 371", "Creature — Skeleton", "{1}{B}", "{B}: Regenerate this creature.", "bf", "1/1")
ba_ = mk_(g, 1, "Test Baer 371", "Creature — Bear", "{1}{G}", "", "bf", "2/2")
act(code, "wipe", what=["creature"], act="destroy", src="Test Zorn 371")
drive(g, code)
ck(sk_["id"] in Z(g, "bf") and sk_["tap"] and ba_["id"] in Z(g, "gy"), "Massenentfernung: Skelett regeneriert sich und ist getappt", g["log"][-1])
ck(sum(1 for x_ in Z(g, "bf") if g["cards"][x_]["n"] == "Swamp" and g["cards"][x_]["tap"]) == 1, "ein Sumpf bezahlt")
g["botx"]["Test Verdammnis 371"] = {"type": "Sorcery", "text": "Destroy all creatures. They can't be regenerated.", "mana": "{2}{B}{B}", "pt": "", "loy": ""}
act(code, "wipe", what=["creature"], act="destroy", src="Test Verdammnis 371")
drive(g, code)
ck(sk_["id"] in Z(g, "gy"), "„can't be regenerated“: Skelett stirbt")
tr_ = mk_(g, 1, "Test Troll 371", "Creature — Troll", "{2}{G}", "", "bf", "3/3")
an_ = mk_(g, 1, "Test Helfer 371", "Artifact", "{2}", "{1}, {T}: Regenerate target creature.", "bf")
for x_ in Z(g, "bf"):
    g["cards"][x_]["tap"] = False
act(code, "target", id=tr_["id"], act="destroy", src="Test Mord 371")
drive(g, code)
ck(tr_["id"] in Z(g, "bf") and an_["tap"], "einzelnes Ziel: andere Karte regeneriert die Kreatur", g["log"][-1])
with M.OT_LOCK:
    ck([M.ot_regen_passt(g, an_, tr_, w_) for w_ in ("target creature", "target Troll", "target black or green creature", "target Zombie", "another target Troll", "this creature", "target creature with power 5 or greater")]
       == [True, True, True, False, True, False, False], "Beschreibung des Ziels")
    ck([M.ot_regen_text(t_) for t_ in ("Regenerate target creature.", "Choose one —\n• All creatures get -1/-1 until end of turn.\n• Destroy target enchantment.\n• Regenerate each creature you control.", "Draw a card.")]
       == ["Target creature gains regeneration until end of turn.", "Creatures you control gain regeneration until end of turn.", "Draw a card."], "Zauber mit Regeneration", )
# Mensch setzt den Schild selbst
hu_ = mk_(g, 0, "Test Held 371", "Creature — Human", "{1}{W}", "", "bf", "2/2")
act(code, "regen", id=hu_["id"])
with M.OT_LOCK:
    ck("Regeneration" in hu_["eot"]["kw"] and M.ot_regen(g, hu_) and hu_["tap"] and "Regeneration" not in hu_["eot"]["kw"] and not M.ot_regen(g, hu_), "Schild des Menschen gilt einmal")
    hu_["tap"] = False
    M.ot_trg_sentence
    f_ = M.ot_bot_fx_plan(g, 1, an_, "Regenerate each creature you control.", {"ev_": True, "player": 1, "it": an_})
    ck(bool(f_), "Auslöser „regenerate“ verstanden")
    M.ot_bot_effect(g, 1, an_, "Regenerate each creature you control.", {"player": 1, "it": an_, "ev_": True})
    ck("Regeneration" in (tr_.get("eot") or {}).get("kw", []), "Auslöser gibt den Schild", tr_.get("eot"))
# Antwort auf Massenentfernung mit Golgari Charm
code, g = setup(["Swamp", "Forest"])
g["active"] = 0
k1_ = mk_(g, 1, "Test Riese 371", "Creature — Giant", "{4}{G}", "", "bf", "5/5")
ch_ = mk_(g, 1, "Test Amulett 371", "Instant", "{B}{G}", "Choose one —\n• All creatures get -1/-1 until end of turn.\n• Destroy target enchantment.\n• Regenerate each creature you control.", "hand")
zo_ = mk_(g, 0, "Test Gericht 371", "Sorcery", "{3}{W}", "Destroy all creatures.", "hand")
act(code, "play", id=zo_["id"], pay=[])
drive(g, code)
if zo_["id"] in g["stack"]:
    act(code, "resolve", id=zo_["id"])
act(code, "wipe", what=["creature"], act="destroy", src="Test Gericht 371")
drive(g, code)
ck(k1_["id"] in Z(g, "bf") and k1_["tap"] and ch_["id"] in Z(g, "gy"), "Antwort mit Golgari Charm: Riese bleibt", [l_[2] for l_ in g["log"][-6:]])


# ---- Version 370: Fähigkeiten auf dem Stapel
code, g = setup(["Island"] * 4)
g["active"] = 0
q_ = mk_(g, 0, "Test Quelle 370", "Artifact", "{4}", "{2}, {T}: Destroy target creature.", "bf")
kr_ = mk_(g, 1, "Test Opfer 370", "Creature — Beast", "{3}{G}", "", "bf", "4/4")
st_ = mk_(g, 1, "Test Stille 370", "Instant", "{U}", "Counter target activated or triggered ability.", "hand")
n0_ = len(g["log"])
act(code, "abil", id=q_["id"], art="act", text="{2}, {T}: Destroy target creature.", ziele=[kr_["id"]])
drive(g, code)
tx_ = " | ".join(l_[2] for l_ in g["log"][n0_:])
ck("sagt eine aktivierte Fähigkeit" in tx_ and "Fähigkeit von Test Quelle 370 von Mensch wurde neutralisiert" in tx_, "Stifle neutralisiert die angesagte Fähigkeit", tx_)
ck(not g["stack"] and not [c_ for c_ in g["cards"].values() if c_.get("abil")] and not g["seats"][0]["z"]["st"], "Fähigkeit ist danach ganz weg")
st2_ = mk_(g, 1, "Test Stille B370", "Instant", "{U}", "Counter target activated or triggered ability.", "hand")
for x_ in Z(g, "bf"):
    g["cards"][x_]["tap"] = False
act(code, "abil", id=q_["id"], art="act", text="{1}: Scry 1.")
drive(g, code)
ck(st2_["id"] in Z(g, "hand") and not g["stack"], "harmlose Fähigkeit: kein Gegenzauber, sie wird aufgelöst", g["log"][-1])
with M.OT_LOCK:
    c_ = mk_(g, 1, "Test Konter 370", "Instant", "{U}", "", "gy")
    P_ = lambda t_: M.ot_counter_parse(g, 1, c_, t_)
    zauber_ = mk_(g, 0, "Test Zauber 370", "Creature — Bear", "{1}{G}", "", "gy", "2/2")
    leg_ = mk_(g, 0, "Test Legende 370", "Legendary Creature — Bear", "{1}{G}", "", "gy", "2/2")
    fa_ = lambda art_: {"id": "x", "n": "Test Zauber 370", "t": "Ability", "m": "", "o": 0, "abil": {"art": art_, "text": ""}}
    for t_, soll_ in (("Counter target activated or triggered ability.", (True, True, False, False)), ("Counter target triggered ability.", (False, True, False, False)),
                      ("Counter target spell, activated ability, or triggered ability.", (True, True, True, True)),
                      ("Counter target activated ability, triggered ability, or legendary spell.", (True, True, False, True)),
                      ("Counter target instant spell, sorcery spell, or triggered ability.", (False, True, False, False)),
                      ("Counter target triggered ability or colorless spell.", (False, True, False, False))):
        cp_ = P_(t_)
        ist_ = cp_ and tuple(bool(M.ot_counter_fits(g, cp_, x_)) for x_ in (fa_("act"), fa_("trg"), zauber_, leg_))
        ck(ist_ == soll_, "Fähigkeiten und Zauber getrennt: " + t_, ist_)
# Fähigkeiten des Computers auf dem Stapel (Schalter)
code, g = setup(["Forest"] * 6)
ck(act(code, "fstack", on=True).get("fstack") is True, "Schalter sichtbar")
ek_ = mk_(g, 1, "Test Lebler 370", "Enchantment", "{1}{W}", "Whenever another creature you control dies, you gain 2 life.", "bf")
al_ = mk_(g, 1, "Test Elf 370", "Creature — Elf", "{2}{G}", "", "bf", "2/2")
g["active"] = 0
l0_ = g["seats"][1]["life"]
def rein_():
    with M.OT_LOCK:
        M.ot_move(g, 1, al_, "bf", "gy")
        M.ot_ev_flush(g)
rein_()
ck(len(g["stack"]) == 1 and g["cards"][g["stack"][0]]["abil"]["art"] == "trg" and g["seats"][1]["life"] == l0_, "Auslöser des Computers liegt auf dem Stapel", (g["stack"], g["log"][-1]))
oben_ = g["stack"][-1]
sf_ = mk_(g, 0, "Test Eigenstille 370", "Instant", "{U}", "Counter target activated or triggered ability.", "hand")
n0_ = len(g["log"])
r_ = act(code, "play", id=sf_["id"], pay=[], ziele=[oben_])
drive(g, code)
if sf_["id"] in g["stack"]:
    act(code, "resolve", id=sf_["id"])
tx_ = " | ".join(l_[2] for l_ in g["log"][n0_:])
ck("wurde neutralisiert" in tx_ and oben_ not in g["cards"], "der Mensch neutralisiert die Fähigkeit des Computers", tx_[:500])
drive(g, code)
ck(not g["stack"] and g["seats"][1]["life"] == l0_, "neutralisiert: kein Lebenspunkt", g["seats"][1]["life"] - l0_)
with M.OT_LOCK:
    M.ot_move(g, 1, al_, "gy", "bf")
rein_()
drive(g, code)
ck(not g["stack"] and g["seats"][1]["life"] == l0_ + 2, "ohne Antwort wird sie aufgelöst: 2 Leben", (g["stack"], g["seats"][1]["life"] - l0_))


# ---- Version 369: eigene Gegenzauber wirken am Tisch, seltene Folgesätze der Gegenzauber
code, g = setup(["Forest"] * 3)
g["active"], g["phase"] = 1, "main1"
def stz_(seat, n_, typ_, m_, text_=""):
    y_ = mk_(g, seat, n_, typ_, m_, text_, "hand")
    g["seats"][seat]["z"]["hand"].remove(y_["id"]); g["seats"][seat]["z"].setdefault("st", []).append(y_["id"])
    g.setdefault("stack", []).append(y_["id"])
    y_["dest"] = "gy" if "Instant" in typ_ or "Sorcery" in typ_ else "bf"
    return y_
g["react"] = True
bz_ = stz_(1, "Test Botzauber 369", "Creature — Beast", "{4}{G}")
k_ = mk_(g, 0, "Test Eigenkonter 369", "Instant", "{U}{U}", "Counter target spell.", "hand")
act(code, "play", id=k_["id"], pay=[], ziele=[bz_["id"]])
drive(g, code)
if k_["id"] in g["stack"]:
    act(code, "resolve", id=k_["id"])
ck(bz_["id"] in Z(g, "gy") and not g["stack"], "Gegenzauber des Menschen neutralisiert das angesagte Ziel", [l_[2] for l_ in g["log"][-5:]])
with M.OT_LOCK:
    c_ = mk_(g, 1, "Test Konter 369", "Instant", "{U}", "", "gy")
    P_ = lambda t_: M.ot_counter_parse(g, 1, c_, t_) or M.ot_counter_modal(g, 1, c_, t_)
    cp_ = P_("Spree\n+ {1}{U} — Counter target spell.\n+ {3} — Create a token that's a copy of target artifact or creature you control.\n+ {2} — Draw two cards, then discard a card.")
    ck(cp_ and cp_["mehrm"] == "{1}{U}", "Spree: Kosten des Modus", cp_)
    cp_ = P_("Counter target spell unless its controller discards their hand.")
    tz_ = stz_(0, "Test Menschzauber 369", "Creature — Beast", "{4}{G}")
    M.ot_counter_tun(g, 1, c_, tz_["id"], cp_)
    p_ = [x for x in g["prompts"] if x["kind"] == "choice" and x["state"] == "open"]
    ck(p_ and p_[-1]["opts"] == ["Die ganze Hand abwerfen", "Nicht zahlen"] and tz_.get("halt"), "Perplex fragt den Mitspieler", p_ and p_[-1]["opts"])
pid_ = p_[-1]["id"]
act(code, "answer", pid=pid_, w=0)
ck(tz_["id"] in g["stack"] and not H(g, "hand"), "Hand abgeworfen, der Zauber bleibt", (len(H(g, "hand")), g["log"][-1]))
with M.OT_LOCK:
    cp_ = P_("Counter target spell. Its controller can't cast spells this turn.")
    M.ot_counter_tun(g, 1, c_, tz_["id"], cp_)
    ck(tz_["id"] in H(g, "gy") and M.ot_nocast(g, 0) and not M.ot_nocast(g, 1), "Render Silent: keine Zauber mehr für den Mitspieler")
    tz_ = stz_(0, "Test Legende 369", "Legendary Creature — Beast", "{4}{G}")
    tz_["wie"] = {"src": "hand", "mana": 2}
    cp_ = P_("Counter target spell. If the amount of mana spent to cast that spell was less than its mana value, you draw a card.")
    n_ = len(Z(g, "hand"))
    M.ot_counter_tun(g, 1, c_, tz_["id"], cp_)
    ck(len(Z(g, "hand")) == n_ + 1, "Unravel: billiger gewirkt, also Karte ziehen", len(Z(g, "hand")) - n_)
    cp_ = P_("Counter target spell.\nAt the beginning of your next upkeep, pay {3}{U}{U}. If you don't, you lose the game.")
    ck(cp_ and "Pakt {3}{U}{U}" in cp_["nach"], "Pact of Negation verstanden", cp_)
    g["pakt"] = [{"j": 1, "kost": "{3}{U}{U}", "n": "Test Pakt"}]
    M.ot_pakt_zahlen(g, 1)
    ck(g["seats"][1].get("altlose"), "Pakt nicht bezahlbar: Partie verloren")
    g["seats"][1]["altlose"] = False
    cp_ = P_("Choose three. You may choose the same mode more than once.\n• Counter target spell unless its controller pays {3}.\n• Return target creature to its owner's hand.\n• Draw a card.")
    ck(cp_ and len(cp_["then"]) == 2, "Mystic Confluence: drei Modi, Wiederholung erlaubt", cp_)
    for t_ in ("Counter target spell unless its controller pays {2}. Clash with an opponent. If you win, that spell's controller mills four cards.",
               "Counter target spell. Choose 1, 2, or 3 at random. Its controller mills that many cards, then exiles cards from the top of their library until they exile a nonland card with a different name than that spell. They may cast that card without paying its mana cost. Then they put the exiled cards on the bottom of their library in a random order."):
        tz_ = stz_(0, "Test Zufall 369", "Creature — Beast", "{4}{G}")
        b_ = len(H(g, "lib"))
        cp_ = P_(t_)
        ck(cp_ is not None, "verstanden: " + t_[:60])
        for f_ in M.ot_ev_sub_text(g, 1, c_, cp_["nach"], {"player": 0, "evo": 0, "defp": 0, "it": dict(tz_)}):
            f_()
        ck(any("Clash" in l_[2] or "deckt" in l_[2] for l_ in g["log"][-6:]), "ausgeführt: " + t_[:60], [l_[2] for l_ in g["log"][-4:]])


# ---- Version 368: Ziele ansagen, Gegenzauber mit Bedingungen, Schutz als Antwort
def ziel_(text, bed_text, mana="{1}{U}", foe_t="Sorcery", foe_m="{1}{B}", ziel=True, pre=None):
    code, g = setup(["Island", "Island", "Plains", "Plains", "Forest"])
    g["active"] = 0
    kr_ = mk_(g, 1, "Test Eigener 368", "Creature — Beast", "{3}{G}", "", "bf", "4/4")
    w_ = mk_(g, 0, "Test Mord 368", foe_t, foe_m, bed_text, "hand")
    c_ = mk_(g, 1, "Test Antwort 368", "Instant", mana, text, "hand")
    if pre:
        pre(g, kr_, w_, c_)
    r_ = act(code, "play", id=w_["id"], pay=[], ziele=[kr_["id"]] if ziel is True else ziel or [])
    st_ = [x["n"] for x in M.ot_view(g, HUMAN)["stack"]]
    zn_ = [x["zn"] for x in M.ot_view(g, HUMAN)["stack"]]
    drive(g, code)
    return code, g, kr_, w_, c_, r_, zn_
code, g, kr_, w_, c_, r_, zn_ = ziel_("Counter target spell that targets a permanent you control.\nDraw a card.", "Destroy target creature.")
ck(["Test Eigener 368 (" + g["seats"][1]["name"] + ")"] in zn_, "Ziel steht am Stapel", zn_)
ck(any("Test Antwort 368 neutralisiert Test Mord 368" in l_[2] for l_ in g["log"]) and kr_["id"] in Z(g, "bf"), "Keep Safe neutralisiert den Zauber auf die eigene Kreatur", [l_[2] for l_ in g["log"][-6:]])
code, g, kr_, w_, c_, r_, zn_ = ziel_("Counter target spell that targets a permanent you control.", "Destroy target creature.", ziel=False)
ck(c_["id"] in Z(g, "hand"), "ohne angesagtes Ziel bleibt der Gegenzauber auf der Hand")
code, g, kr_, w_, c_, r_, zn_ = ziel_("Target creature you control gains hexproof until end of turn.", "Destroy target creature.")
ck(w_["id"] in H(g, "gy") and any("kein zulässiges Ziel" in l_[2] for l_ in g["log"]), "Hexproof als Antwort: der Zauber verpufft (Regel 608.2b)", [l_[2] for l_ in g["log"][-6:]])
ck("Hexproof" in kr_["eot"]["kw"], "Hexproof bis Zugende", kr_.get("eot"))
code, g, kr_, w_, c_, r_, zn_ = ziel_("Target creature you control gains indestructible until end of turn.", "Return target creature to its owner's hand.")
ck(c_["id"] in Z(g, "hand"), "Unzerstörbarkeit hilft nicht gegen Zurückschicken")
code, g, kr_, w_, c_, r_, zn_ = ziel_("Target creature you control gains protection from the color of your choice until end of turn.", "Destroy target creature.", mana="{W}")
ck("Protection from black" in (kr_.get("eot") or {}).get("kw", []), "Schutz vor der Farbe des Zaubers", kr_.get("eot"))
def hx_(g, kr_, w_, c_):
    kr_["kwg"] = ["Hexproof"]
code, g, kr_, w_, c_, r_, zn_ = ziel_("Draw a card.", "Destroy target creature.", pre=hx_)
ck("Hexproof" in str(r_.get("error")) and w_["id"] in H(g, "hand"), "auf Hexproof darf man nicht zielen", r_.get("error"))
code, g, kr_, w_, c_, r_, zn_ = ziel_("Counter target spell that targets you or a permanent you control.", "Target player discards three cards.", foe_m="{3}{B}", ziel=["p1"])
ck(any("neutralisiert Test Mord 368" in l_[2] for l_ in g["log"]), "Spieler als Ziel (Hindering Light)", [l_[2] for l_ in g["log"][-5:]])
with M.OT_LOCK:
    code, g = setup(["Island"] * 4)
    tc_ = mk_(g, 0, "Test Zauber 368", "Creature — Bear", "{1}{G}", "", "gy", "2/2")
    c_ = mk_(g, 1, "Test Konter 368", "Instant", "{U}", "", "hand")
    def pr_(t_, **kw_):
        cp_ = M.ot_counter_parse(g, 1, c_, t_)
        for k_ in ("wie", "kicked"):
            tc_.pop(k_, None)
        tc_.update(kw_)
        return cp_ and M.ot_counter_fits(g, cp_, tc_)
    for t_, ja_, nein_ in (("Counter target spell cast from a graveyard.", {"wie": {"src": "gy"}}, {"wie": {"src": "hand"}}),
                           ("Counter target spell [that wasn't cast from its owner's hand].", {"wie": {"src": "ex"}}, {"wie": {"src": "hand"}}),
                           ("Counter target spell if it was kicked.", {"kicked": True}, {}),
                           ("Counter target spell if no mana was spent to cast it.", {"wie": {"src": "hand", "mana": 0}}, {"wie": {"src": "hand", "mana": None}}),
                           ("Counter target spell that's the second spell cast this turn.", {"wie": {"src": "hand", "nr": 2}}, {"wie": {"src": "hand", "nr": 1}})):
        ck(pr_(t_, **ja_) is True and pr_(t_, **nein_) is False, "Bedingung: " + t_, (pr_(t_, **ja_), pr_(t_, **nein_)))
    ck(pr_("Counter target creature spell with power or toughness 2 or less.") is True and pr_("Counter target creature spell with power or toughness 1 or less.") is False, "Stern Scolding: Stärke oder Widerstand")
    ck(pr_("Counter target spell if its controller is poisoned.") is False, "Corrupted Resolve ohne Gift")
    g["seats"][0]["poison"] = 1
    ck(pr_("Counter target spell if its controller is poisoned.") is True, "Corrupted Resolve mit Gift")
    ck(pr_("Counter target spell if its mana value is less than or equal to the greatest mana value among permanents you control.") is False, "Dispersal Shield: nur Länder")
    mk_(g, 1, "Test Grüner 368", "Creature — Elf", "{1}{G}", "", "bf", "1/1")
    ck(pr_("Counter target spell if its mana value is less than or equal to the greatest mana value among permanents you control.") is True, "Dispersal Shield: Manawert 2 reicht")
    ck(pr_("Counter target spell if it shares a color with a creature you control.") is True, "Jaded Response: gemeinsame Farbe")
    ck(pr_("Counter target spell if you control more creatures than that spell's controller.") is True, "Unified Will: mehr Kreaturen")


# ---- Version 367: wiederholte Kopien behalten den eigenen Namen (Irma, Part-Time Mutant)
code, g = setup([])
ir_ = mk_(g, 1, "Test Irma 367", "Legendary Creature — Mutant", "{1}{U}", "At the beginning of combat on your turn, Test Irma 367 becomes a copy of up to one other target creature you control, except her name is Test Irma 367 and she has this ability. Then put a +1/+1 counter on her.", "bf", "1/1")
k1_ = mk_(g, 1, "Test Vorbild A367", "Creature — Turtle", "{4}{U}", "Flying", "bf", "5/5")
k2_ = mk_(g, 1, "Test Vorbild B367", "Creature — Turtle", "{4}{G}", "Trample", "bf", "6/6")
with M.OT_LOCK:
    ex_ = "her name is Test Irma 367 and she has this ability"
    ok1_ = M.ot_ev_become(g, 1, ir_, k1_, ex_, False, "Test")
    n1_ = ir_["n"]
    ok2_ = M.ot_ev_become(g, 1, ir_, k2_, ex_, False, "Test")
    tx_ = M.ot_botx(g, [ir_["n"]])[ir_["n"]]["text"]
    ck(ok1_ and n1_ == "Test Irma 367 (Kopie von Test Vorbild A367)", "erste Kopie: Name", n1_)
    ck(ok2_ and ir_["n"] == "Test Irma 367 (Kopie von Test Vorbild B367)", "zweite Kopie: nur das neue Vorbild im Namen", ir_["n"])
    ck("Trample" in tx_ and "Flying" not in tx_ and tx_.count("becomes a copy") == 1, "zweite Kopie: Fähigkeiten des alten Vorbilds sind weg", tx_)
    ck(M.ot_bot_pt(g, ir_) == (6, 6), "zweite Kopie: Stärke 6/6", M.ot_bot_pt(g, ir_))
    M.ot_ev_formoff(ir_)
    ck(ir_["n"] == "Test Irma 367", "Rückverwandlung: wieder sie selbst", ir_["n"])


# ---- Version 366: englische Muster setzen die Werte ein (keine Platzhalter wie <n>)
rx_en = [l_.split("\t") for l_ in open(os.path.join(ROOT, "i18n", "rx.tsv"), encoding="utf-8").read().split("\n") if "\t" in l_]
ph_ = [x_[1] for x_ in rx_en if re.search(r"<[a-z]>", x_[1])]
ck(len(rx_en) > 1000 and not ph_, "englische Muster ohne Platzhalter", ph_[:3])
gr_ = [x_[1] for x_ in rx_en if max([int(n_) for n_ in re.findall(r"[$]([0-9])", x_[1])] + [0]) > re.compile(x_[0]).groups]
ck(not gr_, "englische Muster nutzen nur vorhandene Gruppen", gr_[:3])
def en_(t_):
    for k_, v_ in rx_en:
        m_ = re.search(k_, t_)
        if m_:
            return re.sub(r"[$]([0-9])", lambda x_: m_.group(int(x_.group(1))), v_)
ck(en_("{3} zahlen") == "pay {3}" and en_("✪ Anna: 2 Erfahrungsmarken.") == "✪ Anna: 2 experience counters.", "Beispiele auf Englisch", (en_("{3} zahlen"), en_("✪ Anna: 2 Erfahrungsmarken.")))


# ---- Version 365: erst sterben, dann Auslöser des Kampfschadens
def kampf_(text_, pt_, kw_=""):
    code, g = setup([])
    g["active"], g["phase"] = 0, "combat"
    an_ = mk_(g, 0, "Test Angreifer 365", "Creature — Orc", "{R}", "", "bf", "3/3"); an_["etb"] = -9
    bl_ = mk_(g, 1, "Test Held 365" + pt_ + kw_, "Creature — Human", "{W}", (kw_ + "\n" if kw_ else "") + text_, "bf", pt_); bl_["etb"] = -9
    l_ = g["seats"][0]["life"]
    g["seq"] = g.get("seq", 0)
    p_ = {"id": 9001, "kind": "attack", "state": "blocked", "from": 0, "to": 1, "atk": [{"id": an_["id"], "n": an_["n"], "p": 3}], "pairs": {an_["id"]: bl_["id"]}, "blocked": [an_["id"]], "ver": g["ver"], "btn": g["tn"], "answers": {}}
    g.setdefault("prompts", []).append(p_)
    r_ = act(code, "combat", pid=9001)
    return g, bl_, l_, r_
g, bl_, l_, r_ = kampf_("Whenever this creature is dealt damage, put that many +1/+1 counters on it.", "2/3")
ck(bl_["id"] in Z(g, "gy") and bl_["id"] not in Z(g, "bf"), "tödlicher Schaden: Kreatur stirbt vor ihrer Marke", (r_.get("error"), [l_x[2] for l_x in g["log"][-4:]]))
g, bl_, l_, r_ = kampf_("Whenever this creature is dealt damage, put that many +1/+1 counters on it.", "2/4")
ck(bl_["id"] in Z(g, "bf") and bl_["cnt"] == 3, "überlebt sie, bekommt sie drei Marken", bl_["cnt"])
g, bl_, l_, r_ = kampf_("", "2/2", "Indestructible")
ck(bl_["id"] in Z(g, "bf"), "unzerstörbar: bleibt liegen")
code, g = setup([])
c_ = mk_(g, 1, "Test Spruch 365", "Instant", "{3}{U}", "", "hand")
with M.OT_LOCK:
    ck(not M.ot_bot_fx_plan(g, 1, c_, "Move all counters from target nonland permanent you control onto another target nonland permanent you control.", {}), "ohne Marken: Spruch lohnt nicht")
    y1_ = mk_(g, 1, "Test Ork 365", "Creature — Orc", "{R}", "", "bf", "2/2"); y1_["cnt"] = 2
    ck(not M.ot_bot_fx_plan(g, 1, c_, "Move all counters from target nonland permanent you control onto another target nonland permanent you control.", {}), "nur eine Karte: lohnt nicht")
    mk_(g, 1, "Test Elf 365", "Creature — Elf", "{G}", "", "bf", "1/1")
    ck(M.ot_bot_fx_plan(g, 1, c_, "Move all counters from target nonland permanent you control onto another target nonland permanent you control.", {}), "mit Quelle und Ziel: wirken")


# ---- Version 364: Gegenzauber mit X und Zusatzkosten, Zählungen an Ausrüstungen
code, g = setup(["Island"] * 5)
def st_(n_, typ_, m_):
    y_ = mk_(g, 0, n_, typ_, m_, "", "hand")
    g["seats"][0]["z"]["hand"].remove(y_["id"]); g["seats"][0]["z"].setdefault("st", []).append(y_["id"])
    g.setdefault("stack", []).append(y_["id"])
    y_["dest"] = "gy" if "Instant" in typ_ or "Sorcery" in typ_ else "bf"
    return y_
g["active"] = 0
z1_ = st_("Test Hexerei 364", "Sorcery", "{4}{R}")
new(g, 0, "Mountain", "bf"); new(g, 0, "Mountain", "bf")
sy_ = mk_(g, 1, "Test Synkope 364", "Instant", "{X}{U}", "Counter target spell unless its controller pays {X}. If that spell is countered this way, exile it instead of putting it into its owner's graveyard.", "hand")
with M.OT_LOCK:
    sr_ = M.ot_bot_counter2(g, 1, z1_)
ck(sr_ and sr_[0] == "play" and sy_["xv"] == 3 and len(sr_[1]["pay"]) == 4, "X ist eins mehr als das offene Mana", (sr_, sy_.get("xv")))
sy_["xv"] = 3
with M.OT_LOCK:
    cp_ = M.ot_counter_parse(g, 1, sy_, "Counter target spell unless its controller pays {X}. If that spell is countered this way, exile it instead of putting it into its owner's graveyard.")
    ck(cp_ and M.ot_counter_preis(g, 1, sy_, cp_) == 3 and cp_["weg"] == "ex", "X wird eingesetzt", cp_)
    c_ = mk_(g, 1, "Test Entzug 364", "Instant", "{U}{U}", "", "gy")
    cp_ = M.ot_counter_parse(g, 1, c_, "As an additional cost to cast this spell, return a land you control to its owner's hand.\nCounter target spell.")
    ck(cp_ and cp_["zk"] == "return a land you control to its owner's hand" and M.ot_ev_kosten(g, 1, cp_["zk"], False), "Zusatzkosten erkannt", cp_)
    h_ = len(Z(g, "hand"))
    M.ot_ev_kosten(g, 1, cp_["zk"])
    ck(len(Z(g, "hand")) == h_ + 1, "Land auf die Hand zurück")
    cp_ = M.ot_counter_parse(g, 1, c_, "As an additional cost to cast this spell, tap an untapped artifact you control or pay {1}.\nCounter target spell.")
    ck(cp_ and cp_["mehr"] == 1 and not cp_["zk"], "stattdessen {1} zahlen", cp_)
    cp_ = M.ot_counter_parse(g, 1, c_, "Refuse deals damage to target spell's controller equal to that spell's mana value.")
    l_ = g["seats"][0]["life"]
    M.ot_counter_tun(g, 1, c_, z1_["id"], cp_)
    ck(g["seats"][0]["life"] == l_ - 5 and z1_["id"] in g["stack"], "Refuse: Schaden in Höhe des Manawerts, Zauber bleibt", g["seats"][0]["life"] - l_)
    zb_ = mk_(g, 1, "Test Zauberer 364", "Creature — Human Wizard", "{U}", "", "bf", "1/1")
    zb_["etb"] = -5
    ck(M.ot_ev_kosten(g, 1, "tap an untapped Wizard you control", False) and not M.ot_ev_kosten(g, 1, "tap an untapped Goblin you control", False), "Zauberer tappen als Kosten")
    kr_ = mk_(g, 1, "Test Ritter 364", "Creature — Human Knight", "{W}", "", "bf", "2/2")
    fl_ = mk_(g, 1, "Test Flegel 364", "Artifact — Equipment", "{2}", "Equipped creature gets +1/+1 for each color among permanents you control.\nEquip {2}", "bf")
    fl_["att"] = kr_["id"]
    ck(M.ot_bot_pt(g, kr_) == (4, 4), "Ausrüstung zählt Farben (weiß, blau)", M.ot_bot_pt(g, kr_))
    fl2_ = mk_(g, 1, "Test Hammer 364", "Artifact — Equipment", "{2}", "Equipped creature gets +1/+0 for each artifact you control and has vigilance.", "bf")
    fl2_["att"] = kr_["id"]
    ck(M.ot_bot_pt(g, kr_) == (6, 4), "Zusatz „and has …“ stört die Zählung nicht", M.ot_bot_pt(g, kr_))


# ---- Version 363: Schwärme und Endsegment
import time as time_
code, g = setup(["Forest"] * 7)
M.ot_make_token(g, 1, "Test Schwarm 363", "Creature — Insect", "1/1", "G", "Landfall — Whenever a land you control enters, create a 1/1 green Insect creature token. If you control six or more lands, create a token that's a copy of this creature instead.", 3)
wa_ = mk_(g, 1, "Forest", "Basic Land — Forest", "", "", "bf")
t0_ = time_.time()
for _ in range(9):
    ev_(g, code, lambda: M.ot_landfall(g, 1, wa_))
n_ = sum(1 for x in Z(g, "bf") if g["cards"][x]["tok"])
ck(M.OT_TOK_MAX <= n_ <= M.OT_TOK_MAX + 1, "Schwarm wächst bis zur Obergrenze", n_)
ck(time_.time() - t0_ < 12, "Schwarm bleibt schnell", round(time_.time() - t0_, 1))
ck(any("Weitere erzeugt der Tisch" in l_[2] for l_ in g["log"]), "Hinweis auf die Obergrenze")
code, g = setup([])
for k_ in range(7):
    mk_(g, 1, f"Test Handkarte {k_} 363", "Creature — Golem", "{9}{9}", "", "hand", "1/1")
mk_(g, 1, "Test Fieber 363", "Enchantment", "{1}{U}{R}", "At the beginning of each player's end step, that player draws a card.", "bf")
g["phase"] = "main2"; g["seats"][1]["bot_end"] = None
act(code, "dice", sides=2)
ck(len(Z(g, "hand")) <= 7, "im Endsegment erst ziehen, dann auf sieben abwerfen", len(Z(g, "hand")))


# ---- Version 362: Gegenzauber auf bleibenden Karten, Force of Will
code, g = setup([])
def st_(n_, typ_, m_):
    y_ = mk_(g, 0, n_, typ_, m_, "", "hand")
    g["seats"][0]["z"]["hand"].remove(y_["id"]); g["seats"][0]["z"].setdefault("st", []).append(y_["id"])
    g.setdefault("stack", []).append(y_["id"])
    y_["dest"] = "gy" if "Instant" in typ_ or "Sorcery" in typ_ else "bf"
    return y_
def tuz_(schritt_):
    with M.OT_LOCK:
        return M.ot_bot_fx_do(g, 1, schritt_[1])
g["active"] = 0
el_ = mk_(g, 1, "Test Erzfee 362", "Creature — Faerie", "{3}{U}", "Flying\n{U}, Sacrifice this creature: Counter target noncreature spell.", "bf", "2/2")
kr_ = st_("Test Kreaturzauber 362", "Creature — Orc", "{4}{R}")
with M.OT_LOCK:
    ck(M.ot_bot_counter2(g, 1, kr_) is None, "Kreaturzauber ist kein erlaubtes Ziel")
z1_ = st_("Test Hexerei 362", "Sorcery", "{4}{R}")
with M.OT_LOCK:
    ck(M.ot_bot_counter2(g, 1, z1_) is None, "ohne blaues Mana keine Fähigkeit")
is_ = mk_(g, 1, "Island", "Basic Land — Island", "", "", "bf")
with M.OT_LOCK:
    sr_ = M.ot_bot_counter2(g, 1, z1_)
ck(sr_ and sr_[1]["kind"] == "gegen", "Fähigkeit wird gewählt", sr_)
tuz_(sr_)
ck(z1_["id"] in H(g, "gy") and el_["id"] in Z(g, "gy") and is_["tap"], "geopfert, bezahlt, neutralisiert")
fw_ = mk_(g, 1, "Test Willenskraft 362", "Instant", "{3}{U}{U}", "You may pay 1 life and exile a blue card from your hand rather than pay this spell's mana cost.\nCounter target spell.", "hand")
with M.OT_LOCK:
    ck(M.ot_bot_counter2(g, 1, kr_) is None, "ohne zweite blaue Karte kein Tausch")
bl_ = mk_(g, 1, "Test Blaue Karte 362", "Creature — Merfolk", "{U}", "", "hand", "1/1")
l_ = g["seats"][1]["life"]
with M.OT_LOCK:
    sr_ = M.ot_bot_counter2(g, 1, kr_)
ck(sr_ and sr_[1]["kind"] == "pitch", "Karte ins Exil statt Mana", sr_)
tuz_(sr_)
ck(kr_["id"] in H(g, "gy") and bl_["id"] in Z(g, "ex") and fw_["id"] in Z(g, "gy") and g["seats"][1]["life"] == l_ - 1, "Kosten bezahlt und neutralisiert")
z2_ = st_("Test Hexerei 2 362", "Sorcery", "{4}{R}")
sn_ = mk_(g, 1, "Test Schlange 362", "Creature — Snake", "{G}", "", "bf", "2/2")
ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, sn_, "Counter target spell. Put X +1/+1 counters on this creature, where X is that spell's mana value.", {}) or []])
ck(z2_["id"] in H(g, "gy") and sn_["cnt"] == 5, "Auslöser beim Eintreffen neutralisiert und zählt den Manawert", sn_["cnt"])
c_ = mk_(g, 1, "Test Hochmut 362", "Instant", "{1}{U}", "", "gy")
with M.OT_LOCK:
    cp_ = M.ot_counter_parse(g, 1, c_, "Counter target spell unless its controller pays {1}. If you control a creature with flying, counter that spell unless its controller pays {4} instead.")
    p1_ = M.ot_counter_preis(g, 1, c_, cp_)
mk_(g, 1, "Test Falke 362", "Creature — Bird", "{U}", "Flying", "bf", "1/1")
with M.OT_LOCK:
    ck((p1_, M.ot_counter_preis(g, 1, c_, cp_)) == (1, 4), "Bedingung erhöht den Preis", (p1_, M.ot_counter_preis(g, 1, c_, cp_)))


# ---- Version 361: Gegenzauber allgemein
code, g = setup([])
def pa_(t_, n_="Test Gegenzauber 361"):
    c_ = mk_(g, 1, n_, "Instant", "{1}{U}", t_, "hand")
    with M.OT_LOCK:
        return M.ot_counter_parse(g, 1, c_, t_)
def st_(n_, typ_, m_):
    y_ = mk_(g, 0, n_, typ_, m_, "", "hand")
    g["seats"][0]["z"]["hand"].remove(y_["id"]); g["seats"][0]["z"].setdefault("st", []).append(y_["id"])
    g.setdefault("stack", []).append(y_["id"])
    y_["dest"] = "gy" if "Instant" in typ_ or "Sorcery" in typ_ else "bf"
    return y_
rot_, blau_ = st_("Test Roter 361", "Creature — Orc", "{3}{R}"), st_("Test Blauer 361", "Instant", "{3}{U}")
cp_ = pa_("Counter target red or green spell.")
ck(cp_ and M.ot_counter_fits(g, cp_, rot_) and not M.ot_counter_fits(g, cp_, blau_), "Farbe des Zaubers zählt")
cp_ = pa_("Counter target nonblue spell.")
ck(cp_ and M.ot_counter_fits(g, cp_, rot_) and not M.ot_counter_fits(g, cp_, blau_), "nonblue")
cp_ = pa_("Counter target creature or enchantment spell. If that spell is countered this way, exile it instead of putting it into its owner's graveyard.")
ck(cp_ and cp_["weg"] == "ex" and M.ot_counter_fits(g, cp_, rot_), "Exil statt Friedhof erkannt", cp_)
cp_ = pa_("Counter target spell that targets a permanent you control.")
ck(cp_ and not M.ot_counter_fits(g, cp_, rot_), "Ziel des Zaubers unbekannt: nicht spielen")
ck(pa_("Counter target spell. Frobnicate it.") is None, "unbekannter Zusatz: nicht spielen")
c_ = mk_(g, 1, "Test Lapsus 361", "Instant", "{1}{U}", "", "gy")
l_ = g["seats"][0]["life"]
with M.OT_LOCK:
    M.ot_counter_tun(g, 1, c_, blau_["id"], pa_("Counter target spell. If that spell is countered this way, put it on top of its owner's library instead of into that player's graveyard. Its controller loses 3 life and you gain 3 life.") if False else M.ot_counter_parse(g, 1, c_, "Counter target spell. If that spell is countered this way, put it on top of its owner's library instead of into that player's graveyard. Its controller loses 3 life and you gain 3 life."))
ck(H(g, "lib")[-1:] == [blau_["id"]] and g["seats"][0]["life"] == l_ - 3, "oben auf die Bibliothek, 3 Leben weg", (H(g, "lib")[-1:], g["seats"][0]["life"] - l_))
with M.OT_LOCK:
    M.ot_counter_tun(g, 1, c_, rot_["id"], M.ot_counter_parse(g, 1, c_, "Counter target spell unless its controller pays {3}."))
p_ = g["prompts"][-1]
ck(p_["kind"] == "choice" and p_["to"] == 0 and rot_["id"] in g["stack"], "Mitspieler wird nach {3} gefragt", p_)
r_ = act(code, "resolve", id=rot_["id"])
ck("error" in r_ and rot_["id"] in g["stack"], "Auflösen erst nach der Antwort", r_.get("error"))
act(code, "answer", pid=p_["id"], w=1)
ck(rot_["id"] in H(g, "gy") and rot_["id"] not in g["stack"], "nicht bezahlt: neutralisiert")
ck((M.ot_counter_parse(g, 1, c_, "Counter all other spells.") or {}).get("alle"), "alle anderen Zauber")


# ---- Version 360: Sprüche mit den Regeln der Auslöser
code, g = setup([])
def sp_(name_, text_, typ_="Sorcery"):
    y_ = mk_(g, 1, name_, typ_, "{2}", text_, "hand")
    with M.OT_LOCK:
        r_ = M.ot_bot_fx_plan(g, 1, y_, text_)
    if r_:
        ev_(g, code, lambda: [s_() for s_ in r_])
    return r_
for i_ in range(14):
    mk_(g, 1, f"Test Vorrat 360 {i_}", "Creature — Elf", "{2}{G}", "", "lib", "1/1")
z_ = mk_(g, 1, "Test Zeitkarte 360", "Creature — Wizard", "{5}{U}", "", "ex", "5/5")
z_["nc"] = {"time": 3}
h_ = len(Z(g, "hand"))
ck(sp_("Test Zeitreise 360", "Time travel.\nDraw a card.") and z_["nc"]["time"] == 2, "Zeitreise nimmt eine Marke von der suspendierten Karte", z_["nc"])
x_ = mk_(g, 0, "Test Riese V360", "Creature — Giant", "{6}", "", "bf", "8/8")
ck(sp_("Test Umwandlung 360", "Turn target creature face down. It's a 2/2 Cyberman artifact creature.") and M.ot_bot_pt(g, x_) == (2, 2), "Kreatur wird verdeckt", M.ot_bot_pt(g, x_))
h_ = len(Z(g, "hand"))
ck(sp_("Test Einblick 360", "Reveal the top ten cards of your library. Starting with the next opponent in turn order, each opponent chooses a different nonland card from among them. Put the chosen cards into your hand and the rest on the bottom of your library in a random order.") is not None and len(Z(g, "hand")) == h_ + 2, "Gegner wählen eine Karte", len(Z(g, "hand")) - h_)
ck(sp_("Test Unsinn 360", "Frobnicate target creature. Draw a card.") is None, "unbekannter Satz: weiterhin nicht spielen")
ck(sp_("Test Unsinn 360 b", "As an additional cost to cast this spell, frobnicate. Draw a card.") is None, "unbekannte Zusatzkosten: nicht spielen")


# ---- Version 359: verzögerte Auslöser, Einzelfälle
code, g = setup([])
q_ = mk_(g, 1, "Test Merker", "Creature — Human", "{U}", "", "bf", "2/2")
b_ = mk_(g, 1, "Test Freund V359", "Creature — Elf", "{G}", "", "bf", "3/3")
x_ = mk_(g, 0, "Test Feind V359", "Creature — Orc", "{B}", "", "bf", "6/6")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("Whenever a creature dies this turn, you gain 2 life.")
l_ = g["seats"][1]["life"]
ck(len(g.get("evtmp") or []) == 1, "Auslöser bis Zugende gemerkt")
ev_(g, code, lambda: M.ot_sac(g, 1, b_, "Test"))
ck(g["seats"][1]["life"] == l_ + 2, "verzögerter Auslöser wirkt", g["seats"][1]["life"] - l_)
g["tn"] = g.get("tn", 0) + 1
b2_ = mk_(g, 1, "Test Freund 2 V359", "Creature — Elf", "{G}", "", "bf", "1/1")
l_ = g["seats"][1]["life"]
ev_(g, code, lambda: M.ot_sac(g, 1, b2_, "Test"))
ck(g["seats"][1]["life"] == l_, "im nächsten Zug nicht mehr")
q_["nc"], q_["tap"] = {"time": 1}, True
tu_("Untap each permanent you control with a counter on it.")
ck(not q_["tap"], "Karten mit Marken enttappt")
tu_("This creature gains trample, haste, and annihilator 1 until end of turn.")
ck(M.ot_bot_has(g, q_, "Trample") and "Annihilator 1" in (q_.get("eot") or {}).get("kw", []), "gemischte Schlüsselwort-Liste", q_.get("eot"))
tu_("Exchange control of target creature you control and target creature an opponent controls.")
ck(x_["o"] == 1 and q_["o"] == 0, "Kontrolle getauscht", (x_["o"], q_["o"]))


# ---- Version 358: eigener Name im Satz, X beim Eintreffen, Zusatzmana
code, g = setup([])
q_ = mk_(g, 1, "Traxxos, Prüfstein", "Legendary Creature — Golem", "{4}", "", "bf", "3/3")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
q_["tap"] = True
tu_("Untap Traxxos.")
ck(not q_["tap"], "Kurzname wird erkannt")
n_ = len(Z(g, "bf"))
tu_("Create X 1/1 colorless Hero creature tokens.")
ck(len(Z(g, "bf")) == n_, "X ohne Wert ist 0")
q_["xv"] = 3
tu_("Create X 1/1 colorless Hero creature tokens.")
ck(len(Z(g, "bf")) == n_ + 3, "X aus den gezahlten Kosten", len(Z(g, "bf")) - n_)
b_ = mk_(g, 1, "Test Flieger 358", "Creature — Bird", "{U}", "Flying", "bf", "1/1")
tu_("Creatures you control gain first strike until end of turn if a creature you control has first strike. The same is true for flying, deathtouch, and trample.")
ck(M.ot_bot_has(g, q_, "Flying") and not M.ot_bot_has(g, q_, "Trample"), "gleiches gilt für vorhandene Schlüsselwörter")
s1_ = mk_(g, 1, "Swamp", "Basic Land — Swamp", "", "", "bf")
s2_ = mk_(g, 1, "Swamp", "Basic Land — Swamp", "", "", "bf")
with M.OT_LOCK:
    ck(M.ot_bot_pay(g, 1, "{2}{B}") is None, "zwei Sümpfe zahlen keine drei Mana")
mk_(g, 1, "Test Gruftgeist 358", "Creature — Spirit", "{3}{B}", "Whenever you tap a Swamp for mana, add an additional {B}.", "bf", "2/2")
with M.OT_LOCK:
    ck(len(M.ot_bot_pay(g, 1, "{2}{B}") or []) == 2, "Zusatzmana zählt mit", M.ot_bot_pay(g, 1, "{2}{B}"))
    ck(M.ot_bot_pay(g, 1, "{B}{B}{B}") is None, "Zusatzmana nur für allgemeine Kosten")


# ---- Version 357: Sätze für mehrere Spieler, Opfer, Marken entfernen, Wirken aus dem Friedhof
code, g = setup([("Test Berg 357", "Basic Land — Mountain")] if False else [])
q_ = mk_(g, 1, "Test Vielredner", "Creature — Human", "{U}", "", "bf", "2/2")
b_ = mk_(g, 1, "Test Freund V357", "Creature — Elf", "{G}", "", "bf", "3/3")
for i_ in range(3):
    mk_(g, 1, "Mountain", "Basic Land — Mountain", "", "", "bf")
for k_ in (0, 1):
    for i_ in range(12):
        mk_(g, k_, f"Test Vorrat 357 {k_} {i_}", "Creature — Elf", "{2}{G}", "", "lib", "1/1")
x_ = mk_(g, 1, "Test Blitz 357", "Instant", "{R}", "Test Blitz 357 deals 3 damage to any target.", "gy")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
h0_, h1_ = len(H(g, "hand")), len(Z(g, "hand"))
tu_("Draw a card. Each opponent attacking that player does the same.", atkp={"from": 0, "to": 1, "atk": []})
ck((len(H(g, "hand")) - h0_, len(Z(g, "hand")) - h1_) == (1, 1), "Fluch: Angreifer zieht ebenfalls", (len(H(g, "hand")) - h0_, len(Z(g, "hand")) - h1_))
tu_("Exile the top card of your library.")
q_["cnt"] = 3
tu_("Remove two +1/+1 counters from this creature.")
ck(q_["cnt"] == 1, "zwei Marken entfernt", q_["cnt"])
tu_("Sacrifice another creature.")
ck(b_["id"] in Z(g, "gy") and q_["id"] in Z(g, "bf"), "andere Kreatur geopfert")
tu_("Cast target instant or sorcery card from your graveyard.")
ck(sum(g["cards"][y_]["tap"] for y_ in Z(g, "bf") if g["cards"][y_]["n"] == "Mountain") == 1 and x_["id"] in Z(g, "ex"), "Zauber aus dem Friedhof bezahlt und danach im Exil",
   [g["cards"][y_]["tap"] for y_ in Z(g, "bf")])
l0_, l1_ = g["seats"][0]["life"], g["seats"][1]["life"]
tu_("Each player reveals the top card of their library, loses life equal to that card's mana value, then puts it into their hand.")
ck(g["seats"][1]["life"] == l1_ - 3 and g["seats"][0]["life"] == l0_ - 3, "aufgedeckte Karte kostet Leben", (g["seats"][0]["life"] - l0_, g["seats"][1]["life"] - l1_))
tu_("Investigate two times.")
ck(sum("Clue" in g["cards"][y_]["n"] for y_ in Z(g, "bf")) == 2, "zweimal ermitteln")


# ---- Version 356: Spielsteine mit eigenen Fähigkeiten, Rollen
code, g = setup([])
q_ = mk_(g, 1, "Test Tokenmacher", "Creature — Human", "{U}", "", "bf", "2/2")
mk_(g, 1, "Test Artefakt 356", "Artifact", "{1}", "", "bf")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
nx_ = lambda a_: [g["cards"][x_] for x_ in Z(g, "bf") if a_ in g["cards"][x_]["n"]]
tu_('Create a 0/0 colorless Construct artifact creature token with "This token gets +1/+1 for each artifact you control."')
ck(len(nx_("Construct")) == 1 and M.ot_bot_pt(g, nx_("Construct")[0]) == (2, 2), "Konstrukt zählt Artefakte", [(y_["n"], M.ot_bot_pt(g, y_)) for y_ in nx_("Construct")])
tu_('Create two 1/1 red Goblin creature tokens with haste and "When this token dies, draw a card." Draw a card.' if False else 'Create two 1/1 red Goblin creature tokens with haste and "When this token dies, draw a card."')
ck(len(nx_("Goblin")) == 2 and M.ot_bot_has(g, nx_("Goblin")[0], "Haste") and "dies" in g["botx"][nx_("Goblin")[0]["n"]]["text"], "zwei Goblins mit Eile und Text")
tu_('Create a red Artifact token named Feather with "{1}, Sacrifice this token: Draw a card."'.replace("Artifact", "artifact"))
ck(len(nx_("Feather")) == 1 and "Artifact" in nx_("Feather")[0]["t"], "benannter Artefaktstein", [y_["t"] for y_ in nx_("Feather")])
tu_("Create a Monster Role token attached to target creature you control.")
r_ = nx_("Monster")
ck(len(r_) == 1 and r_[0].get("att") in g["cards"], "Rolle an Kreatur")
z_ = g["cards"][r_[0]["att"]]
ck(M.ot_bot_has(g, z_, "Trample"), "Rolle gibt Trampelschaden")
tu_('Each opponent creates a 1/1 red Pirate creature token with "This token can\'t block."')
ck(any("Pirate" in g["cards"][x_]["n"] for x_ in H(g, "bf")), "Gegner bekommt den Spielstein")


# ---- Version 355: weitere Zählungen
code, g = setup([])
q_ = mk_(g, 1, "Test Zählwerk", "Artifact Creature — Elf Construct", "{3}", "", "bf", "2/2")
b_ = mk_(g, 1, "Test Freund V355", "Creature — Elf", "{G}", "", "bf", "4/1")
mk_(g, 1, "Test Zauber 355", "Instant", "{U}", "", "gy")
mk_(g, 0, "Test Zauber 355 b", "Sorcery", "{U}", "", "gy")
q_["nc"] = {"time": 3, "ribbon": 1}
def nu_(t_, **k_):
    with M.OT_LOCK:
        return M.ot_ev_num(g, 1, q_, t_, {"player": 0, "it": b_, "n": 5, **k_})
for t_, r_ in [("the number of time counters on this creature", 3), ("the number of counters on this creature", 4), ("the number of instant and sorcery cards in that player's graveyard", 1),
               ("the amount of damage it dealt to that player", 5), ("the difference between that creature's power and its toughness", 3), ("the power of the creature that died", 4),
               ("the number of other creatures you control that share a creature type with it", 1), ("the number of creatures you control with base power and toughness 2/2", 1),
               ("the number of creatures that player controls", 0), ("the number of Elves you control or the number of artifacts you control, whichever is greater", 2)]:
    ck(nu_(t_) == r_, "Zahl: " + t_, nu_(t_))


# ---- Version 354: weitere Bedingungen
code, g = setup([])
q_ = mk_(g, 1, "Test Bedingungen", "Creature — Human Soldier", "{W}{W}", "", "bf", "2/2")
b_ = mk_(g, 1, "Test Freund V354", "Creature — Elf", "{G/W}", "", "bf", "7/7")
mk_(g, 1, "Test Alte Eule", "Creature — Bird", "{U}", "Flying", "gy", "1/1")
def co_(t_, **k_):
    with M.OT_LOCK:
        return M.ot_ev_cond(g, 1, q_, t_, {"player": 0, "it": b_, **k_})
for t_, r_ in [("that creature has power 7 or greater", True), ("this creature has power 3 or greater", False), ("5 is 3 or more", True), ("it has counters on it", False),
               ("a creature card in your graveyard has flying", True), ("a creature you control has first strike", False), ("an opponent is the monarch", False),
               ("it has greater power than this creature", True), ("its power is greater than each other creature's power", True), ("it isn't a token", True), ("it's white", True),
               ("there are two or more creature cards in your graveyard", False), ("there are one or more creature cards in your graveyard", True), ("that creature is 7/7", True),
               ("you control no Thopters other than this creature", True), ("you control twenty or more artifacts", False), ("you control two or more creatures with different names", True),
               ("you control the creature with the greatest power or tied for the greatest power", True), ("you control that creature", True), ("you have exactly thirteen cards in your hand", False),
               ("your devotion to white and black is three or greater", True), ("your devotion to white and black is four or greater", False), ("the gift was promised", False),
               ("two or more players have lost the game", False), ("that creature is an Elf", True), ("you have the city's blessing", False)]:
    ck(co_(t_) is r_, "Bedingung: " + t_, co_(t_))


# ---- Version 353: Satz für Satz, Angriffspflicht, Marken nach Wahl, Partiegewinn
code, g = setup([])
q_ = mk_(g, 1, "Test Satzbauer", "Creature — Human", "{U}", "", "bf", "2/2")
b_ = mk_(g, 1, "Test Freund V353", "Creature — Elf", "{U}", "", "bf", "3/3")
for i_ in range(12):
    mk_(g, 1, f"Test Vorrat 353 {i_}", "Creature — Elf", "{2}{G}", "", "lib", "1/1")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("Put a +1/+1 counter on each of up to two target creatures.")
ck(q_["cnt"] == 1 and b_["cnt"] == 1, "Marken auf bis zu zwei Kreaturen", (q_["cnt"], b_["cnt"]))
tu_("Put a flying, first strike, or trample counter on target creature you control.")
ck(any(M.ot_bot_has(g, y_, "Flying") for y_ in (q_, b_)), "Marke nach Wahl")
tu_("This creature attacks that player this combat if able.")
ck((q_.get("mussan") or {}).get("k") == 0, "Angriffspflicht gemerkt", q_.get("mussan"))
n_ = len(g["log"])
with M.OT_LOCK:
    M.ot_bot_fx_plan(g, 1, q_, "Choose target creature an opponent controls. Destroy that creature.", {"player": 0, "it": q_})
ck(len(g["log"]) == n_, "Planen schreibt nichts ins Protokoll")
tu_("Put this creature into its owner's library third from the top.")
ck(Z(g, "lib")[-3] == q_["id"], "an dritter Stelle in der Bibliothek")
tu_("You win the game.", b_)
ck(g["seats"][0].get("altlose") or g["status"] != "play", "Partie gewonnen")


# ---- Version 352: Zweige, Münzen, Würfel, Wahl eines Ziels
code, g = setup([])
q_ = mk_(g, 1, "Test Entscheider", "Creature — Human", "{U}", "", "bf", "2/2")
b_ = mk_(g, 1, "Test Freund V352", "Creature — Elf", "{U}", "", "bf", "3/3")
for i_ in range(12):
    mk_(g, 1, f"Test Vorrat 352 {i_}", "Creature — Elf", "{2}{G}", "", "lib", "1/1")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
h_ = len(Z(g, "hand"))
tu_("Exile the top card of your library. If it's a land card, you gain 5 life. Otherwise, draw two cards.")
ck(len(Z(g, "hand")) == h_ + 2 and g["seats"][1]["life"] == 40, "Otherwise-Zweig nach dem Exil", (len(Z(g, "hand")) - h_, g["seats"][1]["life"]))
tu_("Exile the top card of your library. If it's a creature card, you gain 5 life. Otherwise, draw two cards.")
ck(len(Z(g, "hand")) == h_ + 2 and g["seats"][1]["life"] == 45, "If-Zweig nach dem Exil", (len(Z(g, "hand")) - h_, g["seats"][1]["life"]))
tu_("Choose target creature you control. Put two +1/+1 counters on that creature. Draw a card.", None)
ck(b_["cnt"] + q_["cnt"] == 2 and len(Z(g, "hand")) == h_ + 3, "gewähltes Ziel bekommt die Marken", (b_["cnt"], q_["cnt"]))
z_ = M.random.random
M.random.random = lambda: 0.1
tu_("Flip a coin. If you win the flip, you gain 3 life. If you lose the flip, you lose 3 life.")
ck(g["seats"][1]["life"] == 48, "Münzwurf gewonnen", g["seats"][1]["life"])
M.random.random = lambda: 0.9
tu_("Flip a coin. If you win the flip, you gain 3 life. If you lose the flip, you lose 3 life.")
ck(g["seats"][1]["life"] == 45, "Münzwurf verloren", g["seats"][1]["life"])
M.random.random = z_
tu_("Roll a d6. You gain life equal to the result.")
ck(46 <= g["seats"][1]["life"] <= 51, "Würfelergebnis als Zahl", g["seats"][1]["life"])
tu_("Each player loses 2 life.")
ck(g["seats"][0]["life"] == 38, "jeder Spieler verliert Leben", g["seats"][0]["life"])


# ---- Version 351: Dungeons und Initiative
code, g = setup([])
q_ = mk_(g, 1, "Test Abenteurer", "Creature — Human", "{U}", "", "bf", "2/2")
for i_ in range(12):
    mk_(g, 1, "Island" if i_ % 2 else f"Test Vorrat 351 {i_}", "Basic Land — Island" if i_ % 2 else "Creature — Elf", "" if i_ % 2 else "{G}", "", "lib", "" if i_ % 2 else "1/1")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
for t_ in [r_[0] for d_ in M.OT_DUNGEONS.values() for r_ in d_.values()]:
    ck(M.ot_ev_sub(g, 1, q_, t_.rstrip("."), {"player": 0, "probe": True}) is not None, "Raum verstanden: " + t_)
for _ in range(4):
    tu_("Venture into the dungeon.")
s_ = g["seats"][1]
ck(s_["dung"]["r"] == "Tempel von Dumathoin" and s_.get("dungc") == 1, "Dungeon in vier Räumen abgeschlossen", (s_["dung"], s_.get("dungc")))
tu_("Venture into the dungeon.")
ck(s_["dung"]["r"] == "Höhleneingang", "neuer Dungeon beginnt", s_["dung"])
s_["dung"] = None
tu_("You take the initiative.")
ck(g.get("initiative") == 1 and s_["dung"]["n"] == "Unterstadt", "Initiative: in die Unterstadt", (g.get("initiative"), s_["dung"]))


# ---- Version 350: Rückfrage mit Auswahl
code, g = setup([])
q_ = mk_(g, 1, "Test Frager", "Creature — Human", "{U}", "", "bf", "2/2")
for i_ in range(4):
    mk_(g, 1, f"Test Vorrat 350 {i_}", "Creature — Elf", "{G}", "", "lib", "1/1")
for i_ in range(4):
    mk_(g, 0, "Island", "Basic Land — Island", "", "", "bf")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
h_ = len(Z(g, "hand"))
tu_("Draw a card unless that player pays {4}.")
f_ = [p_ for p_ in g["prompts"] if p_["kind"] == "choice"][-1]
ck(f_["to"] == 0 and len(Z(g, "hand")) == h_ and f_["opts"][0] == "Zahlen: {4}", "Mensch wird gefragt", f_["opts"])
act(code, "answer", pid=f_["id"], act="do", w=0)
ck(len(Z(g, "hand")) == h_ and f_["state"] == "done", "bezahlt: keine Karte", f_["state"])
for x_ in H(g, "bf"):
    g["cards"][x_]["tap"] = True
tu_("Draw a card unless that player pays {4}.")
f_ = [p_ for p_ in g["prompts"] if p_["kind"] == "choice"][-1]
r_ = act(code, "answer", pid=f_["id"], act="do", w=0)
ck(f_["state"] == "open", "ohne Mana nicht bezahlbar", f_["state"])
act(code, "answer", pid=f_["id"], act="do", w=1)
ck(len(Z(g, "hand")) == h_ + 1, "nicht bezahlt: Karte gezogen", len(Z(g, "hand")) - h_)
l_ = g["seats"][0]["life"]
tu_("Each opponent faces a villainous choice — That player loses 2 life, or you draw a card.")
f_ = [p_ for p_ in g["prompts"] if p_["kind"] == "choice"][-1]
act(code, "answer", pid=f_["id"], act="do", w=0)
ck(g["seats"][0]["life"] == l_ - 2, "schurkische Wahl", l_ - g["seats"][0]["life"])


# ---- Version 349: Verwandeln, Kopien, Belebung, vorbereitete Zauber
code, g = setup(["Island"] * 6)
q_ = mk_(g, 1, "Test Falter V349 // Test Drache V349", "Creature — Insect // Creature — Dragon", "{U}", "At the beginning of your upkeep, transform this creature." + chr(10) + "//" + chr(10) + "Flying", "bf", "1/1 // 5/5")
b_ = mk_(g, 1, "Test Bruder V349", "Creature — Giant", "{4}{G}", "Trample", "bf", "7/7")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("Transform this creature.")
ck(q_["n"] == "Test Drache V349" and M.ot_bot_pt(g, q_) == (5, 5) and "Dragon" in q_["t"], "auf die Rückseite gedreht", (q_["n"], q_["t"], M.ot_bot_pt(g, q_)))
ev_(g, code, lambda: M.ot_move(g, 1, q_, "bf", "hand"))
ck(q_["n"].startswith("Test Falter") and "orig" not in q_, "auf der Hand wieder die Vorderseite", q_["n"])
k_ = mk_(g, 1, "Test Spiegler V349", "Creature — Shapeshifter", "{U}", "", "bf", "1/1")
tu_("This creature becomes a copy of another target creature you control until end of turn, except it's 1/4 and it has flying.", k_)
ck(M.ot_bot_pt(g, k_) == (1, 4) and "Giant" in k_["t"] and M.ot_bot_has(g, k_, "Flying"), "Kopie mit Ausnahmen", (k_["n"], k_["t"], M.ot_bot_pt(g, k_)))
M.ot_ev_formoff(k_, True)
ck(k_["n"] == "Test Spiegler V349" and M.ot_bot_pt(g, k_) == (1, 1), "am Zugende wieder sie selbst", k_["n"])
a_ = mk_(g, 1, "Test Kessel V349", "Artifact", "{2}", "", "bf")
tu_("Target noncreature artifact you control becomes a 3/3 Construct artifact creature until end of turn.", k_)
ck(M.ot_bot_pt(g, a_) == (3, 3) and "Creature" in a_["t"], "Artefakt belebt", (a_["t"], M.ot_bot_pt(g, a_)))
v_ = mk_(g, 1, "Test Lehrling V349 // Test Einsicht V349", "Creature — Wizard // Sorcery", "{U} // {1}{U}", "Flying" + chr(10) + "//" + chr(10) + "Draw two cards.", "bf", "1/1")
for i_ in range(4):
    mk_(g, 1, f"Test Vorrat 349 {i_}", "Creature — Elf", "{G}", "", "lib", "1/1")
h_ = len(Z(g, "hand"))
tu_("This creature becomes prepared.", v_)
ck(v_.get("prep") is True or len(Z(g, "hand")) == h_ + 2, "vorbereitet")
ev_(g, code, lambda: M.ot_bot_prepared(g, 1))
ck(len(Z(g, "hand")) == h_ + 2 and not v_.get("prep"), "Kopie des vorbereiteten Zaubers gewirkt", len(Z(g, "hand")) - h_)


# ---- Version 348: Zahlen, die erst beim Ausführen feststehen
code, g = setup([])
q_ = mk_(g, 1, "Test Rechner", "Creature — Human", "{U}", "", "bf", "2/2")
for i_ in range(6):
    mk_(g, 1, f"Test Vorrat 348 {i_}", "Creature — Elf", "{2}{G}", "", "lib", "1/1")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("Exile the top three cards of your library. Put a +1/+1 counter on this creature for each card exiled this way.")
ck(q_["cnt"] == 3, "je Karte im Exil eine Marke", q_["cnt"])
l_ = g["seats"][0]["life"]
tu_("Reveal the top card of your library and put that card into your hand. Each opponent loses life equal to that card's mana value.")
ck(g["seats"][0]["life"] == l_ - 3, "Manawert der aufgedeckten Karte", l_ - g["seats"][0]["life"])
g["seats"][1]["exp"] = 2
tu_("Put X +1/+1 counters on this creature, where X is the number of experience counters you have.")
ck(q_["cnt"] == 5, "Erfahrungsmarken zählen", q_["cnt"])


# ---- Version 347: Bedingungen
code, g = setup([])
q_ = mk_(g, 1, "Test Bedinger", "Creature — Human", "{U}", "", "bf", "2/2")
h_ = mk_(g, 0, "Test Feind V347", "Creature — Orc", "{B}", "", "bf", "4/4")
def bd_(c_, it_=None, **k_):
    return M.ot_ev_cond(g, 1, q_, c_, {"player": 0, "it": it_ or q_, **k_})
q_["cnt"] = 3
ck(bd_("this creature has three or more +1/+1 counters on it") is True and bd_("it has no counters on it") is False, "Zahl der Marken")
ck(bd_("its power is 6 or greater") is False and bd_("its power is 4 or greater") is True and bd_("that creature's power is less than this creature's power", h_) is True, "Stärke als Bedingung",
   (bd_("its power is 6 or greater"), bd_("its power is 4 or greater"), bd_("that creature's power is less than this creature's power", h_)))
ck(bd_("you cast it from your hand") is False, "nicht gewirkt")
q_["wz"] = "hand"
ck(bd_("you cast it from your hand") is True and bd_("you didn't cast it from your hand") is False, "aus der Hand gewirkt")
ck(bd_("you control fewer creatures than each opponent") is False and bd_("an opponent controls more lands than you") is False, "Vergleich mit Gegnern")


# ---- Version 346: freiwillige Kosten
code, g = setup(["Swamp"] * 5)
q_ = mk_(g, 1, "Test Zahler", "Creature — Human", "{U}", "", "bf", "2/2")
for i_ in range(12):
    mk_(g, 1, f"Test Vorrat 346 {i_}", "Creature — Elf", "{G}", "", "lib", "1/1")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
h_ = len(Z(g, "hand"))
tu_("You may pay {X}{B}. If you do, draw X cards.")
ck(len(Z(g, "hand")) == h_ + 4 and all(g["cards"][x]["tap"] for x in Z(g, "bf") if x != q_["id"]), "X mit allem übrigen Mana bezahlt", len(Z(g, "hand")) - h_)
l_ = g["seats"][1]["life"]
tu_("You may pay that much life. If you do, draw that many cards.", None, n=3)
ck(g["seats"][1]["life"] == l_ - 3 and len(Z(g, "hand")) == h_ + 7, "Leben in Höhe des Wertes bezahlt", (g["seats"][1]["life"], len(Z(g, "hand"))))
tu_("You may put a land card from your hand onto the battlefield. If you don't, draw a card.")
ck(len(Z(g, "hand")) in (h_ + 6, h_ + 8), "Land legen oder ziehen")
tu_("You may draw a card unless that player pays {4}.")
ck(any(p_["kind"] == "choice" and p_["state"] == "open" for p_ in g["prompts"]), "Mitspieler wird gefragt, ob er zahlt")


# ---- Version 345: Marken verschieben, tappen, abwerfen, opfern
code, g = setup([])
q_ = mk_(g, 1, "Test Tidus", "Creature — Human", "{U}", "", "bf", "2/2")
e_ = mk_(g, 1, "Test Träger V345", "Creature — Elf", "{1}{G}", "", "bf", "1/1")
e_["cnt"] = 3
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("Move any number of +1/+1 counters from other creatures you control onto this creature.")
ck(q_["cnt"] == 3 and e_["cnt"] == 0, "drei Marken verschoben", (q_["cnt"], e_["cnt"]))
for i_ in range(4):
    mk_(g, 1, f"Test Stapel {i_}", "Creature — Elf", "{G}", "", "lib", "1/1")
h_ = len(Z(g, "hand"))
tu_("Discard your hand, then draw that many cards.")
ck(len(Z(g, "hand")) == min(h_, 4) and len(Z(g, "gy")) >= h_, "Hand abgeworfen und neu gezogen", (h_, len(Z(g, "hand"))))
tu_("You may tap an untapped creature you control. If you do, you gain 2 life.")
ck(e_["tap"] and not q_["tap"], "schwächste Kreatur als Kosten getappt")


# ---- Version 344: Blinken, Kopieren, Zusatzkampf
code, g = setup(["Island"] * 3)
q_ = mk_(g, 1, "Test Blinzler", "Creature — Human Wizard", "{U}", "", "bf", "2/2")
e_ = mk_(g, 1, "Test Ankömmling V344", "Creature — Elf", "{1}{G}", "When Test Ankömmling V344 enters, you gain 4 life.", "bf", "1/1")
k_ = mk_(g, 1, "Test Klotz V344", "Creature — Golem", "{6}", "", "bf", "6/6")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
l_ = g["seats"][1]["life"]
tu_("You may exile another target creature you control, then return that card to the battlefield under its owner's control.")
ck(e_["id"] in Z(g, "bf") and e_["etb"] == g["tn"] and k_["etb"] != g["tn"], "Kreatur mit Betreten-Auslöser geblinzelt", (e_["etb"], g["tn"]))
tu_("Exile target creature you control. Return that card to the battlefield under its owner's control at the beginning of the next end step.")
ck(e_["id"] in Z(g, "ex") and any(r_["id"] == e_["id"] for r_ in g["returns"]), "Rückkehr im nächsten Endsegment vorgemerkt")
z_ = mk_(g, 1, "Test Zauber V344", "Instant", "{U}", "You gain 3 life.", "gy")
l_ = g["seats"][1]["life"]
tu_("You may copy that spell. You may choose new targets for the copy.", None, it=z_)
ck(g["seats"][1]["life"] == l_ + 3, "Spruch kopiert", g["seats"][1]["life"] - l_)
g["active"] = 1
q_["tap"] = True
tu_("Untap all creatures you control. After this phase, there is an additional combat phase.")
ck(not q_["tap"] and (g["seats"][1].get("xcombat") or {}).get("n") == 1, "zusätzliche Kampfphase", g["seats"][1].get("xcombat"))


# ---- Version 343: Mitspieler-Sätze, zusammengesetzte Sätze, geopferte Angreifer
code, g = setup([])
q_ = mk_(g, 1, "Test Kor V343", "Creature — Human", "{R}", "Whenever Test Kor V343 attacks, you may sacrifice another creature. If you do, draw a card.", "bf", "4/4")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
for i_ in range(6):
    mk_(g, 1, f"Test Vorrat {i_}", "Creature — Elf", "{G}", "", "lib", "1/1")
    mk_(g, 0, f"Test Vorrat M{i_}", "Creature — Elf", "{G}", "", "lib", "1/1")
a_, b_, l_ = len(Z(g, "hand")), len(g["seats"][0]["z"]["hand"]), g["seats"][0]["life"]
tu_("You and that player each draw two cards.")
ck(len(Z(g, "hand")) == a_ + 2 and len(g["seats"][0]["z"]["hand"]) == b_ + 2, "beide ziehen zwei")
tu_("Defending player mills two cards and loses 3 life.")
ck(g["seats"][0]["life"] == l_ - 3 and len(g["seats"][0]["z"]["gy"]) == 2, "zwei Verben, ein Spieler", (g["seats"][0]["life"], len(g["seats"][0]["z"]["gy"])))
tu_("You may draw a card. If you do, discard a card.")
ck(len(Z(g, "hand")) == a_ + 2 and len(Z(g, "gy")) >= 1, "ziehen und abwerfen")
with M.OT_LOCK:
    t_ = M.ot_make_token(g, 1, "Testling", "Token Creature — Elf", "1/1", "G", "", 1)[0]
    M.ot_attack_triggers(g, 1, {"from": 1, "to": 0, "total": 5, "atk": [{"id": q_["id"], "n": "a", "p": 4, "cmd": False}, {"id": t_["id"], "n": "b", "p": 1, "cmd": False}]})
ck(True, "geopferter Angreifer lässt den Angriff nicht abbrechen")


# ---- Version 342: Schlüsselwortaktionen
code, g = setup(["Swamp", "Swamp"])
q_ = mk_(g, 1, "Test Kundschafter", "Creature — Merfolk Scout", "{U}", "", "bf", "1/1")
h_ = mk_(g, 0, "Test Feind Z", "Creature — Orc", "{B}", "", "bf", "4/4")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
mk_(g, 1, "Test Riff Z", "Land", "", "", "lib")
hd_ = len(Z(g, "hand"))
tu_("This creature explores.")
ck(len(Z(g, "hand")) == hd_ + 1 and not q_["cnt"], "Land erkundet: auf die Hand")
mk_(g, 1, "Test Koloss Z", "Creature — Giant", "{1}{G}", "", "lib", "9/9")
tu_("Each creature you control explores.")
ck(q_["cnt"] == 1, "Nichtland erkundet: Marke", q_["cnt"])
tu_("Suspect target creature an opponent controls.")
ck(h_.get("susp") and M.ot_bot_has(g, h_, "Menace") and h_.get("noblk"), "verdächtigt")
tu_("Manifest dread.")
v_ = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["fd"]]
ck(len(v_) == 1 and tuple(M.ot_bot_pt(g, v_[0])) == (2, 2), "Manifest dread: eine verdeckte 2/2", v_)
tu_("The Ring tempts you.")
ck(g["seats"][1].get("ring") == 1 and sum(bool(g["cards"][x].get("ringb")) for x in Z(g, "bf")) == 1, "Ringträger gewählt")
tu_("Incubate 3.")
with M.OT_LOCK:
    M.ot_bot_incubator(g, 1)
i_ = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"].startswith("Phyrexian")]
ck(len(i_) == 1 and tuple(M.ot_bot_pt(g, i_[0])) == (3, 3), "Incubator verwandelt sich in eine 3/3", i_)


# ---- Version 341: Kontrolle und Anlegen
code, g = setup([])
q_ = mk_(g, 1, "Test Meisterdieb", "Creature — Human Rogue", "{U}", "", "bf", "2/2")
i_ = mk_(g, 0, "Test Kleinod Y", "Artifact", "{4}", "", "bf")
h_ = mk_(g, 0, "Test Feind Y", "Creature — Orc", "{B}", "", "bf", "5/5")
s_1 = mk_(g, 1, "Test Klinge Y", "Artifact — Equipment", "{1}", "Equipped creature gets +1/+1.", "bf")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("Gain control of target artifact for as long as you control this creature.")
ck(i_["o"] == 1 and i_["id"] in Z(g, "bf") and i_["own"] == 0, "Artefakt übernommen")
tu_("Attach this Equipment to target creature you control.", s_1)
ck(s_1.get("att") == q_["id"], "Ausrüstung angelegt", s_1.get("att"))
tu_("Gain control of target creature until end of turn. Untap it. It gains haste until end of turn.")
ck(h_["o"] == 1 and h_.get("back") == 0 and M.ot_bot_has(g, h_, "Haste") and not M.ot_bot_has(g, q_, "Haste"), "Kreatur bis Zugende geliehen", (h_["o"], h_.get("back"), h_.get("eot")))
with M.OT_LOCK:
    M.ot_move(g, 1, q_, "bf", "gy")
ck(i_["o"] == 0 and i_["id"] in g["seats"][0]["z"]["bf"], "Artefakt kehrt zurück, sobald der Dieb geht")


# ---- Version 340: Schaden und Kampf
code, g = setup([])
q_ = mk_(g, 1, "Test Hitzkopf", "Creature — Giant", "{R}", "", "bf", "4/4")
h_ = mk_(g, 0, "Test Feind X", "Creature — Orc", "{B}", "", "bf", "2/2")
x_ = mk_(g, 0, "Test Riese X", "Creature — Giant", "{4}{B}", "", "bf", "3/3")
g["seats"][0]["life"] = 40
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
def ziele_():
    s_ = g["seats"][1]
    r_ = [t_ for x_ in [s_.pop("bot_todo", None), *(s_.pop("bot_todoq", None) or [])] if x_ for t_ in [x_["target"], *x_["rest"]]]
    r_ += [p_["target"] for p_ in g["prompts"] if p_["kind"] == "target" and p_.get("target")]
    g["prompts"] = [p_ for p_ in g["prompts"] if p_["kind"] != "target"]
    return set(r_)
tu_("It deals 5 damage divided as you choose among any number of targets.")
z_ = ziele_()
ck(z_ == {h_["id"], x_["id"]}, "fünf Schaden auf 3/3 und 2/2 verteilt", (z_, h_["id"], x_["id"], g["log"][-4:]))
tu_("This creature deals 2 damage to each creature your opponents control and each opponent.")
w_ = g["seats"][1].pop("bot_wipe", None)
ck(w_ and w_["foes"] and g["seats"][0]["life"] == 38, "Schaden an alle und den Spieler", (w_, g["seats"][0]["life"]))
tu_("This creature fights up to one target creature you don't control.")
z_ = ziele_()
ck(z_ == {x_["id"]} and q_["id"] in Z(g, "bf"), "kämpft gegen den Riesen und überlebt", z_)


# ---- Version 339: Spielermarken
code, g = setup([])
q_ = mk_(g, 1, "Test Dynamo", "Artifact", "{2}", "", "bf")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("You get {E}{E}{E}.")
ck(g["seats"][1].get("energy") == 3, "drei Energie", g["seats"][1].get("energy"))
hd_ = len(Z(g, "hand"))
tu_("You may pay {E}{E}. If you do, draw a card.")
ck(g["seats"][1]["energy"] == 1 and len(Z(g, "hand")) == hd_ + 1, "zwei Energie bezahlt und gezogen", g["seats"][1]["energy"])
ck(not M.ot_bot_fx_plan(g, 1, q_, "You may pay {E}{E}. If you do, draw a card.", {"player": 0, "it": q_}), "zu wenig Energie: nichts")
tu_("That player gets two poison counters.")
tu_("You get an experience counter.")
ck(g["seats"][0]["poison"] == 2 and g["seats"][1].get("exp") == 1, "Gift und Erfahrung", (g["seats"][0]["poison"], g["seats"][1].get("exp")))
act(code, "energy", d=2)
ck(M.OT[code]["seats"][0].get("energy") == 2, "Energie von Hand", M.OT[code]["seats"][0].get("energy"))


# ---- Version 338: aus dem Exil und von der Hand
code, g = setup(["Mountain"] * 4)
q_ = mk_(g, 1, "Test Diebin", "Creature — Human Rogue", "{R}", "", "bf", "2/2")
i_ = mk_(g, 0, "Test Kleinod W", "Artifact", "{2}", "", "lib")
ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, q_, "Exile the top card of that player's library. You may play that card for as long as it remains exiled, and you may spend mana as though it were mana of any color to cast that spell.", {"player": 0, "it": q_}) or [lambda: ck(False, "Satz verstanden")]])
ck(i_["id"] in Z(g, "ex") and i_["imp"]["until"] == "forever" and i_.get("own") == 0 and M.ot_imp_ok(g, 1, i_), "gestohlene Karte darf gespielt werden", i_.get("imp"))
code, g = setup([])
q_ = mk_(g, 1, "Test Lockvogel", "Creature — Human Rogue", "{R}", "", "bf", "2/2")
d_ = mk_(g, 1, "Test Drache W", "Creature — Dragon", "{6}{R}", "", "hand", "6/6")
e_ = mk_(g, 1, "Test Wicht W", "Creature — Goblin", "{R}", "", "hand", "1/1")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("You may put a Goblin permanent card from your hand onto the battlefield.")
ck(e_["id"] in Z(g, "bf") and d_["id"] in Z(g, "hand"), "Kobold von der Hand ins Spiel")
tu_("You may cast a creature spell from your hand without paying its mana cost.")
ck(d_["id"] in Z(g, "bf"), "Drache ohne Manakosten gewirkt")


# ---- Version 337: Bibliothek
code, g = setup([])
q_ = mk_(g, 1, "Test Sucherin", "Creature — Goblin Wizard", "{R}", "", "bf", "2/2")
Z(g, "lib").clear()
ka_ = [mk_(g, 1, f"Test Füllkarte V{i_}", "Sorcery", "{1}{R}", "", "lib") for i_ in range(3)]
gb_ = mk_(g, 1, "Test Kobold V", "Creature — Goblin", "{1}{R}", "", "lib", "2/2")
ar_ = mk_(g, 1, "Test Apparat V", "Artifact", "{3}", "", "lib")
gr_ = mk_(g, 1, "Test Hain V", "Land", "", "", "lib")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("Search your library for an artifact card with mana value 3 or less, reveal that card, put it into your hand, then shuffle.")
ck(ar_["id"] in Z(g, "hand") and len(Z(g, "lib")) == 5, "Artefakt gesucht")
tu_("Reveal cards from the top of your library until you reveal a Goblin card. Put that card onto the battlefield and the rest on the bottom of your library in a random order.")
ck(gb_["id"] in Z(g, "bf") and len(Z(g, "lib")) == 4, "Kobold aufgedeckt und ins Spiel")
with M.OT_LOCK:
    Z(g, "lib").remove(gr_["id"]); Z(g, "lib").append(gr_["id"])
tu_("Reveal the top card of your library. If it's a land card, put it onto the battlefield. Otherwise, put that card into your hand.")
ck(gr_["id"] in Z(g, "bf") and len(Z(g, "lib")) == 3, "oberste Karte ist ein Land und kommt ins Spiel")
tu_("Look at the top two cards of your library. Put one of them into your hand and the other on the bottom of your library.")
ck(len(Z(g, "lib")) == 2 and len(Z(g, "hand")) == 2, "eine auf die Hand, eine nach unten", (len(Z(g, "lib")), len(Z(g, "hand"))))


# ---- Version 336: Exil, bis die Karte geht
code, g = setup([])
q_ = mk_(g, 1, "Test Verbanner", "Creature — Human Cleric", "{W}", "When this creature enters, exile target creature an opponent controls until this creature leaves the battlefield.", "bf", "2/2")
h_ = mk_(g, 0, "Test Opfer U", "Creature — Orc", "{B}", "", "bf", "4/4")
r_ = mk_(g, 1, "Test Ring U", "Enchantment", "{W}", "When this enchantment enters, exile another target nonland permanent." + chr(10) + "When this enchantment leaves the battlefield, return the exiled card to the battlefield under its owner's control.", "bf")
i_ = mk_(g, 0, "Test Stein U", "Artifact", "{4}", "", "bf")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
def weg_():
    with M.OT_LOCK:
        for x_ in (g["seats"][1].pop("bot_todo", None), *(g["seats"][1].pop("bot_todoq", None) or [])):
            for t_ in [x_["target"], *x_["rest"]] if x_ else []:
                y_ = g["cards"][t_]
                if t_ in g["seats"][y_["o"]]["z"]["bf"]:
                    M.ot_move(g, y_["o"], y_, "bf", "ex")
        g["prompts"] = []
tu_("Exile target creature an opponent controls until this creature leaves the battlefield.")
ck(g["exl"][str(q_["id"])] == {"ids": [h_["id"]], "auto": True}, "Bindung gemerkt", g.get("exl"))
if h_["id"] in g["seats"][0]["z"]["bf"]:
    with M.OT_LOCK:
        M.ot_move(g, 0, h_, "bf", "ex")
weg_()
with M.OT_LOCK:
    M.ot_move(g, 1, q_, "bf", "gy")
ck(h_["id"] in g["seats"][0]["z"]["bf"], "Opfer kehrt zurück, sobald der Verbanner geht")
with M.OT_LOCK:
    g["seats"][1]["bot_todo"] = None
    M.ot_bot_effect(g, 1, r_, "Exile another target nonland permanent.", {"player": 0})
l_ = g["exl"].get(str(r_["id"])) or {}
ck(l_.get("auto") is False and len(l_.get("ids", [])) == 1, "Ring merkt sich die Karte", l_)


# ---- Version 335: Friedhof
code, g = setup([])
q_ = mk_(g, 1, "Test Totenruferin", "Creature — Human Cleric", "{B}", "", "bf", "2/2")
a_ = mk_(g, 1, "Test Gebein", "Creature — Skeleton", "{1}{B}", "", "gy", "2/1")
b_ = mk_(g, 1, "Test Gigant T", "Creature — Giant", "{5}{B}", "", "gy", "6/6")
e_ = mk_(g, 1, "Test Trank", "Artifact", "{2}", "", "gy")
f_ = mk_(g, 0, "Test Feind T", "Creature — Orc", "{3}{B}", "", "gy", "5/5")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("Return up to two target creature cards with power 2 or less from your graveyard to the battlefield.")
ck(a_["id"] in Z(g, "bf") and b_["id"] in Z(g, "gy"), "nur die kleine Kreatur zurück")
tu_("Put target creature card from an opponent's graveyard onto the battlefield under your control.")
ck(f_["id"] in Z(g, "bf") and f_["o"] == 1 and f_.get("own") == 0, "Kreatur des Gegners wiederbelebt", (f_["o"], f_.get("own")))
tu_("Return another target artifact card from your graveyard to your hand.")
ck(e_["id"] in Z(g, "hand"), "Artefakt auf die Hand")
tu_("Return that card to the battlefield under your control at the beginning of the next end step.", it=b_)
ck(b_["id"] in Z(g, "gy") and len(g.get("returns", [])) == 1, "Rückkehr vorgemerkt")
with M.OT_LOCK:
    M.ot_end_step(g)
ck(b_["id"] in Z(g, "bf"), "zum Endsegment zurück")
tu_("Exile target creature.") if False else None
h_ = mk_(g, 0, "Test Rest", "Sorcery", "{B}", "", "gy")
tu_("Exile target opponent's graveyard.")
ck(not g["seats"][0]["z"]["gy"], "Friedhof des Gegners im Exil")


# ---- Version 334: Kopien als Spielstein
code, g = setup([])
q_ = mk_(g, 1, "Test Spiegelmeister", "Legendary Creature — Human Wizard", "{U}", "", "bf", "2/2")
b_ = mk_(g, 1, "Test Greif Q", "Creature — Griffin", "{W}", "Flying", "bf", "3/3")
h_ = mk_(g, 0, "Test Drache Q", "Creature — Dragon", "{R}", "Flying", "bf", "6/6")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tk_ = lambda: [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["tok"]]
tu_("Create a token that's a copy of this creature, except it isn't legendary.")
ck(len(tk_()) == 1 and tk_()[0]["n"] == q_["n"] and "Legendary" not in tk_()[0]["t"], "Kopie ohne legendär", tk_())
tu_("Create a token that's a copy of another target creature you control. That token gains haste. Sacrifice it at the beginning of the next end step.")
k_ = tk_()[-1]
ck(k_["n"] == "Test Greif Q" and M.ot_bot_has(g, k_, "Haste") and k_.get("exend") == "sac" and not b_.get("exend"), "Kopie mit Eile, am Ende geopfert", k_)
tu_("Create a token that's a copy of that creature, except it's 1/1 and it's a Spirit in addition to its other types.", it=h_)
k_ = tk_()[-1]
ck(tuple(M.ot_bot_pt(g, k_)) == (1, 1) and "Spirit" in k_["t"] and M.ot_bot_has(g, k_, "Flying"), "Drachenkopie als 1/1-Geist mit Flugfähigkeit", (M.ot_bot_pt(g, k_), k_["t"]))


# ---- Version 333: Spielsteine
code, g = setup([])
q_ = mk_(g, 1, "Test Präger", "Creature — Human", "{W}", "", "bf", "2/2")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
nam_ = lambda k_: sorted(g["cards"][x]["n"] for x in g["seats"][k_]["z"]["bf"] if g["cards"][x]["tok"])
tu_("Create a 1/1 white Cat creature token with lifelink, a 1/1 white Bird creature token with flying, and a 2/4 white Ox creature token.")
ck(nam_(1) == ["Bird 1/1", "Cat 1/1", "Ox 2/4"], "drei verschiedene Spielsteine", nam_(1))
ck(any(g["cards"][x]["n"] == "Bird 1/1" and M.ot_bot_has(g, g["cards"][x], "Flying") for x in Z(g, "bf")), "Vogel fliegt")
tu_("Create Ragavan, a legendary 2/1 red Monkey creature token. Exile that token at the beginning of the next end step.")
r_ = next((g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"] == "Ragavan 2/1"), {})
ck("Legendary" in r_.get("t", "") and r_.get("exend") is True and not q_.get("exend"), "Ragavan geht am Ende ins Exil", r_)
tu_("Target opponent creates two 2/2 green Centaur creature tokens with protection from black.")
ck(nam_(0) == ["Centaur 2/2", "Centaur 2/2"], "Gegner erhält zwei Zentauren", nam_(0))
at_ = [{"id": q_["id"], "n": q_["n"], "p": 2, "cmd": False}]
M.ot_prompt(g, kind="attack", **{"from": 1}, to=0, atk=at_, total=2, pw=None, pwn=None)
tu_("Create two 1/1 white Soldier creature tokens that are tapped and attacking.")
pr_ = [p_ for p_ in g["prompts"] if p_["kind"] == "attack"][-1]
ck(len(pr_["atk"]) == 3 and all(g["cards"][x["id"]]["tap"] for x in pr_["atk"][1:]), "zwei Soldaten greifen mit an", pr_["atk"])


# ---- Version 332: Marken aller Art
code, g = setup([])
q_ = mk_(g, 1, "Test Gärtnerin", "Creature — Human Druid", "{G}", "", "bf", "2/2")
b_ = mk_(g, 1, "Test Schaf", "Creature — Sheep", "{W}", "", "bf", "1/1")
h_ = mk_(g, 0, "Test Feind S", "Creature — Orc", "{B}", "", "bf", "2/2")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("Bolster 2.")
ck(b_["cnt"] == 2 and q_["cnt"] == 0, "Bolster: kleinste Widerstandskraft", (b_["cnt"], q_["cnt"]))
tu_("Support 2.")
ck(b_["cnt"] == 3, "Support: andere Zielkreatur", b_["cnt"])
tu_("Double the number of +1/+1 counters on each creature you control.")
ck(b_["cnt"] == 6 and q_["cnt"] == 0, "verdoppelt", b_["cnt"])
tu_("Put a flying counter on target non-Human creature you control.")
ck(M.ot_bot_has(g, b_, "Flying") and not M.ot_bot_has(g, q_, "Flying"), "Flugmarke auf Nichtmenschen")
tu_("Put a -1/-1 counter on each creature your opponents control.")
ck(h_["cnt"] == -1 and b_["cnt"] == 6, "-1/-1 nur bei Gegnern", h_["cnt"])
tu_("Put a stun counter on target creature an opponent controls.")
ck(h_.get("nountap") == 1, "Betäubungsmarke")


# ---- Version 331: Gruppen tappen, zerstören, reizen, phasen
code, g = setup([])
q_ = mk_(g, 1, "Test Zauberin", "Creature — Human Wizard", "{U}", "", "bf", "2/2")
b_ = mk_(g, 1, "Test Samurai", "Creature — Human Samurai", "{R}", "", "bf", "3/3")
h_ = mk_(g, 0, "Test Feind R", "Creature — Orc", "{B}", "", "bf", "1/1")
x_ = mk_(g, 0, "Test Riese R", "Creature — Giant", "{B}", "", "bf", "4/4")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
tu_("Tap up to two target creatures.")
ck(h_["tap"] and x_["tap"] and not b_["tap"], "zwei gegnerische Kreaturen getappt")
tu_("Those creatures don't untap during their controller's next untap step.", grp_ids=[h_["id"], x_["id"]])
ck(h_.get("nountap") and x_.get("nountap"), "bleiben getappt")
b_["tap"] = q_["tap"] = True
tu_("Untap it and all Samurai you control.") if False else tu_("Untap all Samurai you control.")
ck(not b_["tap"] and q_["tap"], "nur Samurai enttappt")
tu_("Goad each creature that player controls.")
ck(h_.get("goad") == [1] and x_.get("goad") == [1], "alle Kreaturen des Spielers gereizt", (h_.get("goad"), x_.get("goad")))
tu_("Destroy all tapped creatures your opponents control.")
td_ = [g["seats"][1].get("bot_todo") or {}] + [p_ for p_ in g["prompts"] if p_["kind"] == "target"]
ck({h_["id"], x_["id"]} <= set(re.findall(r"[0-9]+", str(td_))), "getappte Kreaturen der Gegner werden zerstört", td_)
tu_("This creature phases out.")
ck(q_.get("phased") and q_["id"] in Z(g, "ex"), "phast aus")


# ---- Version 330: Gruppen und Ziele verstärken
code, g = setup([])
q_ = mk_(g, 1, "Test Feldherr", "Creature — Human Warrior", "{R}", "", "bf", "2/2")
b_ = mk_(g, 1, "Test Klingone", "Creature — Klingon", "{R}", "", "bf", "3/3")
h_ = mk_(g, 0, "Test Feind Q", "Creature — Orc", "{B}", "", "bf", "1/1")
x_ = mk_(g, 0, "Test Riese Q", "Creature — Giant", "{B}", "", "bf", "4/4")
def tu_(t_, c_=None, **k_):
    c_ = c_ or q_
    ev_(g, code, lambda: [s_() for s_ in M.ot_bot_fx_plan(g, 1, c_, t_, {"player": 0, "it": c_, **k_}) or [lambda: ck(False, "Satz verstanden: " + t_)]])
pt_ = lambda y_: tuple(M.ot_bot_pt(g, y_))
tu_("Klingons and Warriors you control get +1/+1 and gain trample until end of turn.")
ck(pt_(q_) == (3, 3) and pt_(b_) == (4, 4) and M.ot_bot_has(g, b_, "Trample") and pt_(h_) == (1, 1), "zwei Typen verstärkt", (pt_(q_), pt_(b_), pt_(h_)))
tu_("Another target creature you control gains flying until end of turn.")
ck(M.ot_bot_has(g, b_, "Flying") and not M.ot_bot_has(g, q_, "Flying"), "eine andere Kreatur fliegt")
tu_("Double the power and toughness of each creature you control until end of turn.")
ck(pt_(q_) == (6, 6) and pt_(b_) == (8, 8), "Stärke und Widerstandskraft verdoppelt", (pt_(q_), pt_(b_)))
tu_("Creatures your opponents control get -2/-2 until end of turn.")
ck(h_["id"] in g["seats"][0]["z"]["gy"] and pt_(x_) == (2, 2), "Gegner -2/-2: kleine Kreatur stirbt", pt_(x_))
tu_("Creatures without flying your opponents control can't block this turn.")
ck(x_.get("noblk") == [1], "Gegner kann nicht blocken", x_.get("noblk"))
tu_("This creature can't be blocked this turn.")
ck(q_["eot"].get("unbl") is True, "nicht blockbar")


# ---- Version 329: Monarch, Ausscheiden, Ziele, Mühlen, Exil, Länder, Spielsteine
code, g = setup([])
L_ = lambda n_, t_: mk_(g, 1, n_, "Enchantment", "{B}", t_, "bf")
L_("Test Hof Q", "Whenever you become the monarch, you gain 1 life.")
L_("Test Mühle Q", "Whenever one or more nonland cards are milled, you gain 2 life.")
L_("Test Spross Q", "Whenever an opponent plays a land, you gain 4 life.")
L_("Test Tokenfest", "Whenever you create a token, you gain 8 life.")
L_("Test Wächter Q", "Whenever a creature you control becomes the target of a spell or ability an opponent controls, you gain 16 life.")
L_("Test Hinterlist", "Whenever you scry, you gain 32 life.")
L_("Test Seelenhirt", "Whenever a creature is exiled from the battlefield, you gain 64 life.")
def dl_(fn):
    a_ = g["seats"][1]["life"]
    ev_(g, code, fn)
    return g["seats"][1]["life"] - a_
ck(dl_(lambda: M.ot_monarch_set(g, 1)) == 1, "wird Monarch")
ls_ = [new(g, 0, "Test Bear", "lib") for _ in range(3)]
ck(dl_(lambda: [M.ot_move(g, 0, x_, "lib", "gy") for x_ in ls_]) == 2, "drei Karten gemühlt: einmal")
la_ = new(g, 0, "Forest", "hand")
ck(dl_(lambda: M.ot_move(g, 0, la_, "hand", "bf")) == 4, "Gegner spielt ein Land")
ck(dl_(lambda: M.ot_make_token(g, 1, "Goblin 1/1", "Token Creature — Goblin", "1/1", "R", "", 2)) == 16, "zwei Spielsteine: zweimal")
b_ = new(g, 1, "Test Bear", "bf")
ck(dl_(lambda: M.ot_act_target(g, 0, b_["id"], "other", "Test", "Test")) == 16, "Kreatur wird Ziel eines Gegners")
new(g, 1, "Test Bear", "lib")
ck(dl_(lambda: M.ot_bot_scry(g, 1, 1, "Test")) == 32, "Hellsicht")
ck(dl_(lambda: M.ot_move(g, 1, b_, "bf", "ex")) == 64, "Kreatur geht ins Exil")


# ---- Version 328: Opfern, Marken, Enttappen als Ereignisse
code, g = setup([])
p_ = mk_(g, 1, "Test Korvold", "Creature — Dragon", "{B}", "Whenever you sacrifice another permanent, draw a card.", "bf", "4/4")
t_ = mk_(g, 1, "Test Mazirek", "Creature — Insect", "{B}", "Whenever a player sacrifices another permanent, each opponent loses 1 life.", "bf", "2/2")
for k_ in range(4):
    new(g, 1, "Test Bear", "lib")
b_ = new(g, 1, "Test Bear", "bf")
n0_, l0_ = len(Z(g, "hand")), g["seats"][0]["life"]
ev_(g, code, lambda: M.ot_sac(g, 1, b_, "Test"))
ck(len(Z(g, "hand")) == n0_ + 1 and g["seats"][0]["life"] == l0_ - 1, "eigenes Opfer: beide Auslöser einmal", (len(Z(g, "hand")) - n0_, l0_ - g["seats"][0]["life"]))
h_ = new(g, 0, "Test Bear", "bf")
ev_(g, code, lambda: M.ot_sac(g, 0, h_, "Test"))
ck(len(Z(g, "hand")) == n0_ + 1 and g["seats"][0]["life"] == l0_ - 2, "fremdes Opfer: nur „a player“", (len(Z(g, "hand")) - n0_, l0_ - g["seats"][0]["life"]))
b_ = new(g, 1, "Test Bear", "bf")
ev_(g, code, lambda: M.ot_move(g, 1, b_, "bf", "gy"))
ck(len(Z(g, "hand")) == n0_ + 1, "gestorben, aber nicht geopfert: kein Auslöser")
code, g = setup([])
p_ = mk_(g, 1, "Test Magier Q", "Creature — Wizard", "{U}", "Whenever a +1/+1 counter is put on this creature, draw a card.", "bf", "1/1")
q_ = mk_(g, 1, "Test Aufstieg Q", "Enchantment", "{G}", "Whenever one or more +1/+1 counters are put on a creature you control, you gain 1 life.", "bf")
u_ = mk_(g, 1, "Test Schlüssel Q", "Artifact", "{3}", "Whenever this artifact becomes untapped, each opponent loses 1 life.", "bf")
for k_ in range(4):
    new(g, 1, "Test Bear", "lib")
u_["tap"] = True
ev_(g, code, lambda: None)
n0_, l0_, l1_ = len(Z(g, "hand")), g["seats"][1]["life"], g["seats"][0]["life"]
ev_(g, code, lambda: p_.update(cnt=2))
ck(len(Z(g, "hand")) == n0_ + 2 and g["seats"][1]["life"] == l0_ + 1, "zwei Marken: zweimal ziehen, einmal Leben", (len(Z(g, "hand")) - n0_, g["seats"][1]["life"] - l0_))
ev_(g, code, lambda: u_.update(tap=False))
ck(g["seats"][0]["life"] == l1_ - 1, "enttappt: Auslöser", l1_ - g["seats"][0]["life"])


# ---- Version 327: „Choose one —“ in Auslösern
code, g = setup([])
p_ = mk_(g, 1, "Test Gargaroth", "Creature — Beast", "{G}", "Whenever you gain life, choose one —\n• Create a 3/3 green Beast creature token.\n• You gain 1 life.", "bf", "3/3")
ck(M.ot_ev_lines(g, p_)[0][1].count("•") == 2, "beide Modi hängen am Auslöser", M.ot_ev_lines(g, p_))
ev_(g, code, lambda: M.ot_lose(g["seats"][1], -2))
ck(any("Beast" in g["cards"][x]["n"] and g["cards"][x]["tok"] for x in Z(g, "bf")), "wertvollster Modus gewählt: Bestie", [g["cards"][x]["n"] for x in Z(g, "bf")])
code, g = setup([])
p_ = mk_(g, 1, "Test Drescher", "Creature — Lizard", "{R}", "Whenever you gain life, choose one that hasn't been chosen this turn —\n• Each opponent loses 1 life.\n• Draw a card.", "bf", "1/1")
for k_ in range(4):
    new(g, 1, "Test Bear", "lib")
n0_, l0_ = len(Z(g, "hand")), g["seats"][0]["life"]
for k_ in range(3):
    ev_(g, code, lambda: M.ot_lose(g["seats"][1], -1))
ck(len(Z(g, "hand")) == n0_ + 1 and g["seats"][0]["life"] == l0_ - 1, "jeder Modus nur einmal je Zug", (len(Z(g, "hand")) - n0_, l0_ - g["seats"][0]["life"]))


# ---- Version 326: „for each“, Verlauf des Zuges, freiwilliges Exil
code, g = setup([])
p_ = mk_(g, 1, "Test Hydra S", "Creature — Hydra", "{G}", "When this creature dies, create a 1/1 green Snake creature token for each +1/+1 counter on it.", "bf", "0/0")
p_["cnt"] = 3
ev_(g, code, lambda: M.ot_move(g, 1, p_, "bf", "gy"))
ck(sum("Snake" in g["cards"][x]["n"] for x in Z(g, "bf")) == 3, "drei Marken: drei Schlangen", [g["cards"][x]["n"] for x in Z(g, "bf")])
code, g = setup([])
for k_ in range(3):
    mk_(g, 0, f"Test Artefakt {k_}", "Artifact", "{1}", "", "gy")
q_ = mk_(g, 1, "Test Zombieherr", "Creature — Zombie", "{B}", "At the beginning of your end step, if a Zombie died under your control this turn, draw a card.", "bf", "1/1")
w_ = mk_(g, 1, "Test Wächter", "Creature — Elemental", "{G}", "When this creature dies, you may exile it. If you do, return target card from your graveyard to your hand.", "bf", "2/2")
for k_ in range(3):
    new(g, 1, "Test Bear", "lib")
n0_ = len(Z(g, "hand"))
f_ = lambda t_, **c_: M.ot_ev_text(g, 1, q_, t_, {"player": 0, "it": q_, **c_})
ck(f_("Draw a card for each artifact card in that player's graveyard.") == "Draw 3 cards.", "for each im Friedhof des Gegners", f_("Draw a card for each artifact card in that player's graveyard."))
ck(f_("Each opponent loses 1 life for each creature you control.") == "Each opponent loses 2 life.", "for each creature you control", f_("Each opponent loses 1 life for each creature you control."))
ck(M.ot_ev_cond(g, 1, q_, "a Zombie died under your control this turn", {}) is False, "noch kein Zombie gestorben")
z_ = mk_(g, 1, "Test Zombie Q", "Creature — Zombie", "{B}", "", "bf", "1/1")
ev_(g, code, lambda: M.ot_move(g, 1, z_, "bf", "gy"))
ck(M.ot_ev_cond(g, 1, q_, "a Zombie died under your control this turn", {}) is True, "Zombie gestorben: Bedingung erfüllt")
ev_(g, code, lambda: M.ot_move(g, 1, w_, "bf", "gy"))
ck(w_["id"] in Z(g, "ex") and len(Z(g, "hand")) == n0_ + 1, "Wächter geht ins Exil, eine Karte kehrt zurück", (w_["id"] in Z(g, "ex"), len(Z(g, "hand")) - n0_))


# ---- Version 325: Schlüsselwörter mit Auslösern
code, g = setup(["Swamp", "Swamp"])
ex_ = mk_(g, 1, "Test Erpresser", "Creature — Human", "{W}", "Extort\nExalted", "bf", "1/1")
ev2_ = mk_(g, 1, "Test Wachser", "Creature — Ooze", "{G}", "Flying, evolve", "bf", "1/1")
un_ = mk_(g, 1, "Test Wiedergänger", "Creature — Zombie", "{B}", "Undying", "bf", "3/2")
an_ = mk_(g, 1, "Test Vernichter", "Creature — Eldrazi", "{8}", "Annihilator 2", "bf", "8/8")
l0_, l1_ = g["seats"][0]["life"], g["seats"][1]["life"]
cast_(1, mk_(g, 1, "Test Riese X", "Creature — Giant", "{G}", "", "hand", "4/4"))
ck(g["seats"][0]["life"] == l0_ - 1 and g["seats"][1]["life"] == l1_ + 1, "Extort: bezahlt, 1 Leben", (g["seats"][0]["life"] - l0_, g["seats"][1]["life"] - l1_))
ck(ev2_["cnt"] == 1, "Evolve: größere Kreatur bringt eine Marke", ev2_["cnt"])
ev_(g, code, lambda: M.ot_move(g, 1, un_, "bf", "gy"))
ck(un_["id"] in Z(g, "bf") and un_["cnt"] == 1, "Undying: kehrt mit Marke zurück", un_["cnt"])
ev_(g, code, lambda: M.ot_move(g, 1, un_, "bf", "gy"))
ck(un_["id"] in Z(g, "gy"), "Undying: mit Marke bleibt sie im Friedhof")
new(g, 0, "Test Bear", "bf")
g["active"], g["phase"] = 1, "main1"
M.ot_act(code, g["seats"][1]["client"], "attack", {"target": 0, "atk": [{"id": an_["id"], "p": 8}]}, None, None)
L_ = [l_[2] for l_ in g["log"][-8:]]
ck(any("opfert" in x and "Test Vernichter" in x for x in L_) and [q_ for q_ in g["prompts"] if q_["kind"] == "attack"][-1]["total"] == 9, "Annihilator und Exalted beim Alleinangriff", L_)
lw_ = mk_(g, 1, "Test Waffe", "Artifact — Equipment", "{2}", "Living weapon\nEquipped creature gets +2/+2.", "hand")
ev_(g, code, lambda: M.ot_move(g, 1, lw_, "hand", "bf"))
ck(lw_.get("att") in Z(g, "bf") and "Germ" in g["cards"][lw_["att"]]["n"], "Living weapon: Keim mit Ausrüstung")
hi_ = mk_(g, 1, "Test Versteck", "Land", "", "Hideaway 4", "hand")
for k_ in range(5):
    new(g, 1, "Test Bear", "lib")
n0_ = len(Z(g, "lib"))
ev_(g, code, lambda: M.ot_move(g, 1, hi_, "hand", "bf"))
ck(len(Z(g, "lib")) == n0_ - 1 and any(g["cards"][x].get("hid") == hi_["id"] for x in Z(g, "ex")), "Hideaway: eine Karte verdeckt im Exil")
etb_, other_ = M.ot_bot_triggers(g, mk_(g, 1, "Test Rätsel", "Enchantment", "{U}", "Whenever you gain life, frobnicate the moon.", "bf"))
ck(len(other_) == 1, "unbekannte Wirkung wird weiter gemeldet", other_)


# ---- Version 324: Auslöser im Kampf
code, g = setup([])
a1_ = mk_(g, 1, "Test Vampir A", "Creature — Vampire", "{B}", "", "bf", "2/2")
a2_ = mk_(g, 1, "Test Vampir B", "Creature — Vampire", "{B}", "Whenever this creature attacks and isn't blocked, you gain 3 life.", "bf", "2/2")
p_ = mk_(g, 1, "Test Heerführer", "Enchantment", "{B}", "Whenever you attack with two or more creatures, draw a card.\nWhenever one or more Vampires you control attack, you gain 1 life.\nWhenever a creature you control attacks alone, you gain 7 life.", "bf")
for k_ in range(3):
    new(g, 1, "Test Bear", "lib")
g["active"], g["phase"] = 1, "main1"
n0_, l0_ = len(Z(g, "hand")), g["seats"][1]["life"]
M.ot_act(code, BOT if "BOT" in globals() else g["seats"][1]["client"], "attack", {"target": 0, "atk": [{"id": a1_["id"], "p": 2}, {"id": a2_["id"], "p": 2}]}, None, None)
pa_ = [q_ for q_ in g["prompts"] if q_["kind"] == "attack"][-1]
ck(len(Z(g, "hand")) == n0_ + 1 and g["seats"][1]["life"] == l0_ + 1, "Angriff mit zwei Vampiren: Karte und 1 Leben", (len(Z(g, "hand")) - n0_, g["seats"][1]["life"] - l0_))
act(code, "answer", pid=pa_["id"], blocks={}, blocked=[])
ck(g["seats"][1]["life"] == l0_ + 4, "nicht geblockt: 3 Leben", g["seats"][1]["life"] - l0_)
code, g = setup([])
m_ = new(g, 0, "Test Bear", "bf")
p_ = mk_(g, 1, "Test Festung", "Enchantment", "{W}", "Whenever a creature attacks you or a planeswalker you control, you gain 1 life.\nWhenever you're dealt damage, draw that many cards.", "bf")
for k_ in range(4):
    new(g, 1, "Test Bear", "lib")
g["active"], g["phase"] = 0, "main1"
n0_, l0_ = len(Z(g, "hand")), g["seats"][1]["life"]
act(code, "attack", target=1, atk=[{"id": m_["id"], "p": 2}])
ck(g["seats"][1]["life"] == l0_ + 1 - 2 and len(Z(g, "hand")) == n0_ + 2, "Angriff des Menschen: 1 Leben, dann 2 Schaden und 2 Karten", (g["seats"][1]["life"] - l0_, len(Z(g, "hand")) - n0_))


# ---- Version 323: Auslöser beim Wirken
code, g = setup([])
p_ = mk_(g, 1, "Test Mastermind", "Creature — Faerie", "{U}", "Whenever an opponent casts their second spell each turn, draw a card.\nWhenever you cast a Dragon or Elf spell, you gain 1 life.\nWhenever you cast a spell from anywhere other than your hand, you gain 5 life.", "bf", "1/1")
q_ = mk_(g, 1, "Test Eldrazi", "Creature — Eldrazi", "{8}", "When you cast this spell, draw two cards.", "hand", "8/8")
for k_ in range(6):
    new(g, 1, "Test Bear", "lib")
n0_, l0_ = len(Z(g, "hand")), g["seats"][1]["life"]
cast_(0, new(g, 0, "Test Bear", "hand"))
ck(len(Z(g, "hand")) == n0_, "erster Zauber des Gegners: nichts")
cast_(0, new(g, 0, "Test Bear", "hand"))
ck(len(Z(g, "hand")) == n0_ + 1, "zweiter Zauber des Gegners: eine Karte")
cast_(1, q_)
ck(len(Z(g, "hand")) == n0_ + 2, "When you cast this spell: zwei Karten", len(Z(g, "hand")) - n0_)
cast_(1, mk_(g, 1, "Test Elf X", "Creature — Elf", "{G}", "", "gy", "1/1"), "gy")
ck(g["seats"][1]["life"] == l0_ + 6, "Elf aus dem Friedhof gewirkt: 1 + 5 Leben", g["seats"][1]["life"] - l0_)


# ---- Version 322: Betreten des Spielfelds
code, g = setup([])
p_ = mk_(g, 1, "Test Priest", "Creature — Cleric", "{W}", "Whenever a creature an opponent controls enters, you may have that player lose 1 life.\nWhenever a token you control enters, you gain 1 life.\nWhenever one or more Elves you control enter, draw a card.", "bf", "1/1")
l0_, l1_, n0_ = g["seats"][0]["life"], g["seats"][1]["life"], len(Z(g, "hand"))
a_ = new(g, 0, "Test Bear", "hand")
e1_, e2_ = mk_(g, 1, "Test Elf A", "Creature — Elf", "{G}", "", "hand", "1/1"), mk_(g, 1, "Test Elf B", "Creature — Elf", "{G}", "", "hand", "1/1")
n0_ = len(Z(g, "hand"))
ev_(g, code, lambda: (M.ot_move(g, 0, a_, "hand", "bf"), M.ot_make_token(g, 1, "Food", "Token Artifact — Food"), M.ot_move(g, 1, e1_, "hand", "bf"), M.ot_move(g, 1, e2_, "hand", "bf")))
ck(g["seats"][0]["life"] == l0_ - 1 and g["seats"][1]["life"] == l1_ + 1 and len(Z(g, "hand")) == n0_ - 2 + 1, "Betreten: Gegner, Spielstein, one or more Elves",
   (g["seats"][0]["life"] - l0_, g["seats"][1]["life"] - l1_, len(Z(g, "hand")) - n0_))
T2_ = lambda d: M.ot_ev_target(g, 1, p_, d, {"player": 0})
ck([y["n"] for y in T2_("target creature defending player controls")] == ["Test Bear"] and T2_("target artifact that player controls") == [] and T2_("target seltsames Ding") is None, "Ziele nach Beschreibung")


# ---- Version 321: Karten kommen in den Friedhof oder verlassen ihn
code, g = setup([])
p_ = mk_(g, 1, "Test Gitrog", "Creature — Frog", "{G}", "Whenever one or more land cards are put into your graveyard from anywhere, draw a card.\nWhenever one or more cards leave your graveyard, create a 3/2 red and white Spirit creature token.", "bf", "6/6")
ls_ = [new(g, 1, "Swamp", "lib") for _ in range(2)]
for k_ in range(3):
    new(g, 1, "Test Bear", "lib")
n0_ = len(Z(g, "hand"))
ev_(g, code, lambda: [M.ot_move(g, 1, x_, "lib", "gy") for x_ in ls_])
ck(len(Z(g, "hand")) == n0_ + 1, "one or more land cards: einmal je Vorgang", len(Z(g, "hand")) - n0_)
ev_(g, code, lambda: [M.ot_move(g, 1, x_, "gy", "ex") for x_ in ls_])
ck(sum("Spirit" in g["cards"][x]["n"] for x in Z(g, "bf")) == 1, "cards leave your graveyard: ein Geist")
s_ = mk_(g, 1, "Test Avatar", "Creature — Avatar", "{W}", "When Test Avatar is put into a graveyard from anywhere, shuffle it into its owner's library.", "bf", "5/5")
ev_(g, code, lambda: M.ot_move(g, 1, s_, "bf", "gy"))
ck(s_["id"] in Z(g, "lib"), "Serra Avatar: in die Bibliothek gemischt")


# ---- Version 320: Ziehen, Abwerfen, Cycling
code, g = setup([])
p_ = mk_(g, 1, "Test Zweite", "Enchantment", "{U}", "Whenever you draw your second card each turn, create a 1/1 blue Faerie creature token with flying.", "bf")
q_ = mk_(g, 1, "Test Nekusar", "Creature — Zombie", "{U}", "Whenever an opponent draws a card, Test Nekusar deals 1 damage to that player.", "bf", "2/4")
for k_ in range(5):
    new(g, 1, "Test Bear", "lib"); new(g, 0, "Test Bear", "lib")
l0_ = g["seats"][0]["life"]
ev_(g, code, lambda: (M.ot_draw(g, 1, 3), M.ot_draw(g, 0, 2)))
ck(sum("Faerie" in g["cards"][x]["n"] for x in Z(g, "bf")) == 1, "zweite gezogene Karte: genau ein Spielstein")
ck(g["seats"][0]["life"] == l0_ - 2, "Gegner zieht zwei Karten: 2 Schaden", g["seats"][0]["life"] - l0_)
code, g = setup([])
p_ = mk_(g, 1, "Test Miser", "Creature — Zombie", "{B}", "Whenever you discard a creature card, create a 2/2 black Zombie creature token.\nWhenever you discard a noncreature, nonland card, draw a card.", "bf", "4/4")
a_ = new(g, 1, "Test Bear", "hand")
b_ = mk_(g, 1, "Test Relikt", "Artifact", "{1}", "", "hand")
new(g, 1, "Test Bear", "lib")
n0_ = len(Z(g, "hand"))
ev_(g, code, lambda: (M.ot_move(g, 1, a_, "hand", "gy"), M.ot_move(g, 1, b_, "hand", "gy")))
ck(sum("Zombie" in g["cards"][x]["n"] for x in Z(g, "bf")) == 1 and len(Z(g, "hand")) == n0_ - 1, "Abwerfen je Kartentyp", (len(Z(g, "hand")), n0_))
c_ = mk_(g, 1, "Test Balrog", "Creature — Demon", "{B}", "Cycling {2}\nWhen you cycle this card, create two Treasure tokens.", "hand", "4/4")
g["op_"] = ["cycle", c_["id"]]
ev_(g, code, lambda: M.ot_move(g, 1, c_, "hand", "gy"))
ck(sum(g["cards"][x]["n"] == "Treasure" for x in Z(g, "bf")) == 2, "When you cycle this card: zwei Schätze")


# ---- Version 319: Leben gewinnen und verlieren
code, g = setup([])
p1_ = mk_(g, 1, "Test Pridemate", "Creature — Cat", "{W}", "Whenever you gain life, put a +1/+1 counter on this creature.", "bf", "2/2")
p2_ = mk_(g, 1, "Test Bond", "Enchantment", "{B}", "Whenever you gain life, target opponent loses that much life.", "bf")
p3_ = mk_(g, 1, "Test Erste", "Enchantment", "{B}", "Whenever you gain life for the first time each turn, draw a card.", "bf")
l0_, n0_ = g["seats"][0]["life"], len(Z(g, "hand"))
ev_(g, code, lambda: (M.ot_lose(g["seats"][1], -3), M.ot_lose(g["seats"][1], -1)))
ck(p1_["cnt"] == 2 and g["seats"][0]["life"] == l0_ - 4 and len(Z(g, "hand")) == n0_ + 1, "Lebensgewinn: je Ereignis, that much, erstes Mal im Zug",
   (p1_["cnt"], g["seats"][0]["life"] - l0_, len(Z(g, "hand")) - n0_))
code, g = setup([])
p_ = mk_(g, 1, "Test Blut", "Enchantment", "{B}", "Whenever an opponent loses life, you gain that much life.", "bf")
p2_ = mk_(g, 1, "Test Bond", "Enchantment", "{B}", "Whenever you gain life, target opponent loses that much life.", "bf")
ev_(g, code, lambda: M.ot_lose(g["seats"][0], 1))
ck(g["seats"][0]["life"] <= 0, "Exquisite Blood und Sanguine Bond: Schleife endet mit dem Sieg", g["seats"][0]["life"])


# ---- Version 318: Auslöser zu Beginn der Phasen
code, g = setup([])
p_ = mk_(g, 1, "Test Accord", "Enchantment", "{W}", "At the beginning of each end step, if you gained 4 or more life this turn, create a 4/4 white Angel creature token with flying.", "bf")
q_ = mk_(g, 1, "Test Upkeep", "Enchantment", "{B}", "At the beginning of each opponent's upkeep, this enchantment deals 2 damage to that player.", "bf")
g["active"] = 0
g["phase"] = "main1"
with M.OT_LOCK:
    M.ot_lose(g["seats"][1], -4)
    M.ot_end_step(g)
    M.ot_end_step(g)
ck(sum("Angel" in g["cards"][x]["n"] for x in Z(g, "bf")) == 1, "each end step mit Bedingung: genau ein Engel", [g["cards"][x]["n"] for x in Z(g, "bf")])
l0_ = g["seats"][0]["life"]
with M.OT_LOCK:
    M.ot_ev_phase(g, "upkeep")
    M.ot_ev_phase(g, "upkeep")
ck(g["seats"][0]["life"] == l0_ - 2, "each opponent's upkeep: einmal 2 Schaden", g["seats"][0]["life"] - l0_)
g["active"], g["tn"] = 1, g.get("tn", 0) + 1
l1_ = g["seats"][1]["life"]
with M.OT_LOCK:
    M.ot_ev_phase(g, "upkeep")
ck(g["seats"][1]["life"] == l1_ and g["seats"][0]["life"] == l0_ - 2, "in der eigenen Versorgung nichts")
code, g = setup([])
p_ = mk_(g, 1, "Test Mine", "Artifact", "{2}", "At the beginning of each player's draw step, if this artifact is untapped, that player draws an additional card.", "bf")
for k_ in range(3):
    new(g, 0, "Test Bear", "lib")
h0_ = len(H(g, "hand"))
g["active"] = 0
with M.OT_LOCK:
    M.ot_ev_phase(g, "draw")
ck(len(H(g, "hand")) == h0_ + 1, "Howling Mine: der Mensch zieht zusätzlich", len(H(g, "hand")) - h0_)


# ---- Version 317: Bedingungen, freiwillige Kosten und Zahlen der Auslöser
code, g = setup([])
p_ = mk_(g, 1, "Test Engel", "Creature — Angel", "{W}", "", "bf", "3/4")
T_ = lambda t, **k: M.ot_ev_text(g, 1, p_, t, {"player": 0, "it": p_, **k})
ck(T_("If you gained 4 or more life this turn, draw a card.") == "", "Bedingung nicht erfüllt: keine Wirkung", T_("If you gained 4 or more life this turn, draw a card."))
with M.OT_LOCK:
    M.ot_lose(g["seats"][1], -5)
    M.ot_ev_flush(g)
ck(T_("If you gained 4 or more life this turn, draw a card.") == "Draw a card.", "Bedingung erfüllt")
ck(T_("Draw cards equal to its power.") == "Draw 3 cards.", "equal to its power", T_("Draw cards equal to its power."))
ck(T_("You gain X life, where X is this creature's toughness.") == "You gain 4 life.", "where X is", T_("You gain X life, where X is this creature's toughness."))
ck(T_("Create that many Treasure tokens.", n=2) == "Create 2 Treasure tokens.", "that many", T_("Create that many Treasure tokens.", n=2))
ck(T_("You may pay {2}. If you do, draw a card.") == "", "freiwillige Kosten ohne Mana: nichts")
ck(T_("If you control a creature with power 3 or greater, draw a card.") == "Draw a card." and T_("If you control four or more creatures, draw a card.") == "", "you control …")
code, g = setup([])
for k_ in range(3):
    mk_(g, 1, "Swamp", "Basic Land — Swamp", "", "", "bf")
p_ = mk_(g, 1, "Test Spellbomb", "Artifact", "{1}", "When this artifact is put into a graveyard from the battlefield, you may pay {B}. If you do, draw a card.", "bf")
n0_ = len(Z(g, "hand"))
ev_(g, code, lambda: M.ot_move(g, 1, p_, "bf", "gy"))
ck(len(Z(g, "hand")) == n0_ + 1 and sum(g["cards"][x]["tap"] for x in Z(g, "bf")) == 1, "Kosten bezahlt, Karte gezogen", len(Z(g, "hand")) - n0_)
p_ = mk_(g, 1, "Test Rancor", "Enchantment — Aura", "{G}", "When this Aura is put into a graveyard from the battlefield, return it to its owner's hand.", "bf")
ev_(g, code, lambda: M.ot_move(g, 1, p_, "bf", "gy"))
ck(p_["id"] in Z(g, "hand"), "Aura kehrt auf die Hand zurück")
w_ = mk_(g, 1, "Test Wurm", "Creature — Wurm", "{G}", "Whenever a creature an opponent controls dies, that player loses 2 life.", "bf", "1/1")
b_ = mk_(g, 0, "Test Fremde", "Creature — Elf", "{G}", "", "bf", "1/1")
l0_ = g["seats"][0]["life"]
ev_(g, code, lambda: M.ot_move(g, 0, b_, "bf", "gy"))
ck(g["seats"][0]["life"] == l0_ - 2, "that player loses 2 life", g["seats"][0]["life"] - l0_)


# ---- Version 316: Ereignisse – Sterben und Verlassen des Spielfelds
code, g = setup([])
a_ = mk_(g, 1, "Test Sterber", "Creature — Human", "{B}", "When this creature dies, draw a card.", "bf", "1/1")
n0_ = len(Z(g, "hand"))
ev_(g, code, lambda: M.ot_move(g, 1, a_, "bf", "gy"))
ck(len(Z(g, "hand")) == n0_ + 1, "When this creature dies: Karte gezogen", (n0_, len(Z(g, "hand"))))
code, g = setup([])
w_ = mk_(g, 1, "Test Wächter", "Creature — Human", "{B}", "Whenever another nontoken creature you control dies, you gain 2 life.\nWhenever a creature an opponent controls dies, you gain 1 life.", "bf", "1/1")
a_ = mk_(g, 1, "Test Eigene", "Creature — Elf", "{G}", "", "bf", "1/1")
b_ = mk_(g, 0, "Test Fremde", "Creature — Elf", "{G}", "", "bf", "1/1")
l0_ = g["seats"][1]["life"]
ev_(g, code, lambda: (M.ot_move(g, 1, a_, "bf", "gy"), M.ot_move(g, 0, b_, "bf", "gy")))
ck(g["seats"][1]["life"] == l0_ + 3, "Eigene (2) und gegnerische (1) Kreatur gestorben", g["seats"][1]["life"] - l0_)
ck(M.ot_bot_triggers(g, w_)[1] == [], "bekannte Auslöser werden nicht mehr gemeldet", M.ot_bot_triggers(g, w_))
code, g = setup([])
w1_ = mk_(g, 1, "Test Wächter A", "Creature — Human", "{B}", "Whenever this creature or another creature you control dies, you gain 1 life.", "bf", "1/1")
w2_ = mk_(g, 1, "Test Elf B", "Creature — Elf", "{B}", "", "bf", "1/1")
l0_ = g["seats"][1]["life"]
ev_(g, code, lambda: (M.ot_move(g, 1, w1_, "bf", "gy"), M.ot_move(g, 1, w2_, "bf", "gy")))
ck(g["seats"][1]["life"] == l0_ + 2, "Gemeinsam gestorben: beide zählen (Regel 603.10a)", g["seats"][1]["life"] - l0_)
code, g = setup([])
w_ = mk_(g, 1, "Test Opportunist", "Creature — Human", "{B}", "Whenever one or more other creatures die, draw a card. This ability triggers only once each turn.", "bf", "1/1")
xs_ = [mk_(g, 0, "Test Ziel " + k_, "Creature — Elf", "{G}", "", "bf", "1/1") for k_ in "ABC"]
n0_ = len(Z(g, "hand"))
ev_(g, code, lambda: [M.ot_move(g, 0, x_, "bf", "gy") for x_ in xs_[:2]])
ev_(g, code, lambda: M.ot_move(g, 0, xs_[2], "bf", "gy"))
ck(len(Z(g, "hand")) == n0_ + 1, "one or more, einmal je Zug: genau eine Karte", len(Z(g, "hand")) - n0_)
fits_ = lambda d, y: M.ot_ev_fits(g, 1, w_, d, y, 0)
z_ = mk_(g, 0, "Test Zombie", "Legendary Creature — Zombie", "{2}{B}", "", "bf", "4/4")
ck(fits_("a Zombie", z_) and fits_("a Human or Zombie creature an opponent controls", z_) and fits_("a creature with power 4 or greater", z_)
   and not fits_("a creature you control", z_) and not fits_("a nonlegendary creature", z_) and not fits_("a white creature", z_), "Beschreibungen der Auslöser")


# ---- Version 315: Quandrix Charm, Restore Relic, „creatures target player controls“
code, g = setup([])
g["seats"][1]["bot_atk"] = None
b_ = mk_(g, 1, "Test Zwerg", "Creature — Dwarf", "{R}", "", "bf", "1/1")
plan_run(g, S_("Test Quandrix"), "Target creature has base power and toughness 5/5 until end of turn.")
ck(M.ot_bot_pt(g, b_) == (5, 5), "Quandrix Charm: aus 1/1 wird 5/5", (M.ot_bot_pt(g, b_), g["log"][-1][2]))
code, g = setup([])
r_ = mk_(g, 1, "Test Relikt", "Artifact", "{4}", "", "gy")
plan_run(g, S_("Test Relic"), "Exile target artifact or creature card from your graveyard. Create a token that's a copy of it.")
ck(r_["id"] in Z(g, "ex") and [g["cards"][i_]["n"] for i_ in Z(g, "bf") if g["cards"][i_]["tok"]] == ["Test Relikt"], "Restore Relic: Karte im Exil, Kopie im Spiel", g["log"][-1][2])
code, g = setup([])
ck(M.ot_fx_counting(g, 1, S_("Test Shields"), "Creatures target player controls get +0/+1 and gain all creature types until end of turn.") == "Creatures you control get +0/+1 until end of turn.",
   "Shields of Velis Vel: der Computer wählt die eigenen Kreaturen")


# ---- Version 314: X Leben als Zusatzkosten für menschliche Spieler (Toxic Deluge)
td_ = "As an additional cost to cast this spell, pay X life.\nAll creatures get -X/-X until end of turn."
code, g = setup([])
g["active"] = 0
d_ = mk_(g, 0, "Test Deluge", "Sorcery", "{2}{B}", td_, "hand")
act(code, "play", id=d_["id"], pay=[], xlife=4)
drive(g, code)
ck(g["seats"][0]["life"] == 36 and any("X = 4 und zahlt 4 Leben" in l_[2] for l_ in g["log"]), "Toxic Deluge: der Mensch zahlt beim Wirken 4 Leben", [l_[2] for l_ in g["log"][-4:]])
ck(any(r_["n"] == "Test Deluge" and r_.get("xl") == 4 for r_ in g["resolved"]), "Toxic Deluge: X steht beim aufgelösten Zauber", g["resolved"][-2:])
code, g = setup([])
g["active"], g["seats"][0]["life"] = 0, 5
d_ = mk_(g, 0, "Test Deluge", "Sorcery", "{2}{B}", td_, "hand")
act(code, "play", id=d_["id"], pay=[], xlife=50)
ck(g["seats"][0]["life"] == 0, "Toxic Deluge: höchstens so viele Leben, wie da sind (Regel 119.4)", g["seats"][0]["life"])
code, g = setup([])
g["active"] = 0
d_ = mk_(g, 0, "Test Normal", "Sorcery", "{2}{B}", "Draw a card.", "hand")
act(code, "play", id=d_["id"], pay=[], xlife=4)
ck(g["seats"][0]["life"] == 40, "Ohne „pay X life“ wird nichts abgezogen", g["seats"][0]["life"])


# ---- Version 313: Strahlungsmarken (Regel 728)
code, g = setup([])
plan_run(g, S_("Test Mothman"), "Each player gets two rad counters.")
ck([x.get("rad") for x in g["seats"]] == [2, 2], "Strahlung: jeder Spieler bekommt zwei Marken", g["log"][-1][2])
code, g = setup([])
x_ = S_("Test Drink", "{X}{B}"); x_["xv"] = 5
plan_run(g, x_, "You get half X rad counters, rounded up.")
ck(g["seats"][1]["rad"] == 3, "Contaminated Drink: die Hälfte von 5, aufgerundet", g["seats"][1]["rad"])
code, g = setup([])
s_ = g["seats"][1]; s_["rad"], s_["life"] = 3, 40
new(g, 1, "Test Bear", "lib"); new(g, 1, "Forest", "lib"); new(g, 1, "Test Bear", "lib")
g["lore_tn"], g["phase"] = 0, "draw"
with M.OT_LOCK:
    M.ot_set_phase(g, "main1")
ck((s_["rad"], s_["life"], len(Z(g, "gy"))) == (1, 38, 3), "Strahlung: drei Karten mahlen, zwei ohne Land kosten 2 Leben und 2 Marken", g["log"][-1][2])
with M.OT_LOCK:
    M.ot_saga_turn(g)
ck(len(Z(g, "gy")) == 3, "Strahlung: nur einmal je Zug")
act(code, "rad", d=2); act(code, "rad", d=-5)
ck(g["seats"][0]["rad"] == 0, "Strahlung: von Hand einstellen, nie unter 0", g["seats"][0]["rad"])
ck(M.ot_view(g, HUMAN)["seats"][1]["rad"] == 1, "Strahlung: steht in der Tischansicht")


# ---- Version 312: Final Act (Schlachten), Ultimate Magic: Meteor, Tegwyll's Scouring
code, g = setup([])
ck(plan_run(g, S_("Test Act"), "Destroy all battles.") is None, "Final Act: ohne Schlacht kein Modus")
b_ = mk_(g, 0, "Test Invasion", "Battle — Siege", "{3}{R}", "", "bf")
plan_run(g, S_("Test Act"), "Destroy all battles.")
ck((g["seats"][1].get("bot_todo") or {}).get("target") == b_["id"], "Final Act: Schlacht des Gegners wird zerstört")
me_ = "Draw a card. If this spell was cast from exile, for each opponent, choose an artifact or land that player controls. Destroy the chosen permanents."
for zo_, soll_ in (("hand", None), ("ex", True)):
    code, g = setup([])
    r_ = mk_(g, 0, "Test Relikt", "Artifact", "{4}", "{T}: Draw a card.", "bf")
    t_ = M.ot_fx_cond(g, 1, S_("Test Meteor"), me_, {"zone": zo_})
    ck(plan_run(g, S_("Test Meteor"), t_) is not None and bool((g["seats"][1].get("bot_todo") or {}).get("target") == r_["id"]) == bool(soll_),
       f"Meteor: {'nach Foretell mit' if soll_ else 'aus der Hand ohne'} Zerstörung", t_)
te_ = ("You may cast this spell as though it had flash by tapping three untapped creatures you control with flying in addition to paying its other costs.\n"
       "Destroy all creatures. Create three 1/1 black Faerie Rogue creature tokens with flying.")
code, g = setup([])
ck(M.ot_fx_counting(g, 1, S_("Test Scouring"), te_).startswith("Destroy all creatures."), "Tegwyll's Scouring: Aufblitz-Zeile entfällt")


# ---- Version 311: Steam Augury, Abstract Performance
code, g = setup([])
n_, l_ = len(Z(g, "hand")), len(Z(g, "lib"))
plan_run(g, S_("Test Augury"), "Reveal the top five cards of your library and separate them into two piles. An opponent chooses one of those piles. Put that pile into your hand and the other into your graveyard.")
ck(len(Z(g, "lib")) == l_ - 5 and len(Z(g, "hand")) - n_ + len(Z(g, "gy")) == 5 and len(Z(g, "hand")) > n_, "Steam Augury: fünf Karten auf Hand und Friedhof verteilt", g["log"][-1][2])
ab_ = ("Exile the top four cards of your library in a face-down pile, then exile the top four cards of your library in a face-up pile. An opponent chooses one of those piles. "
       "Put that pile into your graveyard. Look at the cards in the other pile. You may cast a spell from among them without paying its mana cost. Put the rest into your hand.")
code, g = setup([])
for _ in range(4):
    new(g, 1, "Test Bear", "lib")  # offener Stapel
for _ in range(4):
    mk_(g, 1, "Test Riese", "Creature — Giant", "{5}{G}", "", "lib", "6/6")  # verdeckter Stapel (oben)
n_, l_ = len(Z(g, "hand")), len(Z(g, "lib"))
ck(plan_run(g, S_("Test Abstract"), ab_) is not None, "Abstract Performance: wird verstanden")
ck(len(Z(g, "lib")) == l_ - 8 and len(Z(g, "gy")) == 4 and len(Z(g, "ex")) == 0 and len(Z(g, "hand")) == n_ + 3 and len(Z(g, "bf")) == 1,
   "Abstract Performance: ein Stapel in den Friedhof, eine Karte frei gewirkt, drei auf die Hand", [x_[2] for x_ in g["log"][-3:]])


# ---- Version 310: Free the Fae, Saheeli's Directive
code, g = setup([])
f_ = mk_(g, 1, "Test Fee", "Creature — Faerie", "{3}{U}", "", "lib", "3/3")
for _ in range(3):
    new(g, 1, "Forest", "lib")
plan_run(g, S_("Test Fae"), "Mill four cards. Then put an instant, sorcery, or Faerie card from among the milled cards into your hand.")
ck(f_["id"] in Z(g, "hand") and len(Z(g, "gy")) == 3, "Free the Fae: Fee auf die Hand, drei Karten im Friedhof", g["log"][-1][2])
code, g = setup([])
a_ = mk_(g, 1, "Test Relikt", "Artifact", "{3}", "", "lib"); b_ = mk_(g, 1, "Test Koloss", "Artifact Creature — Golem", "{8}", "", "lib", "8/8"); k_ = mk_(g, 1, "Test Elf", "Creature — Elf", "{G}", "", "lib", "1/1")
plan_run(g, S_("Test Directive"), "Reveal the top 3 cards of your library. You may put any number of artifact cards with mana value 3 or less from among them onto the battlefield. "
         "Then put all cards revealed this way that weren't put onto the battlefield into your graveyard.")
ck(a_["id"] in Z(g, "bf") and b_["id"] in Z(g, "gy") and k_["id"] in Z(g, "gy"), "Saheeli's Directive: nur Artefakte bis Manawert X", g["log"][-1][2])


# ---- Version 309: Ever After, Ultimate Nullification (unter die Bibliothek)
ev_ = "Return up to two target creature cards from your graveyard to the battlefield. Each of those creatures is a black Zombie in addition to its other colors and types. Put Test After on the bottom of its owner's library."
code, g = setup(["Swamp"] * 6)
new(g, 1, "Swamp", "lib")
a_ = mk_(g, 1, "Test After", "Sorcery", "{4}{B}{B}", ev_, "hand")
k_ = [mk_(g, 1, f"Test Toter {n_}", "Creature — Giant", "{5}{G}", "", "gy", "6/6") for n_ in (1, 2)]
run(g, code)
ck(all(x["id"] in Z(g, "bf") for x in k_), "Ever After: zwei Kreaturen kommen zurück", [l_[2] for l_ in g["log"][-6:]])
ck(Z(g, "lib")[:1] == [a_["id"]], "Ever After: liegt unter der Bibliothek", [l_[2] for l_ in g["log"][-6:]])
un_ = "As an additional cost to cast this spell, sacrifice a legendary creature.\nExile all creatures and graveyards. Put Test Null on the bottom of its owner's library."
code, g = setup([])
u_ = mk_(g, 1, "Test Null", "Sorcery", "{2}{B}{B}", un_, "hand")
mk_(g, 1, "Test Bär", "Creature — Bear", "{1}{G}", "", "bf", "2/2")
ck(M.ot_bot_zus(g, 1, u_, un_) is None, "Ultimate Nullification: ohne legendäre Kreatur nicht")
le_ = mk_(g, 1, "Test Legende", "Legendary Creature — God", "{4}{G}", "", "bf", "4/4")
ck(M.ot_bot_zus(g, 1, u_, un_) == {"sac": le_["id"]}, "Ultimate Nullification: legendäre Kreatur opfern")
for x_ in range(4):
    mk_(g, 0, f"Test Riese {x_}", "Creature — Giant", "{5}{G}", "", "bf", "6/6")
ck(M.ot_bot_wipe_parse(M.ot_fx_counting(g, 1, u_, un_)) is not None or plan_run(g, u_, un_) is not None, "Ultimate Nullification: Wirkung wird verstanden")


# ---- Version 308: Thunderherd Migration, New Blood (Zusatzkosten vorzeigen bzw. tappen), Transpose mit Rebound
mt_ = "As an additional cost to cast this spell, reveal a Dinosaur card from your hand or pay {1}.\nSearch your library for a basic land card, put it onto the battlefield tapped, then shuffle."
code, g = setup(["Forest"] * 2)
new(g, 1, "Forest", "lib")
m_ = mk_(g, 1, "Test Migration", "Sorcery", "{1}{G}", mt_, "hand")
ck(M.ot_bot_zus(g, 1, m_, mt_) is None, "Thunderherd Migration: ohne Dinosaurier wartet der Computer")
d_ = mk_(g, 1, "Test Dino", "Creature — Dinosaur", "{6}{G}{G}", "", "hand", "7/7")
ck(M.ot_bot_zus(g, 1, m_, mt_) == {"rev": d_["id"]}, "Thunderherd Migration: Dinosaurier vorzeigen")
run(g, code)
ck(any("zeigt Test Dino von der Hand vor" in l_[2] for l_ in g["log"]) and d_["id"] in Z(g, "hand") + Z(g, "bf"), "Thunderherd Migration: Karte bleibt auf der Hand", [l_[2] for l_ in g["log"][-6:]])
nb_ = "As an additional cost to cast this spell, tap an untapped Vampire you control.\nGain control of target creature. Change the text of that creature by replacing all instances of one creature type with Vampire."
code, g = setup(["Swamp"] * 4)
n_ = mk_(g, 1, "Test Blood", "Sorcery", "{2}{B}{B}", nb_, "hand")
v_ = mk_(g, 1, "Test Vampir", "Creature — Vampire", "{1}{B}", "", "bf", "2/2"); y_ = mk_(g, 0, "Test Opfer", "Creature — Giant", "{5}{G}", "", "bf", "6/6")
ck(M.ot_bot_zus(g, 1, n_, nb_) == {"tapc": v_["id"]}, "New Blood: Vampir wird getappt")
v_["tap"] = True
ck(M.ot_bot_zus(g, 1, n_, nb_) is None, "New Blood: ohne ungetappten Vampir nicht")
ck(M.ot_zus_check(g, 1, n_, {"tapc": v_["id"]}, nb_).get("error"), "New Blood: getappter Vampir wird abgelehnt")
v_["tap"] = False
run(g, code)
ck(y_["id"] in Z(g, "bf"), "New Blood: der Computer übernimmt die Kreatur", [l_[2] for l_ in g["log"][-6:]])
tr_ = 'You lose 1 life. If this spell was cast from your hand, create a 0/1 black Wizard creature token with "Whenever you cast a noncreature spell, this token deals 1 damage to each opponent."'
for reb_, soll_ in ((False, 1), (True, 0)):
    code, g = setup([])
    x_ = mk_(g, 1, "Test Transpose", "Instant", "{B}", tr_, "ex")
    with M.OT_LOCK:
        M.ot_bot_effect(g, 1, x_, tr_, {"zone": "ex" if reb_ else "hand"})
    ck(sum(1 for i_ in Z(g, "bf") if "Wizard" in g["cards"][i_]["n"]) == soll_, f"Transpose: {'aus dem Exil ohne' if reb_ else 'aus der Hand mit'} Spielstein", g["log"][-1][2])
code, g = setup(["Island"] * 3)
plan_run(g, S_("Test Circle"), 'Create a 0/1 black Wizard creature token with "Whenever you cast a noncreature spell, this token deals 1 damage to each opponent."')
q_ = mk_(g, 1, "Test Zauber", "Sorcery", "{1}{U}", "Draw a card.", "hand")
Z(g, "lib")[:] = [new(g, 1, "Island", "ex")["id"] for _ in range(4)]  # gezogen wird sicher ein Land
Z(g, "ex").clear()
run(g, code)
ck(g["seats"][0]["life"] == 39, "Zauberer-Spielstein: 1 Schaden beim Nicht-Kreatur-Zauber", [l_[2] for l_ in g["log"][-6:]])


# ---- Version 307: Eldrazi Confluence, Circle of Power
code, g = setup([])
t_ = mk_(g, 0, "Test Spielstein", "Token Creature — Beast", "", "", "bf", "5/5"); t_["tok"] = True
st_ = plan_run(g, S_("Test Confluence"), "Exile target nonland permanent, then return it to the battlefield tapped under its owner's control. "
               'Create a 1/1 colorless Eldrazi Scion creature token with "Sacrifice this token: Add {C}."')
ck(st_ is not None and t_["id"] not in H(g, "bf"), "Eldrazi Confluence: gegnerischer Spielstein kommt nicht zurück", [l_[2] for l_ in g["log"][-2:]])
sc_ = [g["cards"][i_] for i_ in Z(g, "bf") if "Eldrazi Scion" in g["cards"][i_]["n"]]
ck(len(sc_) == 1 and "Add {C}" in g["botx"][sc_[0]["n"]]["text"], "Eldrazi Confluence: Scion mit Mana-Fähigkeit", g["log"][-1][2])
code, g = setup([])
e_ = mk_(g, 1, "Test Eintritt", "Creature — Elf", "{2}{G}", "When this creature enters, draw a card.", "bf", "2/2")
plan_run(g, S_("Test Confluence"), "Exile target nonland permanent, then return it to the battlefield tapped under its owner's control.")
ck(e_["id"] in Z(g, "bf") and e_["tap"], "Eldrazi Confluence: eigene Kreatur flackert getappt", g["log"][-1][2])
code, g = setup([])
l_ = g["seats"][0]["life"]
plan_run(g, S_("Test Circle"), 'Create a 0/1 black Wizard creature token with "Whenever you cast a noncreature spell, this token deals 1 damage to each opponent."\n'
         "Wizards you control get +1/+0 and gain lifelink until end of turn.")
w_ = [g["cards"][i_] for i_ in Z(g, "bf") if "Wizard" in g["cards"][i_]["n"]]
ck(len(w_) == 1 and M.ot_bot_pt(g, w_[0])[0] == 1 and M.ot_bot_has(g, w_[0], "Lifelink"), "Circle of Power: Zauberer mit +1/+0 und Lebensverknüpfung", [l2_[2] for l2_ in g["log"][-3:]])
ck("Whenever you cast a noncreature spell" in g["botx"][w_[0]["n"]]["text"], "Circle of Power: Zauberer trägt seine Fähigkeit")


# ---- Version 306: Replenish, Runic Repetition
code, g = setup([])
e1_ = mk_(g, 1, "Test Segen", "Enchantment", "{3}{W}", "", "gy"); e2_ = mk_(g, 1, "Test Fluch", "Enchantment", "{4}{W}", "", "gy"); a_ = mk_(g, 1, "Test Relikt", "Artifact", "{6}", "", "gy")
au_ = mk_(g, 1, "Test Aura", "Enchantment — Aura", "{1}{W}", "Enchant creature", "gy")
plan_run(g, S_("Test Replenish"), "Return all enchantment cards from your graveyard to the battlefield.")
ck([x["id"] in Z(g, "bf") for x in (e1_, e2_, a_, au_)] == [True, True, False, False], "Replenish: beide Verzauberungen, kein Artefakt, keine Aura", g["log"][-1][2])
code, g = setup([])
f1_ = mk_(g, 1, "Test Rückblende", "Sorcery", "{3}{R}", "Draw a card.\nFlashback {5}{R}", "ex"); f2_ = mk_(g, 1, "Test Ohne", "Sorcery", "{6}{R}", "Draw a card.", "ex")
plan_run(g, S_("Test Repetition"), "Return target exiled card with flashback you own to your hand.")
ck(f1_["id"] in Z(g, "hand") and f2_["id"] in Z(g, "ex"), "Runic Repetition: nur die Karte mit Flashback", g["log"][-1][2])
code, g = setup([])
ck(plan_run(g, S_("Test Repetition"), "Return target exiled card with flashback you own to your hand.") is None, "Runic Repetition: ohne Ziel nicht")


# ---- Version 305: Crux of Fate (nur Drachen), Crisis of Conscience (alles außer Ländern und Spielsteinen)
code, g = setup([])
d_ = mk_(g, 0, "Test Drache", "Creature — Dragon", "{4}{R}{R}", "Flying", "bf", "6/6"); d2_ = mk_(g, 0, "Test Drache", "Creature — Dragon", "{4}{R}{R}", "Flying", "bf", "6/6")
b_ = new(g, 0, "Test Bear", "bf")
ck(M.ot_bot_wipe_parse("Destroy all Dragon creatures.") == (["ty_Dragon"], "destroy", False) and M.ot_wipe_hit(d_, ["ty_Dragon"], g) and not M.ot_wipe_hit(b_, ["ty_Dragon"], g),
   "Crux of Fate: nur Drachen werden getroffen")
cx_ = "Choose one —\n• Destroy all Dragon creatures.\n• Destroy all non-Dragon creatures."
mb_ = new(g, 1, "Test Bear", "bf")
ck((M.ot_fx_modal(g, 1, S_("Test Crux"), cx_) or [""])[0] == "Destroy all Dragon creatures.", "Crux of Fate: der Computer wählt den Modus, der den Gegner trifft")
tk_ = new(g, 0, "Test Bear", "bf"); tk_["tok"] = True; ld_ = new(g, 0, "Plains", "bf")
ck([M.ot_wipe_hit(x, ["nonland_nt"], g) for x in (d_, tk_, ld_)] == [True, False, False], "Crisis of Conscience: Spielsteine und Länder bleiben")
ck(M.ot_bot_wipe_parse("Destroy all nonland, nontoken permanents.") == (["nonland_nt"], "destroy", False), "Crisis of Conscience: Modus wird verstanden")
ck(M.ot_wipe_label("ty_Dragon") == "alle Kreaturen vom Typ Dragon" and M.ot_wipe_label("nonland_nt").startswith("alle bleibenden"), "Beschriftungen der neuen Massenentfernungen")


# ---- Version 304: Maestro's Gift, Cabaretti Confluence, Will of the Temur
code, g = setup([])
b_ = new(g, 1, "Test Bear", "bf")
plan_run(g, S_("Test Gift"), "Create a token that's a copy of target creature you control. That token gains haste until end of turn.")
tk_ = [g["cards"][i_] for i_ in Z(g, "bf") if g["cards"][i_]["tok"]]
ck(len(tk_) == 1 and tk_[0]["n"] == "Test Bear" and M.ot_bot_has(g, tk_[0], "Haste") and not tk_[0].get("exend"), "Maestro's Gift: Kopie mit Eile bleibt", g["log"][-1][2])
code, g = setup([])
b_ = new(g, 1, "Test Bear", "bf")
plan_run(g, S_("Test Cabaretti"), "Create a token that's a copy of target creature you control. It gains haste. Sacrifice it at the beginning of the next end step.")
ck(sum(1 for i_ in Z(g, "bf") if g["cards"][i_]["tok"]) == 1, "Cabaretti Confluence: Kopie im Spiel", g["log"][-1][2])
with M.OT_LOCK:
    M.ot_set_phase(g, "end")
ck(sum(1 for i_ in Z(g, "bf") if g["cards"][i_]["tok"]) == 0 and b_["id"] in Z(g, "bf") and any("wird geopfert" in l_[2] for l_ in g["log"][-4:]),
   "Cabaretti Confluence: Kopie wird zum Endsegment geopfert", [l_[2] for l_ in g["log"][-4:]])
code, g = setup([])
mk_(g, 0, "Test Relikt", "Artifact", "{6}", "{T}: Draw a card.", "bf"); mk_(g, 0, "Test Legende", "Legendary Creature — God", "{9}", "", "bf", "9/9")
plan_run(g, S_("Test Temur"), "Create a token that's a copy of target permanent, except it's a 4/4 Dragon creature with flying in addition to its other types.")
tk_ = [g["cards"][i_] for i_ in Z(g, "bf") if g["cards"][i_]["tok"]]
ck(len(tk_) == 1 and tk_[0]["n"] == "Test Relikt (Dragon 4/4)" and M.ot_bot_pt(g, tk_[0]) == (4, 4) and M.ot_bot_has(g, tk_[0], "Flying") and "Artifact" in tk_[0]["t"],
   "Will of the Temur: Artefakt-Kopie als Drache 4/4 mit Flugfähigkeit, keine Legende", (g["log"][-1][2], tk_))


# ---- Version 303: Will of the Mardu, Will of the Sultai, Will of the Abzan
code, g = setup([])
for _ in range(3):
    new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Mardu"), "Create a number of 1/1 red Warrior creature tokens equal to the number of creatures target player controls.")
ck(sum(1 for i_ in Z(g, "bf") if g["cards"][i_]["tok"]) == 3, "Will of the Mardu: drei Krieger bei drei Kreaturen des Gegners", g["log"][-1][2])
code, g = setup(["Forest"] * 4)
b_ = new(g, 1, "Test Bear", "bf")
plan_run(g, S_("Test Sultai"), "Put X +1/+1 counters on target creature, where X is the number of lands you control. It gains trample until end of turn.")
ck(b_["cnt"] == 4 and M.ot_bot_has(g, b_, "Trample"), "Will of the Sultai: vier Marken und Trampelschaden auf dieselbe Kreatur", g["log"][-1][2])
code, g = setup([])
l_ = new(g, 1, "Test Shockland", "gy"); new(g, 1, "Plains", "gy")
plan_run(g, S_("Test Sultai"), "Target player mills three cards. Return all land cards from your graveyard to the battlefield tapped.")
ck(l_["id"] in Z(g, "bf") and l_["tap"], "Will of the Sultai: Länder aus dem Friedhof getappt", g["log"][-1][2])
code, g = setup([])
new(g, 0, "Test Bear", "bf")
st_ = plan_run(g, S_("Test Abzan"), "Any number of target opponents each sacrifice a creature with the greatest power among creatures that player controls and lose 3 life.")
ck(st_ is not None and g["seats"][0]["life"] == 37, "Will of the Abzan: Opfer und 3 Leben", g["log"][-1][2])


# ---- Version 302: Windswift Slice (überzähliger Schaden), Brokers Charm (+1/+0 und Schaden)
code, g = setup([])
x_ = mk_(g, 1, "Test Riese", "Creature — Giant", "{5}{G}", "", "bf", "6/6"); y_ = mk_(g, 0, "Test Opfer", "Creature — Elf", "{3}{G}", "", "bf", "3/2")
st_ = plan_run(g, S_("Test Slice"), "Target creature you control deals damage equal to its power to target creature you don't control. "
               "Create a number of 1/1 green Elf Warrior creature tokens equal to the amount of excess damage dealt this way.")
ck(st_ is not None and g["seats"][1]["bot_todo"]["target"] == y_["id"] and sum(1 for i_ in Z(g, "bf") if g["cards"][i_]["n"] == "Elf Warrior 1/1") == 4,
   "Windswift Slice: 6 Schaden auf Widerstand 2 ergibt vier Elfen", g["log"][-1][2])
bt_ = "Target creature you control gets +1/+0 until end of turn. It deals damage equal to its power to target creature or planeswalker an opponent controls."
code, g = setup([])
x_ = mk_(g, 1, "Test Riese", "Creature — Giant", "{5}{G}", "", "bf", "2/2"); y_ = mk_(g, 0, "Test Opfer", "Creature — Elf", "{3}{G}", "", "bf", "3/3")
st_ = plan_run(g, S_("Test Brokers"), bt_)
ck(st_ is not None and g["seats"][1]["bot_todo"]["target"] == y_["id"] and M.ot_bot_pt(g, x_)[0] == 3, "Brokers Charm: +1/+0 macht den Schaden tödlich", g["log"][-1][2])
code, g = setup([])
x_ = mk_(g, 1, "Test Riese", "Creature — Giant", "{5}{G}", "", "bf", "2/2"); y_ = mk_(g, 0, "Test Opfer", "Creature — Elf", "{3}{G}", "", "bf", "3/4")
ck(plan_run(g, S_("Test Brokers"), bt_) is None, "Brokers Charm: ohne tödlichen Schaden nicht")


# ---- Version 301: Recurring Insight, Traverse Eternity (Karten nach Handkarten bzw. Manawert)
code, g = setup([])
for _ in range(3):
    new(g, 0, "Plains", "hand")
n_ = len(Z(g, "hand"))
plan_run(g, S_("Test Insight"), "Draw cards equal to the number of cards in target opponent's hand.")
ck(len(Z(g, "hand")) == n_ + 3, "Recurring Insight: drei Karten bei drei Handkarten des Gegners", len(Z(g, "hand")) - n_)
code, g = setup([])
mk_(g, 1, "Test Relikt", "Artifact", "{4}", "", "bf"); mk_(g, 1, "Test Riese", "Creature — Giant", "{5}{R}", "", "bf", "6/6")
n_ = len(Z(g, "hand"))
plan_run(g, S_("Test Eternity"), "Draw cards equal to the greatest mana value among historic permanents you control.")
ck(len(Z(g, "hand")) == n_ + 4, "Traverse Eternity: nur historische Karten zählen (4, nicht 6)", len(Z(g, "hand")) - n_)
n_ = len(Z(g, "hand"))
plan_run(g, S_("Test Temur"), "Target player draws cards equal to the greatest mana value among permanents you control.")
ck(len(Z(g, "hand")) == n_ + 6, "Will of the Temur: höchster Manawert aller eigenen Karten", len(Z(g, "hand")) - n_)


# ---- Version 300: Abenteuer-Hälfte als Gegenzauber (Mesmeric Glare), Zauber zurück auf die Hand (Take It Back)
def adv_counter(text, foe="{2}{G}", foe_text="Destroy all creatures."):
    code, g = setup(["Island"] * 3)
    g["active"] = 0
    for _ in range(3):
        new(g, 1, "Test Bear", "bf")
    w_ = mk_(g, 0, "Test Ziel", "Sorcery", foe, foe_text, "hand")
    c_ = mk_(g, 1, "Test Sprite // Test Glare", "Creature — Faerie // Instant — Adventure", "{U}{U} // {2}{U}", "Flying\n//\n" + text, "hand", "2/1")
    act(code, "play", id=w_["id"], pay=[])
    drive(g, code)
    return g, w_, c_
g, w_, c_ = adv_counter("Counter target spell with mana value 3 or less. (Then exile this card. You may cast the creature later from exile.)")
ck(w_["id"] in H(g, "gy") and c_["id"] in Z(g, "ex") and sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Bear") == 3,
   "Mesmeric Glare: Massenentfernung mit Manawert 3 neutralisiert, Karte im Exil", [x[2] for x in g["log"][-6:]])
ck(M.ot_imp_ok(g, 1, c_), "Mesmeric Glare: Kreatur bleibt aus dem Exil spielbar", c_.get("imp"))
g, w_, c_ = adv_counter("Return target spell to its owner's hand. (Then exile this card.)")
ck(w_["id"] in H(g, "hand") and c_["id"] in Z(g, "ex") and sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Bear") == 3,
   "Take It Back: Zauber geht auf die Hand zurück und wirkt nicht", [x[2] for x in g["log"][-6:]])
fh_ = "Choose one —\n• Draw a card.\n• Return target spell or creature to its owner's hand.\n• Creatures you control get +1/+2 until end of turn."
g, w_, c_, L_ = counter_(fh_)
ck(w_["id"] in H(g, "hand") and c_["id"] in Z(g, "gy"), "Fatehold Charm: Zauber zurück auf die Hand", L_[-6:])


# ---- Version 299: Gegenzauber als Modus (Cryptic Command, Dromar's Charm, Soul Manipulation, Silumgar's Command)
cc_ = "Choose two —\n• Counter target spell.\n• Return target permanent to its owner's hand.\n• Tap all creatures your opponents control.\n• Draw a card."
g, w_, c_, L_ = counter_(cc_)
ck(w_["id"] in H(g, "gy") and any("wählt für Test Konter: Counter target spell. / " in x for x in L_) and c_["id"] in Z(g, "gy"),
   "Cryptic Command: Gegenzauber und ein zweiter Modus, angesagt", L_[-6:])
ck(len(Z(g, "hand")) == 1, "Cryptic Command: zweiter Modus zieht eine Karte", L_[-6:])
dc_ = "Choose one —\n• You gain 5 life.\n• Counter target spell.\n• Target creature gets -2/-2 until end of turn."
g, w_, c_, L_ = counter_(dc_)
ck(w_["id"] in H(g, "gy") and g["seats"][1]["life"] == 40, "Dromar's Charm: nur der Gegenzauber-Modus", L_[-6:])
sm_t = "Choose one or both —\n• Counter target creature spell.\n• Return target creature card from your graveyard to your hand."
g, w_, c_, L_ = counter_(sm_t, pre=lambda g: new(g, 1, "Test Bear", "gy"))
ck(w_["id"] in H(g, "gy") and any(g["cards"][x]["n"] == "Test Bear" for x in Z(g, "hand")), "Soul Manipulation: beide Modi", L_[-6:])
g, w_, c_, L_ = counter_(sm_t, foe_t="Artifact", pre=lambda g: new(g, 1, "Test Bear", "gy"))
ck(w_["id"] in H(g, "bf"), "Soul Manipulation: Artefakt lässt sich nicht neutralisieren", L_[-6:])
g, w_, c_, L_ = counter_("Choose two —\n• Counter target noncreature spell.\n• Destroy target planeswalker.", foe_t="Artifact")
ck(w_["id"] in H(g, "bf") and c_["id"] in Z(g, "hand"), "„Choose two“ ohne zweiten möglichen Modus: nicht wirkbar", L_[-6:])


# ---- Version 298: Gegenzauber mit Grenzen (Disdainful Stroke, Drown in the Loch, Launch Mishap, Disallow, Deny the Witch)
g, w_, c_, L_ = counter_("Counter target spell with mana value 4 or greater.")
ck(w_["id"] in H(g, "gy"), "Disdainful Stroke: Manawert 5 wird neutralisiert", L_[-5:])
g, w_, c_, L_ = counter_("Counter target spell with mana value 3 or less.")
ck(w_["id"] in H(g, "bf") and c_["id"] in Z(g, "hand"), "Manawert 5 ist für „3 or less“ kein Ziel", L_[-5:])
lo_ = "Counter target spell with mana value less than or equal to the number of cards in its controller's graveyard."
g, w_, c_, L_ = counter_(lo_)
ck(w_["id"] in H(g, "bf"), "Drown in the Loch: leerer Friedhof, kein Ziel", L_[-5:])
g, w_, c_, L_ = counter_(lo_, pre=lambda g: [new(g, 0, "Plains", "gy") for _ in range(5)])
ck(w_["id"] in H(g, "gy"), "Drown in the Loch: fünf Karten im Friedhof reichen für Manawert 5", L_[-5:])
lm_ = "Counter target creature or planeswalker spell. Create a 1/1 colorless Thopter artifact creature token with flying."
g, w_, c_, L_ = counter_(lm_)
ck(w_["id"] in H(g, "gy") and sum(1 for x in Z(g, "bf") if g["cards"][x]["tok"]) == 1, "Launch Mishap: Kreatur neutralisiert, ein Thopter", L_[-5:])
g, w_, c_, L_ = counter_(lm_, foe_t="Artifact")
ck(w_["id"] in H(g, "bf"), "Launch Mishap: Artefakt ist kein Ziel", L_[-5:])
g, w_, c_, L_ = counter_("Counter target spell, activated ability, or triggered ability. Its controller loses life equal to the number of creatures you control.",
                         pre=lambda g: [new(g, 1, "Test Bear", "bf") for _ in range(2)])
ck(w_["id"] in H(g, "gy") and g["seats"][0]["life"] == 38, "Deny the Witch: 2 Leben bei zwei Kreaturen", L_[-5:])
# ---- Version 297: Suchmuster werden nicht ständig neu übersetzt
import time
code, g = setup([])
tx_ = "Destroy target creature.\nYou gain 3 life."
for _ in range(2):
    M.ot_bot_fx_plan(g, 1, S_("Test Tempo"), tx_)
n_ = len(re._cache)
M.ot_bot_fx_plan(g, 1, S_("Test Tempo"), tx_)
ck(re._MAXCACHE >= 8000 and len(re._cache) == n_ and n_ > 512, "Musterspeicher: alle Muster des Satzplaners passen hinein", n_)
# ---- Version 296: Gegenzauber mit Zusatzwirkung (Absorb, Undermine, Thought Collapse, Confirm Suspicions, Saw It Coming, Fierce Guardianship)
g, w_, c_, L_ = counter_("Counter target spell. You gain 3 life.")
ck(w_["id"] in H(g, "gy") and any("neutralisiert Test Ziel" in x for x in L_) and g["seats"][1]["life"] == 43, "Absorb: neutralisiert und 3 Leben", L_[-5:])
g, w_, c_, L_ = counter_("Counter target spell. Its controller loses 3 life.")
ck(w_["id"] in H(g, "gy") and g["seats"][0]["life"] == 37, "Undermine: Beherrscher verliert 3 Leben", L_[-5:])
g, w_, c_, L_ = counter_("Counter target spell. Its controller mills three cards.")
ck(w_["id"] in H(g, "gy") and len(H(g, "gy")) == 4, "Thought Collapse: Beherrscher mahlt drei Karten", L_[-5:])
g, w_, c_, L_ = counter_("Counter target spell.\nInvestigate three times.")
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["tok"]) == 3, "Confirm Suspicions: drei Hinweise", L_[-5:])
g, w_, c_, L_ = counter_("Counter target spell.\nForetell {1}{U}")
ck(w_["id"] in H(g, "gy"), "Saw It Coming: Foretell-Zeile stört nicht", L_[-5:])
g, w_, c_, L_ = counter_("Counter target spell. You win the lottery.")
ck(c_["id"] in Z(g, "hand") and w_["id"] in H(g, "bf"), "unbekannter Zusatz: der Computer rät nicht", L_[-5:])
fg_ = "If you control a commander, you may cast this spell without paying its mana cost.\nCounter target noncreature spell."
def cmd_(g):
    b_ = new(g, 1, "Test Bear", "bf"); b_["cmd"] = True
g, w_, c_, L_ = counter_(fg_, lands=(), foe_t="Enchantment", pre=cmd_)
ck(w_["id"] in H(g, "gy") and c_["id"] in Z(g, "gy"), "Fierce Guardianship: mit Commander ohne Manakosten", L_[-5:])
g, w_, c_, L_ = counter_(fg_, lands=(), foe_t="Enchantment")
ck(w_["id"] in H(g, "bf") and c_["id"] in Z(g, "hand"), "Fierce Guardianship: ohne Commander und ohne Mana nicht", L_[-5:])
# ---- Version 294: Riveteers Confluence – Land aus dem Friedhof getappt; Prismari Charm – 1 Schaden
code, g = setup([])
ld_ = new(g, 1, "Test Shockland", "gy")
st_ = plan_run(g, S_("Test Riveteers Confluence"), "You may put a land card from your hand or graveyard onto the battlefield tapped.")
ck(st_ is not None and ld_["id"] in Z(g, "bf") and ld_["tap"], "Riveteers Confluence: Land aus dem Friedhof getappt ins Spiel", g["log"][-1][2])
code, g = setup([])
l0_ = g["seats"][0]["life"]
st_ = plan_run(g, S_("Test Prismari Charm"), "Test Prismari Charm deals 1 damage to each of one or two targets.")
ck(st_ is not None, "Prismari Charm: 1 Schaden wird verstanden", g["log"][-1][2])

# ---- Version 293: Obscura Charm – mehrfarbige bleibende Karte mit Manawert ≤3 getappt zurück
code, g = setup([])
dr_ = new(g, 1, "Test Drake", "gy"); new(g, 1, "Test Ogre", "gy")
st_ = plan_run(g, S_("Test Obscura Charm"), "Return target multicolored permanent card with mana value 3 or less from your graveyard to the battlefield tapped.")
ck(st_ is not None and dr_["id"] in Z(g, "bf") and dr_["tap"], "Obscura Charm: der mehrfarbige Drache kommt getappt zurück", g["log"][-1][2])
code, g = setup([])
new(g, 1, "Test Ogre", "gy")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Obscura Charm"), "Return target multicolored permanent card with mana value 3 or less from your graveyard to the battlefield tapped.") is None,
   "Obscura Charm: einfarbiger Oger zählt nicht")

# ---- Version 292: Crop Rotation – Nichtstandardland aus der Bibliothek aufs Spielfeld
code, g = setup([])
sh_ = new(g, 1, "Test Shockland", "lib")
st_ = plan_run(g, S_("Test Crop"), "Search your library for a land card, put that card onto the battlefield, then shuffle.")
new_ = [g["cards"][x] for x in Z(g, "bf") if M.otland_type(g["cards"][x]["t"]) and "Basic" not in g["cards"][x]["t"]]
ck(st_ is not None and new_, "Crop Rotation: ein Nichtstandardland kommt aufs Spielfeld", [l[2] for l in g["log"][-4:]])

# ---- Version 291: Thrilling Encore – nur Kreaturen, die in diesem Zug gestorben sind
code, g = setup([])
gi_ = new(g, 0, "Test Giant", "bf"); M.ot_move(g, 0, gi_, "bf", "gy")
og_ = new(g, 0, "Test Ogre", "gy")  # lag schon vorher im Friedhof
st_ = plan_run(g, S_("Test Encore"), "Put onto the battlefield under your control all creature cards in all graveyards that were put there from the battlefield this turn.")
ck(st_ is not None and gi_["id"] in Z(g, "bf") and og_["id"] in H(g, "gy"), "Thrilling Encore: nur der Riese (in diesem Zug gestorben) kommt zum Computer", g["log"][-1][2])

# ---- Version 290: Temur Charm – kleine Kreaturen können nicht blocken
code, g = setup(["Mountain"] * 3)
ogr_ = new(g, 1, "Test Ogre", "bf"); be_ = new(g, 0, "Test Knight", "bf"); g["seats"][1].pop("bot_atk", None)
st_ = plan_run(g, S_("Test Temur"), "Creatures with power 3 or less can't block this turn.")
ck(st_ is not None and (be_.get("eot") or {}).get("noblk") and [x["id"] for x in M.ot_bot_safe_attackers(g, 1, 0)] == [ogr_["id"]],
   "Temur Charm: der Ritter (Stärke 3) kann nicht blocken, der Oger greift sicher an", [be_.get("eot"), g["log"][-1][2]])
code, g = setup(["Mountain"] * 3)
g["seats"][1].pop("bot_atk", None)
ck(M.ot_bot_fx_plan(g, 1, S_("Test Temur"), "Creatures with power 3 or less can't block this turn.") is None, "Temur Charm: ohne Angreifer nicht")

# ---- Version 289: Special Move (Foot Toss) – Spieler mit wenig Leben besiegen, eigene Kreatur opfern
code, g = setup([])
og_ = new(g, 1, "Test Ogre", "bf"); og_["etb"] = -5
g["seats"][0]["life"] = 3
st_ = plan_run(g, S_("Test Special"), "Target creature you control deals damage equal to its power to any other target. Then sacrifice it.")
ck(st_ is not None and g["seats"][0]["life"] <= 0 and og_["id"] in Z(g, "gy"), "Special Move: Oger trifft den Spieler und wird geopfert", [g["seats"][0]["life"], g["log"][-2:]])
code, g = setup([])
new(g, 1, "Test Bear", "bf"); sp_ = new(g, 1, "Test Ogre", "hand")
ck(M.ot_bot_fx_plan(g, 1, sp_, "Target creature you control deals damage equal to its power to any other target. Then sacrifice it.") is None,
   "Special Move: ohne lohnendes Ziel opfert der Computer nichts")

# ---- Version 288: Shatter the Source – Schaden an Kreatur, Planeswalker oder Schlacht
code, g = setup([])
gi_ = new(g, 0, "Test Giant", "bf")
st_ = plan_run(g, S_("Test Shatter"), "Test Shatter deals 6 damage to target creature, planeswalker, or battle.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(st_ is not None and td_.get("target") == gi_["id"], "Shatter the Source: Riese als Ziel", td_)

# ---- Version 287: Rootcast Apprenticeship – eigenen Spielstein kopieren, Ziel-Spieler erzeugt Eichhörnchen
code, g = setup([])
tk_ = new(g, 1, "Test Bear", "bf"); tk_["tok"] = True
n0_ = len(Z(g, "bf"))
st_ = plan_run(g, S_("Test Rootcast"), "Create a token that's a copy of target token you control.\nTarget player creates a 1/1 green Squirrel creature token.")
ck(st_ is not None and len(Z(g, "bf")) == n0_ + 2 and sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Bear") == 2,
   "Rootcast Apprenticeship: Spielstein kopiert und Eichhörnchen erzeugt", [g["cards"][x]["n"] for x in Z(g, "bf")])

# ---- Version 286: Road of Return – Commander aus der Kommandozone auf die Hand
code, g = setup([])
cm_ = next((g["cards"][x] for x in Z(g, "cz") if g["cards"][x].get("cmd")), None)
if cm_ is None:
    cm_ = new(g, 1, "Test Giant", "cz"); cm_["cmd"] = True
cm_["casts"] = 1
st_ = plan_run(g, S_("Test Road"), "Put your commander into your hand from the command zone.")
ck(st_ is not None and cm_["id"] in Z(g, "hand"), "Road of Return: Commander kommt auf die Hand", g["log"][-1][2])

# ---- Version 285: Confluences – eigene Kreatur konspiriert; Goad nur im Mehrspieler
code, g = setup([])
og_ = new(g, 1, "Test Ogre", "bf"); new(g, 1, "Test Bear", "hand")
st_ = plan_run(g, S_("Test Obscura"), "Target creature connives. (Draw a card, then discard a card. If you discarded a nonland card, put a +1/+1 counter on that creature.)")
ck(st_ is not None and "konspiriert" in g["log"][-1][2], "Obscura Confluence: eigene Kreatur konspiriert", g["log"][-1][2])
code, g = setup([])
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Maestros"), "Goad each creature target player controls.") is None, "Maestros Confluence: Goad im Zweikampf nicht")

# ---- Version 284: Lorehold Charm – Artefakt (kein Spielstein) opfern, Artefakt zurückholen
code, g = setup([])
ri_ = new(g, 0, "Test Ring", "bf")
st_ = plan_run(g, S_("Test Lorehold"), "Each opponent sacrifices a nontoken artifact of their choice.")
ck(st_ is not None and "Mensch opfert ein Artefakt (kein Spielstein) eigener Wahl" in g["log"][-1][2], "Lorehold Charm: Mensch soll ein Artefakt opfern", g["log"][-1][2])
code, g = setup([])
ri_ = new(g, 1, "Test Ring", "gy")
st_ = plan_run(g, S_("Test Lorehold"), "Return target artifact or creature card with mana value 2 or less from your graveyard to the battlefield.")
ck(st_ is not None and ri_["id"] in Z(g, "bf"), "Lorehold Charm: Artefakt mit Manawert 1 kommt zurück ins Spiel", g["log"][-1][2])

# ---- Version 283: Riveteers Charm – Opfern nach größtem Manawert, „they control“ vor „with“
code, g = setup([])
new(g, 0, "Test Bear", "bf"); wk_ = new(g, 0, "Test Walker", "bf")
st_ = plan_run(g, S_("Test Riveteers"), "Target opponent sacrifices a creature or planeswalker they control with the greatest mana value among creatures and planeswalkers they control.")
pr_ = [p for p in g["prompts"] if p["kind"] == "wipe" and p.get("to") == 0]
ck(st_ is not None and pr_ and pr_[-1]["ids"] == [wk_["id"]], "Riveteers Charm: Mensch muss den Planeswalker (höchster Manawert) opfern", pr_[-1:] if pr_ else g["log"][-2:])

# ---- Version 282: Clan Defiance – Kreatur mit und ohne Flugfähigkeit
code, g = setup([])
be_ = new(g, 0, "Test Bear", "bf"); fl_ = new(g, 0, "Test Drake", "bf")
st_ = plan_run(g, S_("Test Defiance"), "Test Defiance deals 3 damage to target creature with flying.\nTest Defiance deals 3 damage to target creature without flying.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(st_ is not None and td_.get("target") == fl_["id"] and td_.get("rest") == [be_["id"]], "Clan Defiance: Flieger und Bär als zwei Ziele", td_)

# ---- Version 281: Prismari Command – selbst ziehen und abwerfen, Schatz erzeugen
code, g = setup([])
for n_ in ("Test Bear", "Test Ogre"):
    new(g, 1, n_, "hand")
h0_ = len(Z(g, "hand"))
st_ = plan_run(g, S_("Test Prismari"), "Target player draws two cards, then discards two cards.\nTarget player creates a Treasure token.")
ck(st_ is not None and len(Z(g, "hand")) == h0_ and len(Z(g, "gy")) == 2 and any(g["cards"][x]["n"] == "Treasure" for x in Z(g, "bf")),
   "Prismari Command: Computer zieht 2, wirft 2 ab und erzeugt einen Schatz", [l[2] for l in g["log"][-4:]])

# ---- Version 280: Drown in Dreams – zweimal X Karten mahlen
code, g = setup([])
n0_ = len(H(g, "lib"))
st_ = plan_run(g, S_("Test Drown"), "Target player mills twice 3 cards.")
ck(st_ is not None and len(H(g, "lib")) == n0_ - 6, "Drown in Dreams: der Gegner mahlt 6 Karten", [n0_, len(H(g, "lib"))])

# ---- Version 279: Hull Breach – Artefakt und Verzauberung
code, g = setup([])
ri_ = new(g, 0, "Test Ring", "bf"); an_ = new(g, 0, "Test Anthem", "bf")
st_ = plan_run(g, S_("Test Breach"), "Destroy target artifact and target enchantment.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(st_ is not None and td_.get("target") == ri_["id"] and td_.get("rest") == [an_["id"]], "Hull Breach: Artefakt und Verzauberung als Ziele", td_)
code, g = setup([])
new(g, 0, "Test Ring", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Breach"), "Destroy target artifact and target enchantment.") is None, "Hull Breach: ohne gegnerische Verzauberung nicht wirkbar")

# ---- Version 278: Naya Charm – Karte aus dem Friedhof, alle Kreaturen eines Gegners tappen
code, g = setup([])
dv_ = new(g, 1, "Test Ogre", "gy")
st_ = plan_run(g, S_("Test Naya"), "Return target card from a graveyard to its owner's hand.")
ck(st_ is not None and dv_["id"] in Z(g, "hand"), "Naya Charm: Karte aus dem eigenen Friedhof auf die Hand", Z(g, "hand"))
code, g = setup([])
og_ = new(g, 1, "Test Ogre", "bf")
b1_ = new(g, 0, "Test Bear", "bf"); b2_ = new(g, 0, "Test Knight", "bf")
st_ = plan_run(g, S_("Test Naya"), "Tap all creatures target player controls.")
ck(st_ is not None and b1_["tap"] and b2_["tap"] and not og_["tap"], "Naya Charm: alle Kreaturen des Gegners getappt", g["log"][-1][2])

# ---- Version 277: Rakdos Charm – jede Kreatur schadet ihrem Beherrscher
code, g = setup([])
for n_ in ("Test Bear", "Test Ogre", "Test Knight"):
    new(g, 0, n_, "bf")
new(g, 1, "Test Bear", "bf")
st_ = plan_run(g, S_("Test Rakdos"), "Each creature deals 1 damage to its controller.")
ck(st_ is not None and g["seats"][0]["life"] == 37 and g["seats"][1]["life"] == 39, "Rakdos Charm: Mensch 3 Schaden, Computer 1 Schaden",
   [g["seats"][0]["life"], g["seats"][1]["life"]])
code, g = setup([])
new(g, 1, "Test Bear", "bf"); new(g, 1, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf")
rc_ = new(g, 1, "Test Bear", "hand")
ck(M.ot_bot_fx_plan(g, 1, rc_, "Each creature deals 1 damage to its controller.") is None, "Rakdos Charm: nicht wirken, wenn der Computer mehr Kreaturen hat")

# ---- Version 276: Return of the Wildspeaker – nur Nicht-Menschen
code, g = setup([])
og_ = new(g, 1, "Test Ogre", "bf"); kn_ = new(g, 1, "Test Knight", "bf")
st_ = plan_run(g, S_("Test Wildspeaker"), "Non-Human creatures you control get +3/+3 until end of turn.")
ck(st_ is not None and (og_.get("eot") or {}).get("p") == 3 and not (kn_.get("eot") or {}).get("p"),
   "Return of the Wildspeaker: Oger +3/+3, menschlicher Ritter nicht", [og_.get("eot"), kn_.get("eot")])
# ---- Version 273: Calamity of the Titans
code, g = setup([])
new(g, 1, "Test Titan", "hand")
wk_ = new(g, 0, "Test Walker", "bf"); og_ = new(g, 0, "Test Ogre", "bf")
st_ = plan_run(g, S_("Test Calamity"), "As an additional cost to cast this spell, reveal a colorless creature card from your hand.\nExile each creature and planeswalker with mana value less than the revealed card's mana value.")
bw_ = g["seats"][1].get("bot_wipe") or {}
ck(st_ is not None and bw_.get("what") == ["cpmvle4"] and bw_.get("act") == "exile" and M.ot_wipe_hit(wk_, bw_["what"], g),
   "Calamity of the Titans: Manawert 5 vorgezeigt, Kreaturen und Planeswalker bis Manawert 4 ins Exil", bw_)
code, g = setup([])
ck(plan_run(g, dict(S_("Test Calamity"), id="h1"), "As an additional cost to cast this spell, reveal a colorless creature card from your hand.\nExile each creature and planeswalker with mana value less than the revealed card's mana value.") is None,
   "Calamity of the Titans: ohne farblose Kreaturenkarte nicht wirkbar")

# ---- Version 271: Schutz vor jeder Farbe
code, g = setup([])
og_ = new(g, 1, "Test Ogre", "bf")
g["active"], g["phase"] = 1, "main1"
st_ = plan_run(g, S_("Test Immunity"), "Target creature you control gains protection from each color until end of turn.")
ck(st_ is not None and M.ot_prot_cols(g, og_) == set("WUBRG"), "Eldritch Immunity: Oger hat Schutz vor jeder Farbe", og_.get("eot"))
be_ = new(g, 0, "Test Bear", "bf")
ck(not M.ot_evade_ok(g, be_, og_) and M.ot_evade_ok(g, new(g, 0, "Test Golem", "bf"), og_), "Schutz: grüner Bär darf nicht blocken, farblose Artefaktkreatur schon")
code, g = setup([])
kn_ = new(g, 1, "Test Knight", "bf")
st_ = plan_run(g, S_("Test Will"), "Creatures you control gain lifelink, indestructible, and protection from each color until end of turn.")
ck(st_ is not None and M.ot_bot_has(g, kn_, "Lifelink") and M.ot_prot_cols(g, kn_) == set("WUBRG"), "Akroma's Will: Lebensverknüpfung, Unzerstörbar und Schutz", kn_.get("eot"))

# ---- Version 270: Change of Plans – zwei Kreaturen konspirieren
code, g = setup([])
og_ = new(g, 1, "Test Ogre", "bf"); be_ = new(g, 1, "Test Bear", "bf")
new(g, 1, "Test Divination", "hand")
st_ = plan_run(g, S_("Test Plans"), "Each of 2 target creatures you control connive. You may have any number of them phase out. (To have a creature connive, draw a card, then discard a card.)")
L_ = [l[2] for l in g["log"][-3:]]
ck(st_ is not None and sum(1 for l in L_ if "konspiriert" in l) == 2, "Change of Plans: beide Kreaturen konspirieren", L_)

# ---- Version 269: Deploy the Gatewatch
code, g = setup([])
wk_ = new(g, 1, "Test Walker", "lib"); ar_ = new(g, 1, "Test Archmage", "lib"); wk2_ = new(g, 1, "Test Walker", "lib")
n0_ = len(Z(g, "lib"))
st_ = plan_run(g, S_("Test Gatewatch"), "Look at the top seven cards of your library. Put up to two planeswalker cards from among them onto the battlefield. Put the rest on the bottom of your library in a random order.")
ck(st_ is not None and ar_["id"] in Z(g, "bf") and sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Walker") == 1 and len(Z(g, "lib")) == n0_ - 2,
   "Deploy the Gatewatch: Archmage und ein Test Walker (keine zweite Legende), Rest unter die Bibliothek", [g["log"][-1][2]])
lw_ = next(x for x in (wk_, wk2_) if x["id"] in Z(g, "lib"))
ck(Z(g, "lib").index(lw_["id"]) < 5, "Deploy the Gatewatch: der übrige Test Walker liegt jetzt unten in der Bibliothek", Z(g, "lib").index(lw_["id"]))

# ---- Version 267: Portent – verzögert ziehen
code, g = setup([])
st_ = plan_run(g, S_("Test Portent"), "Look at the top three cards of target player's library, then put them back in any order. You may have that player shuffle.\nDraw a card at the beginning of the next turn's upkeep.")
ck(st_ is not None and any(d["draws"] == [[1, 1, False]] for d in g.get("delayed") or []), "Portent: verzögerter Auslöser zum Ziehen vorgemerkt", g.get("delayed"))

# ---- Version 266: Ghastly Conscription
code, g = setup([])
dd_ = [new(g, 0, n_, "gy") for n_ in ("Test Bear", "Test Ogre", "Test Knight")]
new(g, 1, "Test Bear", "gy")
st_ = plan_run(g, S_("Test Conscription"), "Exile all creature cards from target player's graveyard in a face-down pile, shuffle that pile, then manifest those cards. (To manifest a card, put it onto the battlefield face down as a 2/2 creature.)")
ck(st_ is not None and all(x["id"] in Z(g, "bf") and x["fd"] and x.get("own") == 0 for x in dd_) and M.ot_bot_pt(g, dd_[1]) == (2, 2),
   "Ghastly Conscription: drei Kreaturen des Menschen verdeckt als 2/2 beim Computer", [g["log"][-1][2]])

# ---- Version 265: Reins of Power
code, g = setup([])
og_ = new(g, 0, "Test Ogre", "bf"); og2_ = new(g, 0, "Test Ogre", "bf")
og_["tap"] = True
be_ = new(g, 1, "Test Bear", "bf")
g["active"], g["phase"] = 1, "main1"
st_ = plan_run(g, dict(S_("Test Reins"), id="h1"), "Untap all creatures you control and all creatures target opponent controls. You and that opponent each gain control of all creatures the other controls until end of turn. Those creatures gain haste until end of turn.")
ck(st_ is not None and og_["id"] in Z(g, "bf") and be_["id"] in H(g, "bf") and not og_["tap"] and og_.get("back") == 0 and be_.get("back") == 1,
   "Reins of Power: Oger zum Computer (enttappt), Bär zum Menschen, Rückgabe vorgemerkt", [g["log"][-1][2]])

# ---- Version 264: Become the Avalanche
code, g = setup([])
og_ = new(g, 1, "Test Ogre", "bf")
og_["cnt"] = 1
be_ = new(g, 1, "Test Bear", "bf")
g["active"], g["phase"] = 1, "main1"
h0_ = len(Z(g, "hand"))
st_ = plan_run(g, S_("Test Avalanche"), "Draw a card for each creature you control with power 4 or greater. Then creatures you control get +X/+X until end of turn, where X is the number of cards in your hand.")
x_ = len(Z(g, "hand"))
ck(st_ is not None and x_ == h0_ + 1, "Become the Avalanche: eine Karte für den 4/4-Oger", [g["log"][-1][2], h0_, x_])
ck(any("erhalten +%d/+%d bis Zugende" % (x_, x_) in l[2] for l in g["log"][-2:]) and (be_.get("eot") or {}).get("p") == x_,
   "Become the Avalanche: X = Handkarten nach dem Ziehen", [g["log"][-1][2], x_, be_.get("eot")])

# ---- Version 263: Unfinished Business
code, g = setup([])
og_ = new(g, 1, "Test Ogre", "gy")
bl_ = new(g, 1, "Test Blade", "gy")
st_ = plan_run(g, S_("Test Business"), "Return target creature card from your graveyard to the battlefield, then return up to two target Aura and/or Equipment cards from your graveyard to the battlefield attached to that creature.")
ck(st_ is not None and og_["id"] in Z(g, "bf") and bl_["id"] in Z(g, "bf") and bl_.get("att") == og_["id"],
   "Unfinished Business: Oger zurück, Test Blade an ihm angelegt", [g["log"][-1][2]])

# ---- Version 262: Storm of Souls
code, g = setup([])
cr_ = [new(g, 1, n_, "gy") for n_ in ("Test Bear", "Test Ogre", "Test Knight")]
st_ = plan_run(g, S_("Test Storm"), "Return all creature cards from your graveyard to the battlefield. Each of them is a 1/1 Spirit with flying in addition to its other types.")
ck(st_ is not None and all(x["id"] in Z(g, "bf") for x in cr_), "Storm of Souls: alle drei Kreaturen kommen zurück", [g["log"][-1][2]])
ck(all(M.ot_bot_pt(g, x) == (1, 1) and M.ot_bot_has(g, x, "Flying") and "Spirit" in x["t"] for x in cr_),
   "Storm of Souls: 1/1-Geister mit Flugfähigkeit", [(M.ot_bot_pt(g, x), x["t"]) for x in cr_])
with M.OT_LOCK:
    M.ot_move(g, 1, cr_[0], "bf", "gy")
ck(cr_[0]["t"] == "Creature — Bear" and not cr_[0].get("anim"), "Storm of Souls: im Friedhof wieder die normale Karte", cr_[0]["t"])

# ---- Version 261: Spree – nur Modi mit lohnender Wirkung, Zusatzkosten je Modus
code, g = setup(["Plains"] * 3)
bo_ = new(g, 0, "Test Boots", "bf")
r_ = new(g, 1, "Test Raid", "hand")
L = run(g, code)
ck(any("wählt für Test Raid (Spree): Destroy target artifact." in l for l in L) and bo_["id"] in H(g, "gy"),
   "Spree: Computer wählt „Destroy target artifact“ und zerstört Test Boots", L)
ck(not any("Destroy target enchantment" in l for l in L), "Spree: ohne gegnerische Verzauberung kein zweiter Modus", L)

# ---- Version 260: Grip of Phyresis
code, g = setup([])
bl_ = new(g, 0, "Test Blade", "bf")
st_ = plan_run(g, S_("Test Grip"), "Gain control of target Equipment, then create a 0/0 black Phyrexian Germ creature token and attach that Equipment to it.")
gm_ = next((g["cards"][x] for x in Z(g, "bf") if "Germ" in g["cards"][x]["n"]), None)
ck(st_ is not None and bl_["id"] in Z(g, "bf") and gm_ is not None and bl_.get("att") == gm_["id"],
   "Grip of Phyresis: Test Blade gehört jetzt dem Computer und hängt am Keim", [g["log"][-1][2]])

# ---- Version 258: Rituale – Mana in den Manapool, damit eine sonst zu teure Karte wirken
code, g = setup(["Mountain"] * 2)
r_ = new(g, 1, "Test Ritual", "hand")
o_ = new(g, 1, "Test Ogre", "hand")
L = run(g, code)
ck(r_["id"] in Z(g, "gy") and o_["id"] in Z(g, "bf"), "Ritual: Test Ritual gewirkt, dann Test Ogre mit Mana aus dem Manapool", L)
ck(any("(Pool)" in l and "Test Ogre" in l for l in L), "Ritual: Bezahlung nennt das Mana aus dem Pool", L)
code, g = setup(["Mountain"] * 2)
r_ = new(g, 1, "Test Ritual", "hand")
L = run(g, code)
ck(r_["id"] in Z(g, "hand"), "Ritual: ohne lohnende Karte bleibt das Ritual auf der Hand", L)

# ---- Version 257: Past in Flames – Spontanzauber und Hexereien im Friedhof mit Flashback
code, g = setup(["Island"] * 6)
for n_ in ("Test Divination", "Test Divination"):
    new(g, 1, n_, "gy")
st_ = plan_run(g, S_("Test Flames"), "Each instant and sorcery card in your graveyard gains flashback until end of turn. The flashback cost is equal to its mana cost.")
ck(st_ is not None and g["seats"][1].get("fb_all") == g["tn"], "Past in Flames: Friedhof bekommt bis Zugende Flashback", g["seats"][1].get("fb_all"))
L = run(g, code)
ck(any(l.startswith("Computer wirkt Test Divination aus dem Friedhof") for l in L) and any(l.startswith("Flashback (Regel") for l in L) and sum(1 for l in L if l == "Test Divination von Computer wird aufgelöst und geht ins Exil.") >= 1 and not any(l == "Test Divination von Computer wird aufgelöst und geht in den Friedhof." for l in L),
   "Past in Flames: Computer wirkt Test Divination mit Flashback aus dem Friedhof, danach Exil", L)
code, g = setup(["Island"] * 6)
new(g, 1, "Test Divination", "gy")
ck(plan_run(g, dict(S_("Test Flames"), id="h1"), "Each instant and sorcery card in your graveyard gains flashback until end of turn. The flashback cost is equal to its mana cost.") is not None,
   "Past in Flames: beim Auflösen immer ausführen")

# ---- Version 256: Stomp, +1/+1-Marken verteilen
code, g = setup([])
b_ = new(g, 1, "Test Bear", "bf")
st_ = plan_run(g, S_("Test Charm"), "Distribute two +1/+1 counters among one or two target creatures.")
ck(st_ is not None and b_.get("cnt", 0) == 2, "Marken verteilen: beide +1/+1-Marken auf die eigene Kreatur", b_.get("cnt"))
code, g = setup([])
l0_ = g["seats"][0]["life"]
st_ = plan_run(g, S_("Test Stomp"), "Damage can't be prevented this turn. Test Stomp deals 2 damage to any target.")
ck(st_ is not None and g["seats"][0]["life"] == l0_ - 2, "Stomp: „Damage can't be prevented“ stört nicht, 2 Schaden", g["seats"][0]["life"])

# ---- Version 255: Abenteuer – der Computer wirkt die Hexerei-Hälfte, später die Kreatur aus dem Exil
code, g = setup(["Forest"])
g["seats"][1]["z"]["lib"] = []
fl_ = new(g, 1, "Forest", "lib")
c = new(g, 1, "Test Stalk // Test Steps", "hand")
L = run(g, code)
ck(any("als Abenteuer „Test Steps“" in l for l in L), "Abenteuer: Computer wirkt die Hexerei-Hälfte", L)
ck(fl_["id"] in Z(g, "bf"), "Abenteuer: Test Steps holt das Standardland aufs Spielfeld", L)
ck(c["id"] in Z(g, "ex") and (c.get("imp") or {}).get("adv"), "Abenteuer: Karte geht ins Exil und bleibt spielbar", (c.get("imp"), L))
for _ in range(2):
    new(g, 1, "Forest", "bf")
g["tn"] += 1
g["active"], g["phase"] = 1, "main1"
g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g["tn"]
for x in Z(g, "bf"):
    g["cards"][x]["tap"] = False
L = run(g, code)
ck(c["id"] in Z(g, "bf") and not c.get("imp"), "Abenteuer: Kreatur wird später aus dem Exil gewirkt", L)

# ---- Version 254: Schatz wird nicht als Zusatzkosten gewählt (sonst doppelt geopfert: Absturz in der Testrunde)
code, g = setup([])
with M.OT_LOCK:
    M.ot_make_token(g, 1, "Treasure", "Token Artifact — Treasure", text="{T}, Sacrifice this token: Add one mana of any color.")
zs_ = M.ot_bot_zus(g, 1, S_("Test Sac"), "As an additional cost to cast this spell, sacrifice an artifact.")
ck(zs_ is None or not zs_.get("sac"), "Zusatzkosten: Schatz (Manaquelle) wird nicht als zu opfernde Karte gewählt", zs_)
with M.OT_LOCK:
    M.ot_alt_apply(g, 1, S_("Test Sac"), {"sac": "nichtda"})
ck(any("nicht mehr im Spiel" in str(l[2]) for l in g["log"][-2:]), "Zusatzkosten: fehlende Opferkarte führt nicht zum Absturz")

# ---- Version 254: Zauber aus fremder Bibliothek wird ausgeführt, obwohl er im Friedhof des Besitzers landet
code, g = table()
for b_ in ("Island", "Island", "Island"):
    new(g, 1, b_, "bf")
dv_ = new(g, 0, "Test Divination", "lib")
g["active"], g["phase"] = 1, "main1"
with M.OT_LOCK:
    for f_ in M.ot_bot_fx_plan(g, 1, new(g, 1, "Test Bear", "bf"), "Choose an opponent at random. Exile the top card of that player's library. Until end of turn, you may play that card and you may spend mana as though it were mana of any color to cast it. When you cast a spell this way, its owner loses life equal to its mana value.") or []:
        f_()
h0_ = len(g["seats"][1]["z"]["hand"])
L_ = run(g, code)
ck(dv_["id"] in g["seats"][0]["z"]["gy"] and any("Test Divination" in l and "zieht" in l for l in L_),
   "The Ruinous Powers: Test Divination aus dem Exil gewirkt, Wirkung ausgeführt, Karte im Friedhof des Besitzers", L_[-8:])

# ---- Version 253: Artefakte beleben, Everything-Marken, verliehene Schlüsselwörter
code, g = setup([])
mo1_ = new(g, 1, "Test Monument", "bf")
cy_ = new(g, 1, "Test Bear", "bf")
plan_run(g, cy_, "Each noncreature artifact you control becomes a 4/4 artifact creature until end of turn.")
aw_ = new(g, 1, "Test Awakener", "bf")
ck(M.ot_bot_has(g, mo1_, "Flying") and not M.ot_bot_has(g, new(g, 1, "Test Ogre", "bf"), "Flying"),
   "Cyberdrive Awakener: andere Artefaktkreaturen haben Flugfähigkeit, andere Kreaturen nicht")
ck("Creature" in mo1_["t"] and M.ot_bot_pt(g, mo1_) == (4, 4), "Cyberdrive Awakener: Artefakt wird bis Zugende 4/4-Artefaktkreatur", (mo1_["t"], M.ot_bot_pt(g, mo1_)))
with M.OT_LOCK:
    M.ot_move(g, 1, mo1_, "bf", "gy")
ck("Creature" not in mo1_["t"] and not mo1_.get("anim"), "Belebung endet beim Verlassen des Spielfelds", mo1_["t"])
code, g = setup([])
mo2_ = new(g, 1, "Test Monument", "bf")
plan_run(g, new(g, 1, "Test Bear", "bf"), "Put a +1/+1 counter on each of up to three target noncreature artifacts.")
ck(mo2_.get("cnt") == 1, "Katsumasa: +1/+1-Marke auf eigenes Nichtkreatur-Artefakt", mo2_.get("cnt"))
code, g = setup(["Forest"])
om_ = new(g, 1, "Test Bear", "bf")
plan_run(g, om_, "Put an everything counter on each of up to one target land and up to one target creature.")
fo_ = [g["cards"][y] for y in Z(g, "bf") if g["cards"][y]["n"] == "Forest"][0]
ck(fo_.get("evc") and M.ot_bot_mana(g, fo_) == [(1, "WUBRG")] and om_.get("evc"), "Omo: Wald mit Everything-Marke gibt Mana jeder Farbe, Kreatur markiert", M.ot_bot_mana(g, fo_))
ck(M.OT_ATKSELF.match("Whenever Omo enters or attacks, put an everything counter on each of up to one target land and up to one target creature.").group(1) == "Omo",
   "„enters or attacks“ wird als eigener Angriffs-Auslöser erkannt")

# ---- Version 252: Karten aus fremden Bibliotheken
code, g = setup(["Island", "Swamp"])
b1_ = new(g, 0, "Test Bolt", "lib"); b2_ = new(g, 0, "Mountain", "lib")
plan_run(g, S_("Siphon Insight", "{U}{B}"), "Look at the top two cards of target opponent's library. Exile one of them face down and put the other on the bottom of that library. "
         "You may play the exiled card for as long as it remains exiled, and you may spend mana as though it were mana of any color to cast that spell.")
got_ = [x for x in (b1_, b2_) if x["id"] in Z(g, "ex")]
ck(len(got_) == 1 and got_[0].get("own") == 0 and got_[0].get("fd") and (got_[0].get("imp") or {}).get("until") == "forever",
   "Siphon Insight: eine gegnerische Karte verdeckt beim Computer im Exil, dauerhaft spielbar", [(x["n"], x.get("own"), x.get("imp")) for x in (b1_, b2_)])
other_ = b2_ if got_ and got_[0] is b1_ else b1_
ck(H(g, "lib")[0] == other_["id"], "Siphon Insight: die andere Karte liegt unter der Bibliothek")
g["tn"] = g.get("tn", 0) + 5
ck(M.ot_imp_ok(g, 1, got_[0]), "Siphon Insight: auch in späteren Zügen spielbar")
code, g = setup(["Island"])
g["seats"][0]["life"] = 40
bo_ = new(g, 0, "Test Bolt", "lib")
rp_ = new(g, 1, "Test Bear", "bf")
plan_run(g, rp_, "Choose an opponent at random. Exile the top card of that player's library. Until end of turn, you may play that card and you may spend mana as though it were mana of any color to cast it. When you cast a spell this way, its owner loses life equal to its mana value.")
ck(bo_["id"] in Z(g, "ex") and M.ot_imp_ok(g, 1, bo_), "The Ruinous Powers: gegnerische Karte beim Computer im Exil, bis Zugende spielbar")
ck(M.ot_bot_cast(g, 1, [0], dry=True) is not None, "The Ruinous Powers: Computer kann Test Bolt mit blauem Mana wirken (Mana jeder Farbe)")
with M.OT_LOCK:
    M.ot_move(g, 1, bo_, "ex", "st")
ck(g["seats"][0]["life"] == 39, "The Ruinous Powers: Besitzer verliert Leben in Höhe des Manawerts", g["seats"][0]["life"])
with M.OT_LOCK:
    M.ot_move(g, 1, bo_, "st", "gy")
ck(bo_["id"] in H(g, "gy"), "The Ruinous Powers: der Zauber kommt in den Friedhof seines Besitzers")
g["tn"] += 1
code, g = setup([])
for n_ in ("Forest", "Mountain", "Test Bolt"):
    new(g, 0, n_, "lib")
for n_ in ("Forest", "Forest", "Forest"):
    new(g, 1, n_, "lib")
je_ = new(g, 1, "Test Bear", "bf")
plan_run(g, je_, "Each player exiles the top X cards of their library, where X is the amount of mana spent to cast Jeleva.")
ck(len([y for y in H(g, "ex") if g["cards"][y].get("jel") == je_["id"]]) == 2 and len([y for y in Z(g, "ex") if g["cards"][y].get("jel") == je_["id"]]) == 2,
   "Jeleva: jeder Spieler legt X = 2 Karten (Manawert) ins Exil", (H(g, "ex"), Z(g, "ex")))
bolt_ = [g["cards"][y] for y in g["seats"][0]["z"]["ex"] + g["seats"][0]["z"]["lib"] if g["cards"][y]["n"] == "Test Bolt"][0]
if bolt_["id"] in H(g, "ex"):
    g["phase"] = "combat"
    life0_ = g["seats"][0]["life"]
    plan_run(g, je_, "You may cast an instant or sorcery spell from among cards exiled with Jeleva without paying its mana cost.")
    ck(bolt_["id"] in H(g, "gy"), "Jeleva greift an: Test Bolt aus dem Exil ohne Manakosten gewirkt, danach im Friedhof des Besitzers", [str(l[2]) for l in g["log"][-3:]])
code, g = setup([])
g["monarch"] = 0
mq_ = new(g, 1, "Test Bear", "bf")
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, mq_, "if an opponent is the monarch, create a 1/1 black Assassin creature token with deathtouch and haste.")
ck(any(g["cards"][y]["n"].startswith("Assassin") or "Assassin" in g["cards"][y]["n"] for y in Z(g, "bf")), "Queen Marchesa: Assassine, wenn ein Gegner Monarch ist",
   [g["cards"][y]["n"] for y in Z(g, "bf")])
g["monarch"] = 1
nb_ = len(Z(g, "bf"))
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, mq_, "if an opponent is the monarch, create a 1/1 black Assassin creature token with deathtouch and haste.")
ck(len(Z(g, "bf")) == nb_, "Queen Marchesa: kein Assassine, wenn der Computer selbst Monarch ist")

# ---- Version 251: Monarch (Regel 724)
code, g = setup([])
qm_ = new(g, 1, "Test Bear", "bf")
plan_run(g, qm_, "When this creature enters, you become the monarch.".split(", ", 1)[1].capitalize())
ck(g.get("monarch") == 1, "Monarch: „you become the monarch“ macht den Computer zum Monarchen", g.get("monarch"))
lib0 = len(Z(g, "lib"))
with M.OT_LOCK:
    M.ot_end_step(g)
ck(len(Z(g, "lib")) == lib0 - 1 and any("Monarch" in str(l[2]) and "zieht 1 Karte" in str(l[2]) for l in g["log"][-2:]), "Monarch zieht im eigenen Endsegment",
   [str(l[2]) for l in g["log"][-2:]])
g["active"] = 0
lib0 = len(Z(g, "lib"))
with M.OT_LOCK:
    M.ot_end_step(g)
ck(len(Z(g, "lib")) == lib0, "Monarch zieht nicht im Endsegment eines anderen")
act(code, "monarch")
ck(g.get("monarch") == 0, "Monarch: Mensch setzt sich selbst als Monarch")
act(code, "concede")
ck(g.get("monarch") == 1 and g["seats"][0]["conceded"], "Monarch: scheidet der Monarch aus, wird der Spieler am Zug Monarch", g.get("monarch"))
ck(M.ot_view(g, HUMAN).get("monarch") == 1, "Ansicht enthält den Monarchen")

# ---- Version 249: Bojuka Bog (Pflicht), Acidic Slime, Rupture Spire
code, g = setup([])
bb_ = new(g, 1, "Mountain", "bf")
ck(M.ot_bot_fx_plan(g, 1, bb_, "Exile target player's graveyard.") is not None, "Bojuka Bog: Auslöser einer bleibenden Karte wirkt auch bei kleinem Friedhof")
code, g = setup([])
mo_ = new(g, 0, "Test Monument", "bf")
sl_ = new(g, 1, "Test Giant", "bf")
plan_run(g, sl_, "Destroy target artifact, enchantment, or land.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == mo_["id"] or mo_["id"] not in g["seats"][0]["z"]["bf"],
   "Acidic Slime: gegnerisches Artefakt wird Ziel", (td_, [str(l[2]) for l in g["log"][-3:]]))
code, g = setup(["Mountain"])
rs_ = new(g, 1, "Mountain", "bf")
plan_run(g, rs_, "Sacrifice it unless you pay {1}.")
ck(rs_["id"] in Z(g, "bf"), "Rupture Spire: mit ungetapptem Land bezahlt und behalten", [str(l[2]) for l in g["log"][-2:]])
for x in Z(g, "bf"):
    g["cards"][x]["tap"] = True
rs2_ = new(g, 1, "Mountain", "bf")
plan_run(g, rs2_, "Sacrifice it unless you pay {1}.")
ck(rs2_["id"] in Z(g, "gy"), "Rupture Spire: ohne Mana geopfert", [str(l[2]) for l in g["log"][-2:]])

# ---- Version 248: Mirko (Rückkehr mit Finalitätsmarke)
MIR_ = "You may return target creature card with power less than Test Theorist's from your graveyard to the battlefield with a finality counter on it."
code, g = setup([])
th_ = new(g, 1, "Test Theorist", "bf"); th_["cnt"] = 2  # Stärke 4
gi_ = new(g, 1, "Test Giant", "gy"); el_ = new(g, 1, "Test Elf", "gy")
pg_ = M.ot_bot_pt(g, gi_)[0]
plan_run(g, th_, MIR_)
back_ = [x for x in (gi_, el_) if x["id"] in Z(g, "bf")]
ck(len(back_) == 1 and back_[0].get("fin") and M.ot_bot_pt(g, back_[0])[0] < 4, "Mirko: eine schwächere Kreatur mit Finalitätsmarke zurück", [str(l[2]) for l in g["log"][-2:]])
if back_:
    with M.OT_LOCK:
        M.ot_move(g, 1, back_[0], "bf", "gy")
    ck(back_[0]["id"] in Z(g, "ex"), "Finalitätsmarke: stirbt sie, geht sie ins Exil")

# ---- Version 247: Doctor Doom (Länder abwerfen)
code, g = setup(["Mountain"] * 5)
dd_ = new(g, 1, "Test Doom", "bf"); new(g, 1, "Mountain", "hand"); new(g, 1, "Mountain", "hand")
l0_ = g["seats"][0]["life"]
plan_run(g, S_("Daretti, Scrap Savant"), "Discard up to two cards, then draw that many cards.")
ck(g["seats"][0]["life"] == l0_ - 1, "Doctor Doom: zwei Länder in einem Vorgang abgeworfen, Gegner verliert 1 Leben", (l0_, g["seats"][0]["life"], [str(l[2]) for l in g["log"][-3:]]))
gi_ = new(g, 1, "Test Giant", "hand")
with M.OT_LOCK:
    M.ot_move(g, 1, gi_, "hand", "gy")
ck(g["seats"][0]["life"] == l0_ - 1, "Doctor Doom: Nichtland abgeworfen, kein Lebensverlust")

# ---- Version 246: Zimone (erster X-Zauber im Zug), Mirko (Überwachen)
code, g = setup([])
an_ = new(g, 1, "Test Analyst", "bf")
sp1_ = new(g, 1, "Test Giant", "hand"); sp1_["m"] = "{X}{R}"
sp2_ = new(g, 1, "Test Giant", "hand"); sp2_["m"] = "{X}{G}"
with M.OT_LOCK:
    M.ot_cast_triggers(g, 1, sp1_)
    M.ot_cast_triggers(g, 1, sp2_)
ck(an_.get("cnt") == 2, "Zimone: nur der erste X-Zauber im Zug gibt zwei Marken", an_.get("cnt"))
th_ = new(g, 1, "Test Theorist", "bf")
plan_run(g, th_, "Surveil 2.")
ck(th_.get("cnt") == 1, "Mirko: Überwachen gibt eine Marke", [str(l[2]) for l in g["log"][-2:]])

# ---- Version 245: Jean-Luc Picard (historische bleibende Karte betritt)
code, g = setup([])
lu_ = new(g, 1, "Test Luminary", "bf"); h0_ = len(Z(g, "hand"))
gi_ = new(g, 1, "Test Giant", "bf")
with M.OT_LOCK:
    M.ot_perm_enter_triggers(g, 1, gi_)
ck(len(Z(g, "hand")) == h0_, "Picard: nicht historischer Riese, keine Karte")
mo_ = new(g, 1, "Test Monument", "bf")
with M.OT_LOCK:
    M.ot_perm_enter_triggers(g, 1, mo_)
ck(len(Z(g, "hand")) == h0_ + 1, "Picard: Artefakt mit Manawert 6, eine Karte", [str(l[2]) for l in g["log"][-2:]])
with M.OT_LOCK:
    M.ot_perm_enter_triggers(g, 1, lu_)
ck(len(Z(g, "hand")) == h0_ + 1, "Picard: „another“ – er selbst löst nicht aus")

# ---- Version 244: Hero's Blade
code, g = setup([])
hb_ = new(g, 1, "Test Heros Blade", "bf"); gi_ = new(g, 1, "Test Giant", "bf"); ka_ = new(g, 1, "Test Kaalia", "bf")
with M.OT_LOCK:
    M.ot_enter_triggers(g, 1, gi_)
ck(not hb_.get("att"), "Hero's Blade: nicht legendärer Riese bekommt die Ausrüstung nicht")
with M.OT_LOCK:
    M.ot_enter_triggers(g, 1, ka_)
ck(hb_.get("att") == ka_["id"], "Hero's Blade: legendäre Kaalia wird ausgerüstet", [str(l[2]) for l in g["log"][-2:]])

# ---- Version 243: Yennett, Cryptic Sovereign
YEN_ = "Reveal the top card of your library. You may cast it without paying its mana cost if its mana value is odd. If you don't cast it, draw a card."
code, g = setup([])
ye_ = new(g, 1, "Test Giant", "bf"); z_ = g["seats"][1]["z"]
odd_ = next((n for n in ("Test Ogre", "Test Giant", "Test Elf", "Test Knight", "Test Bear") if M.ot_mv(new(g, 1, n, "gy")) % 2 == 1), None)
top_ = new(g, 1, odd_, "lib"); z_["lib"].remove(top_["id"]); z_["lib"].append(top_["id"])
h0_ = len(Z(g, "hand"))
plan_run(g, ye_, YEN_)
ck(top_["id"] in Z(g, "bf") and len(Z(g, "hand")) == h0_, "Yennett: ungerader Manawert, ohne Manakosten ins Spiel", (odd_, [str(l[2]) for l in g["log"][-2:]]))
la_ = new(g, 1, "Mountain", "lib"); z_["lib"].remove(la_["id"]); z_["lib"].append(la_["id"])
plan_run(g, ye_, YEN_)
ck(la_["id"] in Z(g, "hand"), "Yennett: Land (Manawert 0) wird gezogen", [str(l[2]) for l in g["log"][-2:]])

# ---- Version 242: Kaalia of the Vast, Canopy Gargantuan
code, g = setup([])
ka_ = new(g, 1, "Test Kaalia", "bf"); wy_ = new(g, 1, "Test Wyrm", "hand"); gi_ = new(g, 1, "Test Giant", "hand")
pa_ = {"atk": [{"id": ka_["id"], "n": ka_["n"], "p": 2, "cmd": False}], "total": 2, "to": 0}
with M.OT_LOCK:
    M.ot_attack_triggers(g, 1, pa_)
ck(wy_["id"] in Z(g, "bf") and wy_["tap"] and gi_["id"] in Z(g, "hand") and pa_["total"] == 8, "Kaalia: Drache getappt und angreifend, zusammen 8",
   [str(l[2]) for l in g["log"][-3:]])
code, g = setup([])
cg_ = new(g, 1, "Test Colossus", "bf"); gi_ = new(g, 1, "Test Giant", "bf")
t_ = M.ot_bot_pt(g, gi_)[1]
plan_run(g, cg_, "Put a number of +1/+1 counters on each other creature you control equal to that creature's toughness.")
ck(gi_.get("cnt") == t_, "Canopy Gargantuan: Marken in Höhe der Widerstandskraft", gi_.get("cnt"))

# ---- Version 240: Herald's Horn, Twilight Prophet (Segen der Stadt)
code, g = setup([])
gi_ = new(g, 1, "Test Giant", "bf"); hh_ = new(g, 1, "Test Colossus", "bf")
top_ = new(g, 1, "Test Giant", "lib"); z_ = g["seats"][1]["z"]
z_["lib"].remove(top_["id"]); z_["lib"].append(top_["id"])
hh_["chosen"] = "Giant"
plan_run(g, hh_, "Look at the top card of your library. If it's a creature card of the chosen type, you may reveal it and put it into your hand.")
ck(top_["id"] in Z(g, "hand"), "Herald's Horn: Riese oben, kommt auf die Hand", [str(l[2]) for l in g["log"][-2:]])
hh_["chosen"] = "Elf"
t2_ = g["cards"][z_["lib"][-1]]
plan_run(g, hh_, "Look at the top card of your library. If it's a creature card of the chosen type, you may reveal it and put it into your hand.")
ck(z_["lib"][-1] == t2_["id"] or "Elf" in t2_["t"], "Herald's Horn: falscher Typ bleibt oben")
code, g = setup([])
tp_ = new(g, 1, "Test Giant", "bf")
l0_ = g["seats"][1]["life"]
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, tp_, "if you have the city's blessing, reveal the top card of your library and put it into your hand. Each opponent loses X life and you gain X life, where X is that card's mana value.")
ck(g["seats"][1]["life"] == l0_ and any("kein Segen der Stadt" in str(l[2]) for l in g["log"][-2:]), "Twilight Prophet: ohne Segen keine Wirkung")
g["seats"][1]["city"] = True
top_ = new(g, 1, "Test Giant", "lib"); z_ = g["seats"][1]["z"]; z_["lib"].remove(top_["id"]); z_["lib"].append(top_["id"])
h0_ = g["seats"][0]["life"]; mv_ = M.ot_mv(top_)
with M.OT_LOCK:
    M.ot_bot_effect(g, 1, tp_, "if you have the city's blessing, reveal the top card of your library and put it into your hand. Each opponent loses X life and you gain X life, where X is that card's mana value.")
ck(top_["id"] in Z(g, "hand") and g["seats"][0]["life"] == h0_ - mv_ and g["seats"][1]["life"] == l0_ + mv_ and mv_ > 0, "Twilight Prophet: mit Segen Karte, X Leben",
   [str(l[2]) for l in g["log"][-3:]])

# ---- Version 239: „Whenever another Hero you control enters“ (Captain America)
code, g = setup([])
ca_ = new(g, 1, "Test Team Leader", "bf"); sk_ = new(g, 1, "Test Sidekick", "bf"); gi_ = new(g, 1, "Test Giant", "bf")
with M.OT_LOCK:
    M.ot_enter_triggers(g, 1, gi_)
ck(not ca_.get("cnt") and not gi_.get("cnt"), "Captain: Riese ist kein Held, keine Marken")
with M.OT_LOCK:
    M.ot_enter_triggers(g, 1, sk_)
ck(sk_.get("cnt") == 1 and ca_.get("cnt") == 1 and "Haste" in (sk_.get("eot") or {}).get("kw", []), "Captain: Held erhält Eile und Marke, Captain eine Marke",
   [str(l[2]) for l in g["log"][-4:]])

# ---- Version 238: Skullclamp, Kampfschaden-Auslöser für Typen (Olivia)
code, g = setup([])
gi_ = new(g, 1, "Test Giant", "bf"); cl_ = new(g, 1, "Test Clamp", "bf"); cl_["att"] = gi_["id"]
h0_ = len(Z(g, "hand"))
with M.OT_LOCK:
    M.ot_move(g, 1, gi_, "bf", "gy")
ck(len(Z(g, "hand")) == h0_ + 2 and cl_["id"] in Z(g, "bf"), "Skullclamp: ausgerüstete Kreatur stirbt, zwei Karten", [str(l[2]) for l in g["log"][-3:]])
code, g = setup([])
ou_ = new(g, 1, "Test Outlaw", "bf"); gi_ = new(g, 1, "Test Giant", "bf")
with M.OT_LOCK:
    M.ot_damage_triggers(g, 1, 0, [{"id": gi_["id"], "p": 4}])
ck(not any("Treasure" in g["cards"][x]["n"] for x in Z(g, "bf")), "Olivia: Riese ist kein Outlaw, kein Schatz")
with M.OT_LOCK:
    M.ot_damage_triggers(g, 1, 0, [{"id": ou_["id"], "p": 2}])
ck(any("Treasure" in g["cards"][x]["n"] for x in Z(g, "bf")), "Olivia: Schurke (Rogue) trifft, ein Schatz", [str(l[2]) for l in g["log"][-3:]])
ck(M.ot_dmgtyp_fits(g, ou_["id"], "Mutants, Ninjas, and/or Rogues") and not M.ot_dmgtyp_fits(g, ou_["id"], "Mutants, Ninjas, and/or Turtles"), "Typliste „and/or“")

# ---- Version 237: Ziel eines Typs bis Zugende, Connive, Daretti
code, g = setup([])
gi_ = new(g, 1, "Test Giant", "bf"); co_ = new(g, 1, "Test Colossus", "bf")
plan_run(g, S_("Kotori, Pilot Prodigy"), "Target artifact creature you control gains lifelink and vigilance until end of turn.")
ck("Lifelink" in (co_.get("eot") or {}).get("kw", []) and not gi_.get("eot"), "Kotori: nur die Artefaktkreatur erhält Lebensverknüpfung")
code, g = setup([])
gi_ = new(g, 1, "Test Giant", "bf"); og_ = new(g, 1, "Test Ogre", "bf")
h0_ = len(Z(g, "hand"))
plan_run(g, S_("Doctor Doom"), "Target Ogre you control gains menace until end of turn. It connives.")
ck("Menace" in (og_.get("eot") or {}).get("kw", []) and not gi_.get("eot") and len(Z(g, "hand")) == h0_ and any("konspiriert" in str(l[2]) for l in g["log"][-3:]),
   "Doctor Doom: Oger erhält Bedrohlich und konspiriert", [str(l[2]) for l in g["log"][-3:]])
code, g = setup(["Mountain"] * 5)
la_ = new(g, 1, "Mountain", "hand"); h0_ = len(Z(g, "hand"))
plan_run(g, S_("Daretti, Scrap Savant"), "Discard up to two cards, then draw that many cards.")
ck(la_["id"] in Z(g, "gy") and len(Z(g, "hand")) == h0_, "Daretti +2: Land abgeworfen, eine Karte gezogen", [str(l[2]) for l in g["log"][-2:]])

# ---- Version 236: Auslöser mit „if you control …“ und „you lose N life and …“
def trig_(g, c, txt):
    L0_ = len(g["log"])
    with M.OT_LOCK:
        M.ot_bot_effect(g, 1, c, txt)
    return [str(l[2]) for l in g["log"][L0_:]]
code, g = setup([])
sp_ = new(g, 1, "Test Elf", "bf")
L_ = trig_(g, sp_, "if you control an artifact, create a 1/1 colorless Thopter artifact creature token with flying.")
ck(any("Bedingung nicht erfüllt" in t for t in L_) and not any("Thopter" in g["cards"][x]["n"] for x in Z(g, "bf")), "Bedingung: ohne Artefakt kein Thopter", L_)
new(g, 1, "Test Colossus", "bf")
L_ = trig_(g, sp_, "if you control an artifact, create a 1/1 colorless Thopter artifact creature token with flying.")
ck(any("Thopter" in g["cards"][x]["n"] for x in Z(g, "bf")), "Bedingung: mit Artefakt ein Thopter", L_)
l0_ = g["seats"][1]["life"]
L_ = trig_(g, sp_, "you lose 1 life and amass Zombies 1.")
ck(g["seats"][1]["life"] == l0_ - 1 and any("Zombie Army" in g["cards"][x]["n"] for x in Z(g, "bf")), "Dreadhorde Invasion: 1 Leben und Heer", L_)
L_ = trig_(g, sp_, "you lose 1 life and create a 1/1 colorless Phyrexian Mite artifact creature token with toxic 1 and \"This token can't block.\"")
ck(g["seats"][1]["life"] == l0_ - 2 and any("Mite" in g["cards"][x]["n"] for x in Z(g, "bf")), "Skrelv's Hive: 1 Leben und Milbe", L_)

# ---- Version 235: Immortal Obligation, Jailbreak
IO_ = ("Return target creature card from an opponent's graveyard to the battlefield under their control with a duty counter on it. For as long as that "
       "creature has a duty counter on it, it is goaded, can't attack you or a permanent you control, and can't block creatures you control.")
code, g = setup(["Plains"] * 2)
gi_ = new(g, 0, "Test Giant", "gy")
ck(M.ot_bot_fx_plan(g, 1, S_("Immortal Obligation"), IO_) is None, "Immortal Obligation: zu zweit nicht")
gi_["duty"] = 1
ck(not M.ot_goad_ok(g, 0, gi_, 1) and M.ot_cant_block(g, gi_, 1) and not M.ot_cant_block(g, gi_, 2), "Pflichtmarke: greift den Computer nicht an, blockt seine Kreaturen nicht")
code, g = setup(["Plains"] * 2)
mo_ = new(g, 0, "Test Monument", "gy"); gi_ = new(g, 1, "Test Giant", "gy")
plan_run(g, S_("Jailbreak"), "Return target permanent card in an opponent's graveyard to the battlefield under their control. When that permanent enters, return up to one target permanent card with equal or lesser mana value from your graveyard to the battlefield.")
ck(mo_["id"] in H(g, "bf") and gi_["id"] in Z(g, "bf"), "Jailbreak: Monument zum Gegner, Riese zum Computer")

# ---- Version 234: Explosion of Riches
code, g = setup(["Mountain"] * 6)
h0_ = len(Z(g, "hand")); l0_ = g["seats"][0]["life"]
plan_run(g, S_("Explosion of Riches"), "Draw a card, then each other player may draw a card. Whenever a card is drawn this way, Explosion of Riches deals 5 damage to target opponent chosen at random from among your opponents.")
ck(len(Z(g, "hand")) == h0_ + 1 and g["seats"][0]["life"] == l0_ - 5, "Explosion of Riches: eine Karte, 5 Schaden am Gegner", (len(Z(g, "hand")) - h0_, l0_ - g["seats"][0]["life"]))

# ---- Version 231: Harvest Season
HS_ = "Search your library for up to X basic land cards, where X is the number of tapped creatures you control, put those cards onto the battlefield tapped, then shuffle."
code, g = setup(["Forest"] * 3)
c_ = S_("Harvest Season")
ck(M.ot_bot_fx_plan(g, 1, c_, M.ot_fx_counting(g, 1, c_, HS_)) is None, "Harvest Season: ohne getappte Kreaturen nicht")
for n_ in ("Test Giant", "Test Elf"):
    new(g, 1, n_, "bf")["tap"] = True
b0_ = len(Z(g, "bf"))
plan_run(g, c_, M.ot_fx_counting(g, 1, c_, HS_))
ck(len(Z(g, "bf")) == b0_ + 2, "Harvest Season: zwei Standardländer bei zwei getappten Kreaturen", len(Z(g, "bf")) - b0_)

# ---- Version 230: Funde der Abschluss-Testrunde (Ghostly Flicker mit Tapland)
code, g = setup([])
he_ = new(g, 1, "Test Herald", "bf"); mo_ = new(g, 1, "Test Moor", "bf"); mo_["tap"] = True
plan_run(g, S_("Ghostly Flicker"), "Exile two target artifacts, creatures, and/or lands you control, then return those cards to the battlefield under your control.")
ck(mo_["id"] in Z(g, "bf") and mo_["tap"], "Ghostly Flicker: Tapland kommt getappt zurück (614.1c)", mo_.get("tap"))
code, g = setup(["Island"])
he_ = new(g, 1, "Test Herald", "bf"); mo_ = new(g, 1, "Test Moor", "bf"); mo_["tap"] = True
is_ = g["cards"][Z(g, "bf")[0]]; is_["tap"] = True
plan_run(g, S_("Ghostly Flicker"), "Exile two target artifacts, creatures, and/or lands you control, then return those cards to the battlefield under your control.")
ck(not is_["tap"] and mo_["tap"], "Ghostly Flicker: wählt die getappte Insel statt des Taplands", (is_["tap"], mo_["tap"]))

# ---- Version 229: Skull Storm, Rile
code, g = setup(["Swamp"] * 9)
for x in list(g["seats"][0]["z"]["bf"]):
    if "Creature" in g["cards"][x]["t"]:
        g["seats"][0]["z"]["bf"].remove(x)
g["seats"][0]["life"] = 31
plan_run(g, S_("Skull Storm"), "Each opponent sacrifices a creature of their choice. Each opponent who can't loses half their life, rounded up.")
ck(g["seats"][0]["life"] == 15, "Skull Storm: ohne Kreatur 16 von 31 Leben verloren", g["seats"][0]["life"])
code, g = setup(["Mountain"])
gi_ = new(g, 1, "Test Giant", "bf"); el_ = new(g, 1, "Test Elf", "bf")
plan_run(g, S_("Rile"), "Rile deals 1 damage to target creature you control. That creature gains trample until end of turn. Draw a card.")
ck("Trample" in (gi_.get("eot") or {}).get("kw", []) and not el_.get("eot"), "Rile: Riese bekommt Trampelschaden, nicht der 1/1-Elf")

# ---- Version 228: Zusatzzug, Murmurs from Beyond, Invincible Hymn
code, g = setup(["Island"] * 5)
r0_ = g["turn"]
plan_run(g, S_("Time Warp"), "Target player takes an extra turn after this one.")
ck(g.get("xturns") == [1], "Time Warp: Zusatzzug vorgemerkt", g.get("xturns"))
M.ot_act(code, g["seats"][1]["client"], "pass", {}, 0, M.db)
LL_ = [str(l[2]) for l in g["log"]]
LL_ = LL_[max(k for k, t in enumerate(LL_) if t.startswith("Time Warp:")):]
rr_ = [int(re.match(r"Computer beendet den Zug\. Runde (\d+): Computer hat einen Zusatzzug", t).group(1)) for t in LL_
       if re.match(r"Computer beendet den Zug\. Runde (\d+): Computer hat einen Zusatzzug", t)]
ck(len(rr_) == 1 and not g.get("xturns") and not any(t.startswith(f"Computer beendet den Zug. Runde {rr_[0]}: Mensch") for t in LL_),
   "Time Warp: Computer ist gleich noch einmal am Zug (gleiche Runde)", (rr_, LL_))
code, g = setup(["Island"] * 3)
l0_ = list(g["seats"][1]["z"]["lib"][:3]); h0_ = len(Z(g, "hand"))
plan_run(g, S_("Murmurs from Beyond"), "Reveal the top three cards of your library. An opponent chooses one of them. Put that card into your graveyard and the rest into your hand.")
ck(len(Z(g, "hand")) == h0_ + 2 and sum(1 for x in l0_ if x in Z(g, "gy")) == 1, "Murmurs from Beyond: zwei auf die Hand, eine in den Friedhof")
code, g = setup(["Plains"] * 8)
g["seats"][1]["life"] = 20
plan_run(g, S_("Invincible Hymn"), "Count the number of cards in your library. Your life total becomes that number.")
ck(g["seats"][1]["life"] == len(g["seats"][1]["z"]["lib"]) and g["seats"][1]["life"] > 30, "Invincible Hymn: Leben = Bibliothek", g["seats"][1]["life"])
g["seats"][1]["life"] = 90
ck(M.ot_bot_fx_plan(g, 1, S_("Invincible Hymn"), "Count the number of cards in your library. Your life total becomes that number.") is None, "Invincible Hymn: bei viel Leben nicht")

# ---- Version 227: Gamble, Grab the Reins
code, g = setup(["Mountain"])
h0_ = len(Z(g, "hand")); l0_ = len(g["seats"][1]["z"]["lib"])
plan_run(g, S_("Gamble"), "Search your library for a card, put that card into your hand, discard a card at random, then shuffle.")
ck(len(g["seats"][1]["z"]["lib"]) == l0_ - 1 and len(Z(g, "hand")) == h0_, "Gamble: eine Karte gesucht, eine zufällig abgeworfen")
code, g = setup(["Mountain"] * 4)
gi_ = new(g, 0, "Test Giant", "bf"); gi_["tap"] = True; og_ = new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Grab the Reins"), "Until end of turn, you gain control of target creature and it gains haste.")
ck(og_["id"] in Z(g, "bf") and gi_["id"] in H(g, "bf"), "Grab the Reins: ungetappten Oger statt getappten Riesen übernommen")

# ---- Version 224: Land aus dem Friedhof (Wreck and Rebuild, Witherbloom Command)
code, g = setup(["Forest"] * 3)
sh_ = new(g, 1, "Test Shockland", "gy")
plan_run(g, S_("Wreck and Rebuild"), "Mill five cards, then you may put a land card from your graveyard onto the battlefield tapped.")
ck(sh_["id"] in Z(g, "bf") and sh_.get("tap"), "Wreck and Rebuild: Land getappt aus dem Friedhof ins Spiel")
code, g = setup(["Forest"] * 3)
sh_ = new(g, 1, "Test Shockland", "gy")
plan_run(g, S_("Witherbloom Command"), "Target player mills three cards, then you return a land card from your graveyard to your hand.")
ck(any(re.search(r"Witherbloom Command: Computer nimmt .+ aus dem Friedhof auf die Hand", str(l[2])) for l in g["log"][-5:]),
   "Witherbloom Command: Land aus dem Friedhof auf die Hand")

# ---- Version 223: Mob Rule
code, g = setup(["Swamp", "Forest"])
new(g, 0, "Test Shockland", "bf"); new(g, 0, "Test Bear", "bf"); ri_ = new(g, 0, "Test Ring", "bf"); new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Witherbloom Command"), "Destroy target noncreature, nonland permanent with mana value 2 or less.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == ri_["id"], "Witherbloom Command: Ring zerstören, kein Land und keine Kreatur", td_)
code, g = setup(["Mountain"] * 6)
gi_ = new(g, 0, "Test Giant", "bf"); el_ = new(g, 0, "Test Elf", "bf")
ck(M.ot_fx_modal(g, 1, S_("Mob Rule"), "Choose one —\n• Gain control of all creatures with power 4 or greater until end of turn. Untap those creatures. They gain haste until end of turn.\n• Gain control of all creatures with power 3 or less until end of turn. Untap those creatures. They gain haste until end of turn.") is not None,
   "Mob Rule: ein Modus wird gewählt")
plan_run(g, S_("Mob Rule"), "Gain control of all creatures with power 4 or greater until end of turn. Untap those creatures. They gain haste until end of turn.")
ck(gi_["id"] in Z(g, "bf") and el_["id"] in H(g, "bf") and "Haste" in (gi_.get("eot") or {}).get("kw", []), "Mob Rule: Riese übernommen, Elf bleibt")
ck(M.ot_bot_fx_plan(g, 1, S_("Mob Rule"), "Gain control of all creatures with power 3 or less until end of turn. Untap those creatures. They gain haste until end of turn.") is None,
   "Mob Rule: kleine Kreaturen (zusammen Stärke 1) lohnen nicht")

# ---- Version 221: Nameless Inversion, Fall of the Hammer, Gild, Temur Charm, Growth Spasm
code, g = setup(["Swamp"] * 2)
kn_ = new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Knight", "bf")
plan_run(g, S_("Nameless Inversion"), "Target creature gets +3/-3 and loses all creature types until end of turn.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == kn_["id"] and td_.get("act") == "destroy", "Nameless Inversion: Oger stirbt, nicht der Ritter (+3/-3)", td_)
code, g = setup(["Mountain"] * 2)
new(g, 1, "Test Giant", "bf"); og_ = new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Fall of the Hammer"), "Target creature you control deals damage equal to its power to another target creature.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == og_["id"], "Fall of the Hammer: Riese trifft den Oger", td_)
code, g = setup(["Swamp"] * 4)
new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Gild"), "Exile target creature. Create a Gold token.")
go_ = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"] == "Gold"]
ck(len(go_) == 1 and go_[0]["tok"] and "Artifact" in go_[0]["t"], "Gild: Gold-Spielstein erzeugt", [g["cards"][x]["n"] for x in Z(g, "bf")])
code, g = setup(["Forest"] * 3)
plan_run(g, S_("Growth Spasm"), "Search your library for a basic land card, put it onto the battlefield tapped, then shuffle. Create a 0/1 colorless Eldrazi Spawn creature token. It has \"Sacrifice this token: Add {C}.\"")
ck(any("Eldrazi Spawn" in g["cards"][x]["n"] for x in Z(g, "bf")), "Growth Spasm: Eldrazi-Spawn erzeugt", [g["cards"][x]["n"] for x in Z(g, "bf")])
code, g = setup(["Forest", "Island", "Mountain"])
new(g, 1, "Test Giant", "bf"); og_ = new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Temur Charm"), "Target creature you control gets +1/+1 until end of turn. It fights target creature you don't control.") is not None,
   "Temur Charm: Kampf-Modus erkannt")

# ---- Version 220: Landsuche-Varianten, Kaya's Wrath, Sleep of the Dead, Sleep
code, g = setup(["Forest"] * 3)
for t_ in ("Search your library for a basic land card, reveal that card, put it into your hand, then shuffle.",
           "Search your library for a Plains, Island, Swamp, Mountain, or Forest card and put that card onto the battlefield. Then shuffle.",
           "Search your library for up to two basic land cards and/or Desert cards, put them onto the battlefield tapped, then shuffle."):
    ck(M.ot_bot_fx_plan(g, 1, S_("Test Land Search"), t_) is not None, "Landsuche erkannt", t_[:60])
code, g = setup(["Island"] * 5)  # Fund aus Testrunde 219: keine Kopie eines 0/0-Spielsteins (Orc Army)
g.setdefault("botx", {})["Orc Army 0/0"] = {"type": "Token Creature — Orc Army", "text": "", "mana": "", "pt": "0/0", "loy": "", "col": "B"}
oa_ = M.ot_newcard(g, 1, {"name": "Orc Army 0/0", "type": "Token Creature — Orc Army"}, tok=True, etb=0); g["seats"][1]["z"]["bf"].append(oa_); g["cards"][oa_]["cnt"] = 4
ck(M.ot_bot_fx_plan(g, 1, S_("Quantum Misalignment"), "Create a token that's a copy of target creature you control, except it isn't legendary.") is None,
   "Quantum Misalignment: keine Kopie einer 0/0-Armee")
code, g = setup(["Plains"] * 4)
new(g, 1, "Test Bear", "bf"); new(g, 1, "Test Elf", "bf"); new(g, 0, "Test Giant", "bf"); l0_ = g["seats"][1]["life"]
plan_run(g, S_("Kaya's Wrath"), "Destroy all creatures. You gain life equal to the number of creatures you controlled that were destroyed this way.")
ck(g["seats"][1]["life"] == l0_ + 2, "Kaya's Wrath: 2 eigene Kreaturen -> 2 Leben", g["seats"][1]["life"] - l0_)
code, g = setup(["Island"] * 2)
gi_ = new(g, 0, "Test Giant", "bf"); new(g, 0, "Test Elf", "bf")
plan_run(g, S_("Sleep of the Dead"), "Tap target creature. It doesn't untap during its controller's next untap step.")
ck(gi_.get("tap") and gi_.get("nountap"), "Sleep of the Dead: Riese getappt und eingefroren")
act(code, "phase", p="end")
for _ in range(3):
    if g["active"] == 0:
        break
    M.ot_act(code, g["seats"][1]["client"], "pass", {}, 0, M.db)
ck(g["active"] == 0 and gi_.get("tap") and not gi_.get("nountap"), "Sleep of the Dead: Riese enttappt im nächsten Zug nicht",
   (g["active"], gi_.get("tap"), [l[2] for l in g["log"][-4:]]))
code, g = setup(["Island"] * 4)
g["phase"] = "main2"
new(g, 0, "Test Giant", "bf"); new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Sleep"), "Tap all creatures target player controls. Those creatures don't untap during that player's next untap step.") is None,
   "Sleep: nach dem Kampf nicht")
g["phase"] = "main1"
plan_run(g, S_("Sleep"), "Tap all creatures target player controls. Those creatures don't untap during that player's next untap step.")
ck(all(g["cards"][x].get("nountap") for x in H(g, "bf") if "Creature" in g["cards"][x]["t"]), "Sleep: alle Kreaturen des Gegners eingefroren")

# ---- Version 219: Unbreakable Bond, Redress Fate, Yuna's Decision
code, g = setup(["Swamp"] * 5)
ck(M.ot_bot_fx_plan(g, 1, S_("Unbreakable Bond"), "Return target creature card from your graveyard to the battlefield with a lifelink counter on it.") is None,
   "Unbreakable Bond: ohne Kreaturenkarte im Friedhof nicht wirken")
gi_ = new(g, 1, "Test Giant", "gy"); new(g, 1, "Test Bear", "gy")
plan_run(g, S_("Unbreakable Bond"), "Return target creature card from your graveyard to the battlefield with a lifelink counter on it.")
ck(gi_["id"] in Z(g, "bf") and "Lifelink" in (gi_.get("kwc") or []) and M.ot_bot_has(g, gi_, "Lifelink"), "Unbreakable Bond: Riese mit Lebensverknüpfung zurück")
code, g = setup(["Plains"] * 8)
new(g, 1, "Test Ring", "gy")
ck(M.ot_bot_fx_plan(g, 1, S_("Redress Fate"), "Return all artifact and enchantment cards from your graveyard to the battlefield.") is None,
   "Redress Fate: ein kleines Artefakt lohnt nicht")
t1_ = new(g, 1, "Test Talisman", "gy"); t2_ = new(g, 1, "Test Stone", "gy"); t3_ = new(g, 1, "Test Ring", "gy")
plan_run(g, S_("Redress Fate"), "Return all artifact and enchantment cards from your graveyard to the battlefield.")
ok_ = sum(M.ot_mv(y) for y in (t1_, t2_, t3_)) + 1 >= 6
ck(not ok_ or all(y["id"] in Z(g, "bf") for y in (t1_, t2_, t3_)), "Redress Fate: alle Artefakte zurück ins Spiel")
code, g = setup(["Forest"] * 4)
gi_ = new(g, 1, "Test Giant", "gy"); new(g, 1, "Test Bolt", "gy"); kn_ = new(g, 1, "Test Knight", "gy")
plan_run(g, S_("Yuna's Decision"), "Return one or two target permanent cards from your graveyard to your hand.")
ck(gi_["id"] in Z(g, "hand") and kn_["id"] in Z(g, "hand") and not any(g["cards"][x]["n"] == "Test Bolt" for x in Z(g, "hand")),
   "Yuna's Decision: Riese und Ritter, kein Spontanzauber")

# ---- Version 218: Rush of Knowledge, Traverse Eternity, Recurring Insight
code, g = setup(["Island"] * 5)
new(g, 1, "Test Giant", "bf")
h0_ = len(Z(g, "hand"))
plan_run(g, S_("Rush of Knowledge"), "Draw cards equal to the greatest mana value among permanents you control.")
ck(len(Z(g, "hand")) == h0_ + 6, "Rush of Knowledge: Riese (Manawert 6) -> 6 Karten")
ck(M.ot_bot_fx_plan(g, 1, S_("Traverse Eternity"), "Draw cards equal to the greatest mana value among historic permanents you control.") is None,
   "Traverse Eternity: ohne historische bleibende Karte nicht wirken")
new(g, 1, "Test Talisman", "bf"); new(g, 1, "Test Stone", "bf"); gi2_ = new(g, 1, "Test Giant", "bf"); gi2_["t"] = "Legendary Creature — Giant"
h0_ = len(Z(g, "hand"))
plan_run(g, S_("Traverse Eternity"), "Draw cards equal to the greatest mana value among historic permanents you control.")
ck(len(Z(g, "hand")) == h0_ + 6, "Traverse Eternity: legendärer Riese -> 6 Karten")
code, g = setup(["Island"] * 6)
for _ in range(4):
    new(g, 0, "Plains", "hand")
h0_ = len(Z(g, "hand"))
plan_run(g, S_("Recurring Insight"), "Draw cards equal to the number of cards in target opponent's hand.")
ck(len(Z(g, "hand")) == h0_ + len(g["seats"][0]["z"]["hand"]), "Recurring Insight: so viele Karten wie der Gegner auf der Hand hat")

# ---- Version 217: Seeds of Renewal, Bile Blight, Warping Wail
code, g = setup(["Forest"] * 6)
gi_ = new(g, 1, "Test Giant", "gy"); kn_ = new(g, 1, "Test Knight", "gy"); new(g, 1, "Plains", "gy"); new(g, 1, "Test Bear", "gy")
plan_run(g, S_("Seeds of Renewal"), "Return up to two target cards from your graveyard to your hand.")
ck(gi_["id"] in Z(g, "hand") and kn_["id"] in Z(g, "hand"), "Seeds of Renewal: Riese und Ritter zurück auf die Hand")
code, g = setup(["Swamp"] * 3)
b1_ = new(g, 0, "Test Ogre", "bf"); b2_ = new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Bile Blight"), "Target creature and all other creatures with the same name as that creature get -3/-3 until end of turn.")
td_ = g["seats"][1].get("bot_todo") or {}
ok_ = M.ot_bot_pt(g, b1_)[1] <= 3
ck(not ok_ or {td_.get("target")} | set(td_.get("rest") or []) == {b1_["id"], b2_["id"]}, "Bile Blight: beide Oger (falls Widerstandskraft ≤ 3)", td_)
code, g = setup(["Island"] * 3)
el_ = new(g, 0, "Test Elf", "bf"); new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Warping Wail"), "Exile target creature with power or toughness 1 or less.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == el_["id"] and td_.get("act") == "exile", "Warping Wail: Elf (1/1) ins Exil, nicht der Riese", td_)

# ---- Version 216: Kopien von Artefakten (Echo Storm, Saheeli's Artistry), Quantum Misalignment
code, g = setup(["Island"] * 6)
new(g, 0, "Test Ring", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Echo Storm"), "Create a token that's a copy of target artifact.") is None, "Echo Storm: Manawert-1-Artefakt lohnt nicht")
new(g, 0, "Test Talisman", "bf")
plan_run(g, S_("Echo Storm"), "Create a token that's a copy of target artifact.")
tk_ = g["cards"][Z(g, "bf")[-1]]
ck(tk_["n"] == "Test Talisman" and tk_.get("tok"), "Echo Storm: Spielstein-Kopie des gegnerischen Talismans")
code, g = setup(["Island"] * 6)
og_ = new(g, 1, "Test Ogre", "bf"); og_["t"] = "Legendary Creature — Ogre"
plan_run(g, S_("Quantum Misalignment"), "Create a token that's a copy of target creature you control, except it isn't legendary.")
tk_ = g["cards"][Z(g, "bf")[-1]]
ck(tk_["n"] == "Test Ogre" and tk_.get("tok") and "Legendary" not in tk_["t"], "Quantum Misalignment: nicht-legendäre Kopie des legendären Ogers", tk_["t"])
code, g = setup(["Island"] * 6)
new(g, 0, "Test Knight", "bf")
plan_run(g, S_("Saheeli's Artistry"), "Create a token that's a copy of target creature, except it's an artifact in addition to its other types.")
tk_ = g["cards"][Z(g, "bf")[-1]]
ck(tk_["n"] == "Test Knight" and tk_["t"].startswith("Artifact "), "Saheeli's Artistry: Ritter-Kopie ist zusätzlich ein Artefakt", tk_["t"])

# ---- Version 215: Profane Command, Heliod's Intervention
code, g = setup(["Swamp"] * 6)
og_ = new(g, 1, "Test Ogre", "gy"); gi_ = new(g, 1, "Test Giant", "gy")
g["seats"][0]["life"] = 17
plan_run(g, S_("Profane Command"), "Target player loses 4 life.\nReturn target creature card with mana value 4 or less from your graveyard to the battlefield.")
ck(g["seats"][0]["life"] == 13 and og_["id"] in Z(g, "bf") and gi_["id"] in Z(g, "gy"), "Profane Command X=4: Gegner verliert 4, Oger (Manawert ≤ 4) kommt zurück, Riese bleibt")
code, g = setup(["Swamp"] * 6)
kn_ = new(g, 1, "Test Knight", "bf")
plan_run(g, S_("Profane Command"), "Up to 2 target creatures gain fear until end of turn.")
ck(M.ot_bot_has(g, kn_, "Fear"), "Profane Command: Furcht für den Ritter vor dem Angriff")
g["phase"] = "main2"
ck(M.ot_bot_fx_plan(g, 1, S_("Profane Command"), "Up to 2 target creatures gain fear until end of turn.") is None, "Profane Command: Furcht nach dem Kampf nicht")
code, g = setup(["Plains"] * 5)
l0_ = g["seats"][1]["life"]
plan_run(g, S_("Heliod's Intervention"), "Target player gains twice 3 life.")
ck(g["seats"][1]["life"] == l0_ + 6, "Heliod's Intervention X=3: 6 Leben")

# ---- Version 214: Farewell, Crux of Fate, Perplexing Test, Nightmare Unmaking
def md_(txt):
    with M.OT_LOCK:
        r_ = M.ot_fx_modal(g, 1, {"n": "X", "id": "0", "t": "Sorcery", "m": ""}, txt)
    return r_[0] if r_ else ""
code, g = setup(["Plains"] * 6)
for n_ in ("Test Giant", "Test Knight", "Test Ogre"):
    new(g, 0, n_, "bf")
for n_ in ("Test Bolt",) * 7:
    new(g, 0, n_, "gy")
FW = "Choose one or more —\n• Exile all artifacts.\n• Exile all creatures.\n• Exile all enchantments.\n• Exile all graveyards."
ch_ = md_(FW)
ck("Exile all creatures." in ch_ and "Exile all graveyards." in ch_, "Farewell: Kreaturen und Friedhöfe (Gegner haben 7 Karten im Friedhof)", ch_)
plan_run(g, S_("Farewell"), "Exile all graveyards.")
ck(not g["seats"][0]["z"]["gy"], "Farewell: gegnerischer Friedhof im Exil")
code, g = setup(["Swamp"] * 5)
new(g, 0, "Test Giant", "bf"); new(g, 0, "Test Knight", "bf")
CX = "Choose one —\n• Destroy all Dragon creatures.\n• Destroy all non-Dragon creatures."
ck(md_(CX) == "Destroy all non-Dragon creatures.", "Crux of Fate: alle Nicht-Drachen", md_(CX))
plan_run(g, S_("Crux of Fate"), "Destroy all non-Dragon creatures.")
ck((g["seats"][1].get("bot_wipe") or {}).get("what") == ["nt_Dragon"], "Crux of Fate: Massenentfernung nt_Dragon", g["seats"][1].get("bot_wipe"))
code, g = setup(["Island"] * 5)
for _ in range(4):
    tk_ = new(g, 0, "Test Bear", "bf"); tk_["tok"] = True
new(g, 1, "Test Ogre", "bf")
PT = "Choose one —\n• Return all creature tokens to their owners' hands.\n• Return all nontoken creatures to their owners' hands."
ck(md_(PT) == "Return all creature tokens to their owners' hands.", "Perplexing Test: gegnerische Spielsteine zurück", md_(PT))
ck(M.ot_wipe_hit(tk_, ["creature_tok"], g) and not M.ot_wipe_hit(g["cards"][Z(g, "bf")[-1]], ["creature_tok"], g), "Perplexing Test: nur Spielsteine getroffen")
code, g = setup(["Swamp"] * 5)
new(g, 0, "Test Giant", "bf"); be_ = new(g, 1, "Test Bear", "bf")
for y_ in list(Z(g, "hand")):
    Z(g, "hand").remove(y_)
for _ in range(3):
    new(g, 1, "Plains", "hand")
NU = "Choose one —\n• Exile each creature with power greater than the number of cards in your hand.\n• Exile each creature with power less than the number of cards in your hand."
ch_ = md_(NU)
ck(ch_.startswith("Exile each creature with power greater"), "Nightmare Unmaking: Stärke größer als Handkarten", ch_)
plan_run(g, S_("Nightmare Unmaking"), "Exile each creature with power greater than the number of cards in your hand.")
w_ = g["seats"][1].get("bot_wipe") or {}
ck(w_.get("what") == ["pg%d" % len(Z(g, "hand"))] and M.ot_wipe_label("pg3") == "Kreaturen mit Stärke größer als 3", "Nightmare Unmaking: Schlüssel pg<Handkarten>", w_)

# ---- Version 213: Return to Dust, Return of the Wildspeaker
RD = "Exile target artifact or enchantment. If you cast this spell during your main phase, you may exile up to one other target artifact or enchantment."
code, g = setup(["Plains"] * 4)
r1_ = new(g, 0, "Test Ring", "bf"); r2_ = new(g, 0, "Test Talisman", "bf"); new(g, 0, "Test Stone", "bf")
plan_run(g, S_("Return to Dust", "{2}{W}{W}"), RD)
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("act") == "exile" and len([td_.get("target")] + list(td_.get("rest") or [])) == 2, "Return to Dust in der Hauptphase: zwei Ziele", td_)
g["seats"][1]["bot_todo"] = None; g["active"] = 0
plan_run(g, S_("Return to Dust", "{2}{W}{W}"), RD)
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("act") == "exile" and not td_.get("rest"), "Return to Dust im fremden Zug: ein Ziel", td_)
RW = "Draw cards equal to the greatest power among non-Human creatures you control."
code, g = setup(["Forest"] * 5)
new(g, 1, "Test Ogre", "bf")
h0_ = len(Z(g, "hand"))
plan_run(g, S_("Return of the Wildspeaker"), RW)
ck(len(Z(g, "hand")) == h0_ + M.ot_bot_pt(g, g["cards"][Z(g, "bf")[-1]])[0], "Return of the Wildspeaker: zieht so viele Karten wie die Stärke des Ogers")

# ---- Version 212: Schildmarken (Protection Magic)
code, g = setup(["Plains"] * 3)
og_ = new(g, 1, "Test Ogre", "bf"); kn_ = new(g, 1, "Test Knight", "bf"); be_ = new(g, 1, "Test Bear", "bf"); el_ = new(g, 1, "Test Elf", "bf")
plan_run(g, S_("Protection Magic"), "Put a shield counter on each of up to three target creatures.")
ck(og_.get("kwc") == ["Schild"] and kn_.get("kwc") == ["Schild"] and be_.get("kwc") == ["Schild"] and not el_.get("kwc"), "Protection Magic: drei stärkste Kreaturen bekommen eine Schildmarke")
code, g = setup(["Plains"] * 3)
ck(M.ot_bot_fx_plan(g, 1, S_("Protection Magic"), "Put a shield counter on each of up to three target creatures.") is None, "Protection Magic: ohne Kreatur nicht wirken")

# ---- Version 211: Hellsicht sortiert (Länder nach unten, wenn genug Länder da sind)
code, g = setup(["Island"] * 8)
l1_ = new(g, 1, "Plains", "lib"); gi_ = new(g, 1, "Test Giant", "lib")
plan_run(g, S_("Opt"), "Scry 2.")
lib_ = Z(g, "lib")
ck(lib_[0] == l1_["id"] and lib_[-1] == gi_["id"], "Hellsicht 2 mit 8 Ländern: Land unter die Bibliothek, Riese bleibt oben", [l[2] for l in g["log"][-2:]])
code, g = setup(["Island"] * 2)
for y_ in list(Z(g, "hand")):
    if M.otland_type(g["cards"][y_]["t"]): Z(g, "hand").remove(y_)
gi_ = new(g, 1, "Test Giant", "lib"); l1_ = new(g, 1, "Plains", "lib")
plan_run(g, S_("Opt"), "Scry 2.")
lib_ = Z(g, "lib")
ck(lib_[0] == gi_["id"] and lib_[-1] == l1_["id"], "Hellsicht 2 mit 2 Ländern: Riese unter die Bibliothek, Land oben")

# ---- Version 210: verliehene Manafähigkeit in Anführungszeichen ist keine eigene Manaquelle (Summoning Materia)
code, g = setup(["Island"] * 3)
sm_ = new(g, 1, "Test Bolt", "bf"); sm_["n"] = "Summoning Materia"; sm_["t"] = "Artifact — Equipment"
g.setdefault("botx", {})["Summoning Materia"] = {"type": "Artifact — Equipment", "text": 'Equipped creature gets +2/+2 and has vigilance and "{T}: Add {G}."\nEquip {2}', "mana": "{2}{G}", "pt": "", "loy": ""}
ck(M.ot_bot_mana(g, sm_) == [], "ot_bot_mana: Summoning Materia erzeugt selbst kein Mana", M.ot_bot_mana(g, sm_))

# ---- Version 209: Stufe 109 (Summons of Saruman)
SS = "Amass Orcs X. Mill X cards. You may cast an instant or sorcery spell with mana value X or less from among them without paying its mana cost.\nFlashback—{3}{U}{R}, Exile X cards from your graveyard."
code, g = setup(["Island"] * 6)
pl_ = new(g, 1, "Plains", "lib"); dv_ = new(g, 1, "Test Divination", "lib"); bo_ = new(g, 1, "Test Bolt", "lib")
h0_ = len(Z(g, "hand"))
c_ = S_("Summons of Saruman", "{X}{U}{R}"); c_["xv"] = 3
plan_run(g, c_, SS)
army_ = [g["cards"][x] for x in Z(g, "bf") if "Army" in g["cards"][x]["t"]]
L = [l[2] for l in g["log"][-8:]]
ck(army_ and army_[0].get("cnt") == 3 and len(Z(g, "hand")) == h0_ + 2 and all(x["id"] in Z(g, "gy") for x in (pl_, dv_, bo_))
   and sum("ohne Manakosten" in l for l in L) == 1, "Summons of Saruman X=3: Orc-Heer mit 3 Marken, 3 gemahlen, Divination gewirkt", L)

# ---- Version 208: Stufe 108 (Volcanic Offering)
VO = "Destroy target nonbasic land you don't control and target nonbasic land of an opponent's choice you don't control.\nVolcanic Offering deals 7 damage to target creature you don't control and 7 damage to target creature of an opponent's choice you don't control."
code, g = setup(["Mountain"] * 5)
kn_ = new(g, 0, "Test Knight", "bf"); be_ = new(g, 0, "Test Bear", "bf"); sh_ = new(g, 0, "Test Shockland", "bf"); new(g, 0, "Plains", "bf")
plan_run(g, S_("Volcanic Offering"), VO)
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == kn_["id"] and set(td_.get("rest") or []) == {be_["id"], sh_["id"]}, "Volcanic Offering: Ritter (Computer), Bär (für den Gegner), Shockland; Plains (Standardland) nicht", td_)
code, g = setup(["Mountain"] * 5)
new(g, 0, "Test Elf", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Volcanic Offering"), VO) is None, "Volcanic Offering: gegen einen Elfen nicht wirken")

# ---- Version 207: Stufe 107 (Retether)
RT = "Return each Aura card from your graveyard to the battlefield. Only creatures can be enchanted this way."
code, g = setup(["Plains"] * 4)
og_ = new(g, 1, "Test Ogre", "bf"); a1_ = new(g, 1, "Test Aura", "gy"); a2_ = new(g, 1, "Test Aura", "gy")
plan_run(g, S_("Retether"), RT)
ck(a1_["id"] in Z(g, "bf") and a2_["id"] in Z(g, "bf") and a1_.get("att") == og_["id"] and a2_.get("att") == og_["id"], "Retether: beide Auren an den Oger")
code, g = setup(["Plains"] * 4)
new(g, 1, "Test Aura", "gy"); new(g, 1, "Test Aura", "gy")
ck(M.ot_bot_fx_plan(g, 1, S_("Retether"), RT) is None, "Retether: ohne eigene Kreatur nicht wirken")

# ---- Version 207: Kampfsprüche nicht außerhalb des Kampfes ohne Manakosten wirken
code, g = setup(["Island"] * 6)
rs_ = new(g, 1, "Test Bolt", "ex")
rs_["n"] = "Response // Resurgence"
g.setdefault("botx", {})["Response // Resurgence"] = {"type": "Instant", "text": "Response deals 5 damage to target attacking or blocking creature.", "mana": "{R/W}{R/W}", "pt": "", "loy": ""}
new(g, 0, "Test Knight", "bf")
g["phase"] = "main1"
with M.OT_LOCK:
    r_ = M.ot_free_spell(g, 1, rs_, "ex")
ck(r_ is False and rs_["id"] in Z(g, "ex"), "ot_free_spell: Response in der Hauptphase nicht gewirkt (kein Angreifer)")

# ---- Version 206: Stufe 106 (Diviner's Portent, Revivify)
DP = "Roll a d20 and add the number of cards in your hand.\n1—14 | Draw X cards.\n15+ | Scry X, then draw X cards."
code, g = setup(["Island"] * 6)
h0_ = len(Z(g, "hand"))
c_ = S_("Diviner's Portent", "{X}{U}{U}{U}"); c_["xv"] = 3
plan_run(g, c_, DP)
L = [l[2] for l in g["log"][-4:]]
ck(len(Z(g, "hand")) == h0_ + 3 and any("würfelt W20" in l for l in L), "Diviner's Portent X=3: Wurf im Protokoll, 3 Karten gezogen", L)
RV = "Roll a d20 and add the number of creature cards in your graveyard that were put there from the battlefield this turn.\n1—14 | Return all creature cards in your graveyard that were put there from the battlefield this turn to your hand.\n15+ | Return those cards from your graveyard to the battlefield."
code, g = setup(["Plains"] * 3)
og_ = new(g, 1, "Test Ogre", "bf"); kn_ = new(g, 1, "Test Knight", "bf"); old_ = new(g, 1, "Test Giant", "gy")
with M.OT_LOCK:
    M.ot_move(g, 1, og_, "bf", "gy"); M.ot_move(g, 1, kn_, "bf", "gy")
plan_run(g, S_("Revivify"), RV)
both_ = (og_["id"] in Z(g, "bf") and kn_["id"] in Z(g, "bf")) or (og_["id"] in Z(g, "hand") and kn_["id"] in Z(g, "hand"))
ck(both_ and old_["id"] in Z(g, "gy"), "Revivify: Oger und Ritter zusammen zurück (Hand oder Spielfeld je nach Wurf), alter Riese bleibt")
code, g = setup(["Plains"] * 3)
new(g, 1, "Test Giant", "gy")
ck(M.ot_bot_fx_plan(g, 1, S_("Revivify"), RV) is None, "Revivify: ohne Kreaturen aus diesem Zug nicht wirken")

# ---- Version 205: Stufe 105 (Villainous Wealth, Extract Brain)
VW = "Target opponent exiles the top X cards of their library. You may cast any number of spells with mana value X or less from among them without paying their mana costs."
code, g = setup(["Swamp"] * 7)
gi_ = new(g, 0, "Test Giant", "lib"); dv_ = new(g, 0, "Test Divination", "lib"); pl_ = new(g, 0, "Plains", "lib"); og_ = new(g, 0, "Test Ogre", "lib")
h0_ = len(Z(g, "hand"))
c_ = S_("Villainous Wealth", "{X}{B}{G}{U}"); c_["xv"] = 4
plan_run(g, c_, VW)
ck(og_["id"] in Z(g, "bf") and og_.get("own") == 0 and len(Z(g, "hand")) == h0_ + 2 and dv_["id"] in H(g, "gy")
   and pl_["id"] in H(g, "ex") and gi_["id"] in H(g, "ex"),
   "Villainous Wealth X=4: Oger unter Kontrolle des Computers, Divination gewirkt, Plains und Riese (Manawert 6) bleiben im Exil")
EB = "Target opponent chooses X cards from their hand. Look at those cards. You may cast a spell from among them without paying its mana cost."
code, g = setup(["Swamp"] * 5)
for x in list(H(g, "hand")):
    with M.OT_LOCK:
        M.ot_move(g, 0, g["cards"][x], "hand", "gy")
bo_ = new(g, 0, "Test Bolt", "hand"); kn_ = new(g, 0, "Test Knight", "hand"); gi_ = new(g, 0, "Test Giant", "hand")
c_ = S_("Extract Brain", "{X}{U}{B}"); c_["xv"] = 2
plan_run(g, c_, EB)
ck(kn_["id"] in Z(g, "bf") and gi_["id"] in H(g, "hand"), "Extract Brain X=2: Mensch zeigt Bolt und Ritter, Computer wirkt den Ritter")

# ---- Version 204: Stufe 104 (Memory Plunder, Flawless Forgery, Psionic Ritual)
code, g = setup(["Island"] * 5)
dv_ = new(g, 0, "Test Divination", "gy"); new(g, 0, "Test Bolt", "gy")
h0_ = len(Z(g, "hand"))
plan_run(g, S_("Memory Plunder"), "You may cast target instant or sorcery card from an opponent's graveyard without paying its mana cost.")
ck(len(Z(g, "hand")) == h0_ + 2 and dv_["id"] in H(g, "gy"), "Memory Plunder: Divination des Menschen gewirkt (Computer zieht 2), Karte bleibt im Friedhof des Besitzers")
code, g = setup(["Island"] * 5)
dv_ = new(g, 0, "Test Divination", "gy")
h0_ = len(Z(g, "hand"))
plan_run(g, S_("Flawless Forgery"), "Casualty 3\nExile target instant or sorcery card from an opponent's graveyard. Copy that card. You may cast the copy without paying its mana cost.")
ck(len(Z(g, "hand")) == h0_ + 2 and dv_["id"] in H(g, "ex"), "Flawless Forgery: Divination ins Exil, Kopie gewirkt")
code, g = setup(["Island"] * 6)
new(g, 0, "Test Bolt", "gy")
ck(M.ot_bot_fx_plan(g, 1, S_("Psionic Ritual"), "Exile target instant or sorcery card from a graveyard and copy it. You may cast the copy without paying its mana cost.") is None,
   "Psionic Ritual: für einen Spruch mit Manawert 1 nicht wirken")

# ---- Version 203: Stufe 103 (Epic Experiment, Muse Vortex)
EE = "Exile the top X cards of your library. You may cast instant and sorcery spells with mana value X or less from among them without paying their mana costs. Then put all cards exiled this way that weren't cast into your graveyard."
MV = "Exile the top X cards of your library. You may cast an instant or sorcery spell with mana value X or less from among them without paying its mana cost. Then put the exiled instant and sorcery cards that weren't cast this way into your hand and the rest on the bottom of your library in a random order."
code, g = setup(["Island"] * 6)
pl_ = new(g, 1, "Plains", "lib"); dv_ = new(g, 1, "Test Divination", "lib"); bo_ = new(g, 1, "Test Bolt", "lib")
h0_ = len(Z(g, "hand"))
c_ = S_("Epic Experiment", "{X}{U}{R}"); c_["xv"] = 3
plan_run(g, c_, EE)
L = [l[2] for l in g["log"][-12:]]
ck(any("wirkt Test Divination ohne Manakosten" in l for l in L) and any("wirkt Test Bolt ohne Manakosten" in l for l in L)
   and pl_["id"] in Z(g, "gy") and dv_["id"] in Z(g, "gy") and len(Z(g, "hand")) == h0_ + 2,
   "Epic Experiment X=3: Divination und Bolt ohne Manakosten, Plains in den Friedhof", L)
code, g = setup(["Island"] * 6)
pl_ = new(g, 1, "Plains", "lib"); dv_ = new(g, 1, "Test Divination", "lib"); bo_ = new(g, 1, "Test Bolt", "lib")
c_ = S_("Muse Vortex", "{X}{U}{U}"); c_["xv"] = 3
plan_run(g, c_, MV)
L = [l[2] for l in g["log"][-12:]]
ck(sum("ohne Manakosten" in l for l in L) == 1 and dv_["id"] in Z(g, "gy") and bo_["id"] in Z(g, "hand") and pl_["id"] in Z(g, "lib")
   and Z(g, "lib").index(pl_["id"]) == 0, "Muse Vortex X=3: Divination gewirkt, Bolt auf die Hand, Plains unter die Bibliothek", L)
c_ = S_("Epic Experiment", "{X}{U}{R}"); c_["xv"] = 1
ck(M.ot_bot_fx_plan(g, 1, c_, EE) is None, "Epic Experiment: mit X=1 nicht wirken")

# ---- Version 202: Stufe 102 (Reverse the Sands, Everybody Lives!)
RS = "Redistribute any number of players' life totals."
code, g = setup(["Plains"] * 8)
g["seats"][1]["life"], g["seats"][0]["life"] = 12, 38
plan_run(g, S_("Reverse the Sands"), RS)
ck(g["seats"][1]["life"] == 38 and g["seats"][0]["life"] == 12, "Reverse the Sands: Computer tauscht 12 gegen 38")
code, g = setup(["Plains"] * 8)
g["seats"][1]["life"], g["seats"][0]["life"] = 30, 35
ck(M.ot_bot_fx_plan(g, 1, S_("Reverse the Sands"), RS) is None, "Reverse the Sands: bei kleinem Unterschied nicht wirken")
code, g = setup(["Plains"] * 2)
g["seats"][0]["nolife"] = True
with M.OT_LOCK:
    M.ot_lose(g["seats"][0], 5); M.ot_lose(g["seats"][0], -3)
ck(g["seats"][0]["life"] == 43, "Everybody Lives!: kein Lebensverlust, Lebensgewinn bleibt möglich", g["seats"][0]["life"])

# ---- Version 201: Stufe 101 (Gravestorm)
FB = "Gravestorm (When you cast this spell, copy it for each permanent put into a graveyard from the battlefield this turn.)\nInvestigate."
code, g = setup(["Island"] * 3)
a_ = new(g, 0, "Test Bear", "bf"); b_ = new(g, 1, "Test Ogre", "bf"); new(g, 1, "Test Giant", "gy")
with M.OT_LOCK:
    M.ot_move(g, 0, a_, "bf", "gy"); M.ot_move(g, 1, b_, "bf", "gy")
fb_ = new(g, 1, "Test Bolt", "hand")
with M.OT_LOCK:
    M.ot_cast_kw(g, 1, fb_, "Follow the Bodies", FB)
ck(fb_.get("storm") == 2, "Gravestorm: zwei Kopien für Bär und Oger (alter Riese zählt nicht)", fb_.get("storm"))
ck(M.ot_bot_fx_plan(g, 1, S_("Follow the Bodies"), FB) is not None, "Follow the Bodies: Text bekannt (Gravestorm-Zeile)")
g["tn"] += 1
with M.OT_LOCK:
    fb_.pop("storm", None); M.ot_cast_kw(g, 1, fb_, "Follow the Bodies", FB)
ck(not fb_.get("storm"), "Gravestorm: im nächsten Zug keine Kopien mehr")

# ---- Version 199: Stufe 99 (Boneyard Parley, Aethermage's Touch)
BP = "Exile up to five target creature cards from graveyards. An opponent separates those cards into two piles. Put all cards from the pile of your choice onto the battlefield under your control and the rest into their owners' graveyards."
code, g = setup(["Swamp"] * 7)
gi_ = new(g, 0, "Test Giant", "gy"); kn_ = new(g, 0, "Test Knight", "gy"); og_ = new(g, 1, "Test Ogre", "gy"); be_ = new(g, 1, "Test Bear", "gy")
plan_run(g, S_("Boneyard Parley"), BP)
inb_ = [x for x in (gi_, kn_, og_, be_) if x["id"] in Z(g, "bf")]
ck(gi_ in inb_ and gi_.get("own") == 0 and kn_["id"] in H(g, "gy") and len(inb_) == 2,
   "Boneyard Parley: Stapel Riese+Bär (31) vor Ritter+Oger (26); der Riese gehört weiter dem Menschen, der Ritter bleibt im Friedhof", [x["n"] for x in inb_])
code, g = setup(["Swamp"] * 7)
new(g, 1, "Test Bear", "gy"); new(g, 0, "Test Elf", "gy")
ck(M.ot_bot_fx_plan(g, 1, S_("Boneyard Parley"), BP) is None, "Boneyard Parley: lohnt sich bei schwachen Friedhöfen nicht")
AT = "Reveal the top four cards of your library. You may put a creature card from among them onto the battlefield. It gains \"At the beginning of your end step, return this creature to its owner's hand.\" Then put the rest of the cards revealed this way on the bottom of your library in any order."
code, g = setup(["Island"] * 4)
g["active"], g["phase"] = 1, "main1"
gi_ = new(g, 1, "Test Giant", "lib"); new(g, 1, "Plains", "lib")
plan_run(g, S_("Aethermage's Touch"), AT)
ok1_ = gi_["id"] in Z(g, "bf") and any(r.get("hand") for r in g.get("returns", []))
with M.OT_LOCK:
    M.ot_end_step(g)
ck(ok1_ and gi_["id"] in Z(g, "hand") and not g.get("returns"), "Aethermage's Touch: Riese kommt ins Spiel und kehrt zum eigenen Endsegment auf die Hand zurück")

# ---- Version 198: Stufe 98 (Response // Resurgence, Hunting Wilds, Fiery Encore)
ck(M.ot_bot_reactive(g, 1, S_("Response // Resurgence"), "Response deals 5 damage to target attacking or blocking creature.") is not None,
   "Response: als Antwort auf einen Angriff aufgehoben")
code, g = setup(["Forest"] * 4)
bf0_ = set(Z(g, "bf"))
plan_run(g, S_("Hunting Wilds"), "Kicker {3}{G}\nSearch your library for up to two Forest cards, put them onto the battlefield tapped, then shuffle.\nIf this spell was kicked, untap all Forests put onto the battlefield this way. They become 3/3 green creatures with haste that are still lands.")
nw_ = [g["cards"][x] for x in Z(g, "bf") if x not in bf0_]
ck(len(nw_) == 2 and all("Forest" in x["t"] and x["tap"] and "Creature" not in x["t"] for x in nw_), "Hunting Wilds ohne Kicker: zwei Wälder getappt, keine Kreaturen", [x["n"] for x in nw_])
FE = "Discard a card, then draw a card. When you discard a nonland card this way, Fiery Encore deals damage equal to that card's mana value to target creature or planeswalker.\nStorm"
code, g = setup(["Mountain"] * 5)
kn_ = new(g, 0, "Test Knight", "bf"); gi_ = new(g, 1, "Test Giant", "hand"); be_ = new(g, 1, "Test Bear", "hand")
plan_run(g, S_("Fiery Encore"), FE)
st_ = g["seats"][1].get("bot_todo") or {}
ck(gi_["id"] in Z(g, "gy") and be_["id"] in Z(g, "hand") and st_.get("target") == kn_["id"], "Fiery Encore: Riese (Manawert 6) abwerfen, Ritter (4) stirbt", st_)
code, g = setup(["Mountain"] * 5)
new(g, 0, "Test Knight", "bf"); new(g, 1, "Test Bear", "hand")
ck(M.ot_bot_fx_plan(g, 1, S_("Fiery Encore"), FE) is None, "Fiery Encore: ohne passende Karte zum Abwerfen nicht wirken")

# ---- Version 197: Stufe 97 (Nova Flame)
NF = "Put X +1/+1 counters on target creature you control. It deals damage equal to its power to each other creature."
code, g = setup(["Mountain"] * 8)
gi_ = new(g, 1, "Test Giant", "bf"); new(g, 0, "Test Knight", "bf"); new(g, 0, "Test Ogre", "bf")
c_ = S_("Nova Flame", "{X}{2}{R}{R}"); c_["xv"] = 1
plan_run(g, c_, NF)
w_ = g["seats"][1].get("bot_wipe") or {}
ck(gi_["cnt"] == 1 and w_.get("what") == ["t7"] and w_.get("skip") == [gi_["id"]], "Nova Flame X=1: Riese wird 7/7, 7 Schaden an jeder anderen Kreatur", w_)
code, g = setup(["Mountain"] * 8)
new(g, 1, "Test Bear", "bf"); new(g, 1, "Test Ogre", "bf"); new(g, 0, "Test Elf", "bf")
c_ = S_("Nova Flame", "{X}{2}{R}{R}"); c_["xv"] = 1
ck(M.ot_bot_fx_plan(g, 1, c_, NF) is None, "Nova Flame: nicht wirken, wenn es kaum Gegner trifft")

# ---- Version 196: Stufe 96 (Eerie Ultimatum, Too Greedily, Too Deep)
code, g = setup(["Forest"] * 7)
for n_ in ("Test Giant", "Test Ogre", "Test Ogre", "Test Bear"):
    new(g, 1, n_, "gy")
new(g, 1, "Test Bolt", "gy")
plan_run(g, S_("Eerie Ultimatum"), "Return any number of permanent cards with different names from your graveyard to the battlefield.")
nb_ = [g["cards"][x]["n"] for x in Z(g, "bf") if "Creature" in g["cards"][x]["t"]]
ck(sorted(nb_) == ["Test Bear", "Test Giant", "Test Ogre"] and sum(1 for x in Z(g, "gy") if g["cards"][x]["n"] == "Test Ogre") == 1,
   "Eerie Ultimatum: je Name eine Karte (Riese, Oger, Bär), zweiter Oger und Blitz bleiben", nb_)
TG = "Put target creature card from a graveyard onto the battlefield under your control. That creature deals damage equal to its power to each other creature."
code, g = setup(["Swamp"] * 7)
gi_ = new(g, 0, "Test Giant", "gy"); new(g, 0, "Test Knight", "bf"); new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Too Greedily, Too Deep"), TG)
w_ = g["seats"][1].get("bot_wipe") or {}
ck(gi_["id"] in Z(g, "bf") and w_.get("what") == ["t6"] and w_.get("skip") == [gi_["id"]],
   "Too Greedily, Too Deep: gegnerischer Riese kommt zum Computer, 6 Schaden an jeder anderen Kreatur", w_)
code, g = setup(["Swamp"] * 7)
new(g, 1, "Test Bear", "gy"); new(g, 1, "Test Giant", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Too Greedily, Too Deep"), TG) is None, "Too Greedily, Too Deep: lohnt sich nicht, wenn nur der eigene Riese leiden würde")

# ---- Version 195: Stufe 95 (Brought Back)
BB = "Choose up to two target permanent cards in your graveyard that were put there from the battlefield this turn. Return them to the battlefield tapped."
code, g = setup(["Plains"] * 2)
og_ = new(g, 1, "Test Ogre", "bf"); kn_ = new(g, 1, "Test Knight", "bf"); old_ = new(g, 1, "Test Giant", "gy")
with M.OT_LOCK:
    M.ot_move(g, 1, og_, "bf", "gy"); M.ot_move(g, 1, kn_, "bf", "gy")
plan_run(g, S_("Brought Back"), BB)
ck(og_["id"] in Z(g, "bf") and kn_["id"] in Z(g, "bf") and og_["tap"] and kn_["tap"] and old_["id"] in Z(g, "gy"),
   "Brought Back: Oger und Ritter (in diesem Zug gestorben) getappt zurück, alter Riese bleibt im Friedhof")
code, g = setup(["Plains"] * 2)
new(g, 1, "Test Giant", "gy")
ck(M.ot_bot_fx_plan(g, 1, S_("Brought Back"), BB) is None, "Brought Back: ohne in diesem Zug gestorbene Karten nicht wirken")

# ---- Version 194: Stufe 94 (Genesis Wave, Genesis Ultimatum, Wakanda Forever!)
code, g = setup(["Forest"] * 7)
gi_ = new(g, 1, "Test Giant", "lib"); bo_ = new(g, 1, "Test Bolt", "lib"); be_ = new(g, 1, "Test Bear", "lib"); fo_ = new(g, 1, "Forest", "lib")
c_ = S_("Genesis Wave", "{X}{G}{G}{G}"); c_["xv"] = 4
plan_run(g, c_, "Reveal the top X cards of your library. You may put any number of permanent cards with mana value X or less from among them onto the battlefield. Then put all cards revealed this way that weren't put onto the battlefield into your graveyard.")
ck(be_["id"] in Z(g, "bf") and fo_["id"] in Z(g, "bf") and gi_["id"] in Z(g, "gy") and bo_["id"] in Z(g, "gy"),
   "Genesis Wave X=4: Bär und Wald ins Spiel, Riese (Manawert 6) und Blitz in den Friedhof")
code, g = setup(["Forest"] * 7)
gi_ = new(g, 1, "Test Giant", "lib"); bo_ = new(g, 1, "Test Bolt", "lib")
plan_run(g, S_("Genesis Ultimatum"), "Look at the top five cards of your library. Put any number of permanent cards from among them onto the battlefield and the rest into your hand. Exile Genesis Ultimatum.")
ck(gi_["id"] in Z(g, "bf") and bo_["id"] in Z(g, "hand"), "Genesis Ultimatum: Riese ins Spiel, Blitz auf die Hand")
code, g = setup(["Forest"] * 6)
gi_ = new(g, 1, "Test Giant", "lib"); be_ = new(g, 1, "Test Bear", "lib"); bo_ = new(g, 1, "Test Bolt", "lib")
plan_run(g, S_("Wakanda Forever!"), "Reveal the top six cards of your library. You may put a permanent card from among them onto the battlefield with an indestructible counter on it. You may put a permanent card from among them into your hand. Put the rest into your graveyard.")
ck(gi_["id"] in Z(g, "bf") and M.ot_bot_has(g, gi_, "Indestructible") and bo_["id"] in Z(g, "gy") and (be_["id"] in Z(g, "hand") or be_["id"] in Z(g, "gy")),
   "Wakanda Forever!: Riese mit Unzerstörbar-Marke ins Spiel, Blitz in den Friedhof")

# ---- Version 193: Stufe 93 (Discover)
code, g = setup(["Mountain"] * 5)
be_ = new(g, 1, "Test Bear", "lib"); fo_ = new(g, 1, "Forest", "lib"); gi_ = new(g, 1, "Test Giant", "lib")
plan_run(g, S_("Daring Discovery"), "Discover 4.")
ck(be_["id"] in Z(g, "bf") and gi_["id"] in Z(g, "lib")[:3] and fo_["id"] in Z(g, "lib")[:3],
   "Discover 4: Riese (Manawert 6) und Wald unter die Bibliothek, Bär ohne Manakosten ins Spiel")
code, g = setup(["Mountain"] * 5)
ne_ = new(g, 1, "Test Negate", "lib")
plan_run(g, S_("Walk with the Ancestors"), "Discover 4.")
ck(ne_["id"] in Z(g, "hand"), "Discover: Gegenzauber, den der Computer jetzt nicht nutzen kann, kommt auf die Hand")

# ---- Version 192: Stufe 92 (Wash Out, Dream Cache)
WO = "Return all permanents of the color of your choice to their owners' hands."
code, g = setup(["Island"] * 4)
gi_ = new(g, 0, "Test Giant", "bf"); new(g, 0, "Test Knight", "bf"); new(g, 1, "Test Bear", "bf")
plan_run(g, S_("Wash Out"), WO)
w_ = g["seats"][1].get("bot_wipe") or {}
ck(w_.get("what") == ["colG"] and w_.get("act") == "hand", "Wash Out: Grün trifft den Riesen (Bedrohung 25) mehr als den eigenen Bären", w_)
ck(M.ot_wipe_hit(gi_, ["colG"], g) and not M.ot_wipe_hit(gi_, ["colW"], g) and not M.ot_wipe_hit(g["cards"][Z(g, "bf")[0]], ["colG"], g),
   "Farbe einer bleibenden Karte: Riese grün, Land farblos")
ck(M.ot_wipe_label("colG") == "alle grünen bleibenden Karten", "Wash Out: Beschriftung der Rückfrage")
code, g = setup(["Island"] * 4)
new(g, 0, "Test Bear", "bf"); new(g, 1, "Test Giant", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Wash Out"), WO) is None, "Wash Out: lohnt sich nicht, wenn der Computer selbst mehr verliert")
code, g = setup(["Island"] * 3)
for _ in range(3): new(g, 1, "Test Bolt", "lib")
h0 = len(Z(g, "hand")); l0 = len(Z(g, "lib"))
plan_run(g, S_("Dream Cache"), "Draw three cards, then put two cards from your hand both on top of your library or both on the bottom of your library.")
ck(len(Z(g, "hand")) == h0 + 1 and len(Z(g, "lib")) == l0 - 1 and any("unter die Bibliothek" in str(l[2]) for l in g["log"][-3:]),
   "Dream Cache: drei ziehen, zwei unter die Bibliothek")

# ---- Version 191: Stufe 91 (Insurrection, Ray of Command)
code, g = setup(["Mountain"] * 8)
g_ = new(g, 0, "Test Giant", "bf"); g_["tap"] = True; be_ = new(g, 0, "Test Bear", "bf"); my_ = new(g, 1, "Test Ogre", "bf"); my_["tap"] = True
plan_run(g, S_("Insurrection"), "Untap all creatures and gain control of them until end of turn. They gain haste until end of turn.")
ck(g_["id"] in Z(g, "bf") and be_["id"] in Z(g, "bf") and not g_["tap"] and not my_["tap"] and M.ot_bot_has(g, be_, "Haste"),
   "Insurrection: Riese und Bär wechseln enttappt mit Eile, eigener Oger enttappt")
code, g = setup(["Mountain"] * 8)
new(g, 0, "Test Bear", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Insurrection"), "Untap all creatures and gain control of them until end of turn. They gain haste until end of turn.") is None,
   "Insurrection: bei wenig gegnerischer Stärke nicht wirken")
code, g = setup(["Island"] * 4)
og_ = new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Ray of Command"), "Untap target creature an opponent controls and gain control of it until end of turn. That creature gains haste until end of turn. When you lose control of the creature, tap it.")
ck(og_["id"] in Z(g, "bf") and og_.get("tapback"), "Ray of Command: Oger übernommen, wird bei Rückgabe getappt")
act(code, "phase", p="end")
for _ in range(3):
    if og_["id"] in H(g, "bf"):
        break
    act(code, "pass") if g["active"] == 0 else M.ot_act(code, g["seats"][1]["client"], "pass", {}, 0, M.db)
ck(og_["id"] in H(g, "bf") and any("Test Ogre kehrt zu Mensch zurück und wird getappt." in str(l[2]) for l in g["log"]),
   "Ray of Command: Oger kehrt getappt zurück", [l[2] for l in g["log"][-6:]])

# ---- Version 190: Stufe 90 (Delayed Blast Fireball, Crash the Party, Skittering Invasion)
code, g = setup(["Mountain"] * 3)
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Elf", "bf"); l0 = g["seats"][0]["life"]
plan_run(g, S_("Delayed Blast Fireball"), "Delayed Blast Fireball deals 2 damage to each opponent and each creature they control. If this spell was cast from exile, it deals 5 damage to each opponent and each creature they control instead.\nForetell {4}{R}{R}")
w_ = g["seats"][1].get("bot_wipe") or {}
ck(g["seats"][0]["life"] == l0 - 2 and w_.get("foes"), "Delayed Blast Fireball: 2 Schaden an Gegner und ihre Kreaturen", (w_, g["seats"][0]["life"] - l0))
CP = "Create a tapped 4/4 green Rhino Warrior creature token for each tapped creature you control."
code, g = setup(["Forest"] * 6)
ck(M.ot_bot_fx_plan(g, 1, S_("Crash the Party"), CP) is None, "Crash the Party: ohne getappte eigene Kreatur nicht wirken")
b1 = new(g, 1, "Test Bear", "bf"); b1["tap"] = True; b2 = new(g, 1, "Test Elf", "bf"); b2["tap"] = True
plan_run(g, S_("Crash the Party"), CP)
rh_ = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"].startswith("Rhino Warrior 4/4")]
ck(len(rh_) == 2 and all(x["tap"] for x in rh_), "Crash the Party: zwei getappte Nashörner", [g["cards"][x]["n"] for x in Z(g, "bf")])
code, g = setup(["Island"] * 7)
plan_run(g, S_("Skittering Invasion"), 'Create five 0/1 colorless Eldrazi Spawn creature tokens. They have "Sacrifice this token: Add {C}."')
sp_ = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"] == "Eldrazi Spawn 0/1"]
ck(len(sp_) == 5 and "Add {C}" in g["botx"]["Eldrazi Spawn 0/1"]["text"], "Skittering Invasion: fünf Eldrazi-Spawn mit Mana-Fähigkeit")

# ---- Version 189: Stufe 89 (Fireball, Goblin Negotiation, Enter the God-Eternals)
code, g = setup(["Mountain"] * 6)
kn_ = new(g, 0, "Test Knight", "bf")
c_ = S_("Fireball", "{X}{R}"); c_["xv"] = 4
ck(plan_run(g, c_, "This spell costs {1} more to cast for each target beyond the first.\nFireball deals X damage divided evenly, rounded down, among any number of targets.") is not None,
   "Fireball: X Schaden an ein Ziel")
code, g = setup(["Mountain"] * 7)
be_ = new(g, 0, "Test Bear", "bf"); n0 = len(Z(g, "bf"))
c_ = S_("Goblin Negotiation", "{X}{R}{R}"); c_["xv"] = 5
plan_run(g, c_, "Goblin Negotiation deals X damage to target creature. Create a number of 1/1 red Goblin creature tokens equal to the amount of excess damage dealt to that creature this way.")
st_ = g["seats"][1].get("bot_todo") or {}
ck(st_.get("target") == be_["id"] and len(Z(g, "bf")) == n0 + 3, "Goblin Negotiation X=5 auf den Bären (2/2): drei Goblins", (st_, len(Z(g, "bf")) - n0))
code, g = setup(["Mountain"] * 7)
c_ = S_("Goblin Negotiation", "{X}{R}{R}"); c_["xv"] = 2
new(g, 0, "Test Giant", "bf")
ck(M.ot_bot_fx_plan(g, 1, c_, "Goblin Negotiation deals X damage to target creature. Create a number of 1/1 red Goblin creature tokens equal to the amount of excess damage dealt to that creature this way.") is None,
   "Goblin Negotiation: ohne tödliches Ziel nicht wirken")
code, g = setup(["Island"] * 5)
be_ = new(g, 0, "Test Bear", "bf"); l1 = g["seats"][1]["life"]
plan_run(g, S_("Enter the God-Eternals"), "Enter the God-Eternals deals 4 damage to target creature and you gain life equal to the damage dealt this way. Target player mills four cards. Amass Zombies 4.")
ck(g["seats"][1]["life"] == l1 + 4 and (g["seats"][1].get("bot_todo") or {}).get("target") == be_["id"], "Enter the God-Eternals: 4 Schaden an den Bären, 4 Leben")

# ---- Version 187: Stufe 87 (Finalitätsmarke, Selbst-Exil mit Zeitmarken, Lifestream's Blessing, Suspended Sentence)
code, g = setup(["Swamp"] * 6)
gi_ = new(g, 1, "Test Giant", "gy")
plan_run(g, S_("Charnel Serenade"), "Surveil 3, then return a creature card from your graveyard to the battlefield with a finality counter on it. Exile Charnel Serenade with three time counters on it.\nSuspend 3—{2}{B}")
ck(gi_["id"] in Z(g, "bf") and gi_.get("fin"), "Charnel Serenade: Riese kommt mit Finalitätsmarke zurück")
with M.OT_LOCK:
    M.ot_move(g, 1, gi_, "bf", "gy")
ck(gi_["id"] in Z(g, "ex") and gi_["id"] not in Z(g, "gy") and not gi_.get("fin"), "Finalitätsmarke: Riese geht ins Exil statt in den Friedhof (122.1h)")
code, g = setup(["Swamp"] * 2)
be_ = new(g, 0, "Test Bear", "bf"); se_ = new(g, 1, "Test Sentence", "hand"); l0 = g["seats"][0]["life"]
act(code, "phase", p="main1")
se_["botspell"] = {"kind": "spell", "zone": "hand"}
M.ot_act(code, g["seats"][1]["client"], "play", {"id": se_["id"]}, 0, M.db)
L = run(g, code)
ck(se_["id"] in Z(g, "ex") and be_["id"] in H(g, "gy") and g["seats"][0]["life"] == l0 - 3,
   "Suspended Sentence: Bär zerstört, Mensch verliert 3, der Spruch liegt danach im Exil", L)
code, g = setup(["Forest"] * 6)
new(g, 1, "Test Giant", "bf"); h0 = len(Z(g, "hand"))
plan_run(g, S_("Lifestream's Blessing"), "Draw X cards, where X is the greatest power among creatures you controlled as you cast this spell. If this spell was cast from exile, you gain twice X life.\nForetell {4}{G}")
ck(len(Z(g, "hand")) == h0 + M.ot_bot_pt(g, g["cards"][Z(g, "bf")[-1]])[0], "Lifestream's Blessing: zieht so viele Karten wie die größte Stärke")

# ---- Version 186: Stufe 86 (Aggressive Biomancy)
BIO = 'Create 2 tokens that are copies of target creature you control, except they have "When this token enters, it fights up to one target creature you don\'t control."'
code, g = setup(["Forest"] * 6)
gi_ = new(g, 1, "Test Giant", "bf"); new(g, 1, "Test Bear", "bf"); kn_ = new(g, 0, "Test Knight", "bf")
plan_run(g, S_("Aggressive Biomancy"), BIO)
st_ = g["seats"][1].get("bot_todo") or {}
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Giant" and g["cards"][x]["tok"]) == 2 and st_.get("target") == kn_["id"],
   "Aggressive Biomancy X=2: zwei Riesen-Kopien, eine kämpft gegen den Ritter", st_)
code, g = setup(["Forest"] * 6)
ck(M.ot_bot_fx_plan(g, 1, S_("Aggressive Biomancy"), BIO) is None, "Aggressive Biomancy: ohne eigene Kreatur nicht wirken")

# ---- Version 185: Stufe 85 (Flicker of Fate, Charnel Serenade, Cloud's Limit Break, Arboreal Grazer)
code, g = setup(["Plains"] * 3)
he_ = new(g, 1, "Test Herald", "bf"); s0 = he_.get("seq", 0)
plan_run(g, S_("Flicker of Fate"), "Exile target creature or enchantment, then return it to the battlefield under its owner's control.")
ck(he_["id"] in Z(g, "bf") and he_.get("seq", 0) > s0 and he_.get("etb") == g["tn"], "Flicker of Fate: Herold kommt neu aufs Spielfeld")
code, g = setup(["Swamp"] * 6)
gi_ = new(g, 1, "Test Giant", "gy")
plan_run(g, S_("Charnel Serenade"), "Surveil 3, then return a creature card from your graveyard to the battlefield with a finality counter on it. Exile Charnel Serenade with three time counters on it.\nSuspend 3—{2}{B}")
ck(gi_["id"] in Z(g, "bf"), "Charnel Serenade: Riese aus dem Friedhof ins Spiel")
code, g = setup(["Plains"] * 2)
kn_ = new(g, 0, "Test Knight", "bf"); kn_["tap"] = True; new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Cloud's Limit Break"), "Tiered\n• Cross-Slash — {0} — Destroy target tapped creature.\n• Blade Beam — {1} — Destroy any number of target tapped creatures with different controllers.\n• Omnislash — {3}{W} — Destroy all tapped creatures.")
st_ = g["seats"][1].get("bot_todo") or {}
ck(st_.get("target") == kn_["id"] and st_.get("act") == "destroy", "Cloud's Limit Break: getappten Ritter zerstören", st_)
code, g = setup(["Forest"] * 3)
for x in list(Z(g, "hand")):
    if "Land" in g["cards"][x]["t"]:
        M.ot_move(g, 1, g["cards"][x], "hand", "gy")
plan_run(g, S_("Arboreal Grazer"), "Put a land card from your hand onto the battlefield tapped.")
ck(any("hat kein Land auf der Hand" in str(l[2]) for l in g["log"][-3:]), "Arboreal Grazer ohne Land auf der Hand: Meldung im Protokoll")

# ---- Version 184: Stufe 84 (Cruel Ultimatum, Exterminatus, Ghostly Flicker; Milben in Testrunde 2)
code, g = setup(["Plains"] * 3)
with M.OT_LOCK:
    mi_ = M.ot_make_token(g, 1, "Phyrexian Mite 1/1", "Token Artifact Creature — Phyrexian Mite", "1/1", "", "Toxic 1\nThis token can't block.", 1)[0]
    M.ot_goad_expire(g, 1)
ck(M.ot_cant_block(g, mi_) and not M.ot_cant_block(g, new(g, 1, "Test Bear", "bf")), "Milbe kann laut Text nicht blocken, Bär schon; Goad-Ablauf stürzt nicht ab")
code, g = setup(["Swamp"] * 7)
og_ = new(g, 1, "Test Ogre", "gy"); be_ = new(g, 0, "Test Bear", "bf")
for _ in range(4): new(g, 0, "Test Bolt", "hand")
h1 = len(Z(g, "hand")); l0 = g["seats"][0]["life"]; l1 = g["seats"][1]["life"]
plan_run(g, S_("Cruel Ultimatum"), "Target opponent sacrifices a creature of their choice, discards three cards, then loses 5 life. You return a creature card from your graveyard to your hand, draw three cards, then gain 5 life.")
ck(og_["id"] in Z(g, "hand") and len(Z(g, "hand")) == h1 + 4 and g["seats"][0]["life"] == l0 - 5 and g["seats"][1]["life"] == l1 + 5,
   "Cruel Ultimatum: Gegner verliert 5, Computer holt Oger, zieht 3, gewinnt 5")
code, g = setup(["Plains"] * 7)
co_ = new(g, 0, "Test Colossus", "bf"); new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Exterminatus"), "Nonland permanents your opponents control lose indestructible until end of turn.\nDestroy all nonland permanents.")
w_ = g["seats"][1].get("bot_wipe") or {}
ck(w_.get("what") == ["nonland"] and not M.ot_bot_has(g, co_, "Indestructible"), "Exterminatus: Unzerstörbar weg, alle bleibenden Karten außer Ländern", w_)
code, g = setup(["Island"] * 4)
he_ = new(g, 1, "Test Herald", "bf"); g["cards"][Z(g, "bf")[0]]["tap"] = True
n0 = len(Z(g, "bf"))
plan_run(g, S_("Ghostly Flicker"), "Exile two target artifacts, creatures, and/or lands you control, then return those cards to the battlefield under your control.")
ck(he_["id"] in Z(g, "bf") and len(Z(g, "bf")) == n0, "Ghostly Flicker: Herold und ein Land kommen zurück")

# ---- Version 183: Stufe 83 (eigene Karten aus dem Friedhof)
code, g = setup(["Swamp"] * 5)
og_ = new(g, 1, "Test Ogre", "gy")
plan_run(g, S_("Incarnation Technique"), "Demonstrate\nMill five cards, then return a creature card from your graveyard to the battlefield.")
ck(any("Creature" in g["cards"][x]["t"] for x in Z(g, "bf")), "Incarnation Technique: Kreatur aus dem Friedhof ins Spiel")
code, g = setup(["Plains"] * 7)
gi_ = new(g, 1, "Test Giant", "gy"); og_ = new(g, 1, "Test Ogre", "gy"); be_ = new(g, 1, "Test Bear", "gy")
plan_run(g, S_("Reunion of the House"), "Return any number of target creature cards with total power 10 or less from your graveyard to the battlefield. Exile Reunion of the House.")
ck(gi_["id"] in Z(g, "bf") and og_["id"] in Z(g, "bf") and be_["id"] in Z(g, "gy"), "Reunion of the House: Riese und Oger (Stärke 9), Bär passt nicht mehr")
code, g = setup(["Plains"] * 5)
an_ = new(g, 1, "Test Anthem", "gy"); ra_ = new(g, 1, "Test Rally", "gy"); bo_ = new(g, 1, "Test Bolt", "gy")
plan_run(g, S_("Reconstruct History"), "Return up to one target artifact card, up to one target enchantment card, up to one target instant card, up to one target sorcery card, and up to one target planeswalker card from your graveyard to your hand.\nExile Reconstruct History.")
ck(bo_["id"] in Z(g, "hand") and sum(1 for y in (an_, ra_) if y["id"] in Z(g, "hand")) == 1, "Reconstruct History: ein Spontanzauber und eine Verzauberung")
code, g = setup(["Plains"] * 5)
an_ = new(g, 1, "Test Anthem", "gy"); ra_ = new(g, 1, "Test Rally", "gy")
plan_run(g, S_("Dance of the Manse"), "Return up to 3 target artifact and/or non-Aura enchantment cards each with mana value 3 or less from your graveyard to the battlefield. If 3 is 6 or more, those permanents are 4/4 creatures in addition to their other types.")
ck(an_["id"] in Z(g, "bf") and ra_["id"] in Z(g, "bf"), "Dance of the Manse X=3: beide Verzauberungen ins Spiel")

# ---- Version 182: Stufe 82 (Spielsteine)
code, g = setup(["Island"] * 5)
be_ = new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Giant", "bf")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Here Comes a New Hero!"), "Target player draws 2 cards. Create a token that's a copy of up to one target creature with mana value 2 or less.")
ck(len(Z(g, "hand")) == h0 + 2 and any(g["cards"][x]["n"] == "Test Bear" and g["cards"][x]["tok"] for x in Z(g, "bf")), "Here Comes a New Hero! X=2: zwei Karten, Kopie des Bären")
code, g = setup(["Island"] * 5)
h0 = len(Z(g, "hand"))
plan_run(g, S_("Here Comes a New Hero!"), "Target player draws 2 cards. Create a token that's a copy of up to one target creature with mana value 2 or less.")
ck(len(Z(g, "hand")) == h0 + 2, "Here Comes a New Hero!: ohne Ziel trotzdem ziehen")
code, g = setup(["Swamp"] * 6)
plan_run(g, S_("Wake the Dragon"), 'Create a 6/6 black and red Dragon creature token with flying, menace, and "Whenever this token deals combat damage to a player, gain control of target artifact that player controls."\nFlashback {6}{B}{R}')
dr_ = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"] == "Dragon 6/6"]
ck(dr_ and M.ot_bot_has(g, dr_[0], "Flying") and M.ot_bot_has(g, dr_[0], "Menace"), "Wake the Dragon: 6/6-Drache mit Flugfähigkeit und Bedrohlich")
WT = 'You gain 6 life. Create 6 1/1 colorless Phyrexian Mite artifact creature tokens with toxic 1 and "This token can\'t block." If 6 is 5 or more, destroy all other creatures.'
code, g = setup(["Plains"] * 8)
for _ in range(3): new(g, 0, "Test Giant", "bf")
plan_run(g, S_("White Sun's Twilight"), WT)
w_ = g["seats"][1].get("bot_wipe") or {}
mites = [x for x in Z(g, "bf") if g["cards"][x]["n"] == "Phyrexian Mite 1/1"]
ck(len(mites) == 6 and set(w_.get("skip") or []) == set(mites) and M.ot_cant_block(g, g["cards"][mites[0]]), "White Sun's Twilight X=6: 6 Milben, alle anderen Kreaturen zerstören", w_)

# ---- Version 181: Stufe 81 (aus dem Friedhof)
code, g = setup(["Swamp"] * 5)
gi_ = new(g, 0, "Test Giant", "gy"); be_ = new(g, 0, "Test Bear", "gy")
plan_run(g, S_("Nurgle's Conscription"), "Put target creature card from an opponent's graveyard onto the battlefield tapped under your control, then exile that player's graveyard.")
ck(gi_["id"] in Z(g, "bf") and gi_["tap"] and gi_.get("own") == 0 and be_["id"] in H(g, "ex") and not H(g, "gy"), "Nurgle's Conscription: Riese getappt übernommen, Friedhof im Exil")
code, g = setup(["Swamp"] * 6)
gi_ = new(g, 0, "Test Giant", "gy"); og_ = new(g, 1, "Test Ogre", "gy"); new(g, 1, "Test Bear", "gy")
plan_run(g, S_("Aberrant Return"), "Put one, two, or three target creature cards from graveyards onto the battlefield under your control. Each of them enters with an additional -1/-1 counter on it.")
ck(gi_["id"] in Z(g, "bf") and og_["id"] in Z(g, "bf") and gi_.get("cnt") == -1 and len([x for x in Z(g, "bf") if "Creature" in g["cards"][x]["t"]]) == 3,
   "Aberrant Return: drei Kreaturen mit -1/-1-Marke")
code, g = setup(["Swamp"] * 5)
r1 = new(g, 1, "Test Raider", "gy"); r2 = new(g, 1, "Test Masker", "gy")
plan_run(g, S_("Back in Town"), "Return 2 target outlaw creature cards from your graveyard to the battlefield.")
ck(r1["id"] in Z(g, "bf") and r2["id"] in Z(g, "bf"), "Back in Town X=2: zwei Schurken (Rogues) zurück")
ck(plan_run(g, S_("Back in Town"), "Return 2 target outlaw creature cards from your graveyard to the battlefield.") is None, "Back in Town: ohne genug Ziele nicht")
code, g = setup(["Swamp"] * 6)
b1 = new(g, 1, "Test Bear", "gy"); b2 = new(g, 1, "Test Bear", "gy"); b3 = new(g, 1, "Test Bear", "gy"); new(g, 1, "Test Ogre", "gy")
plan_run(g, S_("Haunting Voyage"), "Choose a creature type. Return up to two creature cards of that type from your graveyard to the battlefield.")
ck(sum(1 for b in (b1, b2, b3) if b["id"] in Z(g, "bf")) == 2, "Haunting Voyage: zwei Bären zurück")

# ---- Version 180: Stufe 80 (Kampf und Schaden)
code, g = setup(["Forest"] * 3)
og_ = new(g, 1, "Test Ogre", "bf"); og_["etb"] = -1
be_ = new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Savage Stomp"), "This spell costs {2} less to cast if it targets a Dinosaur you control.\nPut a +1/+1 counter on target creature you control. Then that creature fights target creature you don't control.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(og_.get("cnt") == 1 and td_.get("target") == be_["id"], "Savage Stomp: +1/+1-Marke auf den Oger, Kampf gegen den Bären", (og_.get("cnt"), td_))
code, g = setup(["Swamp"] * 3)
gi_ = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Swift Demise"), "Swift Demise deals 1 damage to target creature. Then destroy each creature you don't control that was dealt damage this turn.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == gi_["id"] and td_.get("act") == "destroy", "Swift Demise: Riese wird zerstört", td_)
CB = "Radiance — Cleansing Beam deals 2 damage to target creature and each other creature that shares a color with it."
code, g = setup(["Mountain"] * 5)
b1 = new(g, 0, "Test Bear", "bf"); b2 = new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Cleansing Beam"), CB)
w_ = g["seats"][1].get("bot_wipe") or {}
ck(set(w_.get("pre") or []) == {b1["id"], b2["id"]}, "Cleansing Beam: beide grünen Bären", w_)
code, g = setup(["Mountain"] * 5)
new(g, 0, "Test Bear", "bf"); new(g, 1, "Test Bear", "bf"); new(g, 1, "Test Bear", "bf")
ck(plan_run(g, S_("Cleansing Beam"), CB) is None, "Cleansing Beam: nicht, wenn eigene grüne Kreaturen mehr verlieren")

# ---- Version 179: Stufe 79 (in die Bibliothek)
code, g = setup(["Swamp"] * 4)
gi_ = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("This Is How It Ends"), "Target creature's owner shuffles it into their library, then faces a villainous choice — They lose 5 life, or they shuffle another creature they own into their library.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == gi_["id"] and "Schurkenwahl" in td_.get("note", ""), "This Is How It Ends: Riese, Hinweis auf die Schurkenwahl", td_)
code, g = setup(["Island"] * 4)
gi_ = new(g, 0, "Test Archmage", "bf")
plan_run(g, S_("Temporal Cleansing"), "Convoke\nThe owner of target nonland permanent puts it into their library second from the top or on the bottom.")
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == gi_["id"] and "zweite Karte" in td_.get("note", ""), "Temporal Cleansing: Planeswalker, Besitzer wählt", td_)
code, g = setup(["Island"] * 3)
new(g, 0, "Test Bear", "bf")
ck(plan_run(g, S_("Endless Detour"), "The owner of target spell, nonland permanent, or card in a graveyard puts it on their choice of the top or bottom of their library.") is None,
   "Endless Detour: nicht gegen einen kleinen Bären")

# ---- Version 178: Stufe 78 (dauerhafte Kontrolle)
code, g = setup(["Island"] * 6)
gi_ = new(g, 0, "Test Giant", "bf"); be_ = new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Dominate"), "Gain control of target creature with mana value 2 or less.")
ck(be_["id"] in Z(g, "bf") and gi_["id"] in H(g, "bf") and be_.get("own") == 0 and be_["etb"] == g["tn"], "Dominate X=2: Bär übernommen, Riese nicht")
code, g = setup(["Island"] * 6)
gi_ = new(g, 0, "Test Giant", "bf")
ck(plan_run(g, S_("Entrancing Melody"), "Gain control of target creature with mana value 2.") is None, "Entrancing Melody X=2: kein Ziel mit Manawert genau 2")
code, g = setup(["Island"] * 4)
gi_ = new(g, 0, "Test Giant", "bf"); be_ = new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Connive // Concoct"), "Gain control of target creature with power 2 or less.")
ck(be_["id"] in Z(g, "bf"), "Connive: Kreatur mit Stärke höchstens 2")
code, g = setup(["Island"] * 7)
bs_ = [new(g, 0, "Test Bear", "bf") for _ in range(3)]
plan_run(g, S_("Subjugate the Hobbits"), "Gain control of each noncommander creature with mana value 3 or less.")
ck(all(b["id"] in Z(g, "bf") for b in bs_), "Subjugate the Hobbits: alle drei Bären übernommen")

# ---- Version 177: Stufe 77 (Kontrolle bis Zugende)
import copy as _cp
def seat3(g):  # dritter Spieler für Mehrspieler-Wirkungen
    s3 = _cp.deepcopy(g["seats"][0]); s3["name"] = "Dritter"; s3["z"] = {k: [] for k in g["seats"][0]["z"]}
    g["seats"].append(s3)
    return len(g["seats"]) - 1
code, g = setup(["Mountain"] * 5)
g["seats"][1].pop("bot_atk", None)
gi_ = new(g, 0, "Test Giant", "bf"); gi_["tap"] = True
plan_run(g, S_("Act of Aggression"), "Gain control of target creature an opponent controls until end of turn. Untap that creature. It gains haste until end of turn.")
ck(gi_["id"] in Z(g, "bf") and not gi_["tap"] and gi_.get("back") == 0 and M.ot_bot_has(g, gi_, "Haste"), "Act of Aggression: Riese bis Zugende übernommen, enttappt, Eile")
code, g = setup(["Mountain"] * 4)
g["seats"][1].pop("bot_atk", None)
gi_ = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Malevolent Whispers"), "Gain control of target creature until end of turn. Untap that creature. It gets +2/+0 and gains haste until end of turn.\nMadness {3}{R}")
ck(gi_["id"] in Z(g, "bf") and gi_["eot"]["p"] == 2, "Malevolent Whispers: übernommen mit +2/+0", gi_.get("eot"))
CA = "Gain control of all creatures target opponent controls until end of turn. Untap those creatures. They gain haste until end of turn. You can't attack that player this turn. You can't sacrifice those creatures this turn."
code, g = setup(["Mountain"] * 5)
g["seats"][1].pop("bot_atk", None)
new(g, 0, "Test Giant", "bf"); new(g, 0, "Test Giant", "bf")
ck(plan_run(g, S_("Call for Aid"), CA) is None, "Call for Aid: im Zweikampf nicht (niemand anderes zum Angreifen)")
k3 = seat3(g)
plan_run(g, S_("Call for Aid"), CA)
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Giant") == 2 and g["seats"][1]["noatk"]["k"] == 0, "Call for Aid: beide Riesen übernommen, Spieler 0 nicht angreifen")
for x in Z(g, "bf"):
    g["cards"][x]["etb"] = -1
g["seats"][1]["bot_bc"] = g["tn"]
st_ = M.ot_bot_next(g, 1)
ck(st_ and st_[0] == "attack" and st_[1].get("target") == k3, "Call for Aid: Angriff auf den dritten Spieler", st_)

# ---- Version 176: Stufe 76 (Cut Short, Legions to Ashes, Lost to Legend)
CS = "Convoke\nDestroy target planeswalker that was activated this turn or tapped creature."
code, g = setup(["Plains"] * 3)
gi_ = new(g, 0, "Test Giant", "bf")
ck(plan_run(g, S_("Cut Short"), CS) is None, "Cut Short: ungetappte Kreatur ist kein Ziel")
gi_["tap"] = True
plan_run(g, S_("Cut Short"), CS)
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == gi_["id"] and td_.get("act") == "destroy", "Cut Short: getappter Riese wird zerstört", td_)
LA = "Exile target nonland permanent an opponent controls and all tokens that player controls with the same name as that permanent."
code, g = setup(["Plains", "Swamp", "Swamp"])
gi_ = new(g, 0, "Test Bear", "bf")
t1_ = M.ot_make_token(g, 0, "Soldier 1/1", "Token Creature — Soldier", "1/1", "W", n=4)
plan_run(g, S_("Legions to Ashes"), LA)
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("act") == "exile" and td_.get("target") in [x["id"] for x in t1_] and len(td_.get("rest") or []) == 3,
   "Legions to Ashes: vier Soldaten auf einmal statt des Bären", (td_.get("target"), len(td_.get("rest") or [])))
LL_ = "Put target nonland historic permanent into its owner's library fourth from the top."
code, g = setup(["Plains"] * 2)
new(g, 0, "Test Giant", "bf")
ck(plan_run(g, S_("Lost to Legend"), LL_) is None, "Lost to Legend: Riese ist nicht historisch")
wk_ = new(g, 0, "Test Archmage", "bf")
plan_run(g, S_("Lost to Legend"), LL_)
td_ = g["seats"][1].get("bot_todo") or {}
ck(td_.get("target") == wk_["id"] and td_.get("act") == "deep" and td_.get("n") == 3, "Lost to Legend: legendärer Planeswalker als vierte Karte von oben", td_)

# ---- Version 175: Stufe 75 (Furcht und Einschüchterung, Dirge of Dread)
code, g = setup(["Swamp"] * 3)
og_ = new(g, 1, "Test Ogre", "bf"); be_ = new(g, 0, "Test Bear", "bf")
og_["eot"] = {"p": 0, "t": 0, "kw": ["Fear"]}
ck(not M.ot_evade_ok(g, be_, og_) and M.ot_evade_ok(g, new(g, 0, "Test Golem", "bf"), og_), "Furcht: grüner Bär darf nicht blocken, Artefaktkreatur schon")
og_["eot"] = {"p": 0, "t": 0, "kw": ["Intimidate"]}
ck(not M.ot_evade_ok(g, be_, og_), "Einschüchterung: Bär teilt keine Farbe mit dem Oger")
code, g = setup(["Swamp"] * 3)
g["seats"][1].pop("bot_atk", None)
og_ = new(g, 1, "Test Ogre", "bf"); new(g, 0, "Test Knight", "bf")
DD = "All creatures gain fear until end of turn.\nCycling {1}{B}\nWhen you cycle this card, you may have target creature gain fear until end of turn."
plan_run(g, S_("Dirge of Dread"), DD)
ck(M.ot_bot_has(g, og_, "Fear") and og_["id"] in [a["id"] for a in M.ot_bot_safe_attackers(g, 1, 0)], "Dirge of Dread: Oger mit Furcht greift am Ritter vorbei an")
code, g = setup(["Swamp"] * 3)
g["seats"][1].pop("bot_atk", None)
new(g, 1, "Test Ogre", "bf")
ck(plan_run(g, S_("Dirge of Dread"), DD) is None, "Dirge of Dread: ohne gegnerischen Blocker nicht")

# ---- Version 174: Stufe 74 (Suche, Länder, Spielsteine)
FO = "Search your library for an instant card with mana value 3, reveal it, and put it into your hand. Then repeat this process for instant cards with mana values 2 and 1. Then shuffle."
code, g = setup(["Island"] * 7)
g["seats"][1]["z"]["lib"] = [x for x in Z(g, "lib") if "Instant" not in g["cards"][x]["t"]]
ck(plan_run(g, S_("Firemind's Foresight"), FO) is None, "Firemind's Foresight: ohne Spontanzauber nicht")
ng_ = new(g, 1, "Test Negate", "lib"); cd_ = new(g, 1, "Test Condemn", "lib")
plan_run(g, S_("Firemind's Foresight"), FO)
ck(ng_["id"] in Z(g, "hand") and cd_["id"] in Z(g, "hand"), "Firemind's Foresight: Manawert 2 und 1 auf die Hand")
code, g = setup(["Island"] * 3)
plan_run(g, S_("Long-Term Plans"), "Search your library for a card, then shuffle and put that card third from the top.")
ck(len(Z(g, "lib")) >= 3 and "dritte Karte von oben" in g["log"][-1][2], "Long-Term Plans: Karte als dritte von oben", g["log"][-1][2])
code, g = setup(["Mountain", "Forest"])
for _ in range(2):
    new(g, 1, "Forest", "hand")
new(g, 1, "Forest", "gy")
b0 = len(Z(g, "bf"))
plan_run(g, S_("Worldsoul's Rage"), "Worldsoul's Rage deals 3 damage to any target. Put up to 3 land cards from your hand and/or graveyard onto the battlefield tapped.")
ck(len(Z(g, "bf")) == b0 + 3, "Worldsoul's Rage: zwei Länder von der Hand, eins aus dem Friedhof", len(Z(g, "bf")) - b0)
ES = "Vivid — Create a number of 5/5 red and green Elemental creature tokens equal to the number of colors among permanents you control. Then you gain life equal to the number of creatures you control."
code, g = setup(["Forest"] * 6)
ck(plan_run(g, S_("Elemental Spectacle"), ES) is None, "Elemental Spectacle: ohne farbige bleibende Karte nicht")
new(g, 1, "Test Ogre", "bf"); new(g, 1, "Test Talisman", "bf")
l0 = g["seats"][1]["life"]
plan_run(g, S_("Elemental Spectacle"), ES)
el_ = [x for x in Z(g, "bf") if "Elemental" in g["cards"][x]["t"]]
ck(len(el_) >= 1 and g["seats"][1]["life"] == l0 + len(el_) + 1, "Elemental Spectacle: Elementare nach Farben, Leben nach Kreaturen", (len(el_), g["seats"][1]["life"] - l0))

# ---- Version 173: Stufe 73 (Friedhof)
code, g = setup(["Island"] * 3)
tw_ = new(g, 1, "Test Lifelore", "gy")
plan_run(g, S_("Treason of Isengard"), "Put up to one target instant or sorcery card from your graveyard on top of your library.\nAmass Orcs 2.")
arm = [g["cards"][x] for x in Z(g, "bf") if "Army" in g["cards"][x]["t"]]
ck(Z(g, "lib")[-1] == tw_["id"] and arm and arm[0]["cnt"] == 2, "Treason of Isengard: Spruch oben, Orc-Heer mit 2 Marken")
FF = "Put any number of target creature cards from your graveyard on top of your library.\nDraw a card."
code, g = setup(["Swamp"] * 3)
ck(plan_run(g, S_("Footbottom Feast"), FF) is None, "Footbottom Feast: ohne Kreatur im Friedhof nicht")
gi_ = new(g, 1, "Test Giant", "gy")
plan_run(g, S_("Footbottom Feast"), FF)
ck(gi_["id"] in Z(g, "hand"), "Footbottom Feast: Riese oben auf die Bibliothek und gezogen")
SM = "Return an instant card at random from your graveyard to your hand.\nRebound"
code, g = setup(["Mountain"] * 4)
ck(plan_run(g, S_("Surreal Memoir"), SM) is None, "Surreal Memoir: ohne Spontanzauber im Friedhof nicht")
rt_ = new(g, 1, "Test Rethink", "gy")
plan_run(g, S_("Surreal Memoir"), SM)
ck(rt_["id"] in Z(g, "hand"), "Surreal Memoir: Spontanzauber auf die Hand")
PG = "Return all legendary permanent cards from your graveyard to the battlefield."
code, g = setup(["Plains"] * 7)
l1_ = new(g, 1, "Test Walker", "gy"); l2_ = new(g, 1, "Test Archmage", "gy")
pc_ = {"n": "Primevals' Glorious Rebirth", "id": "0", "t": "Legendary Sorcery", "m": "{5}{W}{B}"}
ck(plan_run(g, pc_, PG) is None, "Primevals' Glorious Rebirth: ohne eigene legendäre Kreatur nicht wirkbar (Regel 205.4d)")
new(g, 1, "Test Archmage", "bf")
plan_run(g, pc_, PG)
ck(l1_["id"] in Z(g, "bf") and l2_["id"] in Z(g, "bf"), "Primevals' Glorious Rebirth: legendäre Karten zurück")

# ---- Version 172: Stufe 72 (River's Rebuke, Whelming Wave, Iridian Maelstrom, Consign to Dust)
RR = "Return all nonland permanents target player controls to their owner's hand."
code, g = setup(["Island"] * 6)
new(g, 0, "Test Bear", "bf")
ck(plan_run(g, S_("River's Rebuke"), RR) is None, "River's Rebuke: nicht gegen einen Bären")
for nm_ in ("Test Giant", "Test Dragon", "Test Walker"):
    new(g, 0, nm_, "bf")
plan_run(g, S_("River's Rebuke"), RR)
wp_ = g["seats"][1].get("bot_wipe") or {}
ck(wp_.get("what") == ["nonland_any"] and wp_.get("act") == "hand" and wp_.get("only") == 0, "River's Rebuke: Nichtländer des Gegners auf die Hand", wp_)
code, g = setup(["Island"] * 4)
plan_run(g, S_("Whelming Wave"), "Return all creatures to their owners' hands except for Krakens, Leviathans, Octopuses, and Serpents.")
wp_ = g["seats"][1].get("bot_wipe") or {}
be_ = new(g, 0, "Test Bear", "bf")
ck(wp_.get("what") == ["creature_nosea"] and M.ot_wipe_hit(be_, ["creature_nosea"], g) and
   not M.ot_wipe_hit({"t": "Creature — Kraken", "fd": False, "n": "X", "m": ""}, ["creature_nosea"], g), "Whelming Wave: alle außer Kraken & Co.", wp_.get("what"))
code, g = setup(["Plains"] * 5)
plan_run(g, S_("Iridian Maelstrom"), "Destroy each creature that isn't all colors.")
wp_ = g["seats"][1].get("bot_wipe") or {}
ck(wp_.get("what") == ["creature_n5c"] and M.ot_wipe_hit(be_, ["creature_n5c"], g) and
   not M.ot_wipe_hit({"t": "Creature — Avatar", "fd": False, "n": "X", "m": "{W}{U}{B}{R}{G}"}, ["creature_n5c"], g), "Iridian Maelstrom: fünffarbige Kreaturen bleiben", wp_.get("what"))
CD = "Strive — This spell costs {2}{G} more to cast for each target beyond the first.\nDestroy any number of target artifacts and/or enchantments."
code, g = setup(["Forest"] * 3)
ck(not M.ot_bot_fx_ok(g, 1, S_("Consign to Dust"), CD), "Consign to Dust: ohne Artefakt oder Verzauberung nicht")
rg_ = new(g, 0, "Test Talisman", "bf")
plan_run(g, S_("Consign to Dust"), CD)
ck((g["seats"][1].get("bot_todo") or {}).get("target") == rg_["id"], "Consign to Dust: ein Ziel, das Artefakt des Gegners")

# ---- Version 170: Stufe 70 (Whir of Invention, Ruination, Purify the Grave, Noxious Revival)
WI = "Improvise\nSearch your library for an artifact card with mana value X or less, put it onto the battlefield, then shuffle."
code, g = setup(["Island"] * 6)
c_ = S_("Whir of Invention"); c_["m"] = "{X}{U}{U}{U}"; c_["xv"] = 3
g["seats"][1]["z"]["lib"] = [x for x in Z(g, "lib") if "Artifact" not in g["cards"][x]["t"]]
new(g, 1, "Test Ring", "lib")
ck(plan_run(g, c_, M.ot_x_fill(c_, WI)) is None, "Whir of Invention: nicht für ein Artefakt mit Manawert 1")
gl_ = new(g, 1, "Test Golem", "lib"); new(g, 1, "Test Crawler", "lib")
plan_run(g, c_, M.ot_x_fill(c_, WI))
ck(gl_["id"] in Z(g, "bf") and not any(g["cards"][x]["n"] == "Test Crawler" for x in Z(g, "bf")), "Whir of Invention: Golem (3) statt Crawler (5)")
code, g = setup(["Mountain"] * 4)
for _ in range(2):
    new(g, 0, "Test Tower", "bf")
ck(not M.ot_bot_fx_ok(g, 1, S_("Ruination"), "Destroy all nonbasic lands."), "Ruination: nicht gegen nur zwei Nichtstandardländer")
for nm_ in ("Test Moor", "Test Fountain"):
    new(g, 0, nm_, "bf")
ck(M.ot_bot_fx_ok(g, 1, S_("Ruination"), "Destroy all nonbasic lands."), "Ruination: gegen vier Nichtstandardländer")
plan_run(g, S_("Ruination"), "Destroy all nonbasic lands.")
wp_ = g["seats"][1].get("bot_wipe") or {}
ck(wp_.get("what") == ["nonbasic"] and not M.ot_wipe_hit(g["cards"][Z(g, "bf")[0]], ["nonbasic"], g), "Ruination: Nichtstandardländer, Grundländer bleiben", wp_.get("what"))
code, g = setup(["Plains"])
new(g, 0, "Test Bear", "gy")
ck(plan_run(g, S_("Purify the Grave"), "Exile target card from a graveyard.\nFlashback {W}") is None, "Purify the Grave: nicht gegen einen Bären")
tw_ = new(g, 0, "Test Lifelore", "gy")
plan_run(g, S_("Purify the Grave"), "Exile target card from a graveyard.\nFlashback {W}")
ck(tw_["id"] in g["seats"][0]["z"]["ex"], "Purify the Grave: Flashback-Karte des Gegners ins Exil")
code, g = setup(["Forest"])
new(g, 1, "Test Bear", "gy")
ck(plan_run(g, S_("Noxious Revival"), "Put target card from a graveyard on top of its owner's library.") is None, "Noxious Revival: nicht für einen Bären")
gi_ = new(g, 1, "Test Giant", "gy")
plan_run(g, S_("Noxious Revival"), "Put target card from a graveyard on top of its owner's library.")
ck(Z(g, "lib")[-1] == gi_["id"], "Noxious Revival: Riese oben auf die Bibliothek")

# ---- Version 169: Stufe 69 (Länder aus Friedhof und Bibliothek, Run for Your Life)
LL = "Return up to three target land cards from your graveyard to your hand.\nDredge 3"
code, g = setup(["Forest"] * 2)
ck(plan_run(g, S_("Life from the Loam"), LL) is None, "Life from the Loam: ohne Land im Friedhof nicht")
for _ in range(4):
    new(g, 1, "Forest", "gy")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Life from the Loam"), LL)
ck(len(Z(g, "hand")) == h0 + 3 and sum(1 for x in Z(g, "gy") if g["cards"][x]["n"] == "Forest") == 1, "Life from the Loam: drei Länder auf die Hand", len(Z(g, "hand")) - h0)
VR = "Return up to three target land cards from your graveyard to the battlefield tapped. Create that many 4/2 green Plant Warrior creature tokens with reach.\nFlashback {6}{G}{G}"
code, g = setup(["Forest"] * 6)
new(g, 1, "Forest", "gy")
ck(plan_run(g, S_("Vengeful Regrowth"), VR) is None, "Vengeful Regrowth: mit nur einem Land nicht")
new(g, 1, "Forest", "gy")
b0 = len(Z(g, "bf"))
plan_run(g, S_("Vengeful Regrowth"), VR)
pl_ = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"] == "Plant Warrior 4/2"]
ck(len(pl_) == 2 and len(Z(g, "bf")) == b0 + 4 and M.ot_bot_has(g, pl_[0], "Reach"), "Vengeful Regrowth: zwei Länder getappt, zwei Pflanzen mit Reichweite", len(pl_))
TO = "Search your library for up to X basic land cards, where X is the greatest power among creatures you control. Put those cards onto the battlefield tapped, then shuffle."
code, g = setup(["Forest"] * 5)
ck(plan_run(g, S_("Traverse the Outlands"), M.ot_fx_counting(g, 1, S_("Traverse the Outlands"), TO)) is None, "Traverse the Outlands: ohne Kreatur nicht")
new(g, 1, "Test Ogre", "bf")
for _ in range(4):
    new(g, 1, "Forest", "lib")
b0 = len(Z(g, "bf"))
plan_run(g, S_("Traverse the Outlands"), M.ot_fx_counting(g, 1, S_("Traverse the Outlands"), TO))
ck(len(Z(g, "bf")) == b0 + 3, "Traverse the Outlands: Stärke 3 -> drei Länder", len(Z(g, "bf")) - b0)
RL = "One or two target creatures each gain haste until end of turn. They can't be blocked this turn except by creatures with haste.\nEscape—{2}{U}{R}, Exile four other cards from your graveyard."
code, g = setup(["Island", "Mountain"])
g["seats"][1].pop("bot_atk", None)
og_ = new(g, 1, "Test Ogre", "bf"); og_["etb"] = g["tn"]; wl_ = new(g, 0, "Test Wall", "bf")
plan_run(g, S_("Run for Your Life"), RL)
ck(M.ot_bot_has(g, og_, "Haste") and (og_.get("eot") or {}).get("unbl") and M.ot_bot_noblock(g, og_), "Run for Your Life: neuer Oger mit Eile, nicht blockbar", og_.get("eot"))
code, g = setup(["Island", "Mountain"])
g["seats"][1].pop("bot_atk", None)
new(g, 1, "Test Goblin", "bf")["etb"] = g["tn"]
ck(plan_run(g, S_("Run for Your Life"), RL) is None, "Run for Your Life: für einen 1/1 nicht")

# ---- Version 168: Stufe 68 (Massenschaden mit Bedingung, Spectral Deluge, Stolen by the Fae)
code, g = setup(["Mountain"] * 7)
og_ = new(g, 0, "Test Ogre", "bf"); og_["tap"] = True
be_ = new(g, 0, "Test Bear", "bf"); kn_ = new(g, 0, "Test Knight", "bf")
plan_run(g, S_("Calamity of Cinders"), "Convoke\nCalamity of Cinders deals 6 damage to each untapped creature.")
wp_ = g["seats"][1].get("bot_wipe") or {}
hit_ = [x for x in (og_, be_, kn_) if M.ot_wipe_hit(x, wp_.get("what") or [], g)]
ck(wp_.get("what") == ["u6"] and hit_ == [be_, kn_], "Calamity of Cinders: nur ungetappte Kreaturen", (wp_.get("what"), [x["n"] for x in hit_]))
code, g = setup(["Mountain"] * 8)
gi_ = new(g, 0, "Test Giant", "bf"); ne_ = new(g, 0, "Test Ogre", "bf"); ne_["etb"] = g["tn"]
c_ = S_("Let the Galaxy Burn"); c_["m"] = "{X}{5}{R}"; c_["xv"] = 5
plan_run(g, c_, M.ot_x_fill(c_, "Cascade\nLet the Galaxy Burn deals X plus 2 damage to each creature that didn't enter this turn."))
wp_ = g["seats"][1].get("bot_wipe") or {}
ck(wp_.get("what") == ["o7"] and M.ot_wipe_hit(gi_, wp_["what"], g) and not M.ot_wipe_hit(ne_, wp_["what"], g),
   "Let the Galaxy Burn: X + 2 = 7, neue Kreatur verschont", wp_.get("what"))
SD = "Return each creature your opponents control with toughness X or less to its owner's hand, where X is the number of Islands you control.\nForetell {1}{U}{U}"
code, g = setup(["Plains"] * 6)
new(g, 0, "Test Bear", "bf")
ck(plan_run(g, S_("Spectral Deluge"), SD) is None, "Spectral Deluge: ohne Insel nicht")
code, g = setup(["Island"] * 6)
be_ = new(g, 0, "Test Bear", "bf"); kn_ = new(g, 0, "Test Knight", "bf"); gi_ = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Spectral Deluge"), SD)
wp_ = g["seats"][1].get("bot_wipe") or {}
ck(wp_.get("what") == ["t6"] and wp_.get("act") == "hand" and wp_.get("foes"), "Spectral Deluge: Widerstandskraft bis 6 der Gegner auf die Hand", wp_)
SF = "Return target creature with mana value 3 to its owner's hand. You create 3 1/1 blue Faerie creature tokens with flying."
code, g = setup(["Island"] * 5)
new(g, 0, "Test Bear", "bf")
ck(plan_run(g, S_("Stolen by the Fae"), SF) is None or M.ot_mv(new(g, 0, "Test Bear", "gy")) == 3, "Stolen by the Fae: ohne Ziel mit Manawert 3 nicht")
code, g = setup(["Island"] * 5)
t3_ = next((nm_ for nm_ in ("Test Ogre", "Test Knight", "Test Drake", "Test Bear") if M.ot_mv(new(g, 1, nm_, "gy")) == 3), None)
if t3_:
    tg_ = new(g, 0, t3_, "bf")
    plan_run(g, S_("Stolen by the Fae"), SF)
    td_ = g["seats"][1].get("bot_todo") or {}
    fae_ = [x for x in Z(g, "bf") if "Faerie" in g["cards"][x]["t"]]
    ck(td_.get("target") == tg_["id"] and td_.get("act") == "hand" and len(fae_) == 3, "Stolen by the Fae: Ziel mit Manawert 3, drei Feen", (td_, len(fae_)))
else:
    ck(False, "Stolen by the Fae: keine Testkarte mit Manawert 3")

# ---- Version 167: Stufe 67 (Edikte nach Stärke/Manawert, Incremental Blight, Biogenic Upgrade)
code, g = setup(["Swamp"] * 3)
new(g, 0, "Test Bear", "bf"); gi = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Consumed by Greed"), "Gift a card\nTarget opponent sacrifices a creature with the greatest power among creatures they control. If the gift was promised, return target creature card from your graveyard to your hand.")
pr_ = [p for p in g["prompts"] if p["kind"] == "wipe" and p.get("pick")]
ck(pr_ and pr_[-1]["ids"] == [gi["id"]], "Consumed by Greed: der Mensch muss den Riesen opfern", pr_[-1:] and pr_[-1]["ids"])
code, g = setup(["Swamp"] * 3)
ck(plan_run(g, S_("Soul Shatter"), "Each opponent sacrifices a creature or planeswalker with the greatest mana value among creatures and planeswalkers they control.") is None,
   "Soul Shatter: ohne gegnerische Kreatur nicht")
wk = new(g, 0, "Test Walker", "bf"); new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Soul Shatter"), "Each opponent sacrifices a creature or planeswalker with the greatest mana value among creatures and planeswalkers they control.")
pr_ = [p for p in g["prompts"] if p["kind"] == "wipe" and p.get("pick")]
ck(pr_ and pr_[-1]["ids"] == [wk["id"]] if M.ot_mv(wk) > 2 else pr_, "Soul Shatter: höchster Manawert (Planeswalker)", pr_[-1:] and pr_[-1]["ids"])
IB = "Put a -1/-1 counter on target creature, two -1/-1 counters on another target creature, and three -1/-1 counters on a third target creature."
code, g = setup(["Swamp"] * 5)
el = new(g, 0, "Test Elf", "bf"); be = new(g, 0, "Test Bear", "bf")
ck(plan_run(g, S_("Incremental Blight"), IB) is None, "Incremental Blight: nicht mit nur zwei gegnerischen Kreaturen")
og_ = new(g, 0, "Test Ogre", "bf"); gi = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Incremental Blight"), IB)
td_ = g["seats"][1].get("bot_todo") or {}
dead_ = {td_.get("target")} | set(td_.get("rest") or [])
ck(dead_ == {el["id"], be["id"], og_["id"]} and gi.get("cnt", 0) == 0, "Incremental Blight: Elf, Bär und Oger sterben, der Riese bleibt unberührt", (dead_, gi.get("cnt")))
code, g = setup(["Forest"] * 6)
og_ = new(g, 1, "Test Ogre", "bf"); og_["cnt"] = 1
plan_run(g, S_("Biogenic Upgrade"), "Distribute three +1/+1 counters among one, two, or three target creatures, then double the number of +1/+1 counters on each of those creatures.")
ck(og_["cnt"] == 8, "Biogenic Upgrade: 1 + 3 = 4, verdoppelt 8", og_["cnt"])

# ---- Version 166: Stufe 66 (Amass, mehrfach Bevölkern/Vermehren, Blood Tribute)
code, g = setup(["Island"] * 2)
plan_run(g, S_("Lazotep Plating"), "Amass Zombies 1.\nYou and permanents you control gain hexproof until end of turn.")
arm = [g["cards"][x] for x in Z(g, "bf") if "Army" in g["cards"][x]["t"]]
ck(len(arm) == 1 and arm[0]["n"] == "Zombie Army 0/0" and M.ot_bot_pt(g, arm[0]) == (1, 1) and M.ot_bot_has(g, arm[0], "Hexproof"), "Lazotep Plating: Zombie-Heer 1/1 mit Hexproof")
plan_run(g, S_("Commence the Endgame"), "This spell can't be countered.\nDraw two cards, then amass Zombies X, where X is the number of cards in your hand.")
arm = [g["cards"][x] for x in Z(g, "bf") if "Army" in g["cards"][x]["t"]]
ck(len(arm) == 1 and arm[0]["cnt"] == 1 + len(Z(g, "hand")), "Commence the Endgame: dasselbe Heer wächst um die Handkarten", (len(arm), arm[0]["cnt"], len(Z(g, "hand"))))
code, g = setup(["Forest"] * 3)
ck(plan_run(g, S_("Full Flowering"), "Populate 2 times.") is None, "Full Flowering: ohne Spielstein nicht")
M.ot_make_token(g, 1, "Elf Warrior 1/1", "Token Creature — Elf Warrior", "1/1", "G")
plan_run(g, S_("Full Flowering"), "Populate 2 times.")
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Elf Warrior 1/1") == 3, "Full Flowering: zweimal bevölkert")
code, g = setup(["Island"] * 3)
og_ = new(g, 1, "Test Ogre", "bf"); og_["cnt"] = 1
plan_run(g, S_("Expansion Algorithm"), "Proliferate 3 times.")
ck(og_["cnt"] == 4, "Expansion Algorithm: dreimal vermehrt", og_["cnt"])
code, g = setup(["Swamp"] * 6)
g["seats"][0]["life"] = 31
plan_run(g, S_("Blood Tribute"), "Kicker—Tap an untapped Vampire you control.\nTarget opponent loses half their life, rounded up. If this spell was kicked, you gain life equal to the life lost this way.")
ck(g["seats"][0]["life"] == 15, "Blood Tribute: 31 -> 15 (Hälfte aufgerundet)", g["seats"][0]["life"])

# ---- Version 164: Stufe 64 (Verwandlungen)
code, g = setup(["Island"] * 2)
ogr = new(g, 1, "Test Ogre", "bf"); kn = new(g, 0, "Test Knight", "bf"); g["seats"][1].pop("bot_atk", None)
z0 = len(Z(g, "hand"))
plan_run(g, S_("Snakeform"), "Until end of turn, target creature loses all abilities and becomes a green Snake with base power and toughness 1/1.\nDraw a card.")
ck(M.ot_bot_pt(g, kn) == (1, 1) and not M.ot_bot_has(g, kn, "Vigilance") and len(Z(g, "hand")) == z0 + 1
   and [x["id"] for x in M.ot_bot_safe_attackers(g, 1, 0)] == [ogr["id"]], "Snakeform: Ritter wird 1/1 ohne Fähigkeiten, Oger greift sicher an")
code, g = setup(["Island"] * 2)
new(g, 1, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf"); g["seats"][1].pop("bot_atk", None)
ck(plan_run(g, S_("Turn to Frog"), "Until end of turn, target creature loses all abilities and becomes a blue Frog with base power and toughness 1/1.") is None,
   "Turn to Frog: nicht nötig, wenn der Oger ohnehin sicher angreift")
code, g = setup(["Island"] * 2)
dr = new(g, 0, "Test Dragon", "bf")
ck(plan_run(g, S_("Turn to Frog"), "Until end of turn, target creature loses all abilities and becomes a blue Frog with base power and toughness 1/1.") is None,
   "Turn to Frog: ohne eigene Angreifer nicht")
code, g = setup(["Plains"] * 3)
o1 = new(g, 1, "Test Ogre", "bf"); o2 = new(g, 1, "Test Ogre", "bf"); k1 = new(g, 0, "Test Knight", "bf"); k2 = new(g, 0, "Test Giant", "bf"); g["seats"][1].pop("bot_atk", None)
plan_run(g, S_("Flatline"), "Creatures your opponents control have base power and toughness 0/1 until end of turn.")
ck(M.ot_bot_pt(g, k1) == (0, 1) and M.ot_bot_pt(g, k2) == (0, 1) and M.ot_bot_pt(g, o1) == (3, 3) and len(M.ot_bot_safe_attackers(g, 1, 0)) == 2,
   "Flatline: Ritter und Riese 0/1, beide Oger greifen sicher an")
code, g = setup(["Island"] * 3)
new(g, 1, "Test Ogre", "bf"); new(g, 1, "Test Ogre", "bf"); dr = new(g, 0, "Test Dragon", "bf"); kn = new(g, 0, "Test Knight", "bf"); g["seats"][1].pop("bot_atk", None)
plan_run(g, S_("Polymorphist's Jest"), "Until end of turn, each creature target player controls loses all abilities and becomes a blue Frog with base power and toughness 1/1.")
ck(M.ot_bot_pt(g, dr) == (1, 1) and not M.ot_bot_has(g, dr, "Flying") and M.ot_bot_pt(g, kn) == (1, 1), "Polymorphist's Jest: Drache und Ritter 1/1 ohne Fähigkeiten")

# ---- Version 163: Stufe 63 (Gift)
code, g = setup(["Swamp"] * 3)
z0, l0 = len(Z(g, "hand")), g["seats"][1]["life"]
plan_run(g, S_("Infectious Inquiry"), "You draw two cards and you lose 2 life. Each opponent gets a poison counter.")
ck(len(Z(g, "hand")) == z0 + 2 and g["seats"][1]["life"] == l0 - 2 and g["seats"][0]["poison"] == 1, "Infectious Inquiry: zwei Karten, 2 Leben, eine Giftmarke")
code, g = setup(["Swamp"] * 3)
bea = new(g, 0, "Test Bear", "bf")
st_ = plan_run(g, S_("Vraska's Fall"), "Each opponent sacrifices a creature or planeswalker of their choice and gets a poison counter.")
ck(st_ and g["seats"][0]["poison"] == 1, "Vraska's Fall: Opfern und eine Giftmarke", g["seats"][0]["poison"])
code, g = setup(["Swamp"] * 3)
g["seats"][0]["poison"] = 3; l0 = g["seats"][0]["life"]
plan_run(g, S_("Feed the Infection"), "You draw three cards and you lose 3 life.\nCorrupted — Each opponent who has three or more poison counters loses 3 life.")
ck(g["seats"][0]["life"] == l0 - 3, "Feed the Infection: Gegner mit drei Giftmarken verliert 3 Leben")
code, g = setup(["Swamp"] * 3)
g["seats"][0]["poison"] = 1
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Knight", "bf")
plan_run(g, S_("Phyresis Outbreak"), "Each opponent gets a poison counter. Then each creature your opponents control gets -1/-1 until end of turn for each poison counter its controller has.")
wp_ = g["seats"][1].get("bot_wipe") or {}
ck(g["seats"][0]["poison"] == 2 and wp_.get("what") == ["t2"] and wp_.get("only") == 0, "Phyresis Outbreak: zwei Giftmarken, -2/-2 für die Kreaturen des Gegners", wp_)
CAR = "Target player draws three cards, loses 3 life, and gets three poison counters."
code, g = setup(["Swamp"] * 4)
ck(plan_run(g, S_("Caress of Phyrexia"), CAR) is None, "Caress of Phyrexia: nicht, wenn es den Gegner nicht besiegt")
g["seats"][0]["poison"] = 7
plan_run(g, S_("Caress of Phyrexia"), CAR)
ck(g["seats"][0]["poison"] == 10, "Caress of Phyrexia: zehnte Giftmarke für den Gegner")

# ---- Version 162: Stufe 62 (Kampfhilfen: kann nicht blocken, kann nicht geblockt werden, Stärke verdoppeln, Schaden an getappter Kreatur)
code, g = setup(["Mountain"] * 3)
ogr = new(g, 1, "Test Ogre", "bf"); kn = new(g, 0, "Test Knight", "bf"); g["seats"][1].pop("bot_atk", None)
ck(not M.ot_bot_safe_attackers(g, 1, 0), "Vorher: der Ritter hält den Oger auf")
z0 = len(Z(g, "hand"))
plan_run(g, S_("Renegade Tactics"), "Target creature can't block this turn.\nDraw a card.")
ck((kn.get("eot") or {}).get("noblk") and [x["id"] for x in M.ot_bot_safe_attackers(g, 1, 0)] == [ogr["id"]] and len(Z(g, "hand")) == z0 + 1,
   "Renegade Tactics: Ritter kann nicht blocken, Oger greift sicher an, eine Karte")
ck(M.ot_bot_blocks(g, 0, {"atk": [{"id": ogr["id"], "p": 3}]}) == {} or kn["id"] not in str(M.ot_bot_blocks(g, 0, {"atk": [{"id": ogr["id"], "p": 3}]})), "Ritter blockt nicht")
code, g = setup(["Mountain"] * 3)
new(g, 1, "Test Ogre", "bf"); g["seats"][1].pop("bot_atk", None)
ck(plan_run(g, S_("Renegade Tactics"), "Target creature can't block this turn.\nDraw a card.") is None, "Renegade Tactics: ohne gegnerische Blocker nicht")
code, g = setup(["Island"] * 3)
ogr = new(g, 1, "Test Ogre", "bf"); new(g, 0, "Test Knight", "bf"); g["seats"][1].pop("bot_atk", None)
plan_run(g, S_("Slip Through Space"), "Devoid\nTarget creature can't be blocked this turn.\nDraw a card.")
ck((ogr.get("eot") or {}).get("unbl") and M.ot_bot_noblock(g, ogr) and [x["id"] for x in M.ot_bot_safe_attackers(g, 1, 0)] == [ogr["id"]],
   "Slip Through Space: Oger kann nicht geblockt werden und greift an")
code, g = setup(["Mountain"] * 2)
ogr = new(g, 1, "Test Ogre", "bf"); g["seats"][1].pop("bot_atk", None)
plan_run(g, S_("Unleash Fury"), "Double the power of target creature until end of turn.")
ck(M.ot_bot_pt(g, ogr) == (6, 3), "Unleash Fury: Oger 6/3", M.ot_bot_pt(g, ogr))
code, g = setup(["Mountain"] * 2)
new(g, 1, "Test Ogre", "bf"); new(g, 0, "Test Knight", "bf"); g["seats"][1].pop("bot_atk", None)
ck(plan_run(g, S_("Unleash Fury"), "Double the power of target creature until end of turn.") is None, "Unleash Fury: nicht, wenn der Angreifer geblockt würde")
code, g = setup(["Plains"] * 2)
bea = new(g, 0, "Test Bear", "bf")
ck(plan_run(g, S_("Iron Verdict"), "Iron Verdict deals 5 damage to target tapped creature.\nForetell {W}") is None, "Iron Verdict: ohne getappte Kreatur nicht")
bea["tap"] = True
plan_run(g, S_("Iron Verdict"), "Iron Verdict deals 5 damage to target tapped creature.\nForetell {W}")
ck((g["seats"][1].get("bot_todo") or {}).get("target") == bea["id"], "Iron Verdict: auf den getappten Bären")
code, g = setup(["Mountain"] * 3)
new(g, 0, "Test Drake", "bf")
ck(plan_run(g, S_("Street Spasm"), "Street Spasm deals 3 damage to target creature without flying you don't control.") is None, "Street Spasm: nicht gegen Flieger")
bea = new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Street Spasm"), "Street Spasm deals 3 damage to target creature without flying you don't control.")
ck((g["seats"][1].get("bot_todo") or {}).get("target") == bea["id"], "Street Spasm: auf den Bären, nicht den Drachen")

# ---- Version 161: Stufe 61 (Schaden an Planeswalkern, Spoils of Blood, Golden Ratio)
code, g = setup(["Mountain"] * 4)
wk = new(g, 0, "Test Walker", "bf"); wk["cnt"] = 3
ar = new(g, 0, "Test Archmage", "bf"); ar["cnt"] = 7
new(g, 0, "Test Bear", "bf")
st_ = plan_run(g, S_("Storm's Wrath"), "Storm's Wrath deals 4 damage to each creature and each planeswalker.")
wp_ = g["seats"][1].get("bot_wipe") or {}
ck(st_ and wk["id"] in H(g, "gy") and ar["cnt"] == 3 and wp_.get("what") == ["t4"], "Storm's Wrath: Walker stirbt, Archmage 7 -> 3, Kreaturen 4 Schaden", (wk["id"] in H(g, "gy"), ar["cnt"], wp_))
code, g = setup(["Mountain"] * 4)
own_ = new(g, 1, "Test Walker", "bf"); own_["cnt"] = 2
ck(plan_run(g, S_("Storm's Wrath"), "Storm's Wrath deals 4 damage to each creature and each planeswalker.") is None, "Storm's Wrath: nicht, wenn nur der eigene Planeswalker stirbt")
code, g = setup(["Mountain"] * 4)
wk = new(g, 0, "Test Walker", "bf"); wk["cnt"] = 5
own_ = new(g, 1, "Test Walker", "bf"); own_["cnt"] = 2
g["seats"][1]["cast_t"] = {"tn": g["tn"], "n": 2}
c_ = S_("Volcanic Torrent"); c_["ctn"] = g["tn"]
plan_run(g, c_, "Cascade\nVolcanic Torrent deals X damage to each creature and planeswalker your opponents control, where X is the number of spells you've cast this turn.")
ck(wk["cnt"] == 3 and own_["cnt"] == 2, "Volcanic Torrent: X = 2, nur gegnerische Planeswalker", (wk["cnt"], own_["cnt"]))
SOB = "Create an X/X black Horror creature token, where X is the number of creatures that died this turn."
code, g = setup(["Swamp"] * 5)
g["seats"][0]["died_t"] = {"tn": g["tn"], "n": 1}
ck(plan_run(g, S_("Spoils of Blood"), SOB) is None, "Spoils of Blood: bei einer gestorbenen Kreatur nicht")
g["seats"][1]["died_t"] = {"tn": g["tn"], "n": 3}
plan_run(g, S_("Spoils of Blood"), SOB)
ck(any(g["cards"][x]["n"].startswith("Horror") and M.ot_bot_pt(g, g["cards"][x]) == (4, 4) for x in Z(g, "bf")), "Spoils of Blood: 4/4-Horror (eine plus drei)")
code, g = setup(["Island"] * 3)
new(g, 1, "Test Bear", "bf"); new(g, 1, "Test Ogre", "bf"); b2 = new(g, 1, "Test Bear", "bf"); b2["tap"] = True
z0 = len(Z(g, "hand"))
plan_run(g, S_("Golden Ratio"), "Draw a card for each different power among creatures you control.")
ck(len(Z(g, "hand")) == z0 + 2, "Golden Ratio: zwei verschiedene Stärken, zwei Karten", len(Z(g, "hand")) - z0)

# ---- Version 159: Stufe 60 (Hunter's Prowess, Hunter's Insight, Biomass Mutation, Meteor Blast, Skyscribing)
code, g = setup(["Forest"] * 3)
ogr = new(g, 1, "Test Ogre", "bf"); new(g, 1, "Test Bear", "bf"); g["seats"][1].pop("bot_atk", None)
plan_run(g, S_("Hunter's Prowess"), 'Until end of turn, target creature gets +3/+3 and gains trample and "Whenever this creature deals combat damage to a player, draw that many cards."')
h0 = len(Z(g, "hand"))
with M.OT_LOCK:
    M.ot_damage_triggers(g, 1, 0, [{"id": ogr["id"], "p": 6}])
ck(M.ot_bot_pt(g, ogr) == (6, 6) and M.ot_bot_has(g, ogr, "Trample") and len(Z(g, "hand")) == h0 + 6, "Hunter's Prowess: Oger 6/6 Trample, 6 Kampfschaden – 6 Karten")
code, g = setup(["Forest"] * 3)
drk = new(g, 1, "Test Drake", "bf"); ogr = new(g, 1, "Test Ogre", "bf"); g["seats"][1].pop("bot_atk", None)
plan_run(g, S_("Hunter's Insight"), "Choose target creature you control. Whenever that creature deals combat damage to a player or planeswalker this turn, draw that many cards.")
ck((drk.get("eot") or {}).get("hitdraw") and not (ogr.get("eot") or {}).get("hitdraw"), "Hunter's Insight: auf den fliegenden Drachen, der eher durchkommt")
BIO = "Creatures you control have base power and toughness {0}/{0} until end of turn."
code, g = setup(["Forest"] * 3)
gob = new(g, 1, "Test Goblin", "bf"); bea = new(g, 1, "Test Bear", "bf"); g["seats"][1].pop("bot_atk", None)
ck(plan_run(g, S_("Biomass"), BIO.format(2)) is None, "Biomass Mutation: X=2 bringt zu wenig")
plan_run(g, S_("Biomass"), BIO.format(5))
ck(M.ot_bot_pt(g, gob) == (5, 5) and M.ot_bot_pt(g, bea) == (5, 5), "Biomass Mutation: X=5, Goblin und Bär 5/5", (M.ot_bot_pt(g, gob), M.ot_bot_pt(g, bea)))
code, g = setup(["Mountain"] * 3)
bea = new(g, 0, "Test Bear", "bf"); kni = new(g, 0, "Test Knight", "bf"); new(g, 0, "Test Giant", "bf")
ck(plan_run(g, S_("Meteor Blast"), "Meteor Blast deals 4 damage to each of 3 targets.") is None, "Meteor Blast: X=3 nicht, der Riese überlebt")
plan_run(g, S_("Meteor Blast"), "Meteor Blast deals 4 damage to each of 2 targets.")
td_ = g["seats"][1].get("bot_todo") or {}
ck({td_.get("target")} | set(td_.get("rest") or []) == {bea["id"], kni["id"]} and "4 Schaden" in td_.get("note", ""), "Meteor Blast: X=2 trifft Bär und Ritter", td_)
code, g = setup(["Island"] * 3)
h0, z0 = len(H(g, "hand")), len(Z(g, "hand"))
st_ = plan_run(g, S_("Skyscribing"), "Each player draws 2 cards.\nForecast — {2}{U}, Reveal this card from your hand: Each player draws a card.")
ck(st_ and len(Z(g, "hand")) == z0 + 2 and len(H(g, "hand")) == h0 + 2, "Skyscribing: Vorhersage stört nicht, jeder zieht zwei")

# ---- Version 158: Zählwerke des Zuges (Fists of Flame, Fresh Meat, Volcanic Torrent)
code, g = setup(["Mountain"] * 2)
ogr = new(g, 1, "Test Ogre", "bf"); g["seats"][1].pop("bot_atk", None)
with M.OT_LOCK:
    M.ot_draw(g, 1, 2)
plan_run(g, S_("Fists of Flame"), "Draw a card. Until end of turn, target creature gains trample and gets +1/+0 for each card you've drawn this turn.")
ck((ogr.get("eot") or {}).get("p") == 3 and M.ot_bot_has(g, ogr, "Trample") and M.ot_turn_n(g, 1, "drawn_t") == 3,
   "Fists of Flame: zwei gezogen + eine durch den Zauber = +3/+0 und Trampelschaden", ogr.get("eot"))
code, g = setup(["Forest"] * 4)
FM = "Create a 3/3 green Beast creature token for each creature put into your graveyard from the battlefield this turn."
b1 = new(g, 1, "Test Bear", "bf"); b2 = new(g, 1, "Test Bear", "bf")
M.ot_move(g, 1, b1, "bf", "gy")
ck(plan_run(g, S_("Fresh Meat"), FM) is None, "Fresh Meat: eine gestorbene Kreatur ist zu wenig")
M.ot_move(g, 1, b2, "bf", "gy")
plan_run(g, S_("Fresh Meat"), FM)
bst = [x for x in Z(g, "bf") if g["cards"][x]["n"].startswith("Beast")]
ck(len(bst) == 2 and M.ot_turn_n(g, 1, "died_t") == 2, "Fresh Meat: zwei gestorbene Kreaturen, zwei Bestien", len(bst))
code, g = setup(["Mountain"] * 4)
bea = new(g, 0, "Test Bear", "bf"); ogr = new(g, 0, "Test Ogre", "bf")
M.ot_turn_add(g, 1, "cast_t")
plan_run(g, S_("Volcanic Torrent"), "Cascade\nVolcanic Torrent deals X damage to each creature and planeswalker your opponents control, where X is the number of spells you've cast this turn.")
wp = g["seats"][1].get("bot_wipe") or {}
ck(M.ot_wipe_hit(bea, wp.get("what", []), g) and not M.ot_wipe_hit(ogr, wp.get("what", []), g), "Volcanic Torrent: zweiter Zauber im Zug, 2 Schaden trifft den Bären", wp)
code, g = setup(["Mountain"] * 2)
new(g, 1, "Test Bolt", "hand")
cid_ = Z(g, "hand")[-1]
act(code, "phase", p="main1")
M.ot_act(code, g["seats"][1]["client"], "play", {"id": cid_}, 0, M.db)
ck(M.ot_turn_n(g, 1, "cast_t") >= 1, "Zählwerk: gewirkter Zauber zählt", g["seats"][1].get("cast_t"))

# ---- Version 157: Rückkehr zum Endsegment (Disorder in the Court, Temporal Tribulation, Semester's End)
code, g = setup(["Plains"] * 4)
ogr = new(g, 1, "Test Ogre", "bf")
bea = new(g, 0, "Test Bear", "bf"); kni = new(g, 0, "Test Knight", "bf")
g["seats"][1].pop("bot_atk", None)
plan_run(g, S_("Disorder"), "Exile 2 target creatures, then investigate 2 times. Return the exiled cards to the battlefield tapped under their owners' control "
         "at the beginning of the next end step.")
td_ = g["seats"][1].get("bot_todo") or {}
clu = [x for x in Z(g, "bf") if g["cards"][x]["n"].startswith("Clue")]
ck(td_.get("ret") and td_.get("rtap") and {td_.get("target")} | set(td_.get("rest") or []) == {bea["id"], kni["id"]} and len(clu) == 2,
   "Disorder in the Court: beide Blocker bis zum Endsegment ins Exil, zwei Hinweise", td_)
BOT = g["seats"][1]["client"]
g["seats"][1]["bot_todo"] = None  # das Ziel hier selbst ansagen
M.ot_act(code, BOT, "target", {"id": kni["id"], "act": "exile", "src": "Disorder", "ret": True, "rtap": True}, 0, M.db)
pk_ = [p_ for p_ in g["prompts"] if p_["kind"] == "target" and p_["state"] == "open"][-1]
act(code, "answer", pid=pk_["id"], act="do")
ck(kni["id"] in H(g, "ex") and any(r_["id"] == kni["id"] and r_.get("tap") for r_ in g.get("returns", [])), "Disorder in the Court: Ritter im Exil, kehrt getappt zurück")
with M.OT_LOCK:
    M.ot_end_step(g)
ck(kni["id"] in H(g, "bf") and kni["tap"], "Endsegment: Ritter getappt zurück")
code, g = setup(["Swamp"] * 3)
her = new(g, 1, "Test Herald", "bf"); sw = g["cards"][Z(g, "bf")[0]]; sw["tap"] = True
g["seats"][1].pop("bot_atk", None)
ck(plan_run(g, S_("Temporal"), "Exile two target permanents you control. Return those cards to the battlefield under their owner's control at the beginning of the next end step.") is None,
   "Temporal Tribulation: nicht vor dem Angriff")
g["phase"] = "main2"
plan_run(g, S_("Temporal"), "Exile two target permanents you control. Return those cards to the battlefield under their owner's control at the beginning of the next end step.")
ck(her["id"] in Z(g, "ex") and sw["id"] in Z(g, "ex"), "Temporal Tribulation: Herold und getapptes Land ins Exil")
with M.OT_LOCK:
    M.ot_end_step(g)
ck(her["id"] in Z(g, "bf") and sw["id"] in Z(g, "bf") and not sw["tap"], "Temporal Tribulation: beide zurück, Land ungetappt")
code, g = setup(["Plains"] * 3)
bea = new(g, 1, "Test Bear", "bf"); ogr = new(g, 1, "Test Ogre", "bf"); g["phase"] = "main2"
SEM = ("Exile any number of target creatures and/or planeswalkers you control. At the beginning of the next end step, return each of them to the battlefield under its "
       "owner's control. Each of them enters with an additional +1/+1 counter on it if it's a creature and an additional loyalty counter on it if it's a planeswalker.")
plan_run(g, S_("Semester"), SEM)
with M.OT_LOCK:
    M.ot_end_step(g)
ck(bea["id"] in Z(g, "bf") and ogr["id"] in Z(g, "bf") and bea.get("cnt") == 1 and ogr.get("cnt") == 1, "Semester's End: beide zurück mit +1/+1-Marke")

# ---- Version 156: Goad (Disrupt Decorum, Taunt from the Rampart, Spectacular Showdown)
code, g = setup(["Mountain"] * 3)
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Ogre", "bf")
ck(plan_run(g, S_("Disrupt Decorum"), "Goad all creatures you don't control.") is None, "Disrupt Decorum: im Zweikampf nicht gewirkt")
code, g = setup(["Mountain"] * 3)
bea = new(g, 0, "Test Bear", "bf"); ogr = new(g, 1, "Test Ogre", "bf")
g["seats"][1].pop("bot_atk", None)  # noch nicht angegriffen
st_ = plan_run(g, S_("Taunt"), "Goad all creatures your opponents control. Until your next turn, those creatures can't block.")
ck(st_ and bea.get("goad") == [1] and bea.get("noblk") == [1], "Taunt from the Rampart: vor dem Angriff, Bär gereizt und kann nicht blocken", bea)
M.ot_goad_expire(g, 1)
ck(not bea.get("goad") and not bea.get("noblk"), "Goad endet zu Beginn des nächsten Zuges des Reizenden")
code, g = setup(["Mountain"] * 3)
bea = new(g, 1, "Test Bear", "bf"); bea["goad"] = [0]
new(g, 0, "Test Giant", "bf")
at_ = M.ot_bot_attack(g, 1, [0])
ck(at_ and any(x["id"] == bea["id"] for x in at_[1]["atk"]), "Goad: gereizter Bär greift trotz Riese an (einziger Gegner ist der Reizende)", at_)
wal = new(g, 1, "Test Wall", "bf"); wal["noblk"] = [0]
pa_ = {"atk": [{"id": "x", "p": 3, "n": "X"}], "from": 0}
ck(wal["id"] not in M.ot_bot_blocks(g, 1, {"atk": [{"id": g["seats"][0]["z"]["bf"][-1], "p": 6, "n": "Test Giant", "cmd": False}], "from": 0}).values(),
   "Taunt: Kreatur, die nicht blocken kann, blockt nicht")
code, g = setup(["Mountain"] * 3)
ogr = new(g, 1, "Test Ogre", "bf")
g["seats"][1].pop("bot_atk", None)
plan_run(g, S_("Showdown"), "Put a double strike counter on target creature, then goad each creature that had a double strike counter put on it this way.")
ck(M.ot_bot_has(g, ogr, "Double strike") and ogr.get("goad") == [1], "Spectacular Showdown: eigener Oger mit Doppelschlag-Marke, gereizt", ogr)
M.ot_move(g, 1, ogr, "bf", "gy")
ck(not ogr.get("goad"), "Goad endet beim Verlassen des Spielfelds")
# Mehrspieler: gereizte Kreatur greift nicht den Reizenden an
M.OT.clear()
code = M.ot_create(HUMAN, "Mensch", 3, 40, 0)["code"]
act(code, "deck", kind="precon", id=MECH); act(code, "ready"); act(code, "addbot", id=MECH); act(code, "addbot", id=MECH); act(code, "start")
g = M.OT[code]
while g["status"] == "mull":
    act(code, "keep")
    if g["seats"][0].get("bottom"):
        act(code, "bottom", id=g["seats"][0]["z"]["hand"][0])
for s_ in g["seats"]:
    for k in ("hand", "bf", "gy", "ex", "st"):
        for cid in list(s_["z"].get(k, [])):
            s_["z"][k].remove(cid); s_["z"]["lib"].append(cid)
g["prompts"], g["stack"], g["tn"], g["active"], g["phase"] = [], [], 5, 1, "main1"
ogr = new(g, 1, "Test Ogre", "bf"); ogr["goad"] = [2]
g["seats"][2]["life"] = 3
at_ = M.ot_bot_attack(g, 1, [0, 2])
ck(at_ and at_[1]["target"] == 0, "Goad im Mehrspieler: Oger greift nicht den Reizenden (3 Leben) an, sondern den anderen Gegner", at_)

# ---- Version 155: Auffälligkeiten (Reign of the Pit, Opfer-Rückfrage, Silkguard, Merciful Mandate) und Stufe 56
code, g = setup(["Swamp"] * 6)
gob = new(g, 1, "Test Goblin", "bf"); gia = new(g, 1, "Test Giant", "bf")
bea = new(g, 0, "Test Bear", "bf"); ogr = new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_ok(g, 1, S_("Test Reign"), "Each player sacrifices a creature of their choice. Create an X/X black Demon creature token with flying, "
   "where X is the total power of the creatures sacrificed this way."), "Reign of the Pit: lohnt auch bei gleich vielen Kreaturen (der Dämon gleicht aus)")
plan_run(g, S_("Test Reign"), "Each player sacrifices a creature of their choice. Create an X/X black Demon creature token with flying, "
         "where X is the total power of the creatures sacrificed this way.")
dem = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"].startswith("Demon")]
pr_ = [p_ for p_ in g["prompts"] if p_["kind"] == "wipe" and p_.get("pick") and p_["state"] == "open"]
ck(gob["id"] in Z(g, "gy") and gia["id"] in Z(g, "bf") and dem and dem[0]["n"] == "Demon 1/1" and len(pr_) == 1,
   "Reign of the Pit: Computer opfert den Goblin, Dämon 1/1, Rückfrage an den Menschen", [x["n"] for x in dem])
act(code, "answer", pid=pr_[0]["id"], act="do", sac=[ogr["id"]])
ck(ogr["id"] in H(g, "gy") and bea["id"] in H(g, "bf") and dem[0]["n"] == "Demon 4/4" and M.ot_bot_pt(g, dem[0]) == (4, 4) and M.ot_bot_has(g, dem[0], "Flying"),
   "Reign of the Pit: Mensch opfert den Oger, Dämon wächst auf 4/4", dem[0]["n"])
code, g = setup(["Swamp"] * 3)
new(g, 1, "Test Goblin", "bf"); bea = new(g, 0, "Test Bear", "bf"); ogr = new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Test Edict"), "Each player sacrifices a creature.")
pr_ = [p_ for p_ in g["prompts"] if p_["kind"] == "wipe" and p_.get("pick") == 1]
act(code, "answer", pid=pr_[0]["id"])
ck(pr_ and bea["id"] in H(g, "gy") and ogr["id"] in H(g, "bf"), "Edikt: Mensch wählt per Rückfrage, ohne Wahl die schwächste Kreatur")
code, g = setup(["Plains"] * 2)
bea = new(g, 1, "Test Bear", "bf"); bea["cnt"] = 1
ogr = new(g, 1, "Test Ogre", "bf"); aur = new(g, 1, "Test Aura", "bf"); aur["att"] = ogr["id"]
gob = new(g, 1, "Test Goblin", "bf"); boo = new(g, 1, "Test Boots", "bf")
plan_run(g, S_("Test Silkguard"), "Auras, Equipment, and modified creatures you control gain hexproof until end of turn.")
ck(all(M.ot_bot_has(g, x, "Hexproof") for x in (bea, ogr, aur, boo)) and not M.ot_bot_has(g, gob, "Hexproof"),
   "Silkguard: Marke, verzauberte Kreatur, Aura und Ausrüstung bekommen Hexproof, die Goblin nicht")
MAND = "Untap all creatures you control. If it's a combat phase, you may end the combat phase."
code, g = setup(["Plains"] * 3)
dr = new(g, 0, "Test Dragon", "bf")
pa_ = M.ot_prompt(g, kind="attack", **{"from": 0}, to=1, atk=[{"id": dr["id"], "n": dr["n"], "p": 5, "cmd": False}], total=5, pw=None)
plan_run(g, S_("Test Mandate"), MAND)
ck(pa_["state"] == "declined", "Merciful Mandate: beendet den Kampf, wenn der Computer angegriffen wird", pa_["state"])
code, g = setup(["Plains"] * 3)
kn = new(g, 1, "Test Knight", "bf"); kn["tap"] = True
pa_ = M.ot_prompt(g, kind="attack", **{"from": 1}, to=0, atk=[], total=0, pw=None)
plan_run(g, S_("Test Mandate"), MAND)
ck(not kn["tap"] and pa_["state"] == "open", "Merciful Mandate: ohne Angriff gegen den Computer nur enttappen")
code, g = setup(["Plains"] * 3)
wr = new(g, 1, "Test Wrath", "gy")
l0 = g["seats"][1]["life"]
plan_run(g, S_("Healing Technique"), "Return target card from your graveyard to your hand. You gain life equal to that card's mana value. Exile Healing Technique.")
ck(wr["id"] in Z(g, "hand") and g["seats"][1]["life"] == l0 + 4, "Healing Technique: Wrath zurück, 4 Leben", g["seats"][1]["life"] - l0)
code, g = setup(["Swamp"] * 3)
for _ in range(3):
    new(g, 1, "Test Bear", "bf")
h0, l0 = len(Z(g, "hand")), g["seats"][1]["life"]
plan_run(g, S_("Test Pact"), "Choose a creature type. Target player draws X cards and loses X life, where X is the number of creatures they control of the chosen type.")
ck(len(Z(g, "hand")) == h0 + 3 and g["seats"][1]["life"] == l0 - 3, "Pact of the Serpent: drei Bären – drei Karten, drei Leben")

# ---- Version 154: Friedhof (Persist, Fated Return, Elven Farsight, Roots of Wisdom)
code, g = setup(["Swamp"] * 3)
dr = new(g, 1, "Test Dragon", "gy")
plan_run(g, S_("Test Persist"), "Return target nonlegendary creature card from your graveyard to the battlefield with a -1/-1 counter on it.")
ck(dr["id"] in Z(g, "bf") and dr.get("cnt") == -1 and M.ot_bot_pt(g, dr) == (4, 4), "Persist: Drache kommt mit einer -1/-1-Marke zurück", (dr.get("cnt"), M.ot_bot_pt(g, dr)))
code, g = setup(["Swamp"] * 5)
gi = new(g, 0, "Test Giant", "gy")
lib0 = list(Z(g, "lib"))
plan_run(g, S_("Test Fated"), "Put target creature card from a graveyard onto the battlefield under your control. It gains indestructible. If it's your turn, scry 2.")
ck(gi["id"] in Z(g, "bf") and M.ot_bot_has(g, gi, "Indestructible"), "Fated Return: gegnerischer Riese kommt unter eigene Kontrolle, dauerhaft unzerstörbar")
M.ot_move(g, 1, gi, "bf", "gy")
ck(not gi.get("kwg"), "Fated Return: Unzerstörbarkeit endet beim Verlassen des Spielfelds")
code, g = setup(["Forest"] * 2)
g["seats"][1]["z"]["lib"] = []
new(g, 1, "Forest", "lib"); new(g, 1, "Test Bear", "lib")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Farsight"), "Scry 3, then you may reveal the top card of your library. If a creature card is revealed this way, draw a card.")
ck(len(Z(g, "hand")) == h0 + 1, "Elven Farsight: Kreatur oben – eine Karte ziehen", len(Z(g, "hand")) - h0)
code, g = setup(["Forest"] * 2)
fo = new(g, 1, "Forest", "gy")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Roots"), "Mill three cards, then return a land card or Elf card from your graveyard to your hand. If you can't, draw a card.")
ck(len(Z(g, "hand")) == h0 + 1 and any(g["cards"][x]["n"] in ("Forest", "Test Elf") or "Land" in g["cards"][x]["t"] or "Elf" in g["cards"][x]["t"] for x in Z(g, "hand")),
   "Roots of Wisdom: Land aus dem Friedhof auf die Hand", len(Z(g, "hand")) - h0)

# ---- Version 153: Opfern und Zählen (Parting Thoughts, Perilous Research, Chart a Course, Volcanic Vision)
code, g = setup(["Swamp"] * 4)
og = new(g, 0, "Test Ogre", "bf"); og["cnt"] = 2
h0, l1 = len(Z(g, "hand")), g["seats"][1]["life"]
plan_run(g, S_("Test Thoughts"), "Destroy target creature. You draw X cards and you lose X life, where X is the number of counters on that creature.")
ck((g["seats"][1].get("bot_todo") or {}).get("target") == og["id"] and len(Z(g, "hand")) == h0 + 2 and g["seats"][1]["life"] == l1 - 2,
   "Parting Thoughts: Oger mit 2 Marken zerstören, 2 Karten und 2 Leben", (len(Z(g, "hand")) - h0, l1 - g["seats"][1]["life"]))
code, g = setup(["Island"] * 4)
ck(M.ot_bot_fx_plan(g, 1, S_("Test Research"), "Draw two cards, then sacrifice a permanent.") is None, "Perilous Research: mit 4 Ländern und ohne Spielstein nicht wirken")
code, g = setup(["Island"] * 4)
tk = M.ot_make_token(g, 1, "Clue", "Token Artifact — Clue", "", "")[0]
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Research"), "Draw two cards, then sacrifice a permanent.")
ck(tk["id"] not in Z(g, "bf") and len(Z(g, "hand")) == h0 + 2 and len([x for x in Z(g, "bf") if "Island" in g["cards"][x]["n"]]) == 4,
   "Perilous Research: opfert den Spielstein, nicht das Land")
code, g = setup(["Island"] * 4)
new(g, 1, "Test Bolt", "hand"); new(g, 1, "Test Goblin", "hand")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Course"), "Draw two cards. Then discard a card unless you attacked this turn.")
ck(len(Z(g, "hand")) == h0 + 1, "Chart a Course: ohne Angriff 2 ziehen, 1 abwerfen", len(Z(g, "hand")) - h0)
code, g = setup(["Mountain"] * 6)
new(g, 1, "Test Bolt", "gy"); wr = new(g, 1, "Test Wrath", "gy")
gb = new(g, 0, "Test Goblin", "bf"); kn = new(g, 0, "Test Knight", "bf")
plan_run(g, S_("Test Vision"), "Return target instant or sorcery card from your graveyard to your hand. Test Vision deals damage equal to that card's mana value to each creature your opponents control. Exile Test Vision.")
wp = g["seats"][1].get("bot_wipe") or {}
ck(wr["id"] in Z(g, "hand"), "Volcanic Vision: Hexerei mit dem höchsten Manawert (4) zurück auf die Hand")
ck(M.ot_wipe_hit(gb, wp.get("what", []), g) and M.ot_wipe_hit(kn, wp.get("what", []), g), "Volcanic Vision: 4 Schaden trifft Goblin und Ritter", wp)

# ---- Version 152: Marken (Ruinous Intrusion, Silkguard, Blood Curdle, Rally of Wings)
code, g = setup(["Forest"] * 4)
bear = new(g, 1, "Test Bear", "bf"); stdy = new(g, 0, "Test Study", "bf")
plan_run(g, S_("Test Intrusion"), "Exile target artifact or enchantment. Put X +1/+1 counters on target creature you control, where X is the mana value of the permanent exiled this way.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == stdy["id"] and td.get("act") == "exile" and bear.get("cnt") == 3, "Ruinous Intrusion: Verzauberung (Manawert 3) ins Exil, Bär bekommt 3 Marken", (td, bear.get("cnt")))
code, g = setup(["Forest"] * 4)
ck(M.ot_bot_fx_plan(g, 1, S_("Test Intrusion"), "Exile target artifact or enchantment. Put X +1/+1 counters on target creature you control, where X is the mana value of the permanent exiled this way.") is None,
   "Ruinous Intrusion: ohne gegnerisches Artefakt oder Verzauberung nicht wirken")
code, g = setup(["Forest"] * 4)
cs_ = [new(g, 1, n_, "bf") for n_ in ("Test Bear", "Test Ogre", "Test Goblin")]
csg = {"n": "Test Silkguard", "id": "0", "t": "Instant", "m": "{X}{G}", "xv": 2}
plan_run(g, csg, M.ot_x_fill(csg, "Put a +1/+1 counter on each of up to X target creatures you control." + chr(10) +
                             "Auras, Equipment, and modified creatures you control gain hexproof until end of turn."))
ck([x.get("cnt", 0) for x in cs_] == [1, 1, 0] and M.ot_bot_has(g, cs_[1], "Hexproof") and not M.ot_bot_has(g, cs_[2], "Hexproof"),
   "Silkguard: X = 2 Marken auf die zwei stärksten, diese erhalten Hexproof", [x.get("cnt", 0) for x in cs_])
code, g = setup(["Swamp"] * 3)
og = new(g, 1, "Test Ogre", "bf"); dr = new(g, 0, "Test Dragon", "bf")
plan_run(g, S_("Test Curdle"), "Destroy target creature. Put a menace counter on a creature you control.")
ck((g["seats"][1].get("bot_todo") or {}).get("target") == dr["id"] and M.ot_bot_has(g, og, "Menace"), "Blood Curdle: Drache zerstören, Oger bekommt eine Menace-Marke")
M.ot_move(g, 1, og, "bf", "hand")
ck(not og.get("kwc"), "Schlüsselwortmarke verfällt beim Verlassen des Spielfelds (Regel 122.2)")
code, g = setup(["Plains"] * 3)
dk = new(g, 1, "Test Drake", "bf"); br = new(g, 1, "Test Bear", "bf"); dk["tap"] = True
plan_run(g, S_("Test Rally"), "Untap all creatures you control. Creatures you control with flying get +2/+2 until end of turn.")
ck(not dk["tap"] and (dk.get("eot") or {}).get("p") == 2 and not (br.get("eot") or {}).get("p"), "Rally of Wings: enttappt, nur der Flieger bekommt +2/+2")
code, g = setup(["Plains"] * 3)
dk = new(g, 1, "Test Drake", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Rally"), "Untap all creatures you control. Creatures you control with flying get +2/+2 until end of turn.") is not None,
   "Rally of Wings: auch ohne getappte Kreaturen wirkbar (Verstärkung)")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Mandate"), "Untap all creatures you control. If it's a combat phase, you may end the combat phase.") is None,
   "Merciful Mandate: ohne getappte Kreaturen nicht wirken")

# ---- Version 151: Zurückschicken (Unexpectedly Absent, Repeal, Peel from Reality, Momentary Blink)
code, g = setup(["Plains"] * 4)
st_ = new(g, 0, "Test Study", "bf")
g["seats"][0]["z"]["lib"] = []
for n_ in ("Test Bear", "Test Ogre", "Test Knight"):
    new(g, 0, n_, "lib")
cu = {"n": "Test Absent", "id": "0", "t": "Instant", "m": "{X}{W}{W}", "xv": 2}
plan_run(g, cu, M.ot_x_fill(cu, "Put target nonland permanent into its owner's library just beneath the top X cards of that library."))
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == st_["id"] and td.get("act") == "deep" and td.get("n") == 2, "Unexpectedly Absent: X = 2, gegnerische Verzauberung als Ziel", td)
M.ot_act(code, g["seats"][1]["client"], "target", {"id": st_["id"], "act": "deep", "n": 2, "src": "Test Absent"}, 0, M.db)
pr_ = [p_ for p_ in g["prompts"] if p_["kind"] == "target" and p_.get("state") != "done"]
ck(pr_ and pr_[-1].get("n") == 2, "Unexpectedly Absent am Tisch: Rückfrage mit Tiefe 2", pr_[-1] if pr_ else None)
if pr_:
    act(code, "answer", pid=pr_[-1]["id"])
lib_ = g["seats"][0]["z"]["lib"]
ck(len(lib_) == 4 and lib_[-3] == st_["id"], "Unexpectedly Absent am Tisch: Karte liegt unter den obersten 2", [g["cards"][x]["n"] for x in lib_])
code, g = setup(["Island"] * 4)
og = new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf")
cr = {"n": "Test Repeal", "id": "0", "t": "Instant", "m": "{X}{U}", "xv": 3}
plan_run(g, cr, M.ot_x_fill(cr, "Return target nonland permanent with mana value X to its owner's hand." + chr(10) + "Draw a card."))
ck((g["seats"][1].get("bot_todo") or {}).get("target") == og["id"], "Repeal: X = 3 trifft den Oger (Manawert 3)")
cr["xv"] = 5
ck(M.ot_bot_fx_plan(g, 1, cr, M.ot_x_fill(cr, "Return target nonland permanent with mana value X to its owner's hand.")) is None, "Repeal: kein Ziel mit Manawert 5")
code, g = setup(["Island"] * 4)
hr = new(g, 1, "Test Herald", "bf"); dr = new(g, 0, "Test Dragon", "bf")
plan_run(g, S_("Test Peel"), "Return target creature you control and target creature you don't control to their owners' hands.")
ck(hr["id"] in Z(g, "hand") and (g["seats"][1].get("bot_todo") or {}).get("target") == dr["id"], "Peel from Reality: eigener Herold auf die Hand, gegnerischer Drache als Ziel")
code, g = setup(["Plains"] * 2)
hr = new(g, 1, "Test Herald", "bf"); new(g, 1, "Test Bear", "bf")
s0 = hr.get("seq", 0)
plan_run(g, S_("Test Blink"), "Exile target creature you control, then return it to the battlefield under its owner's control." + chr(10) + "Flashback {3}{U}")
ck(hr["id"] in Z(g, "bf") and hr.get("seq", 0) > s0 and hr.get("etb") == g["tn"], "Momentary Blink: Herold kommt neu aufs Spielfeld (Betreten-Auslöser)", (hr.get("seq"), s0))
code, g = setup(["Plains"] * 2)
new(g, 1, "Test Bear", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Blink"), "Exile target creature you control, then return it to the battlefield under its owner's control.") is None,
   "Momentary Blink: ohne Betreten-Auslöser nicht wirken")

# ---- Version 150: Kampf und Tappen (Primal Might, Clash of Titans, Blustersquall)
code, g = setup(["Forest"] * 4)
bear = new(g, 1, "Test Bear", "bf"); ogre = new(g, 0, "Test Ogre", "bf")
st = plan_run(g, S_("Test Might"), "Target creature you control gets +3/+3 until end of turn. Then it fights up to one target creature you don't control.")
td = g["seats"][1].get("bot_todo") or {}
ck(st and td.get("target") == ogre["id"] and (bear.get("eot") or {}).get("p") == 3 and bear["id"] in Z(g, "bf"),
   "Primal Might: Bär +3/+3 kämpft gegen den Oger und überlebt", (td, bear.get("eot")))
code, g = setup(["Forest"] * 4)
new(g, 0, "Test Giant", "bf"); new(g, 1, "Test Bear", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Might"), "Target creature you control gets +1/+1 until end of turn. Then it fights up to one target creature you don't control.") is None,
   "Primal Might: kein Kampf, wenn die eigene Kreatur nichts erreicht")
code, g = setup(["Mountain"] * 5)
new(g, 1, "Test Dragon", "bf"); ogre = new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Test Clash"), "Target creature fights another target creature.")
ck((g["seats"][1].get("bot_todo") or {}).get("target") == ogre["id"], "Clash of Titans: eigener Drache kämpft gegen den Oger")
code, g = setup(["Island"] * 2)
new(g, 1, "Test Ogre", "bf"); wall = new(g, 0, "Test Wall", "bf")
plan_run(g, S_("Test Squall"), "Tap target creature you don't control." + chr(10) + "Overload {3}{U}")
ck(wall.get("tap"), "Blustersquall: tappt den Blocker vor dem Angriff")
g["phase"] = "main2"; wall["tap"] = False
ck(M.ot_bot_fx_plan(g, 1, S_("Test Squall"), "Tap target creature you don't control.") is None, "Blustersquall: nach dem Angriff nicht")

# ---- Version 149: Durchgang durch die offenen Spruchtexte
NL = chr(10)
def pr(lands, txt, prep=None, m="{2}", t="Sorcery"):
    code, g = setup(lands)
    if prep: prep(g)
    c = {"n": "Test X", "id": "0", "t": t, "m": m}
    return g, M.ot_bot_fx_plan(g, 1, c, M.ot_fx_counting(g, 1, c, txt))
g, st = pr(["Mountain"] * 3, "Target creature gains double strike until end of turn." + NL +
           "Ferocious — That creature also gains trample until end of turn if you control a creature with power 4 or greater.", lambda g: new(g, 1, "Test Dragon", "bf"), "{1}{R}", "Instant")
ck(st is not None, "Temur Battle Rage wird gelesen")
code, g = setup(["Swamp"] * 3)
new(g, 0, "Test Ogre", "bf")
for n_ in ("Test Bolt", "Test Ogre", "Forest", "Test Anthem"):
    new(g, 1, n_, "gy")
plan_run(g, {"n": "Test Heat", "id": "0", "t": "Instant", "m": "{R}"}, "Test Heat deals 2 damage to target creature or planeswalker." + NL +
         "Delirium — Test Heat deals 6 damage instead if there are four or more card types among cards in your graveyard.")
td = g["seats"][1].get("bot_todo") or {}
ck("6 Schaden" in (td.get("note") or "") or card_gone(g, "Test Ogre") if "card_gone" in globals() else "6" in str(td), "Unholy Heat: Delirium mit 4 Kartentypen – 6 Schaden", td)
code, g = setup(["Forest"] * 3)
for n_ in ("Forest", "Forest", "Plains"):
    new(g, 1, n_, "gy")
l0 = len(Z(g, "bf"))
plan_run(g, S_("Test Reclaim"), "Return all land cards from your graveyard to the battlefield tapped.")
ck(len(Z(g, "bf")) == l0 + 3 and not Z(g, "gy"), "Splendid Reclamation: 3 Länder getappt zurück", len(Z(g, "bf")) - l0)
code, g = setup(["Island"] * 3)
for n_ in ("Test Ogre", "Test Bolt", "Forest", "Test Bear"):
    new(g, 1, n_, "gy")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Counsel"), "Return all cards from your graveyard to your hand. Exile Test Counsel. You have no maximum hand size for the rest of the game.")
ck(len(Z(g, "hand")) == h0 + 4 and g["seats"][1].get("nomax"), "Praetor's Counsel: Friedhof auf die Hand, keine Handkartenhöchstzahl", len(Z(g, "hand")) - h0)
code, g = setup(["Forest"] * 3)
new(g, 0, "Test Ogre", "bf")
g["seats"][1]["life"], g["seats"][0]["life"] = 30, 20
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Cache"), "You gain 2 life. Then if you have more life than an opponent, draw a card.")
ck(len(Z(g, "hand")) == h0 + 1 and g["seats"][1]["life"] == 32, "Survival Cache: mehr Leben als ein Gegner – zieht eine Karte", len(Z(g, "hand")) - h0)
code, g = setup(["Forest"] * 4)
for n_ in ("Test Ogre", "Test Bear"):
    new(g, 1, n_, "gy")
plan_run(g, S_("Test Spawning"), "Create a 1/2 green Spider creature token with reach for each creature card in your graveyard.")
sp = [g["cards"][x] for x in Z(g, "bf") if "Spider" in g["cards"][x]["t"]]
ck(len(sp) == 2 and M.ot_bot_has(g, sp[0], "Reach"), "Spider Spawning: eine Spinne je Kreaturenkarte im Friedhof", len(sp))
code, g = setup(["Forest"] * 4)
for n_ in ("Test Ogre", "Test Bear"):
    new(g, 1, n_, "bf")["tap"] = True
plan_run(g, S_("Test Party"), "Create a tapped 4/4 green Rhino Warrior creature token for each tapped creature you control.")
rh = [g["cards"][x] for x in Z(g, "bf") if "Rhino" in g["cards"][x]["t"]]
ck(len(rh) == 2 and all(x["tap"] for x in rh), "Crash the Party: zwei getappte Nashörner", len(rh))
code, g = setup(["Forest"] * 4)
plan_run(g, S_("Test Tyranid"), "Create a number of 3/3 green Tyranid Warrior creature tokens with trample equal to the number of opponents you have.")
ck(sum(1 for x in Z(g, "bf") if "Tyranid" in g["cards"][x]["t"]) == 1, "Tyranid Invasion: ein Spielstein je Gegner (1)")
code, g = setup(["Plains"] * 3)
for n_ in ("Test Ogre", "Test Bear"):
    new(g, 1, n_, "bf")["tap"] = True
plan_run(g, S_("Test Mandate"), "Untap all creatures you control. If it's a combat phase, you may end the combat phase.")
ck(not any(g["cards"][x]["tap"] for x in Z(g, "bf") if "Creature" in g["cards"][x]["t"]), "Merciful Mandate: eigene Kreaturen enttappt")
code, g = setup(["Swamp"] * 3)
l1 = g["seats"][1]["life"]; h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Rain"), "Surveil 2, then draw two cards. Test Rain deals 2 damage to you.")
ck(g["seats"][1]["life"] == l1 - 2 and len(Z(g, "hand")) == h0 + 2, "Notion Rain: 2 Karten, 2 Schaden an sich selbst", (l1 - g["seats"][1]["life"], len(Z(g, "hand")) - h0))
code, g = setup(["Island"] * 3)
for n_ in ("Test Ogre", "Test Bolt"):
    new(g, 1, n_, "gy")
plan_run(g, S_("Test Learn"), "Target player shuffles their graveyard into their library." + NL + "Draw a card.")
ck(not Z(g, "gy"), "Learn from the Past: eigener Friedhof in die Bibliothek")

# ---- Version 148: Olivia's Wrath, Wave Goodbye, Suffer the Past, Zombie Apocalypse
OW = "Each non-Vampire creature gets -X/-X until end of turn, where X is the number of Vampires you control."
def vamp(g):
    cid = M.ot_newcard(g, 1, {"name": "Test Vampire", "type": "Creature — Vampire", "mana": "{1}{B}"})
    Z(g, "bf").append(cid)
    return g["cards"][cid]
code, g = setup(["Swamp"] * 5)
for n_ in ("Test Ogre", "Test Knight", "Test Dragon"):
    new(g, 0, n_, "bf")
vs = [vamp(g) for _ in range(3)]
cw = {"n": "Test Wrath2", "id": "0", "t": "Sorcery", "m": "{3}{B}"}
plan_run(g, cw, M.ot_fx_counting(g, 1, cw, OW))
wp = g["seats"][1].get("bot_wipe") or {}
hit = [g["cards"][x]["n"] for k in (0, 1) for x in g["seats"][k]["z"]["bf"] if M.ot_wipe_hit(g["cards"][x], wp.get("what", []), g)]
ck(sorted(hit) == ["Test Ogre"], "Olivia's Wrath: X = 3 Vampire, trifft nur Nicht-Vampire mit Widerstand bis 3", (wp, hit))
code, g = setup(["Swamp"] * 5)
for n_ in ("Test Knight", "Test Dragon"):
    new(g, 0, n_, "bf")
vamp(g)
ck(not M.ot_bot_fx_ok(g, 1, {"n": "Test Wrath2", "id": "0", "t": "Sorcery", "m": "{3}{B}"}, OW),
   "Olivia's Wrath: mit einem Vampir (-1/-1) und Gegnern mit Widerstand 4 und 5 nicht gewirkt")
code, g = setup(["Swamp"] * 5)
new(g, 0, "Test Ogre", "bf")
cw = {"n": "Test Wrath2", "id": "0", "t": "Sorcery", "m": "{3}{B}"}
ck(M.ot_bot_fx_plan(g, 1, cw, M.ot_fx_counting(g, 1, cw, OW)) is None, "Olivia's Wrath: ohne eigene Vampire nicht gewirkt")
code, g = setup(["Island"] * 5)
foes = [new(g, 0, n_, "bf") for n_ in ("Test Ogre", "Test Dragon", "Test Knight")]
foes[2]["cnt"] = 1  # +1/+1-Marke: bleibt liegen
mine = new(g, 1, "Test Bear", "bf"); mine["cnt"] = 2
plan_run(g, S_("Test Goodbye", "{5}{U}{U}"), "Return each creature without a +1/+1 counter on it to its owner's hand.")
wp = g["seats"][1].get("bot_wipe") or {}
hit = sorted(g["cards"][x]["n"] for k in (0, 1) for x in g["seats"][k]["z"]["bf"] if M.ot_wipe_hit(g["cards"][x], wp.get("what", []), g))
ck(wp.get("act") == "hand" and hit == ["Test Dragon", "Test Ogre"], "Wave Goodbye: nur Kreaturen ohne +1/+1-Marke auf die Hand", (wp, hit))
M.ot_act(code, g["seats"][1]["client"], "wipe", {"what": wp.get("what"), "act": "hand", "src": "Test Goodbye"}, 0, M.db)
ck(foes[2]["id"] in H(g, "bf") and mine["id"] in Z(g, "bf") and any(p_["kind"] == "wipe" and p_.get("to") == 0 for p_ in g["prompts"]),
   "Wave Goodbye am Tisch: Rückfrage an den Gegner, Kreaturen mit Marke bleiben", [p_["kind"] for p_ in g["prompts"]])
code, g = setup(["Swamp"] * 5)
for n_ in ("Test Ogre", "Test Dragon", "Test Bear", "Test Knight"):
    new(g, 0, n_, "gy")
l0, l1 = g["seats"][0]["life"], g["seats"][1]["life"]
cs = {"n": "Test Suffer", "id": "0", "t": "Instant", "m": "{X}{B}", "xv": 3}
plan_run(g, cs, M.ot_x_fill(cs, "Exile X target cards from target player's graveyard. For each card exiled this way, that player loses 1 life and you gain 1 life."))
ck(len(H(g, "gy")) == 1 and len(H(g, "ex")) == 3 and g["seats"][0]["life"] == l0 - 3 and g["seats"][1]["life"] == l1 + 3,
   "Suffer the Past: X = 3 Karten aus dem gegnerischen Friedhof, 3 Leben Entzug", (len(H(g, "gy")), l0 - g["seats"][0]["life"]))
code, g = setup(["Swamp"] * 6)
zs = [new(g, 1, "Test Herald", "gy") for _ in range(3)]
kn = new(g, 0, "Test Knight", "bf")
plan_run(g, S_("Test Apocalypse", "{3}{B}{B}{B}"), "Return all Zombie creature cards from your graveyard to the battlefield tapped, then destroy all Humans.")
ck(all(z_["id"] in Z(g, "bf") and z_["tap"] for z_ in zs) and kn["id"] in H(g, "gy"),
   "Zombie Apocalypse: 3 Zombies getappt zurück, der Mensch (Test Knight) wird zerstört", ([z_["id"] in Z(g, "bf") for z_ in zs], kn["id"] in H(g, "gy")))

# ---- Version 147: Benevolent Offering, Intellectual Offering
NL = chr(10)
code, g = setup(["Plains"] * 4)
new(g, 0, "Test Ogre", "bf")
l1, l0 = g["seats"][1]["life"], g["seats"][0]["life"]
plan_run(g, S_("Test Benevolent", "{3}{W}"), "Choose an opponent. You and that player each create three 1/1 white Spirit creature tokens with flying." + NL +
         "Choose an opponent. You gain 2 life for each creature you control and that player gains 2 life for each creature they control.")
spz = lambda k: [g["cards"][x] for x in g["seats"][k]["z"]["bf"] if "Spirit" in g["cards"][x]["t"]]
ck(len(spz(1)) == 3 and len(spz(0)) == 3 and M.ot_bot_has(g, spz(0)[0], "Flying"), "Benevolent Offering: beide bekommen 3 fliegende Spirits", (len(spz(1)), len(spz(0))))
ck(g["seats"][1]["life"] == l1 + 6 and g["seats"][0]["life"] == l0 + 8, "Benevolent Offering: je 2 Leben pro eigener Kreatur (3 bzw. 4)",
   (g["seats"][1]["life"] - l1, g["seats"][0]["life"] - l0))
code, g = setup(["Island"] * 5)
og = new(g, 0, "Test Ogre", "bf"); og["tap"] = True
mine = new(g, 1, "Test Bear", "bf"); mine["tap"] = True
for x in Z(g, "bf"):
    g["cards"][x]["tap"] = True
h1, h0 = len(Z(g, "hand")), len(H(g, "hand"))
plan_run(g, S_("Test Intellectual", "{4}{U}"), "Choose an opponent. You and that player each draw three cards." + NL +
         "Choose an opponent. Untap all nonland permanents you control and all nonland permanents that player controls.")
ck(len(Z(g, "hand")) == h1 + 3 and len(H(g, "hand")) == h0 + 3, "Intellectual Offering: beide ziehen 3 Karten", (len(Z(g, "hand")) - h1, len(H(g, "hand")) - h0))
ck(not og["tap"] and not mine["tap"] and all(g["cards"][x]["tap"] for x in Z(g, "bf") if "Land" in g["cards"][x]["t"]),
   "Intellectual Offering: Kreaturen beider Seiten enttappt, Länder bleiben getappt")

code, g = setup(["Plains"] * 2)
big = new(g, 1, "Test Dragon", "bf")
lion = new(g, 1, "Test Bear", "bf")
plan_run(g, lion, "Return a creature you control to its owner's hand.")
ck(lion["id"] in Z(g, "hand") and big["id"] in Z(g, "bf"), "Whitemane Lion: nimmt sich selbst zurück, der Drache bleibt liegen")

# ---- Version 146: Mass Mutiny, Occult Epiphany
MM = "For each opponent, gain control of up to one target creature that player controls until end of turn. Untap those creatures. They gain haste until end of turn."
code, g = setup(["Mountain"] * 4)
og = new(g, 0, "Test Ogre", "bf"); og["tap"] = True
bear = new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Mutiny"), MM)
ck(og["id"] in Z(g, "bf") and not og["tap"] and og["o"] == 1 and M.ot_bot_has(g, og, "Haste") and bear["id"] in H(g, "bf"),
   "Mass Mutiny: je Gegner die stärkste Kreatur (Ogre), enttappt, mit Eile", (og["o"], og["tap"]))
g["active"], g["phase"] = 0, "main2"
act(code, "pass")
ck(og["id"] in H(g, "bf") and og["o"] == 0, "Mass Mutiny: beim Aufräumen zurück zum Besitzer")
code, g = setup(["Mountain"] * 4)
g["phase"] = "main2"
new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Mutiny"), MM) is None, "Mass Mutiny: nach dem Kampf nicht gewirkt")
OE = ("Draw 2 cards, then discard 2 cards. Create a 1/1 white Spirit creature token with flying for each card type among cards discarded this way.")
code, g = setup(["Plains"] * 4)
del Z(g, "hand")[:]
for n_ in ("Test Ogre", "Test Bolt"):
    new(g, 1, n_, "hand")
del Z(g, "lib")[:]
for _ in range(2):
    new(g, 1, "Forest", "lib")
plan_run(g, S_("Test Epiphany", "{X}{W}"), OE)
sp = [g["cards"][x] for x in Z(g, "bf") if "Spirit" in g["cards"][x]["t"]]
gy_ = [g["cards"][x] for x in Z(g, "gy")]
typ_ = {w for c_ in gy_ for w in ("Artifact", "Creature", "Enchantment", "Instant", "Land", "Planeswalker", "Sorcery") if w in c_["t"]}
ck(len(gy_) == 2 and typ_ == {"Creature", "Instant"} and len(sp) == 2 and M.ot_bot_has(g, sp[0], "Flying"),
   "Occult Epiphany: so viele fliegende Spirits wie Kartentypen unter den abgeworfenen Karten", (len(sp), sorted(typ_), [c_["n"] for c_ in gy_]))

# ---- Version 145: Painful Truths (Converge), Finale of Revelation (Selbst-Exil), Harvest Season
PT = "Converge — You draw X cards and lose X life, where X is the number of colors of mana spent to cast this spell."
code, g = setup(["Swamp", "Island", "Mountain", "Swamp"])
srcs = [g["cards"][x] for x in Z(g, "bf")]
ck(M.ot_conv(g, srcs[:3]) == 3 and M.ot_conv(g, [srcs[0], srcs[3]]) == 1, "Converge: verschiedene Farben der bezahlenden Quellen", (M.ot_conv(g, srcs[:3]), M.ot_conv(g, [srcs[0], srcs[3]])))
h0, l0 = len(Z(g, "hand")), g["seats"][1]["life"]
pt_ = {"n": "Test Truths", "id": "0", "t": "Instant", "m": "{2}{B}", "conv": 2}
plan_run(g, pt_, PT)
ck(len(Z(g, "hand")) == h0 + 2 and g["seats"][1]["life"] == l0 - 2, "Painful Truths: X = bezahlte Farben (2): 2 Karten, 2 Leben", (len(Z(g, "hand")) - h0, l0 - g["seats"][1]["life"]))
code, g = setup(["Swamp", "Island", "Mountain"])
h0 = len(Z(g, "hand"))
plan_run(g, {"n": "Test Truths", "id": "0", "t": "Instant", "m": "{2}{B}"}, PT)
ck(len(Z(g, "hand")) == h0 + 3, "Painful Truths vor dem Bezahlen: Schätzung aus den ungetappten Quellen (3 Farben)", len(Z(g, "hand")) - h0)
code, g = setup(["Island"] * 7)
fin = new(g, 1, "Test Zombify", "gy")  # Stellvertreter für den aufgelösten Zauber
fin["xv"], fin["m"], fin["t"] = 5, "{X}{U}{U}", "Sorcery"
h0 = len(Z(g, "hand"))
plan_run(g, fin, M.ot_x_fill(fin, "Draw X cards. If X is 10 or more, instead shuffle your graveyard into your library, draw X cards, untap up to five lands, "
                                  "and you have no maximum hand size for the rest of the game.\nExile Test Zombify."))
ck(len(Z(g, "hand")) == h0 + 5 and fin["id"] in Z(g, "ex"), "Finale of Revelation: X = 5 Karten, Zauber ins Exil", (len(Z(g, "hand")) - h0, fin["id"] in Z(g, "ex")))
code, g = setup(["Forest"] * 4)
for n_ in ("Test Bear", "Test Elf"):
    new(g, 1, n_, "bf")["tap"] = True
Z(g, "lib").extend(new(g, 1, "Forest", "hand")["id"] for _ in range(3))
for x in list(Z(g, "hand")):
    if g["cards"][x]["n"] == "Forest" and x in Z(g, "lib"):
        Z(g, "hand").remove(x)
l0 = sum(1 for x in Z(g, "bf") if "Land" in g["cards"][x]["t"])
plan_run(g, {"n": "Test Harvest", "id": "0", "t": "Sorcery", "m": "{3}{G}"},
         "Search your library for up to X basic land cards, where X is the number of tapped creatures you control, put those cards onto the battlefield tapped, then shuffle.")
new_l = [g["cards"][x] for x in Z(g, "bf") if "Land" in g["cards"][x]["t"]]
ck(len(new_l) == l0 + 2 and sum(1 for x in new_l if x["tap"]) >= 2, "Harvest Season: X = 2 getappte Kreaturen, 2 Standardländer getappt", (len(new_l) - l0))

# ---- Version 144: Disaster Radius, Aufräumen doppelter Klauseln
DR = ("As an additional cost to cast this spell, reveal a creature card from your hand. "
      "Test Radius deals X damage to each creature your opponents control, where X is the revealed card's mana value.")
code, g = setup(["Mountain"] * 7)
for n_ in ("Test Bear", "Test Elf", "Test Ogre"):
    new(g, 0, n_, "bf")
new(g, 1, "Test Dragon", "hand")
st_ = plan_run(g, {"n": "Test Radius", "id": "0", "t": "Sorcery", "m": "{5}{R}{R}"}, DR)
wp = g["seats"][1].get("bot_wipe") or {}
ck(st_ and wp.get("what") and str(wp["what"][0]).endswith(str(M.ot_mv({"m": INFO["Test Dragon"][2]}))), "Disaster Radius: X = Manawert der vorgezeigten Kreaturenkarte", wp)
code, g = setup(["Mountain"] * 7)
for n_ in ("Test Bear", "Test Elf", "Test Ogre"):
    new(g, 0, n_, "bf")
ck(plan_run(g, {"n": "Test Radius", "id": "0", "t": "Sorcery", "m": "{5}{R}{R}"}, DR) is None, "Disaster Radius: keine Kreaturenkarte auf der Hand, nicht wirkbar")
code, g = setup(["Swamp"] * 5)
k = new(g, 0, "Test Knight", "bf"); k["cmd"] = True; k["o"] = 1; k["own"] = 0
g["seats"][0]["z"]["bf"].remove(k["id"]); g["seats"][1]["z"]["bf"].append(k["id"])
k2 = new(g, 0, "Test Giant", "bf"); k2["cmd"] = True
plan_run(g, S_("Test Vacuum"), "Target player returns each commander they control from the battlefield to the command zone. Draw a card.")
ck(k2["id"] in H(g, "cz"), "Leadership Vacuum (alte Klausel wieder aktiv): gegnerischer Commander zurück", H(g, "cz"))
code, g = setup(["Swamp"] * 5)
new(g, 0, "Test Dragon", "bf"); new(g, 0, "Test Anthem", "bf"); new(g, 1, "Test Ring", "bf")
plan_run(g, S_("Test Dust", "{7}"), "Everyone sacrifices all permanents they control that are one or more colors.")
ck(not any(g["cards"][x]["n"] in ("Test Dragon", "Test Anthem") for x in H(g, "bf")) and any(g["cards"][x]["n"] == "Test Ring" for x in Z(g, "bf")),
   "All Is Dust: Variante „Everyone sacrifices“", [g["cards"][x]["n"] for x in H(g, "bf")])

# ---- Version 143: Oversimplify, Leadership Vacuum, Wake the Past
OS = ("Exile all creatures. Each player creates a 0/0 green and blue Fractal creature token and puts a number of +1/+1 counters on it equal to "
      "the total power of creatures they controlled that were exiled this way.")
code, g = setup(["Island"] * 5)
new(g, 0, "Test Dragon", "bf"); new(g, 0, "Test Giant", "bf"); new(g, 1, "Test Elf", "bf")
plan_run(g, S_("Test Simplify"), OS)
fr0 = [g["cards"][x] for x in H(g, "bf") if g["cards"][x]["n"] == "Fractal 0/0"]
fr1 = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"] == "Fractal 0/0"]
ck(len(fr0) == 1 and fr0[0]["cnt"] >= 5 and len(fr1) == 1 and not any(g["cards"][x]["n"] in ("Test Dragon", "Test Giant") for x in H(g, "bf")),
   "Oversimplify: alle Kreaturen im Exil, je ein Fractal mit der Stärke als Marken", ([x["cnt"] for x in fr0], [x["cnt"] for x in fr1]))
code, g = setup(["Island"] * 5)
new(g, 0, "Test Elf", "bf"); new(g, 1, "Test Giant", "bf")
ck(plan_run(g, S_("Test Simplify"), OS) is None, "Oversimplify: eigene Kreaturen wertvoller, nicht gewirkt")
LV = "Target player returns each commander they control from the battlefield to the command zone. Draw a card."
code, g = setup(["Island"] * 3)
k = new(g, 0, "Test Knight", "bf"); k["cmd"] = True
plan_run(g, S_("Test Vacuum"), LV)
ck(k["id"] in H(g, "cz"), "Leadership Vacuum: gegnerischer Commander zurück in die Kommandozone", H(g, "cz"))
code, g = setup(["Island"] * 3)
new(g, 0, "Test Knight", "bf")
ck(plan_run(g, S_("Test Vacuum"), LV) is None, "Leadership Vacuum: kein gegnerischer Commander im Spiel, nicht gewirkt")
WP = "Return all artifact cards from your graveyard to the battlefield. They gain haste until end of turn."
code, g = setup(["Island"] * 5)
r1, r2 = new(g, 1, "Test Ring", "gy"), new(g, 1, "Test Stone", "gy")
plan_run(g, S_("Test Wake"), WP)
ck(r1["id"] in Z(g, "bf") and r2["id"] in Z(g, "bf") and "Haste" in r1["eot"]["kw"], "Wake the Past: Artefakte zurück mit Eile", Z(g, "bf"))
code, g = setup(["Island"] * 5)
ck(plan_run(g, S_("Test Wake"), WP) is None, "Wake the Past: leerer Friedhof, nicht gewirkt")

INS = ("Kicker {2}{G}\nChoose one. If this spell was kicked, choose any number instead.\n• Put two +1/+1 counters on target creature.\n"
       "• Target player gains X life, where X is the greatest power among creatures they control.\n• Target creature you control fights target creature you don't control.")
code, g = setup(["Forest"] * 2)
ck(M.ot_bot_fx_plan(g, 1, {"n": "Test Insc", "id": "0", "t": "Instant", "m": "{G}"}, INS) is None, "Modal: kein Modus lohnt sich (keine Kreaturen), nicht gewirkt")

code, g = setup(["Forest"] * 2)
eb = new(g, 1, "Test Bear", "bf")
plan_run(g, {"n": "Test Insc", "id": "0", "t": "Instant", "m": "{G}"}, INS)
ck(eb.get("cnt") == 2, "Modal mit Kicker-Zeile: zwei +1/+1-Marken auf die eigene Kreatur", eb.get("cnt"))

# ---- Version 141: Necromantic Selection, Open the Vaults, Dredge the Mire
NS = ("Destroy all creatures, then return a creature card put into a graveyard this way to the battlefield under your control. "
      "It's a black Zombie in addition to its other colors and types. Exile Test Selection.")
code, g = setup(["Swamp"] * 7)
dr = new(g, 0, "Test Dragon", "bf"); new(g, 0, "Test Giant", "bf"); new(g, 1, "Test Elf", "bf")
sel = new(g, 1, "Test Zombify", "gy")  # Stellvertreter für den aufgelösten Zauber im Friedhof
plan_run(g, sel, NS)
ck(dr["id"] in Z(g, "bf") or any(g["cards"][x]["n"] in ("Test Dragon", "Test Giant") for x in Z(g, "bf")), "Necromantic Selection: beste gegnerische Kreatur unter eigener Kontrolle",
   [g["cards"][x]["n"] for x in Z(g, "bf")])
ck(not any("Creature" in g["cards"][x]["t"] for x in H(g, "bf")) and sel["id"] in Z(g, "ex"), "Necromantic Selection: Gegner ohne Kreaturen, Zauber im Exil",
   ([g["cards"][x]["n"] for x in H(g, "bf")], sel["id"] in Z(g, "ex")))
code, g = setup(["Swamp"] * 7)
new(g, 0, "Test Bear", "bf"); new(g, 1, "Test Giant", "bf")
ck(plan_run(g, S_("Test Selection"), NS) is None, "Necromantic Selection: eigene Kreaturen wertvoller, nicht gewirkt")
OV = "Return all artifact and enchantment cards from all graveyards to the battlefield under their owners' control."
code, g = setup(["Island"] * 6)
for nm_ in ("Test Ring", "Test Stone", "Test Anthem"):
    new(g, 1, nm_, "gy")
new(g, 0, "Test Ring", "gy")
plan_run(g, S_("Test Vaults"), OV)
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] in ("Test Ring", "Test Stone", "Test Anthem")) == 3
   and any(g["cards"][x]["n"] == "Test Ring" for x in H(g, "bf")), "Open the Vaults: alle zurück unter Kontrolle ihrer Besitzer", [g["cards"][x]["n"] for x in Z(g, "bf")])
code, g = setup(["Island"] * 6)
new(g, 0, "Test Anthem", "gy"); new(g, 0, "Test Ring", "gy"); new(g, 1, "Test Ring", "gy")
ck(plan_run(g, S_("Test Vaults"), OV) is None, "Open the Vaults: Gegner bekäme mehr, nicht gewirkt")
DM = "Each opponent chooses a creature card in their graveyard. Put those cards onto the battlefield under your control."
code, g = setup(["Swamp"] * 7)
new(g, 0, "Test Giant", "gy"); new(g, 0, "Test Dragon", "gy")
plan_run(g, S_("Test Mire"), DM)
got = [g["cards"][x] for x in Z(g, "bf") if "Creature" in g["cards"][x]["t"]]
ck(len(got) == 1 and got[0].get("own") == 0, "Dredge the Mire: eine Kreatur des Gegners unter eigener Kontrolle", [(x["n"], x.get("own")) for x in got])
code, g = setup(["Swamp"] * 7)
ck(plan_run(g, S_("Test Mire"), DM) is None, "Dredge the Mire: leerer gegnerischer Friedhof, nicht gewirkt")

# ---- Version 140: Living Death, All Is Dust, Windfall
LD = "Each player exiles all creature cards from their graveyard, then sacrifices all creatures they control, then puts all cards they exiled this way onto the battlefield."
code, g = setup(["Swamp"] * 5)
for nm_ in ("Test Giant", "Test Dragon", "Test Ogre"):
    new(g, 1, nm_, "gy")
new(g, 1, "Test Elf", "bf"); new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Knight", "gy")
plan_run(g, S_("Test Living"), LD)
bfn = sorted(g["cards"][x]["n"] for x in Z(g, "bf") if "Creature" in g["cards"][x]["t"])
ck(bfn == ["Test Dragon", "Test Giant", "Test Ogre"] and any(g["cards"][x]["n"] == "Test Knight" for x in H(g, "bf"))
   and any(g["cards"][x]["n"] == "Test Bear" for x in H(g, "gy")) and any(g["cards"][x]["n"] == "Test Elf" for x in Z(g, "gy")),
   "Living Death: Friedhöfe tauschen mit dem Spielfeld", (bfn, [g["cards"][x]["n"] for x in H(g, "bf")]))
code, g = setup(["Swamp"] * 5)
new(g, 1, "Test Bear", "gy"); new(g, 1, "Test Giant", "bf")
ck(plan_run(g, S_("Test Living"), LD) is None, "Living Death: eigenes Spielfeld besser als der Friedhof, nicht gewirkt")
DU = "Each player sacrifices all permanents they control that are one or more colors."
code, g = setup(["Island"] * 7)
for nm_ in ("Test Giant", "Test Dragon", "Test Ogre", "Test Anthem"):
    new(g, 0, nm_, "bf")
new(g, 1, "Test Ring", "bf")
plan_run(g, S_("Test Dust"), DU)
ck(not any(g["cards"][x]["n"] in ("Test Giant", "Test Dragon", "Test Ogre", "Test Anthem") for x in H(g, "bf"))
   and any(g["cards"][x]["n"] == "Test Ring" for x in Z(g, "bf")) and sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Island") == 7,
   "All Is Dust: farbige Gegnerkarten weg, farbloser Ring und Länder bleiben", [g["cards"][x]["n"] for x in H(g, "bf")])
code, g = setup(["Island"] * 7)
new(g, 0, "Test Bear", "bf"); new(g, 1, "Test Giant", "bf"); new(g, 1, "Test Dragon", "bf")
ck(plan_run(g, S_("Test Dust"), DU) is None, "All Is Dust: eigene farbige Karten wertvoller, nicht gewirkt")
WF = "Each player discards their hand, then draws cards equal to the greatest number of cards a player discarded this way."
code, g = setup(["Island"] * 3)
g["seats"][1]["z"]["hand"].clear(); g["seats"][0]["z"]["hand"].clear()
for _ in range(5):
    new(g, 0, "Test Bear", "hand")
plan_run(g, S_("Test Windfall"), WF)
ck(len(Z(g, "hand")) == 5 and len(H(g, "hand")) == 5, "Windfall: beide ziehen 5", (len(Z(g, "hand")), len(H(g, "hand"))))
code, g = setup(["Island"] * 3)
g["seats"][0]["z"]["hand"].clear(); g["seats"][1]["z"]["hand"].clear()
for _ in range(5):
    new(g, 1, "Test Bear", "hand")
ck(plan_run(g, S_("Test Windfall"), WF) is None, "Windfall: nicht mit großer eigener Hand gegen leere Gegnerhand")

# ---- Version 138: Inspiring Call, Dispatch, Expertise-Zauber (freier Zauber ausgelassen)
NL = String_nl = chr(10)
code, g = setup(["Forest"] * 3)
g["seats"][1]["z"]["lib"].clear()
for _ in range(5):
    new(g, 1, "Forest", "lib")
b1 = new(g, 1, "Test Bear", "bf"); b1["cnt"] = 1
b2 = new(g, 1, "Test Ogre", "bf"); b2["cnt"] = 2
new(g, 1, "Test Elf", "bf")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Inspiring"), "Draw a card for each creature you control with a +1/+1 counter on it. Those creatures gain indestructible until end of turn.")
ck(len(Z(g, "hand")) == h0 + 2 and "Indestructible" in (b1.get("eot") or {}).get("kw", []), "Inspiring Call: zwei Karten, Marken-Kreaturen unzerstörbar",
   (len(Z(g, "hand")) - h0, b1.get("eot")))
code, g = setup(["Plains"] * 2)
for _ in range(3):
    new(g, 1, "Test Ring", "bf")
gi = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Test Dispatch"), "Tap target creature." + NL + "Metalcraft — If you control three or more artifacts, exile that creature.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == gi["id"] and td.get("act") == "exile", "Dispatch mit Metalcraft: Riese ins Exil", td)
code, g = setup(["Forest"] * 4)
g["seats"][1]["z"]["lib"].clear()
for _ in range(8):
    new(g, 1, "Forest", "lib")
new(g, 1, "Test Giant", "bf")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Expertise"), "Draw cards equal to the greatest power among creatures you control." + NL + "You may cast a spell with mana value 5 or less from your hand without paying its mana cost.")
ck(len(Z(g, "hand")) == h0 + 6, "Rishkar's Expertise: 6 Karten (Riese), freier Zauber ausgelassen", len(Z(g, "hand")) - h0)

# ---- Version 137: Ziele nach Stärke/Widerstandskraft „N or greater/less“, „untapped creature“, Umschreibungen
def tgt(g):
    return (g["seats"][1].get("bot_todo") or {}).get("target")
code, g = setup(["Plains"] * 3)
wa = new(g, 0, "Test Wall", "bf"); be = new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Wall Bane"), "Destroy target creature with toughness 4 or greater.")
ck(tgt(g) == wa["id"], "toughness 4 or greater: die Mauer 0/5", g["seats"][1].get("bot_todo"))
code, g = setup(["Plains"] * 3)
gi = new(g, 0, "Test Giant", "bf"); el = new(g, 0, "Test Elf", "bf"); be = new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Small"), "Exile target creature with power 2 or less.")
ck(tgt(g) in (el["id"], be["id"]), "power 2 or less: kein Riese", g["seats"][1].get("bot_todo"))
code, g = setup(["Plains"] * 3)
new(g, 0, "Test Giant", "bf")
ck(plan_run(g, S_("Test Small"), "Exile target creature with power 2 or less.") is None, "power 2 or less: nur ein Riese, nicht gewirkt")
code, g = setup(["Swamp"] * 3)
og = new(g, 0, "Test Ogre", "bf"); gi = new(g, 0, "Test Giant", "bf"); gi["tap"] = True
plan_run(g, S_("Test Untapped"), "Destroy target untapped creature.")
ck(tgt(g) == og["id"], "untapped creature: der ungetappte Oger", g["seats"][1].get("bot_todo"))
code, g = setup(["Plains"] * 3)
dr = new(g, 0, "Test Dragon", "bf"); gi = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Test Sky"), "Destroy target creature an opponent controls with flying.")
ck(tgt(g) == dr["id"], "creature an opponent controls with flying: der Drache", g["seats"][1].get("bot_todo"))
code, g = setup(["Plains"] * 3)
new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Test Smite"), "Destroy target creature that's attacking or blocking.")
ck(not tgt(g), "attacking or blocking: ohne Angriff kein Ziel", g["seats"][1].get("bot_todo"))

# ---- Version 136: Ziele „creature with flying“, „tapped creature“, „creature with power N or greater“; Hand abwerfen und neu ziehen
code, g = setup(["Forest"] * 2)
dr = new(g, 0, "Test Dragon", "bf"); gi = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Test Plummet"), "Destroy target creature with flying.")
ck((g["seats"][1].get("bot_todo") or {}).get("target") == dr["id"], "Plummet: der Flieger, nicht der größere Riese", g["seats"][1].get("bot_todo"))
code, g = setup(["Forest"] * 2)
new(g, 0, "Test Giant", "bf")
ck(plan_run(g, S_("Test Plummet"), "Destroy target creature with flying.") is None, "Plummet: ohne Flieger nicht gewirkt")
code, g = setup(["Swamp"] * 3)
gi = new(g, 0, "Test Giant", "bf"); og = new(g, 0, "Test Ogre", "bf"); og["tap"] = True
plan_run(g, S_("Test Assassinate"), "Destroy target tapped creature.")
ck((g["seats"][1].get("bot_todo") or {}).get("target") == og["id"], "Assassinate: nur die getappte Kreatur", g["seats"][1].get("bot_todo"))
code, g = setup(["Plains"] * 4)
be = new(g, 0, "Test Bear", "bf"); og = new(g, 0, "Test Ogre", "bf"); gi = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Test Smite"), "Destroy target creature with power 4 or greater.")
ck((g["seats"][1].get("bot_todo") or {}).get("target") == gi["id"], "Smite the Monstrous: Riese (Stärke 6)", g["seats"][1].get("bot_todo"))
code, g = setup(["Plains"] * 4)
new(g, 0, "Test Ogre", "bf")
ck(plan_run(g, S_("Test Smite"), "Destroy target creature with power 4 or greater.") is None, "Smite the Monstrous: Oger zu klein, nicht gewirkt")
code, g = setup(["Mountain"] * 6)
g["seats"][1]["z"]["hand"].clear()
for nm_ in ("Mountain", "Mountain", "Mountain"):
    new(g, 1, nm_, "hand")
plan_run(g, S_("Test Wheel"), "Discard all the cards in your hand, then draw that many cards.")
ck(len(Z(g, "hand")) == 3 and all(g["cards"][x]["n"] != "Mountain" or True for x in Z(g, "hand")) and sum(1 for x in Z(g, "gy") if g["cards"][x]["n"] == "Mountain") == 3,
   "Hand neu ziehen: drei überzählige Gebirge abgeworfen, drei Karten gezogen", (len(Z(g, "hand")), len(Z(g, "gy"))))
code, g = setup(["Mountain"] * 6)
g["seats"][1]["z"]["hand"].clear()
for nm_ in ("Test Giant", "Test Dragon", "Test Ogre"):
    new(g, 1, nm_, "hand")
ck(plan_run(g, S_("Test Wheel"), "Discard all the cards in your hand, then draw that many cards.") is None, "Hand neu ziehen: gute Hand behalten")
code, g = setup(["Mountain"] * 3)
g["seats"][1]["z"]["hand"].clear()
new(g, 1, "Test Bear", "hand")
plan_run(g, S_("Test Wheel"), "Discard your hand, then draw four cards.")
ck(len(Z(g, "hand")) == 4, "Discard your hand, then draw four: eine Karte gegen vier", len(Z(g, "hand")))

# ---- Version 135: Cruel Revival, Friedhof ins Exil (Crypt Incursion), Defile, mehrere Kreaturen aus dem Friedhof
code, g = setup(["Swamp"] * 2)
zo = new(g, 0, "Test Herald", "bf"); gi = new(g, 0, "Test Giant", "bf"); zg = new(g, 1, "Test Herald", "gy")
plan_run(g, S_("Test Revival"), "Destroy target non-Zombie creature. It can't be regenerated. Return up to one target Zombie card from your graveyard to your hand.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == gi["id"] and zg["id"] in Z(g, "hand"), "Cruel Revival: Riese als Ziel (kein Zombie), Zombie aus dem Friedhof auf die Hand", td)
code, g = setup(["Swamp"] * 2)
new(g, 0, "Test Bear", "bf")
ck(plan_run(g, S_("Test Revival"), "Destroy target non-Zombie creature. It can't be regenerated. Return up to one target Zombie card from your graveyard to your hand.") is not None,
   "Cruel Revival: ohne Zombie im Friedhof trotzdem wirkbar (up to one)")
code, g = setup(["Swamp"] * 2)
for nm_ in ("Test Giant", "Test Dragon", "Test Ogre"):
    new(g, 0, nm_, "gy")
new(g, 0, "Island", "gy")
l1 = g["seats"][1]["life"]
plan_run(g, S_("Test Crypt"), "Exile all creature cards from target player's graveyard. You gain 3 life for each card exiled this way.")
ck(len(H(g, "gy")) == 1 and len(H(g, "ex")) == 3 and g["seats"][1]["life"] == l1 + 9, "Crypt Incursion: drei Kreaturen ins Exil, 9 Leben", (len(H(g, "gy")), g["seats"][1]["life"] - l1))
code, g = setup(["Swamp"] * 2)
ck(plan_run(g, S_("Test Bog"), "Exile target player's graveyard.") is None, "Friedhof ins Exil: leerer gegnerischer Friedhof, nicht gewirkt")
code, g = setup(["Swamp"] * 3)
og = new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Test Defile"), "Target creature gets -1/-1 until end of turn for each Swamp you control.")
ck(og["id"] in H(g, "gy") or any("-3/-3" in l[2] for l in g["log"][-3:]) or (g["seats"][1].get("bot_todo") or {}).get("target") == og["id"],
   "Defile: -3/-3 bei drei Sümpfen tötet den Oger", [l[2] for l in g["log"][-3:]])
code, g = setup(["Island"] * 2)
ck(plan_run(g, S_("Test Defile"), "Target creature gets -1/-1 until end of turn for each Swamp you control.") is None, "Defile: ohne Sumpf nicht gewirkt")
code, g = setup(["Swamp"] * 2)
for nm_ in ("Test Bear", "Test Giant", "Test Dragon"):
    new(g, 1, nm_, "gy")
plan_run(g, S_("Test After"), "Return up to two target creature cards from your graveyard to the battlefield.")
bfn = sorted(g["cards"][x]["n"] for x in Z(g, "bf") if "Creature" in g["cards"][x]["t"])
ck(bfn == ["Test Dragon", "Test Giant"], "Ever After: die zwei stärksten Kreaturen aus dem Friedhof aufs Spielfeld", bfn)

# ---- Version 134: Famine, Extinguish All Hope, Eyeblight Massacre, Exorcise, Tutoren, Diabolic Vision
code, g = setup(["Swamp"] * 2)
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Ogre", "bf")
l0, l1 = g["seats"][0]["life"], g["seats"][1]["life"]
st_ = plan_run(g, S_("Test Famine"), "Famine deals 3 damage to each creature and each player.")
wp = g["seats"][1].get("bot_wipe") or {}
ck(st_ and wp.get("what") == ["t3"] and g["seats"][0]["life"] == l0 - 3 and g["seats"][1]["life"] == l1 - 3, "Famine: 3 Schaden an jeder Kreatur und jedem Spieler", wp)
wp_ = M.ot_bot_wipe_parse("Destroy all nonenchantment creatures.")
code, g = setup(["Swamp"] * 2)
b_ = new(g, 0, "Test Bear", "bf"); e_ = new(g, 0, "Test Bear", "bf"); e_["t"] = "Enchantment Creature — Bear"
ck(wp_ and wp_[0] == ["creature_nonench"] and M.ot_wipe_hit(b_, wp_[0], g) and not M.ot_wipe_hit(e_, wp_[0], g), "Extinguish All Hope: Verzauberungskreaturen bleiben")
wp_ = M.ot_bot_wipe_parse("Non-Elf creatures get -2/-2 until end of turn.")
el = new(g, 0, "Test Elf", "bf")
ck(wp_ and M.ot_wipe_hit(b_, wp_[0], g) and not M.ot_wipe_hit(el, wp_[0], g), "Eyeblight Massacre: Elfen bleiben, Bären sterben", wp_)
code, g = setup(["Plains"] * 2)
og = new(g, 0, "Test Ogre", "bf"); gi = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Test Exorcise"), "Exile target artifact, enchantment, or creature with power 4 or greater.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == gi["id"] and td.get("act") == "exile", "Exorcise: nur Kreaturen mit Stärke 4 oder mehr", td)
code, g = setup(["Plains"] * 2)
new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Test Exorcise"), "Exile target artifact, enchantment, or creature with power 4 or greater.")
ck(not (g["seats"][1].get("bot_todo") or {}).get("target"), "Exorcise: Oger (Stärke 3) ist kein Ziel")
code, g = setup(["Swamp"] * 3)
g["seats"][1]["z"]["lib"].clear()
for nm_ in ("Island", "Test Bear", "Test Ring", "Island"):
    new(g, 1, nm_, "lib")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Tutor"), "Search your library for an artifact card, reveal it, put it into your hand, then shuffle.")
ck(len(Z(g, "hand")) == h0 + 1 and g["cards"][Z(g, "hand")[-1]]["n"] == "Test Ring" and any("sucht die Karte Test Ring" in l[2] for l in g["log"][-2:]),
   "Fabricate: Artefakt auf die Hand, offen gezeigt")
plan_run(g, S_("Test Tutor"), "Search your library for a card, put that card into your hand, then shuffle.")
ck(len(Z(g, "hand")) == h0 + 2 and any("sucht eine Karte aus der Bibliothek" in l[2] for l in g["log"][-2:]), "Diabolic Tutor: verdeckt eine Karte auf die Hand")
code, g = setup(["Island"] * 6)
g["seats"][1]["z"]["lib"].clear()
for nm_ in ("Island", "Island", "Test Giant", "Island", "Island", "Island"):
    new(g, 1, nm_, "lib")
plan_run(g, S_("Test Vision"), "Look at the top five cards of your library. Put one of them into your hand and the rest on top of your library in any order.")
ck(g["cards"][Z(g, "hand")[-1]]["n"] == "Test Giant" and len(Z(g, "lib")) == 5, "Diabolic Vision: eine Karte auf die Hand, vier bleiben oben")

# ---- Version 133: Terminus (alle Kreaturen unter die Bibliothek), eigene Massen-Wiederbelebung, Roiling Regrowth
code, g = setup(["Plains"] * 2)
gi = new(g, 0, "Test Giant", "bf"); dr = new(g, 0, "Test Dragon", "bf"); be = new(g, 1, "Test Bear", "bf")
st_ = plan_run(g, S_("Test Terminus"), "Put all creatures on the bottom of their owners' libraries.")
wp = dict(g["seats"][1].get("bot_wipe") or {})
ck(st_ and wp.get("act") == "bottom", "Terminus: Massenentfernung unter die Bibliothek geplant", wp)
g["seats"][1]["bot_wipe"] = None
act(code, "wipe", **wp)
ck(H(g, "lib")[:1] in ([gi["id"]], [dr["id"]]) and gi["id"] in H(g, "lib") and dr["id"] in H(g, "lib") and be["id"] in Z(g, "lib")
   and not any("Creature" in g["cards"][x]["t"] for x in H(g, "bf") + Z(g, "bf")), "Terminus: alle Kreaturen liegen unter der Bibliothek ihres Besitzers")
code, g = setup(["Swamp"] * 2)
z1 = new(g, 1, "Test Giant", "gy"); z2 = new(g, 1, "Test Dragon", "gy"); fo = new(g, 0, "Test Ogre", "gy")
st_ = plan_run(g, S_("Test Raise"), "Return all creature cards from your graveyard to the battlefield.")
ck(st_ and z1["id"] in Z(g, "bf") and z2["id"] in Z(g, "bf") and fo["id"] in H(g, "gy"), "Massen-Wiederbelebung: nur der eigene Friedhof")
code, g = setup(["Swamp"] * 2)
ck(plan_run(g, S_("Test Raise"), "Return all creature cards from your graveyard to the battlefield.") is None, "Massen-Wiederbelebung: leerer Friedhof, nicht gewirkt")
code, g = setup(["Forest", "Forest", "Mountain"])
g["cards"][Z(g, "bf")[2]]["tap"] = True
g["seats"][1]["z"]["lib"].clear()
for _ in range(3):
    new(g, 1, "Forest", "lib")
n0 = len(Z(g, "bf"))
st_ = plan_run(g, S_("Test Regrowth"), "Sacrifice a land. Search your library for up to two basic land cards, put them onto the battlefield tapped, then shuffle.")
lnd = [g["cards"][x] for x in Z(g, "bf")]
ck(st_ and len(lnd) == n0 + 1 and not any(x["n"] == "Mountain" for x in lnd) and sum(1 for x in lnd if x["tap"]) == 2,
   "Roiling Regrowth: getapptes Land geopfert, zwei Standardländer getappt geholt", [(x["n"], x["tap"]) for x in lnd])

# ---- Version 132: Broken Wings, Breath Weapon, Banishing Stroke (unter die Bibliothek), Entomb/Buried Alive
code, g = setup(["Plains"] * 2)
dr = new(g, 0, "Test Dragon", "bf"); new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Wings"), "Destroy target artifact, enchantment, or creature with flying.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == dr["id"] and td.get("act") == "destroy", "Broken Wings: zielt auf die fliegende Kreatur, nicht auf den Bären", td)
code, g = setup(["Plains"] * 2)
new(g, 0, "Test Giant", "bf")
ck(plan_run(g, S_("Test Wings"), "Destroy target artifact, enchantment, or creature with flying.") is None
   or not (g["seats"][1].get("bot_todo") or {}).get("target"), "Broken Wings: Kreatur ohne Flugfähigkeit ist kein Ziel")
code, g = setup(["Mountain"] * 2)
b1 = new(g, 0, "Test Bear", "bf"); b2 = new(g, 0, "Test Bear", "bf"); d2 = new(g, 0, "Test Dragon", "bf")
wp_ = M.ot_bot_wipe_parse("Breath Weapon deals 2 damage to each non-Dragon creature.")
ck(wp_ and M.ot_wipe_hit(b1, wp_[0], g) and not M.ot_wipe_hit(d2, wp_[0], g), "Breath Weapon: Bären sterben, Drachen bleiben verschont", wp_)
code, g = setup(["Plains"] * 2)
gi = new(g, 0, "Test Giant", "bf")
plan_run(g, S_("Test Stroke"), "Put target artifact, creature, or enchantment on the bottom of its owner's library.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == gi["id"] and td.get("act") == "bottom", "Banishing Stroke: Ziel kommt unter die Bibliothek", td)
code, g = setup(["Swamp"] * 2)
ck(plan_run(g, S_("Test Entomb"), "Search your library for up to three creature cards, put them into your graveyard, then shuffle.") is None,
   "Buried Alive: ohne Wiederbelebung auf der Hand nicht gewirkt")
code, g = setup(["Swamp"] * 2)
new(g, 1, "Test Zombify", "hand")
g["seats"][1]["z"]["lib"].clear()
for nm_ in ("Test Giant", "Test Bear", "Test Dragon", "Test Ogre", "Island", "Island"):
    new(g, 1, nm_, "lib")
plan_run(g, S_("Test Entomb"), "Search your library for up to three creature cards, put them into your graveyard, then shuffle.")
gyn = sorted(g["cards"][x]["n"] for x in Z(g, "gy"))
ck("Test Giant" in gyn and "Test Dragon" in gyn and "Test Bear" not in gyn and len([x for x in gyn if x.startswith("Test ") and x != "Test Entomb"]) == 3,
   "Buried Alive: die drei stärksten Kreaturen in den Friedhof", gyn)

# ---- Version 131: Blood Money, Ceaseless Conflict, Borrowing 100,000 Arrows, Biomantic Mastery, Wave of Reckoning, getappte Schätze
code, g = setup(["Swamp"] * 2)
for _ in range(3):
    new(g, 0, "Test Giant", "bf")
new(g, 1, "Test Bear", "bf")
st_ = plan_run(g, S_("Test Money"), "Destroy all creatures. For each nontoken creature destroyed this way, you create a tapped Treasure token.")
tr = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"] == "Treasure"]
ck(st_ and len(tr) == 4 and all(x["tap"] for x in tr), "Blood Money: ein getappter Schatz je zerstörter Nicht-Spielstein-Kreatur", len(tr))
code, g = setup(["Plains"] * 2)
for _ in range(3):
    new(g, 0, "Test Giant", "bf")
new(g, 1, "Test Bear", "bf"); new(g, 1, "Test Bear", "bf")
st_ = plan_run(g, S_("Test Conflict"), "Destroy all creatures. Then create a 3/2 red and white Spirit creature token for each nontoken creature you controlled that was destroyed this way.")
sp = [x for x in Z(g, "bf") if g["cards"][x].get("tok")]
ck(st_ and len(sp) == 2, "Ceaseless Conflict: ein 3/2-Geist je eigener zerstörter Kreatur", len(sp))
code, g = setup(["Island"] * 2)
for _ in range(3):
    t_ = new(g, 0, "Test Bear", "bf"); t_["tap"] = True
new(g, 0, "Test Bear", "bf")
for _ in range(8):
    new(g, 1, "Island", "lib")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Arrows"), "Draw a card for each tapped creature target opponent controls.")
ck(len(Z(g, "hand")) == h0 + 3, "Borrowing 100,000 Arrows: eine Karte je getappter Kreatur des Gegners", len(Z(g, "hand")) - h0)
code, g = setup(["Island"] * 2)
for _ in range(4):
    new(g, 0, "Test Bear", "bf")
new(g, 1, "Test Bear", "bf"); new(g, 1, "Test Bear", "bf")
for _ in range(10):
    new(g, 1, "Island", "lib")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Biomantic"), "Draw a card for each creature target player controls, then draw a card for each creature another target player controls.")
ck(len(Z(g, "hand")) == h0 + 6, "Biomantic Mastery: die zwei Spieler mit den meisten Kreaturen", len(Z(g, "hand")) - h0)
code, g = setup(["Plains"] * 2)
gi = new(g, 0, "Test Giant", "bf"); og = new(g, 0, "Test Ogre", "bf"); wl = new(g, 1, "Test Wall", "bf")
st_ = plan_run(g, S_("Test Wave"), "Each creature deals damage to itself equal to its power.")
ck(st_ and gi["id"] in H(g, "gy") and og["id"] in H(g, "gy") and wl["id"] in Z(g, "bf"), "Wave of Reckoning: Riese und Oger sterben, die Mauer bleibt")
code, g = setup(["Plains"] * 2)
new(g, 0, "Test Bear", "bf"); new(g, 1, "Test Giant", "bf")
ck(plan_run(g, S_("Test Wave"), "Each creature deals damage to itself equal to its power.") is None, "Wave of Reckoning: nicht gewirkt, wenn es eigene Kreaturen härter trifft")

# ---- Version 130: Mire in Misery, Necrotic Hex, Soul's Majesty, Rise of the Dark Realms, Second Harvest, Sever the Bloodline, bedingte Kostensenkung
code, g = setup(["Swamp"] * 2)
new(g, 0, "Test Anthem", "bf")
st_ = plan_run(g, S_("Test Mire"), "Each opponent sacrifices a creature or enchantment of their choice.")
ck(st_ and any("eine Kreatur oder eine Verzauberung eigener Wahl" in l[2] for l in g["log"][-2:]), "Mire in Misery: Gegner opfert Kreatur oder Verzauberung")
code, g = setup(["Swamp"] * 2)
for _ in range(4):
    new(g, 0, "Test Bear", "bf")
new(g, 1, "Test Bear", "bf")
st_ = plan_run(g, S_("Test Hex"), "Each player sacrifices six creatures of their choice. You create six tapped 2/2 black Zombie creature tokens.")
zb = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x].get("tok")]
ck(st_ and len(zb) == 6 and all(x["tap"] for x in zb) and any(p_["kind"] == "wipe" and p_.get("pick") == 6 and len(p_["ids"]) == 4 for p_ in g["prompts"]),
   "Necrotic Hex: jeder opfert bis zu sechs Kreaturen, sechs getappte Zombies", len(zb))
code, g = setup(["Island"] * 2)
new(g, 1, "Test Giant", "bf")
for _ in range(8):
    new(g, 1, "Island", "lib")
h0 = len(Z(g, "hand"))
pw0 = max(M.ot_bot_pt(g, g["cards"][x])[0] for x in Z(g, "bf") if "Creature" in g["cards"][x]["t"])
plan_run(g, S_("Test Majesty"), "Draw cards equal to the power of target creature you control.")
ck(len(Z(g, "hand")) == h0 + pw0, "Soul's Majesty: zieht so viele Karten wie die stärkste eigene Kreatur", (len(Z(g, "hand")) - h0, pw0))
code, g = setup(["Island"] * 2)
ck(plan_run(g, S_("Test Majesty"), "Draw cards equal to the power of target creature you control.") is None, "Soul's Majesty: ohne eigene Kreatur nicht gewirkt")
code, g = setup(["Swamp"] * 2)
dg = new(g, 0, "Test Giant", "gy"); dg2 = new(g, 0, "Test Ogre", "gy"); db_ = new(g, 1, "Test Bear", "gy")
plan_run(g, S_("Test Rise"), "Put all creature cards from all graveyards onto the battlefield under your control.")
ck(all(x["id"] in Z(g, "bf") for x in (dg, dg2, db_)) and dg["o"] == 1 and dg.get("own") == 0, "Rise of the Dark Realms: alle Kreaturenkarten unter eigene Kontrolle")
code, g = setup(["Forest"] * 2)
plan_run(g, S_("Test Tokens"), "Create two 1/1 white Soldier creature tokens.")
st_ = plan_run(g, S_("Test Harvest"), "For each token you control, create a token that's a copy of that permanent.")
ck(st_ and len([x for x in Z(g, "bf") if g["cards"][x].get("tok")]) == 4, "Second Harvest: jeder Spielstein wird kopiert")
code, g = setup(["Swamp"] * 2)
o1 = new(g, 0, "Test Ogre", "bf"); o2 = new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Sever"), "Exile target creature and all other creatures with the same name as that creature." + chr(10) + "Flashback {5}{B}{B}")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("act") == "exile" and {td.get("target")} | set(td.get("rest") or []) == {o1["id"], o2["id"]}, "Sever the Bloodline: beide Oger ins Exil", td)
code, g = setup(["Plains"] * 2)
new(g, 0, "Test Ogre", "bf")
st_ = plan_run(g, S_("Test Spear"), "This spell costs {2} less to cast if you gained life this turn." + chr(10) + "Destroy target nonland permanent.")
ck(st_ is not None, "Mortality Spear: bedingte Kostensenkung übergangen, Zerstörung gelesen")

# ---- Version 129: Fact or Fiction, Promise of Loyalty, Divine Reckoning, Populate, Delirium, Spielsteine nach Massenentfernung
FOF = ("Reveal the top five cards of your library. An opponent separates those cards into two piles. Put one pile into your hand and the other into "
       "your graveyard.")
code, g = setup(["Island"] * 2)
for nm_ in ("Test Giant", "Test Bear", "Island", "Test Bolt", "Test Ogre"):
    new(g, 1, nm_, "lib")
h0, y0, l0 = len(Z(g, "hand")), len(Z(g, "gy")), len(Z(g, "lib"))
st_ = plan_run(g, S_("Test FoF"), FOF)
dh, dy = len(Z(g, "hand")) - h0, len(Z(g, "gy")) - y0
ck(st_ and dh + dy == 5 and dh >= 1 and len(Z(g, "lib")) == l0 - 5 and any("teilt in zwei Stapel" in l[2] for l in g["log"][-2:]),
   "Fact or Fiction: fünf Karten aufgeteilt, ein Stapel auf die Hand, der andere in den Friedhof", (dh, dy))
VOW = ("Each player puts a vow counter on a creature they control and sacrifices the rest. Each of those creatures can't attack you or planeswalkers "
       "you control for as long as it has a vow counter on it.")
code, g = setup(["Plains"] * 2)
gi = new(g, 0, "Test Giant", "bf"); new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf")
mb = new(g, 1, "Test Bear", "bf")
st_ = plan_run(g, S_("Test Promise"), VOW)
hc = [x for x in H(g, "bf") if "Creature" in g["cards"][x]["t"]]
ck(st_ and len(hc) == 1 and mb["id"] in Z(g, "bf"), "Promise of Loyalty: jeder behält eine Kreatur, der Rest wird geopfert", [g["cards"][x]["n"] for x in hc])
code, g = setup(["Plains"] * 2)
new(g, 0, "Test Bear", "bf")
for _ in range(3):
    new(g, 1, "Test Giant", "bf")
ck(plan_run(g, S_("Test Promise"), VOW) is None, "Promise of Loyalty: lohnt sich nicht, wenn der Computer mehr verliert")
code, g = setup(["Plains"] * 2)
gi = new(g, 0, "Test Giant", "bf"); new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf")
mb = new(g, 1, "Test Bear", "bf")
plan_run(g, S_("Test Reckoning"), "Each player chooses a creature they control. Destroy the rest." + chr(10) + "Flashback {5}{W}{W}")
wp = g["seats"][1].get("bot_wipe") or {}
ck(wp.get("act") == "destroy" and {mb["id"]} <= set(wp.get("skip") or []) and len(wp.get("skip") or []) == 2,
   "Divine Reckoning: Massenentfernung, je Spieler bleibt eine Kreatur verschont", wp)
code, g = setup(["Plains"] * 2)
plan_run(g, S_("Test Tokens"), "Create a 1/1 white Soldier creature token.")
plan_run(g, S_("Test Rootborn"), "Populate. Creatures you control gain indestructible until end of turn.")
tk = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x].get("tok")]
ck(len(tk) == 2 and tk[0]["n"] == tk[1]["n"] and M.ot_bot_has(g, tk[1], "Indestructible"), "Populate: Kopie des Spielsteins, danach unzerstörbar",
   [x["n"] for x in tk])
ck(M.OT_PROTECT_RX.fullmatch("Populate. Creatures you control gain indestructible until end of turn."), "Rootborn Defenses gilt als Schutzzauber")
code, g = setup(["Plains"] * 2)
st_ = plan_run(g, S_("Test Populate"), "Populate.")
ck(st_ and any("keinen Kreatur-Spielstein" in l[2] for l in g["log"][-2:]), "Populate ohne Spielstein: nur Hinweis")
DS = ("Exile all creatures." + chr(10) + "Delirium — Create a 4/4 white Angel creature token with flying if there are four or more card types among "
      "cards in your graveyard.")
code, g = setup(["Plains"] * 4)
new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Giant", "bf")
for nm_ in ("Test Ogre", "Test Bolt", "Forest", "Test Blade"):
    new(g, 1, nm_, "gy")
plan_run(g, S_("Test Descend"), DS)
ang = [x for x in Z(g, "bf") if g["cards"][x].get("tok")]
wp = g["seats"][1].get("bot_wipe") or {}
ck(len(ang) == 1 and wp.get("act") == "exile" and ang[0] not in (wp.get("pre") or []), "Descend upon the Sinful: mit Delirium ein Engel, den die Entfernung verschont", wp.get("pre"))
code, g = setup(["Plains"] * 4)
new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Giant", "bf")
new(g, 1, "Test Ogre", "gy"); new(g, 1, "Test Bolt", "gy")
plan_run(g, S_("Test Descend"), DS)
ck(not [x for x in Z(g, "bf") if g["cards"][x].get("tok")], "Descend upon the Sinful: ohne Delirium kein Engel")
code, g = setup(["Plains"] * 4)
new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Giant", "bf")
st_ = plan_run(g, S_("Test Kirtar"), "Destroy all creatures. Create two 1/1 white Spirit creature tokens with flying.")
wp = dict(g["seats"][1].get("bot_wipe") or {})
g["seats"][1]["bot_wipe"] = None
act(code, "wipe", **wp)
sp = [x for x in Z(g, "bf") if g["cards"][x].get("tok")]
ck(len(sp) == 2 and not [x for x in H(g, "bf") if "Creature" in g["cards"][x]["t"]], "Massenentfernung trifft danach erzeugte Spielsteine nicht (Kirtar's Wrath)", len(sp))

# ---- Version 128: Auren und Ausrüstung am Tisch anlegen (alle Spieler)
code, g = setup(["Mountain"] * 2)
bl = new(g, 0, "Test Blade", "bf"); og = new(g, 0, "Test Ogre", "bf")
m1 = new(g, 0, "Mountain", "bf"); m2 = new(g, 0, "Mountain", "bf")
bo = new(g, 1, "Test Bear", "bf")
p0 = M.ot_bot_pt(g, og)[0]
r = act(code, "attach", id=bl["id"], to=og["id"], pay=[m1["id"], m2["id"]])
ck(not (r or {}).get("error") and bl.get("att") == og["id"] and any("(bezahlt mit 2× Mountain)" in l[2] for l in g["log"]),
   "Ausrüsten: Test Blade an eigenen Oger, Ausrüstkosten bezahlt", (r or {}).get("error"))
ck(M.ot_bot_pt(g, og)[0] == p0 + 2, "Ausgerüsteter Oger hat +2 Stärke", M.ot_bot_pt(g, og))
ck(any("Mensch rüstet Test Ogre mit Test Blade aus" in l[2] for l in g["log"]), "Ausrüsten steht im Protokoll", g["log"][-1])
r = act(code, "attach", id=bl["id"], to=bo["id"])
ck((r or {}).get("error") and bl.get("att") == og["id"], "Ausrüstung nicht an fremde Kreatur", r)
r = act(code, "attach", id=bl["id"], to="")
ck(not (r or {}).get("error") and not bl.get("att"), "Ausrüstung lösen", r)
sh = new(g, 0, "Test Shackles", "bf")
r = act(code, "attach", id=sh["id"], to=bo["id"])
ck(not (r or {}).get("error") and sh.get("att") == bo["id"] and any("verzaubert Test Bear von Computer" in l[2] for l in g["log"]),
   "Aura an gegnerische Kreatur anlegen", r)
r = act(code, "attach", id=og["id"], to=bo["id"])
ck((r or {}).get("error"), "Nur Auren und Ausrüstungen lassen sich anlegen", r)
act(code, "attach", id=bl["id"], to=og["id"])
act(code, "move", id=og["id"], to="gy")
ck(not bl.get("att"), "Kreatur verlässt das Spielfeld: Ausrüstung löst sich (Regel 704.5n)")

# ---- Version 127: Kirtar's Wrath (Threshold), Planar Outburst, Mutilate, Hour of Promise, Telling Time, Restore
KW = ("Destroy all creatures. They can't be regenerated." + chr(10) + "Threshold — If there are seven or more cards in your graveyard, instead destroy all "
      "creatures, then create two 1/1 white Spirit creature tokens with flying. Creatures destroyed this way can't be regenerated.")
code, g = setup(["Plains"] * 4)
new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Giant", "bf")
st_ = plan_run(g, S_("Test Kirtar"), KW)
ck(st_ and not [x for x in Z(g, "bf") if g["cards"][x].get("tok")], "Kirtar's Wrath: ohne Threshold keine Geister")
code, g = setup(["Plains"] * 4)
new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Giant", "bf")
for _ in range(7):
    new(g, 1, "Test Bolt", "gy")
st_ = plan_run(g, S_("Test Kirtar"), KW)
ck(st_ and len([x for x in Z(g, "bf") if g["cards"][x].get("tok")]) == 2, "Kirtar's Wrath: mit Threshold zwei Geister")
code, g = setup(["Plains"] * 4)
new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Giant", "bf")
st_ = plan_run(g, S_("Test Outburst"), "Destroy all nonland creatures." + chr(10) + "Awaken 4—{5}{W}{W}{W}")
ck(st_ and g["seats"][1]["bot_wipe"]["what"] == ["creature_nonland"], "Planar Outburst: alle Kreaturen außer Landkreaturen, Erwecken übergangen",
   g["seats"][1].get("bot_wipe"))
code, g = setup(["Swamp"] * 2)
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Goblin", "bf")
st_ = plan_run(g, S_("Test Mutilate"), "All creatures get -1/-1 until end of turn for each Swamp you control.")
ck(st_ and g["seats"][1]["bot_wipe"]["what"] == ["t2"], "Mutilate: -2/-2 bei zwei Sümpfen", g["seats"][1].get("bot_wipe"))
code, g = setup(["Forest"] * 2)
for _ in range(3):
    new(g, 1, "Forest", "lib")
b0 = len(Z(g, "bf"))
plan_run(g, S_("Test Hour"), "Search your library for up to two land cards, put them onto the battlefield tapped, then shuffle. Then if you control three or more Deserts, create two 2/2 black Zombie creature tokens.")
ck(len(Z(g, "bf")) == b0 + 2 and not [x for x in Z(g, "bf") if g["cards"][x].get("tok")], "Hour of Promise: zwei Länder, ohne Wüsten keine Zombies", len(Z(g, "bf")) - b0)
code, g = setup(["Island"] * 2)
for nm_ in ("Test Giant", "Test Bear", "Island"):
    new(g, 1, nm_, "lib")
h0 = len(Z(g, "hand")); l0 = len(Z(g, "lib"))
plan_run(g, S_("Test Telling"), "Look at the top three cards of your library. Put one of those cards into your hand, one on top of your library, and one on the bottom of your library.")
ck(len(Z(g, "hand")) == h0 + 1 and len(Z(g, "lib")) == l0 - 1, "Telling Time: eine Karte auf die Hand, zwei zurück in die Bibliothek")
code, g = setup(["Island"] * 2)
lm = new(g, 0, "Test Moor", "gy")
plan_run(g, S_("Test Restore"), "Put target land card from a graveyard onto the battlefield under your control.")
ck(lm["id"] in Z(g, "bf") and lm["o"] == 1 and lm.get("own") == 0, "Restore: gegnerisches Land aus dem Friedhof unter eigene Kontrolle")

# ---- Version 126: Maelstrom Pulse, Relic Crush, Whipflare, Electrolyze, Heroic Reinforcements, Kosten-Zusätze (Cobra Trap, Snuff Out, Rout)
code, g = setup(["Swamp"] * 3)
p1 = new(g, 0, "Test Ogre", "bf"); p2 = new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Pulse"), "Destroy target nonland permanent and all other permanents with the same name as that permanent.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("act") == "destroy" and {td.get("target")} | set(td.get("rest") or []) == {p1["id"], p2["id"]}, "Maelstrom Pulse: beide Oger zerstört", td)
code, g = setup(["Swamp"] * 3)
new(g, 0, "Test Ogre", "bf"); new(g, 1, "Test Ogre", "bf"); new(g, 1, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Pulse"), "Destroy target nonland permanent and all other permanents with the same name as that permanent.") is None,
   "Maelstrom Pulse: nicht gewirkt, wenn mehr eigene gleichnamige Karten fallen")
code, g = setup(["Plains"] * 3)
r1 = new(g, 0, "Test Arena", "bf")
plan_run(g, S_("Test Crush"), "Destroy target artifact or enchantment and up to one other target artifact or enchantment.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == r1["id"] and td.get("act") == "destroy", "Relic Crush: ein Ziel (das zweite ist freiwillig)", td)
code, g = setup(["Mountain"] * 3)
wb = new(g, 0, "Test Bear", "bf"); wg = new(g, 0, "Test Golem", "bf"); new(g, 0, "Test Goblin", "bf")
st_ = plan_run(g, S_("Test Whip"), "Test Whip deals 2 damage to each nonartifact creature.")
ck(st_ and g["seats"][1]["bot_wipe"]["what"] == ["na2"] and M.ot_wipe_hit(wb, ["na2"], g) and not M.ot_wipe_hit(wg, ["na2"], g),
   "Whipflare: Nicht-Artefakt-Kreaturen mit Widerstandskraft bis 2, Artefaktkreatur verschont", g["seats"][1].get("bot_wipe"))
code, g = setup(["Mountain"] * 3)
eb = new(g, 0, "Test Bear", "bf")
for _ in range(2):
    new(g, 1, "Test Bear", "lib")
h0 = len(Z(g, "hand"))
st_ = plan_run(g, S_("Test Electro"), "Test Electro deals 2 damage divided as you choose among one or two targets." + chr(10) + "Draw a card.")
ck(st_ and len(Z(g, "hand")) == h0 + 1, "Electrolyze: 2 Schaden an ein Ziel, eine Karte gezogen", len(Z(g, "hand")) - h0)
code, g = setup(["Plains"] * 3)
new(g, 1, "Test Bear", "bf")
plan_run(g, S_("Test Heroic"), "Create two 1/1 white Soldier creature tokens. Until end of turn, creatures you control get +1/+1 and gain haste.")
toks = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x].get("tok")]
ck(len(toks) == 2 and all("Haste" in (t.get("eot") or {}).get("kw", []) for t in toks), "Heroic Reinforcements: zwei Soldaten mit Eile", len(toks))
code, g = setup(["Forest"] * 3)
ck(M.ot_bot_fx_plan(g, 1, S_("Test Cobra"), "If a noncreature permanent under your control was destroyed this turn by a spell or ability an opponent controlled, "
                    "you may pay {G} rather than pay this spell's mana cost." + chr(10) + "Create four 1/1 green Snake creature tokens.") is not None,
   "Cobra Trap: alternative Kosten übergangen, Schlangen bekannt")
code, g = setup(["Swamp"] * 3)
new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Snuff"), "If you control a Swamp, you may pay 4 life rather than pay this spell's mana cost." + chr(10)
                    + "Destroy target nonblack creature. It can't be regenerated.") is not None, "Snuff Out: mit normalen Kosten als Entfernung")
code, g = setup(["Plains"] * 3)
new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Giant", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Rout"), "You may cast this spell as though it had flash if you pay {2} more to cast it." + chr(10)
                    + "Destroy all creatures. They can't be regenerated.") is not None, "Rout: als Hexerei ohne Aufpreis")

# ---- Version 125: Stitch Together, Far Wanderings (Threshold), Commit, Consuming Vapors
ST = "Return target creature card from your graveyard to your hand." + chr(10) + "Threshold — Return that card from your graveyard to the battlefield instead if there are seven or more cards in your graveyard."
code, g = setup(["Swamp"] * 3)
gi = new(g, 1, "Test Giant", "gy")
plan_run(g, S_("Test Stitch"), ST)
ck(gi["id"] in Z(g, "hand"), "Stitch Together: ohne Threshold auf die Hand")
code, g = setup(["Swamp"] * 3)
gi = new(g, 1, "Test Giant", "gy")
for _ in range(6):
    new(g, 1, "Test Bolt", "gy")
plan_run(g, S_("Test Stitch"), ST)
ck(gi["id"] in Z(g, "bf"), "Stitch Together: mit Threshold aufs Spielfeld")
FW = ("Search your library for a basic land card, put that card onto the battlefield tapped, then shuffle." + chr(10)
      + "Threshold — If there are seven or more cards in your graveyard, instead search your library for up to three basic land cards, put them onto the battlefield tapped, then shuffle.")
code, g = setup(["Forest"] * 2)
for _ in range(4):
    new(g, 1, "Forest", "lib")
for _ in range(7):
    new(g, 1, "Test Bolt", "gy")
b0 = len(Z(g, "bf"))
plan_run(g, S_("Test Wanderings"), FW)
ck(len(Z(g, "bf")) == b0 + 3, "Far Wanderings: mit Threshold drei Standardländer", len(Z(g, "bf")) - b0)
code, g = setup(["Island"] * 3)
og = new(g, 0, "Test Ogre", "bf")
for nm_ in ("Test Bear", "Test Elf"):
    new(g, 0, nm_, "lib")
plan_run(g, S_("Test Commit"), "Put target spell or nonland permanent into its owner's library second from the top.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == og["id"] and td.get("act") == "second", "Commit: gegnerische bleibende Karte als Ziel (zweite von oben)", td)
code, g = setup(["Swamp"] * 3)
g["seats"][0]["bot"] = True
new(g, 0, "Test Giant", "bf")
l0 = g["seats"][1]["life"]
plan_run(g, S_("Test Vapors"), "Target player sacrifices a creature of their choice. You gain life equal to that creature's toughness.")
ck(g["seats"][1]["life"] > l0 and not [x for x in H(g, "bf") if "Creature" in g["cards"][x]["t"]],
   "Consuming Vapors: Computer-Gegner opfert, Computer gewinnt Leben in Höhe der Widerstandskraft", g["seats"][1]["life"] - l0)

# ---- Version 124: Dispatch, Living Death, kostenlos aus der Hand wirken
DISP = "Tap target creature." + chr(10) + "Metalcraft — If you control three or more artifacts, exile that creature."
code, g = setup(["Plains"] * 2)
new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Dispatch"), DISP) is None, "Dispatch: ohne Metalcraft nicht gewirkt")
for _ in range(3):
    new(g, 1, "Test Ring", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Dispatch"), DISP) is not None, "Dispatch: mit drei Artefakten als Exil-Entfernung")
LD = "Each player exiles all creature cards from their graveyard, then sacrifices all creatures they control, then puts all cards they exiled this way onto the battlefield."
code, g = setup(["Swamp"] * 3)
gi = new(g, 1, "Test Giant", "gy"); gd = new(g, 1, "Test Dragon", "gy")
be = new(g, 1, "Test Bear", "bf")
og = new(g, 0, "Test Ogre", "bf"); hb = new(g, 0, "Test Bear", "gy")
plan_run(g, S_("Test Living"), LD)
ck(gi["id"] in Z(g, "bf") and gd["id"] in Z(g, "bf") and be["id"] in Z(g, "gy") and og["id"] in H(g, "gy") and hb["id"] in H(g, "bf"),
   "Living Death: Friedhofskreaturen zurück, Kreaturen im Spiel geopfert (alle Spieler)")
code, g = setup(["Swamp"] * 3)
new(g, 1, "Test Bear", "gy")
new(g, 1, "Test Giant", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Living"), LD) is None, "Living Death: ohne Gewinn nicht gewirkt")
FC = "You may cast a spell with mana value 5 or less from your hand without paying its mana cost."
code, g = setup(["Forest"] * 3)
gx = new(g, 1, "Test Giant", "hand"); bx = new(g, 1, "Test Bear", "hand")
plan_run(g, S_("Test Free"), FC)
ck(bx["id"] in Z(g, "hand") and (gx["id"] in Z(g, "bf")) == (M.ot_mv(gx) <= 5), "Kostenlos wirken: teuerste passende Karte (Manawert bis 5)", M.ot_mv(gx))
code, g = setup(["Forest"] * 3)
new(g, 1, "Test Bear", "hand")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Free"), FC) is None, "Kostenlos wirken: nur kleine Karten auf der Hand, nicht gewirkt")

# ---- Version 123: Threaten / Word of Seizing, Leadership Vacuum, Aether Snap, Prophetic Bolt
code, g = setup(["Mountain"] * 3)
og = new(g, 0, "Test Ogre", "bf"); og["tap"] = True
plan_run(g, S_("Test Seizing"), "Untap target permanent and gain control of it until end of turn. It gains haste until end of turn.")
ck(og["id"] in Z(g, "bf") and not og["tap"] and og["o"] == 1 and og.get("own") == 0 and M.ot_bot_has(g, og, "Haste"),
   "Word of Seizing: Ogre gehört bis Zugende dem Computer, enttappt, mit Eile")
g["active"], g["phase"] = 0, "main2"
act(code, "pass")
ck(og["id"] in H(g, "bf") and og["o"] == 0 and og.get("own") is None, "Threaten: beim Aufräumen zurück zum Besitzer")
code, g = setup(["Mountain"] * 3)
g["phase"] = "main2"
new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Threaten"), "Untap target creature and gain control of it until end of turn. It gains haste until end of turn.") is None,
   "Threaten: nach dem Kampf nicht mehr gewirkt")
code, g = setup(["Island"] * 3)
kc = new(g, 0, "Test Knight", "bf"); kc["cmd"] = True
plan_run(g, S_("Test Vacuum"), "Target player returns each commander they control from the battlefield to the command zone." + chr(10) + "Draw a card.")
ck(kc["id"] in H(g, "cz"), "Leadership Vacuum: gegnerischer Commander in die Kommandozone")
code, g = setup(["Island"] * 3)
ck(M.ot_bot_fx_plan(g, 1, S_("Test Vacuum"), "Target player returns each commander they control from the battlefield to the command zone.") is None,
   "Leadership Vacuum: ohne gegnerischen Commander nicht gewirkt")
code, g = setup(["Swamp"] * 3)
for _ in range(4):
    t_ = new(g, 0, "Test Bear", "bf"); t_["tok"] = True
b1 = new(g, 1, "Test Bear", "bf"); b1["cnt"] = 2
plan_run(g, S_("Test Snap"), "Remove all counters from all permanents and exile all tokens.")
ck(not any(g["cards"].get(x, {}).get("tok") for x in H(g, "bf")) and len(H(g, "bf")) == 0 and b1["cnt"] == 0, "Aether Snap: Spielsteine weg, Marken entfernt")
code, g = setup(["Mountain"] * 3)
og = new(g, 0, "Test Ogre", "bf")
for nm_ in ("Test Bear", "Test Elf", "Test Ogre", "Test Giant"):
    new(g, 1, nm_, "lib")
h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Prophetic"), "Test Prophetic deals 4 damage to any target. Look at the top four cards of your library. Put one of those cards into your hand and the rest on the bottom of your library in any order.")
ck(len(Z(g, "hand")) == h0 + 1, "Prophetic Bolt: eine der vier Karten auf die Hand")

# ---- Version 122: Break Down, Damn, Desperate Ravings, Heal, Animist's Awakening, Commander's Insight, Call the Coppercoats, Benevolent Offering (Leben)
code, g = setup(["Forest"] * 2)
r0 = new(g, 0, "Test Ring", "bf")
plan_run(g, S_("Test Break"), "Destroy target artifact or enchantment. Create a Junk token.")
ck((g["seats"][1].get("bot_todo") or {}).get("target") == r0["id"] and any(g["cards"][x]["n"] == "Junk" for x in Z(g, "bf")),
   "Break Down: Artefakt als Ziel, Junk-Spielstein")
code, g = setup(["Swamp"] * 2)
new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Damn"), "Destroy target creature. A creature destroyed this way can't be regenerated.") is not None, "Damn: Regenerier-Satz übergangen")
code, g = setup(["Mountain"] * 3)
new(g, 1, "Test Bear", "hand"); new(g, 1, "Test Ogre", "hand")
h0 = len(Z(g, "hand"))
n0 = len(g["log"])
plan_run(g, S_("Test Ravings"), "Draw two cards, then discard a card at random.")
ck(len(Z(g, "hand")) == h0 + 1 and any("wirft zufällig" in l[2] for l in g["log"][n0:]), "Desperate Ravings: 2 ziehen, 1 zufällig abwerfen")
code, g = setup(["Plains"] * 3)
l0 = g["seats"][1]["life"]
plan_run(g, S_("Test Heal"), "Target player gains 10 life.")
ck(g["seats"][1]["life"] == l0 + 10, "Target player gains 10 life: Computer zielt auf sich")
code, g = setup(["Forest"] * 3)
lib = g["seats"][1]["z"]["lib"]
lc = new(g, 1, "Forest", "lib"); bc = new(g, 1, "Test Bear", "lib")
plan_run(g, S_("Test Awakening"), "Reveal the top 2 cards of your library. Put all land cards from among them onto the battlefield tapped and the rest on the bottom of your library in a random order.")
ck(lc["id"] in Z(g, "bf") and lc["tap"] and lib[0] == bc["id"], "Animist's Awakening: Land getappt ins Spiel, Rest unter die Bibliothek")
code, g = setup(["Island"] * 4)
k1 = new(g, 1, "Test Knight", "bf"); k1["cmd"] = True; k1["casts"] = 2
n0 = len(g["log"])
plan_run(g, S_("Test Insight"), "Target player draws 3 cards plus an additional card for each time they've cast a commander from the command zone this game.")
ck(any("Computer zieht 5 Karten" in l[2] for l in g["log"][n0:]), "Commander's Insight: 3 + 2 Commander-Wirkungen", [l[2] for l in g["log"][n0:]])
code, g = setup(["Plains"] * 4)
for _ in range(3):
    new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Coppercoats"), "Strive — This spell costs {1}{W} more to cast for each target beyond the first." + chr(10)
         + "Choose any number of target opponents. Create X 1/1 white Human Soldier creature tokens, where X is the number of creatures those opponents control.")
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["n"].startswith("Human Soldier")) == 3, "Call the Coppercoats: 3 Soldaten für 3 gegnerische Kreaturen")
code, g = setup(["Plains"] * 4)
for _ in range(4):
    new(g, 1, "Test Bear", "bf")
new(g, 0, "Test Ogre", "bf")
l1, l0 = g["seats"][1]["life"], g["seats"][0]["life"]
plan_run(g, S_("Test Offering"), "Choose an opponent. You gain 2 life for each creature you control and that player gains 2 life for each creature they control.")
ck(g["seats"][1]["life"] == l1 + 8 and g["seats"][0]["life"] == l0 + 2, "Benevolent Offering (Leben): 8 für den Computer, 2 für den Gegner")

# ---- Version 121: Glimmer of Genius, Ancient Excavation, Artifact/Aura Mutation, All Is Dust, Sylvan/Benevolent Offering
code, g = setup(["Island"] * 4)
ck(M.ot_bot_fx_plan(g, 1, S_("Test Glimmer"), "Scry 2, then draw two cards. You get {E}{E}.") is not None, "Glimmer of Genius: Energie-Satz übergangen")
code, g = setup(["Swamp"] * 4)
for _ in range(3):
    new(g, 1, "Test Bear", "hand")
n0 = len(g["log"])
plan_run(g, S_("Test Excavation"), "Draw cards equal to the number of cards in your hand, then discard a card for each card drawn this way.")
L = [l[2] for l in g["log"][n0:]]
ck(any("Computer zieht 3 Karten" in l for l in L) and len(Z(g, "hand")) == 3, "Ancient Excavation: 3 ziehen, 3 abwerfen", L)
code, g = setup(["Forest"] * 2)
r0 = new(g, 0, "Test Colossus", "bf")
plan_run(g, S_("Test Mutation"), "Destroy target artifact. It can't be regenerated. Create X 1/1 green Saproling creature tokens, where X is that artifact's mana value.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == r0["id"] and sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Saproling 1/1") == 4,
   "Artifact Mutation: Koloss als Ziel, 4 Saprolinge für den Computer", td)
code, g = setup(["Forest"] * 2)
ck(M.ot_bot_fx_plan(g, 1, S_("Test Mutation"), "Destroy target enchantment. Create X 1/1 green Saproling creature tokens, where X is that enchantment's mana value.") is None,
   "Aura Mutation ohne gegnerische Verzauberung: nicht wirken")
code, g = setup(["Island"] * 7)
c1 = new(g, 1, "Test Colossus", "bf")
for nme in ("Test Ogre", "Test Bear", "Test Elf", "Test Study"):
    new(g, 0, nme, "bf")
plan_run(g, S_("Test Dust"), "Each player sacrifices all permanents they control that are one or more colors.")
hn = [g["cards"][x]["n"] for x in H(g, "bf")]
ck(c1["id"] in Z(g, "bf") and not hn and any("opfert (4)" in l[2] for l in g["log"]), "All Is Dust: farblose Karten bleiben, farbige werden geopfert", hn)
code, g = setup(["Plains"] * 4)
plan_run(g, S_("Test Offering"), "Choose an opponent. You and that player each create three 1/1 white Spirit creature tokens with flying.")
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["n"].startswith("Spirit")) == 3 and sum(1 for x in H(g, "bf") if g["cards"][x]["n"].startswith("Spirit")) == 3,
   "Benevolent Offering: Computer und Gegner bekommen je drei Spirits")

# ---- Version 120: Shamanic Revelation, Decimate, Sevinne's Reclamation, Expressive Iteration, Tragic Arrogance, Lethal Scheme
code, g = setup(["Forest"] * 5)
new(g, 1, "Test Bear", "bf"); new(g, 1, "Test Elf", "bf")
nl = len(g["seats"][1]["z"]["lib"])
ck(M.ot_bot_fx_ok(g, 1, S_("Test Shaman"), "Draw a card for each creature you control." + chr(10)
                  + "Ferocious — You gain 4 life for each creature you control with power 4 or greater."),
   "Shamanic Revelation ohne Kreatur mit Stärke 4: Karten ziehen lohnt trotzdem")
code, g = setup(["Mountain"] * 4)
r0 = new(g, 0, "Test Ring", "bf"); b0 = new(g, 0, "Test Bear", "bf"); s0 = new(g, 0, "Test Study", "bf"); new(g, 0, "Forest", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Decimate"), "Destroy target artifact, target creature, target enchantment, and target land.") is not None,
   "Decimate: alle vier Ziele bei den Gegnern vorhanden")
plan_run(g, S_("Test Decimate"), "Destroy target artifact, target creature, target enchantment, and target land.")
td = g["seats"][1].get("bot_todo") or {}
ids = {td.get("target")} | set(td.get("rest") or [])
ck(len(ids) == 4 and {r0["id"], b0["id"], s0["id"]} <= ids, "Decimate: Artefakt, Kreatur, Verzauberung und Land als Ziele", td)
code, g = setup(["Mountain"] * 4)
new(g, 0, "Test Ring", "bf"); new(g, 0, "Test Bear", "bf"); new(g, 0, "Forest", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Decimate"), "Destroy target artifact, target creature, target enchantment, and target land.") is None,
   "Decimate ohne gegnerische Verzauberung: nicht wirken (Regel 601.2c)")
code, g = setup(["Plains"] * 3)
o1 = new(g, 1, "Test Colossus", "gy"); b1 = new(g, 1, "Test Bear", "gy")
plan_run(g, S_("Test Sevinne"), "Return target permanent card with mana value 3 or less from your graveyard to the battlefield. "
         "If this spell was cast from a graveyard, you may copy this spell and may choose a new target for the copy.")
ck(b1["id"] in Z(g, "bf") and o1["id"] in Z(g, "gy"), "Sevinne's Reclamation: nur Manawert 3 oder weniger (Bär, nicht Koloss)")
code, g = setup(["Island"] * 3)
l0 = len(g["seats"][1]["z"]["lib"]); h0 = len(Z(g, "hand"))
plan_run(g, S_("Test Iteration"), "Look at the top three cards of your library. Put one of them into your hand, put one of them on the bottom of your "
         "library, and exile one of them. You may play the exiled card this turn.")
ck(len(Z(g, "hand")) == h0 + 1 and len(g["seats"][1]["z"]["lib"]) == l0 - 2 and len(Z(g, "ex")) == 1,
   "Expressive Iteration: eine auf die Hand, eine unter die Bibliothek, eine ins Exil")
code, g = setup(["Swamp"] * 6)
new(g, 1, "Test Bear", "bf"); og1 = new(g, 1, "Test Ogre", "bf")
for nme in ("Test Ogre", "Test Bear", "Test Elf", "Test Ring", "Test Colossus", "Test Study"):
    new(g, 0, nme, "bf")
plan_run(g, S_("Test Arrogance"), "For each player, you choose from among the permanents that player controls an artifact, a creature, an enchantment, "
         "and a planeswalker. Then each player sacrifices all other nonland permanents they control.")
hn = sorted(g["cards"][x]["n"] for x in H(g, "bf") if not M.otland_type(g["cards"][x]["t"]))
zn = [g["cards"][x]["n"] for x in Z(g, "bf") if not M.otland_type(g["cards"][x]["t"])]
ck(zn == ["Test Ogre"] and "Test Study" in hn and len(hn) <= 3 and "Test Ogre" not in hn,
   "Tragic Arrogance: Computer behält seine beste Kreatur, Gegner behält die schwächsten", (zn, hn))
ck(any("opfert (" in l[2] for l in g["log"]), "Tragic Arrogance: Protokoll „opfert“")
code, g = setup(["Swamp"] * 3)
b0 = new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Scheme"), "Destroy target creature or planeswalker. Each creature that convoked this spell connives.") is not None,
   "Lethal Scheme: Einberufen-Satz wird übergangen")

# ---- Version 119: Massen-Rückkehr auf die Hand, Crippling Fear, Replication Technique, Clone Legion, Wake the Past, Open the Vaults,
#      Echoing Truth, One with the Machine, Circuitous Route
code, g = setup(["Island"] * 5)
b0 = new(g, 0, "Test Bear", "bf"); k0 = new(g, 0, "Test Knight", "bf"); k0["cmd"] = True
plan_run(g, S_("Test Evacuation"), "Return all creatures to their owners' hands.")
bw = g["seats"][1].get("bot_wipe") or {}
ck(bw.get("act") == "hand" and bw.get("what") == ["creature"], "Evacuation: alle Kreaturen zurück auf die Hand", bw)
with M.OT_LOCK:
    M.ot_wipe_do(g, 0, [b0["id"], k0["id"]], "hand", "Test Evacuation", "Mensch")
ck(b0["id"] in H(g, "hand") and k0["id"] in H(g, "hand"), "Rückkehr auf die Hand: auch der Commander geht auf die Hand (Regel 903.9a)")
code, g = setup(["Swamp"] * 4)
e1 = new(g, 1, "Test Elf", "bf"); new(g, 1, "Test Elf", "bf")
b0 = new(g, 0, "Test Bear", "bf"); col = new(g, 0, "Test Colossus", "bf")
plan_run(g, S_("Test Fear"), "Choose a creature type. Creatures that aren't of the chosen type get -3/-3 until end of turn.")
w_ = (g["seats"][1].get("bot_wipe") or {}).get("what") or []
ck(w_ and M.ot_wipe_hit(b0, w_, g) and not M.ot_wipe_hit(col, w_, g) and not M.ot_wipe_hit(e1, w_, g),
   "Crippling Fear: eigene Elfen bleiben, 2/2 stirbt, 4/4 übersteht -3/-3", w_)
code, g = setup(["Island"] * 4)
r1 = new(g, 1, "Test Ring", "bf")
plan_run(g, S_("Test Replication"), "Create a token that's a copy of target permanent you control.")
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Ring") == 2, "Replication Technique: Kopie einer eigenen bleibenden Karte")
code, g = setup(["Island"] * 6)
new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf"); new(g, 1, "Test Elf", "bf")
plan_run(g, S_("Test Legion"), "For each creature target player controls, create a token that's a copy of that creature.")
cp = sorted(g["cards"][x]["n"] for x in Z(g, "bf") if g["cards"][x]["tok"])
ck(cp == ["Test Bear", "Test Ogre"], "Clone Legion: Kopien der gegnerischen Kreaturen", cp)
code, g = setup(["Island"] * 3)
a1 = new(g, 1, "Test Ring", "gy"); a2 = new(g, 1, "Test Colossus", "gy")
plan_run(g, S_("Test Wake"), "Return all artifact cards from your graveyard to the battlefield. They gain haste until end of turn.")
ck(a1["id"] in Z(g, "bf") and a2["id"] in Z(g, "bf") and "Haste" in (a2.get("eot") or {}).get("kw", []), "Wake the Past: Artefakte zurück, Eile")
code, g = setup(["Island"] * 3)
new(g, 1, "Test Ring", "gy"); new(g, 1, "Test Colossus", "gy"); r0 = new(g, 0, "Test Ring", "gy")
plan_run(g, S_("Test Vaults"), "Return all artifact and enchantment cards from all graveyards to the battlefield under their owners' control.")
ck(r0["id"] in H(g, "bf") and sum(1 for x in Z(g, "bf") if "Artifact" in g["cards"][x]["t"]) == 2, "Open the Vaults: jeder bekommt seine Karten zurück")
code, g = setup(["Island"] * 3)
t1 = new(g, 0, "Test Ogre", "bf"); t2 = new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Echo"), "Return target nonland permanent and all other permanents with the same name as that permanent to their owners' hands.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("act") == "hand" and {td.get("target")} | set(td.get("rest") or []) == {t1["id"], t2["id"]}, "Echoing Truth: beide Oger zurück", td)
code, g = setup(["Island"] * 3)
ck(M.ot_bot_fx_plan(g, 1, S_("Test Machine"), "Draw cards equal to the greatest mana value among artifacts you control.") is None,
   "One with the Machine ohne Artefakte: nicht wirken")
new(g, 1, "Test Colossus", "bf")
n0 = len(g["log"])
plan_run(g, S_("Test Machine"), "Draw cards equal to the greatest mana value among artifacts you control.")
ck(any("Test Machine: Computer zieht 4 Karten." in l[2] for l in g["log"][n0:]), "One with the Machine: zieht 4 (Manawert des Koloss)")

# ---- Version 118: Organic Extinction, Mutilate, Reckless Spite, Grave Upheaval, Find, Bestial Menace, Leadership Vacuum,
#      Death by Dragons, Duneblast, Extract from Darkness
code, g = setup(["Plains"] * 9)
b0 = new(g, 0, "Test Bear", "bf"); col = new(g, 0, "Test Colossus", "bf"); new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Test Extinction"), "Destroy all nonartifact creatures.")
bw = g["seats"][1].get("bot_wipe") or {}
ck(bw.get("what") == ["creature_nonartifact"] and M.ot_wipe_hit(b0, bw["what"], g) and not M.ot_wipe_hit(col, bw["what"], g),
   "Organic Extinction: Artefaktkreaturen bleiben", bw)
code, g = setup(["Swamp"] * 3)
new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Mutilate"), "All creatures get -1/-1 until end of turn for each Swamp you control.")
ck((g["seats"][1].get("bot_wipe") or {}).get("what") == ["t3"], "Mutilate: -3/-3 bei drei Sümpfen", g["seats"][1].get("bot_wipe"))
code, g = setup(["Swamp"] * 4)
b0 = new(g, 0, "Test Bear", "bf"); o0 = new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Elf", "bf")
g["cards"][b0["id"]]["m"] = "{1}{B}"
plan_run(g, S_("Test Spite"), "Destroy two target nonblack creatures. You lose 5 life.")
td = g["seats"][1].get("bot_todo") or {}
ids = [td.get("target")] + list(td.get("rest") or [])
ck(b0["id"] not in ids and o0["id"] in ids and len(ids) == 2 and g["seats"][1]["life"] == 35, "Reckless Spite: zwei nicht-schwarze Kreaturen, 5 Leben", (ids, g["seats"][1]["life"]))
code, g = setup(["Swamp"] * 3)
og = new(g, 1, "Test Ogre", "gy")
plan_run(g, S_("Test Upheaval"), "Put target creature card from a graveyard onto the battlefield under your control. It gains haste.")
ck(og["id"] in Z(g, "bf"), "Grave Upheaval: Kreatur aus dem Friedhof ins Spiel")
code, g = setup(["Swamp"] * 5)
for x in list(g["seats"][1]["z"]["gy"]) + list(g["seats"][0]["z"]["gy"]):
    g["cards"][x]["t"] = "Instant"
ck(M.ot_bot_fx_plan(g, 1, S_("Test Beacon"), "Put target artifact or creature card from a graveyard onto the battlefield under your control.") is None,
   "Beacon of Unrest ohne Ziel in irgendeinem Friedhof: nicht wirken (Regel 601.2c)")
og0 = new(g, 0, "Test Ogre", "gy")
plan_run(g, S_("Test Beacon"), "Put target artifact or creature card from a graveyard onto the battlefield under your control.")
ck(og0["id"] in Z(g, "bf") and og0["o"] == 1, "Beacon of Unrest: Oger aus dem gegnerischen Friedhof unter eigene Kontrolle")
with M.OT_LOCK:
    M.ot_move(g, 1, og0, "bf", "gy")
ck(og0["id"] in H(g, "gy") and og0["o"] == 0 and og0["id"] not in Z(g, "gy"), "Gestohlene Kreatur stirbt: sie kommt in den Friedhof ihres Besitzers (Regel 400.3)")
code, g = setup(["Swamp"] * 3)
o1 = new(g, 1, "Test Ogre", "gy"); b1 = new(g, 1, "Test Bear", "gy")
plan_run(g, S_("Test Find"), "Return up to two target creature cards from your graveyard to your hand.")
ck(o1["id"] in Z(g, "hand") and b1["id"] in Z(g, "hand"), "Find: zwei Kreaturenkarten auf die Hand")
code, g = setup(["Forest"] * 5)
plan_run(g, S_("Test Menace"), "Create a 1/1 green Snake creature token, a 2/2 green Wolf creature token, and a 3/3 green Elephant creature token.")
ns = sorted(g["cards"][x]["n"] for x in Z(g, "bf") if g["cards"][x]["tok"])
ck(ns == ["Elephant 3/3", "Snake 1/1", "Wolf 2/2"], "Bestial Menace: drei verschiedene Spielsteine", ns)
code, g = setup(["Island"] * 3)
ck(M.ot_bot_fx_plan(g, 1, S_("Test Vacuum"), "Target player returns each commander they control from the battlefield to the command zone. Draw a card.") is None,
   "Leadership Vacuum ohne gegnerischen Commander im Spiel: nicht wirken")
k0 = new(g, 0, "Test Knight", "bf"); k0["cmd"] = True
plan_run(g, S_("Test Vacuum"), "Target player returns each commander they control from the battlefield to the command zone. Draw a card.")
ck(k0["id"] in H(g, "cz"), "Leadership Vacuum: gegnerischer Commander in die Kommandozone")
code, g = setup(["Mountain"] * 6)
plan_run(g, S_("Test Dragons"), "Each player other than target player creates a 5/5 red Dragon creature token with flying.")
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Dragon 5/5") == 1 and not any(g["cards"][x]["n"] == "Dragon 5/5" for x in H(g, "bf")),
   "Death by Dragons: Drache nur für den Computer")
code, g = setup(["Plains"] * 7)
o1 = new(g, 1, "Test Ogre", "bf"); e1 = new(g, 1, "Test Elf", "bf")
for _ in range(3):
    new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Test Duneblast"), "Choose up to one creature. Destroy the rest.")
bw = g["seats"][1].get("bot_wipe") or {}
ck(bw.get("what") == ["creature"] and bw.get("skip") == [o1["id"]], "Duneblast: der eigene Oger bleibt verschont", bw)
code, g = setup(["Swamp"] * 3)
og0 = new(g, 0, "Test Ogre", "gy")
for x in list(g["seats"][0]["z"]["lib"]) + list(g["seats"][1]["z"]["lib"]):
    pass
plan_run(g, S_("Test Extract"), "Each player mills two cards. Then you put a creature card from a graveyard onto the battlefield under your control.")
got = [g["cards"][x] for x in Z(g, "bf") if "Creature" in g["cards"][x]["t"]]
ck(len(got) == 1 and got[0]["o"] == 1, "Extract from Darkness: eine Kreatur aus einem Friedhof unter eigene Kontrolle", [x["n"] for x in got])

# ---- Version 117: Lavalanche, Pest Infestation, Ezuri's Predation
code, g = setup(["Mountain"] * 5)
b0 = new(g, 0, "Test Bear", "bf"); o0 = new(g, 0, "Test Ogre", "bf")
plan_run(g, {"n": "Test Lava", "id": "0", "t": "Sorcery", "m": "{X}{B}{R}{G}", "xv": 2},
         "Test Lava deals X damage to target player or planeswalker and each creature that player or that planeswalker's controller controls.")
bw = g["seats"][1].get("bot_wipe") or {}
ck(g["seats"][0]["life"] == 38 and bw.get("only") == 0 and bw.get("what") == ["t2"] and M.ot_wipe_hit(b0, bw["what"], g) and not M.ot_wipe_hit(o0, bw["what"], g),
   "Lavalanche: 2 Schaden am Gegner und an seinen Kreaturen", bw)
code, g = setup(["Swamp"] * 4)
r0 = new(g, 0, "Test Ring", "bf")
plan_run(g, {"n": "Test Pests", "id": "0", "t": "Sorcery", "m": "{X}{B}{G}", "xv": 2},
         'Destroy up to X target artifacts and/or enchantments. Create twice X 1/1 black and green Pest creature tokens with "When this token dies, you gain 1 life."')
pe = [x for x in Z(g, "bf") if g["cards"][x]["n"] == "Pest 1/1"]
ck((g["seats"][1].get("bot_todo") or {}).get("target") == r0["id"] and len(pe) == 4
   and "When this token dies, you gain 1 life." in M.ot_botx(g, ["Pest 1/1"])["Pest 1/1"].get("text", ""),
   "Pest Infestation: Artefakt zerstören, vier Pests mit Lebensgewinn beim Sterben")
code, g = setup(["Forest"] * 6)
b0 = new(g, 0, "Test Bear", "bf"); col = new(g, 0, "Test Colossus", "bf")
txt = M.ot_fx_counting(g, 1, S_("Test Predation"), "For each creature your opponents control, create a 4/4 green Phyrexian Beast creature token. Each of those tokens fights a different one of those creatures.")
plan_run(g, S_("Test Predation"), txt)
be = [x for x in Z(g, "bf") if g["cards"][x]["n"] == "Phyrexian Beast 4/4"]
ck(b0["id"] in H(g, "gy") and col["id"] in H(g, "bf") and len(be) == 1,
   "Ezuri's Predation: Bär stirbt, Koloss (unzerstörbar) bleibt, ein Biest überlebt", (len(be), col["id"] in H(g, "bf")))

# ---- Version 116: Curse of the Swine, Dispatch, Phyrexian Rebirth, Victimize, Black Sun's Zenith
code, g = setup(["Island"] * 4)
b0 = new(g, 0, "Test Bear", "bf"); o0 = new(g, 0, "Test Ogre", "bf")
plan_run(g, {"n": "Test Swine", "id": "0", "t": "Sorcery", "m": "{X}{U}", "xv": 2},
         "Exile X target creatures. For each creature exiled this way, its controller creates a 2/2 green Boar creature token.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("act") == "exile" and {td.get("target")} | set(td.get("rest") or []) == {b0["id"], o0["id"]}
   and sum(1 for x in H(g, "bf") if g["cards"][x]["n"] == "Boar 2/2") == 2, "Curse of the Swine: zwei Ziele, zwei Eber für den Gegner", td)
DISP = "Tap target creature. Metalcraft — If you control three or more artifacts, exile that creature."
code, g = setup(["Plains"])
new(g, 0, "Test Ogre", "bf")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Dispatch"), DISP) is None, "Dispatch ohne Metalcraft: nicht wirken")
for _ in range(3):
    new(g, 1, "Test Ring", "bf")
plan_run(g, S_("Test Dispatch"), DISP)
ck((g["seats"][1].get("bot_todo") or {}).get("act") == "exile", "Dispatch mit drei Artefakten: verbannen")
code, g = setup(["Swamp"] * 6)
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Ogre", "bf"); new(g, 1, "Test Elf", "bf")
plan_run(g, S_("Test Rebirth"), "Destroy all creatures, then create an X/X colorless Phyrexian Horror artifact creature token, where X is the number of creatures destroyed this way.")
hz = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["n"].startswith("Phyrexian Horror")]
bw = g["seats"][1].get("bot_wipe") or {}
ck(len(hz) == 1 and hz[0]["n"] == "Phyrexian Horror 3/3" and hz[0]["id"] in (bw.get("skip") or []), "Phyrexian Rebirth: 3/3-Horror, übersteht die eigene Massenentfernung", (hz and hz[0]["n"], bw))
code, g = setup(["Swamp"] * 3)
el = new(g, 1, "Test Elf", "bf"); og1 = new(g, 1, "Test Ogre", "gy"); og2 = new(g, 1, "Test Ogre", "gy")
plan_run(g, S_("Test Victimize"), "Choose two target creature cards in your graveyard. Sacrifice a creature. If you do, return the chosen cards to the battlefield tapped.")
ck(el["id"] in Z(g, "gy") and og1["id"] in Z(g, "bf") and og2["id"] in Z(g, "bf") and og1["tap"] and og2["tap"], "Victimize: Elf opfern, zwei Oger getappt zurück")
code, g = setup(["Swamp"] * 3)
new(g, 1, "Test Elf", "bf"); new(g, 1, "Test Ogre", "gy")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Victimize"), "Choose two target creature cards in your graveyard. Sacrifice a creature. If you do, return the chosen cards to the battlefield tapped.") is None,
   "Victimize mit nur einer Kreaturenkarte im Friedhof: nicht wirken")
code, g = setup(["Swamp"] * 5)
b0 = new(g, 0, "Test Bear", "bf"); col = new(g, 0, "Test Colossus", "bf")
plan_run(g, {"n": "Test Zenith", "id": "0", "t": "Sorcery", "m": "{X}{B}{B}", "xv": 2},
         "Put X -1/-1 counters on each creature. Shuffle Test Zenith into its owner's library.")
bw = g["seats"][1].get("bot_wipe") or {}
ck(M.ot_wipe_hit(b0, bw.get("what") or [], g) and col.get("cnt") == -2 and col["id"] in (bw.get("skip") or []) and M.ot_bot_pt(g, col)[1] == 2,
   "Black Sun's Zenith: 2/2 stirbt, 4/4 behält zwei -1/-1-Marken", (bw, col.get("cnt")))

# ---- Version 115: Toxic Deluge, Culling Ritual, Chandra's Ignition, Kindred Dominance, Dread Summons, Cut a Deal, Fractured Identity, Windfall
code, g = setup(["Swamp"] * 3)
new(g, 0, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf")
new(g, 1, "Test Deluge", "hand")
L = run(g, code)
ck(any("Computer wählt für Test Deluge X = 3 und zahlt 3 Leben (Zusatzkosten), Leben 37." in l for l in L),
   "Toxic Deluge: X = Widerstandskraft der stärksten gegnerischen Kreatur, Leben beim Wirken bezahlt", L)
code, g = setup(["Swamp"] * 3)
e0 = new(g, 0, "Test Elf", "bf"); r0 = new(g, 0, "Test Ring", "bf"); o0 = new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Test Culling"), "Destroy each nonland permanent with mana value 2 or less. Add {B} or {G} for each permanent destroyed this way.")
w_ = (g["seats"][1].get("bot_wipe") or {}).get("what") or []
ck(w_ == ["pmvle2"] and M.ot_wipe_hit(e0, w_, g) and M.ot_wipe_hit(r0, w_, g) and not M.ot_wipe_hit(o0, w_, g),
   "Culling Ritual: bleibende Karten außer Ländern mit Manawert 2 oder weniger", w_)
code, g = setup(["Mountain"] * 3)
o1 = new(g, 1, "Test Ogre", "bf"); new(g, 1, "Test Elf", "bf"); new(g, 0, "Test Bear", "bf")
plan_run(g, S_("Test Ignition"), "Target creature you control deals damage equal to its power to each other creature and each opponent.")
bw = g["seats"][1].get("bot_wipe") or {}
ck(g["seats"][0]["life"] == 37 and bw.get("what") == ["t3"] and bw.get("skip") == [o1["id"]],
   "Chandra's Ignition: stärkste eigene Kreatur, Schaden an allen anderen und am Gegner", bw)
code, g = setup(["Plains"] * 4)
new(g, 1, "Test Elf", "bf"); new(g, 1, "Test Elf", "bf"); og0 = new(g, 0, "Test Ogre", "bf")
plan_run(g, S_("Test Dominance"), "Choose a creature type. Destroy all creatures that aren't of the chosen type.")
w_ = (g["seats"][1].get("bot_wipe") or {}).get("what") or []
ck(w_ and w_[0].startswith("nt_") and M.ot_wipe_hit(og0, w_, g), "Kindred Dominance: eigener Kreaturentyp bleibt", w_)
code, g = setup(["Swamp"] * 5)
cre0 = sum(1 for k in (0, 1) for x in g["seats"][k]["z"]["gy"] if "Creature" in g["cards"][x]["t"])
n0 = len(g["log"])
plan_run(g, {"n": "Test Summons", "id": "0", "t": "Sorcery", "m": "{X}{B}{B}", "xv": 3},
         "Each player mills X cards. For each creature card put into a graveyard this way, you create a tapped 2/2 black Zombie creature token.")
cre1 = sum(1 for k in (0, 1) for x in g["seats"][k]["z"]["gy"] if "Creature" in g["cards"][x]["t"])
zt = sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Zombie 2/2")
ck(zt == cre1 - cre0, "Dread Summons: ein Zombie je gemillter Kreaturenkarte", (zt, cre1 - cre0))
code, g = setup(["Island"] * 4)
h0, h1 = len(H(g, "hand")), len(Z(g, "hand"))
plan_run(g, S_("Test Deal"), "Each opponent draws a card, then you draw a card for each opponent who drew a card this way.")
ck(len(H(g, "hand")) == h0 + 1 and len(Z(g, "hand")) == h1 + 1, "Cut a Deal: Gegner zieht 1, Computer zieht 1 je Gegner")
code, g = setup(["Island"] * 5)
col = new(g, 0, "Test Colossus", "bf")
plan_run(g, S_("Test Fracture"), "Exile target nonland permanent. Each player other than its controller creates a token that's a copy of it.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("target") == col["id"] and td.get("act") == "exile"
   and sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Colossus" and g["cards"][x]["tok"]) == 1,
   "Fractured Identity: Computer erhält die Kopie, das Original kommt ins Exil", td)
code, g = setup(["Island"] * 5)
for x in list(Z(g, "hand")):
    M.ot_move(g, 1, g["cards"][x], "hand", "gy")
while len(H(g, "hand")) < 5:
    M.ot_draw(g, 0, 1)
hn = len(H(g, "hand"))
plan_run(g, S_("Test Windfall"), "Each player discards their hand, then draws cards equal to the greatest number of cards a player discarded this way.")
ck(len(Z(g, "hand")) == hn and len(H(g, "hand")) == hn, "Windfall: beide ziehen so viele, wie die größte abgeworfene Hand", (len(Z(g, "hand")), hn))

# ---- Version 114: Affinity, mehrere Arten, Fumigate, Deadly Tempest, Crackling Doom, Terrain, Compulsive Research, Storm Herd …
code, g = setup(["Island"])
new(g, 1, "Test Ring", "bf"); new(g, 1, "Test Ring", "bf")
new(g, 1, "Test Thoughtcast", "hand")
L = run(g, code)
ck(any("Computer wirkt Test Thoughtcast" in l for l in L) and any("Test Thoughtcast: Computer zieht 2 Karten." in l for l in L),
   "Affinity for artifacts: zwei Artefakte senken die Kosten um {2}", L)
code, g = setup(["Plains"] * 6)
plan_run(g, S_("Test Vengeance"), "Destroy all artifacts, creatures, and enchantments.")
ck((g["seats"][1].get("bot_wipe") or {}).get("what") == ["artifact", "creature", "enchantment"], "Akroma's Vengeance: drei Arten", g["seats"][1].get("bot_wipe"))
code, g = setup(["Plains"] * 4)
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Ogre", "bf"); new(g, 1, "Test Elf", "bf")
plan_run(g, S_("Test Fumigate"), "Destroy all creatures. You gain 1 life for each creature destroyed this way.")
ck(g["seats"][1]["life"] == 43 and g["seats"][0]["life"] == 40, "Fumigate: 1 Leben je zerstörte Kreatur", g["seats"][1]["life"])
code, g = setup(["Swamp"] * 4)
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Ogre", "bf"); new(g, 1, "Test Elf", "bf")
plan_run(g, S_("Test Tempest"), "Destroy all creatures. Each player loses life equal to the number of creatures they controlled that were destroyed this way.")
ck(g["seats"][0]["life"] == 38 and g["seats"][1]["life"] == 39, "Deadly Tempest: jeder verliert je eigene zerstörte Kreatur", (g["seats"][0]["life"], g["seats"][1]["life"]))
code, g = setup(["Mountain"] * 3)
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Ogre", "bf")
n0 = len(g["log"])
plan_run(g, S_("Test Doom"), "Test Doom deals 2 damage to each opponent. Each opponent sacrifices a creature with the greatest power among creatures that player controls.")
L = [l[2] for l in g["log"][n0:]]
ck(g["seats"][0]["life"] == 38 and any("opfert Test Ogre (größte Stärke, Regel 701.21a)" in l for l in L), "Crackling Doom: 2 Schaden, stärkste Kreatur opfern", L)
code, g = setup(["Mountain"] * 3)
for _ in range(3):
    new(g, 0, "Forest", "bf")
plan_run(g, S_("Test Terrain"), "Test Terrain deals damage to each opponent equal to the number of lands that player controls.")
ck(g["seats"][0]["life"] == 37, "Treacherous Terrain: Schaden je Land", g["seats"][0]["life"])
code, g = setup(["Island"] * 4)
fo = new(g, 1, "Forest", "hand")
n0 = len(g["log"])
plan_run(g, S_("Test Research"), "Target player draws three cards. Then that player discards two cards unless they discard a land card.")
L = [l[2] for l in g["log"][n0:]]
dz = [l for l in L if l.startswith("Test Research: Computer wirft")]
ck(any("Test Research: Computer zieht 3 Karten." in l for l in L) and len(dz) == 1 and "Land" in INFO[dz[0][len("Test Research: Computer wirft "):-4]][1],
   "Compulsive Research: zieht 3, wirft nur ein Land ab", L)
code, g = setup(["Plains"] * 5)
g["seats"][1]["life"] = 7
plan_run(g, S_("Test Herd"), "Create X 1/1 white Pegasus creature tokens with flying, where X is your life total.")
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Pegasus 1/1") == 7, "Storm Herd: so viele Pegasi wie Lebenspunkte")
code, g = setup(["Forest"] * 2)
og = new(g, 1, "Test Ogre", "gy")
n0 = len(g["log"])
plan_run(g, S_("Test Grapple"), "Mill three cards, then you may return a creature or land card from your graveyard to your hand.")
L = [l[2] for l in g["log"][n0:]]
gr = [l[len("Test Grapple: Computer nimmt "):-len(" aus dem Friedhof auf die Hand.")] for l in L if l.startswith("Test Grapple: Computer nimmt ")]
ck(len(gr) == 1 and any(k in INFO[gr[0]][1] for k in ("Creature", "Land")), "Grapple with the Past: Kreatur oder Land zurück auf die Hand", L)
code, g = setup(["Swamp"])
og = new(g, 1, "Test Ogre", "gy")
plan_run(g, S_("Test Reanimate"), "Put target creature card from a graveyard onto the battlefield under your control. You lose life equal to that card's mana value.")
ck(og["id"] in Z(g, "bf") and g["seats"][1]["life"] == 37, "Reanimate: Kreatur zurück, Lebensverlust in Höhe des Manawerts", g["seats"][1]["life"])
code, g = setup(["Swamp"])
g["seats"][1]["life"] = 12
new(g, 1, "Test Ogre", "gy")
ck(M.ot_bot_fx_plan(g, 1, S_("Test Reanimate"), "Put target creature card from a graveyard onto the battlefield under your control. You lose life equal to that card's mana value.") is None,
   "Reanimate bei 12 Leben und Manawert 3: nicht wirken")
code, g = setup(["Forest"] * 4)
o1 = new(g, 1, "Test Ogre", "bf"); b1 = new(g, 1, "Test Bear", "bf")
plan_run(g, S_("Test Stampede"), "Until end of turn, creatures you control gain trample and get +X/+X, where X is the greatest power among creatures you control.")
ck((b1.get("eot") or {}).get("p") == 3 and "Trample" in b1["eot"]["kw"], "Overwhelming Stampede: +3/+3 und Trample nach größter Stärke", b1.get("eot"))

# ---- Version 113: Earthquake, Decree of Pain, Decimate, Kopie-Spielstein, Inspiring Call
code, g = setup(["Mountain"] * 3)
qb = new(g, 0, "Test Bear", "bf"); qo = new(g, 0, "Test Ogre", "bf")
st_ = plan_run(g, {"n": "Test Quake", "id": "0", "t": "Sorcery", "m": "{X}{R}", "xv": 2},
               "Test Quake deals X damage to each creature without flying and each player.")
ck(st_ and g["seats"][1]["bot_wipe"]["what"] == ["f2"] and g["seats"][0]["life"] == 38 and g["seats"][1]["life"] == 38,
   "Earthquake mit X = 2: Kreaturen ohne Flugfähigkeit, 2 Schaden an jedem Spieler", (g["seats"][1].get("bot_wipe"), g["seats"][0]["life"]))
ck(M.ot_wipe_hit(qb, ["f2"], g) and not M.ot_wipe_hit(qo, ["f2"], g),
   "Earthquake trifft Widerstandskraft 2, nicht 3")
code, g = setup(["Swamp"] * 6)
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Colossus", "bf"); new(g, 1, "Test Elf", "bf")
h1 = len(Z(g, "hand"))
plan_run(g, {"n": "Test Decree", "id": "0", "t": "Sorcery", "m": "{6}{B}{B}"},
         "Destroy all creatures. They can't be regenerated. Draw a card for each creature destroyed this way.")
ck(len(Z(g, "hand")) == h1 + 2, "Decree of Pain: je zerstörte Kreatur eine Karte, Unzerstörbares zählt nicht", (len(Z(g, "hand")), h1))
code, g = setup(["Mountain"] * 4)
for n in ("Test Ring", "Test Bear", "Test Study", "Forest"):
    new(g, 0, n, "bf")
plan_run(g, {"n": "Test Decimate", "id": "0", "t": "Sorcery", "m": "{2}{R}{G}"},
         "Destroy target artifact, target creature, target enchantment, and target land.")
td = g["seats"][1].get("bot_todo") or {}
ck(td.get("act") == "destroy" and len(td.get("rest") or []) == 3, "Decimate: vier Ziele nacheinander", td)
code, g = setup(["Mountain"] * 4)
for n in ("Test Ring", "Test Bear", "Forest"):
    new(g, 0, n, "bf")
ck(M.ot_bot_fx_plan(g, 1, {"n": "Test Decimate", "id": "0", "t": "Sorcery", "m": ""},
                    "Destroy target artifact, target creature, target enchantment, and target land.") is None,
   "Decimate ohne gegnerische Verzauberung: nicht wirken")
code, g = setup(["Island"] * 5)
new(g, 1, "Test Bear", "bf"); new(g, 0, "Test Colossus", "bf")
n0 = len(g["log"])
plan_run(g, {"n": "Test Rite", "id": "0", "t": "Sorcery", "m": "{2}{U}{U}"}, "Create a token that's a copy of target creature.")
L = [l[2] for l in g["log"][n0:]]
ck(any("erzeugt einen Spielstein als Kopie von Test Colossus von Mensch (Regel 707.2)." in l for l in L)
   and sum(1 for x in Z(g, "bf") if g["cards"][x]["n"] == "Test Colossus" and g["cards"][x]["tok"]) == 1,
   "Rite of Replication: Kopie der stärksten Kreatur", L)
code, g = setup(["Forest"] * 3)
b1 = new(g, 1, "Test Bear", "bf"); b1["cnt"] = 1
e1 = new(g, 1, "Test Elf", "bf")
h1 = len(Z(g, "hand"))
plan_run(g, {"n": "Test Call", "id": "0", "t": "Sorcery", "m": "{3}{G}"},
         "Draw a card for each creature you control with a +1/+1 counter on it. Those creatures gain indestructible until end of turn.")
ck(len(Z(g, "hand")) == h1 + 1 and "Indestructible" in (b1.get("eot") or {}).get("kw", []) and not e1.get("eot"),
   "Inspiring Call: eine Karte, nur die Kreatur mit Marke wird unzerstörbar", (b1.get("eot"), e1.get("eot")))

# ---- Version 112: Time Wipe, Addendum, Unzerstörbar
code, g = setup(["Plains"] * 4)
bb = new(g, 1, "Test Bear", "bf")
for n in ("Test Ogre", "Test Elf", "Test Bear"):
    new(g, 0, n, "bf")
new(g, 1, "Test Timewipe", "hand")
L = run(g, code)
ck(any("Test Timewipe: Computer nimmt Test Bear auf die Hand zurück." in l for l in L) and bb["id"] in Z(g, "hand"),
   "Time Wipe: eigene Kreatur zuerst auf die Hand, dann Massenentfernung", L)
code, g = setup(["Plains"] * 3)
b1 = new(g, 1, "Test Bear", "bf")
fx = {"n": "Test Formation", "id": "0", "t": "Sorcery", "m": "{2}{W}"}
txt = "Creatures you control gain indestructible until end of turn. Addendum — If you cast this spell during your main phase, put a +1/+1 counter on each of those creatures and they gain vigilance until end of turn."
with M.OT_LOCK:
    for f in M.ot_bot_fx_plan(g, 1, fx, txt) or []:
        f()
ck(b1.get("cnt") == 1 and "Vigilance" in (b1.get("eot") or {}).get("kw", []) and "Indestructible" in b1["eot"]["kw"],
   "Addendum in der eigenen Hauptphase: Marke und Wachsamkeit", b1)
g["phase"] = "combat"
b2 = new(g, 1, "Test Elf", "bf")
with M.OT_LOCK:
    for f in M.ot_bot_fx_plan(g, 1, fx, txt) or []:
        f()
ck(not b2.get("cnt"), "Addendum außerhalb der Hauptphase: keine Marke", b2)
code, g = setup(["Plains"] * 4)
col = new(g, 0, "Test Colossus", "bf")
og = new(g, 0, "Test Ogre", "bf")
new(g, 1, "Test Wrath", "hand")
L = run(g, code)
ck(any("Test Colossus von " in l and "ist unzerstörbar und bleibt liegen (Regel 702.12b)." in l for l in L) and col["id"] in H(g, "bf"),
   "Massenentfernung des Computers: Unzerstörbares bleibt liegen", L)

# ---- Version 111: Gegner werfen ab, Zählung „this way“, Thirst for Knowledge
code, g = setup(["Swamp"] * 4)
new(g, 1, "Test Syphon", "hand")
h0 = len(H(g, "hand"))
L = run(g, code)
ck(any("eigener Wahl ab (Regel 701.9a)" in l for l in L) and any("Test Syphon: Computer zieht 1 Karte." in l for l in L) if h0 else True,
   "Syphon Mind: Gegner wirft ab, Computer zieht je abgeworfene Karte", L)
code, g = setup(["Swamp"] * 5)
new(g, 0, "Test Bear", "bf")
new(g, 1, "Test Flesh", "hand")
L = run(g, code)
ck(any("opfert eine Kreatur eigener Wahl" in l for l in L) and any("Test Flesh: Computer erzeugt 1 × Token Zombie 2/2." in l for l in L),
   "Syphon Flesh: Edikt, ein Zombie je geopferte Kreatur", L)
code, g = setup(["Swamp"] * 5)
new(g, 1, "Test Flesh", "hand")
L = run(g, code)
ck(not any("Test Flesh" in l for l in L), "Syphon Flesh ohne gegnerische Kreaturen: nicht gewirkt", L)
code, g = setup(["Island"] * 3)
new(g, 1, "Test Thirst", "hand")
rg = new(g, 1, "Test Ring", "hand")
L = run(g, code)
ck(any("Test Thirst: Computer zieht 3 Karten." in l for l in L) and rg["id"] in Z(g, "gy")
   and sum(1 for l in L if l.startswith("Test Thirst: Computer wirft")) == 1, "Thirst for Knowledge: wirft nur das Artefakt ab", L)
code, g = setup(["Island"] * 3)
new(g, 1, "Test Thirst", "hand")
L = run(g, code)
dz = [l[len("Test Thirst: Computer wirft "):-len(" ab.")] for l in L if l.startswith("Test Thirst: Computer wirft")]
ck(len(dz) == 2 or (len(dz) == 1 and "Artifact" in INFO[dz[0]][1]),
   "Thirst for Knowledge ohne Artefakt auf der Hand: zwei Karten abwerfen (oder ein gezogenes Artefakt)", L)

# ---- Version 110: Zauber mit X in den Kosten (Regel 107.3a, 601.2b)
code, g = setup(["Island"] * 5)
st = new(g, 1, "Test Stroke", "hand")
L = run(g, code)
ck(any("Computer wählt für Test Stroke X = 4 (Regel 107.3a)." in l for l in L) and any("Test Stroke: Computer zieht 4 Karten." in l for l in L)
   and all(g["cards"][x]["tap"] for x in Z(g, "bf") if "Land" in g["cards"][x]["t"]), "Stroke of Genius: größtes bezahlbares X, alle Länder getappt", L)
code, g = setup(["Plains"] * 5)
zn = new(g, 1, "Test Zenith", "hand")
L = run(g, code)
ck(any("Test Zenith: Computer erzeugt 2 × Token" in l for l in L) and zn["id"] in Z(g, "lib"),
   "White Sun's Zenith: X = 2 Katzen, Karte zurück in die Bibliothek", L)
code, g = setup(["Swamp"] * 10)
g["seats"][1]["life"] = 15
new(g, 1, "Test Pact", "hand")
L = run(g, code)
ck(any("Computer wählt für Test Pact X = 5" in l for l in L) and g["seats"][1]["life"] == 10,
   "Damnable Pact: X so, dass 10 Leben übrig bleiben", L)
code, g = setup(["Swamp"] * 10)
g["seats"][1]["life"] = 10
pc = new(g, 1, "Test Pact", "hand")
run(g, code)
ck(pc["id"] in Z(g, "hand"), "Damnable Pact mit 10 Leben: nicht gewirkt")
code, g = setup(["Plains"] * 4)
new(g, 1, "Test Coup", "hand")
L = run(g, code)
ck(any("Test Coup: Computer erzeugt 2 × Token" in l for l in L) and not any("Massenentfernung" in l for l in L),
   "Martial Coup mit X = 2: nur Spielsteine, keine Massenentfernung", L)

# ---- Version 109: Chaos Warp, Ponder, je Gegner ein Ziel, Kreaturen außer Spielsteinen, Fuse, Auslöser-Absatz, sechs Ziele
code, g = setup(["Mountain"] * 3)
og = new(g, 0, "Test Ogre", "bf")
new(g, 1, "Test Warp", "hand")
L = run(g, code)
ck(any("Test Ogre von Mensch mit Test Warp: in die Bibliothek mischen, dann oberste Karte aufdecken; eine bleibende Karte kommt ins Spiel." in l for l in L),
   "Chaos Warp: Ziel gewählt, der Besitzer führt es selbst aus", L)
code, g = setup(["Island"])
top = [new(g, 1, "Test Bear", "lib") for _ in range(3)]
new(g, 1, "Test Ponder", "hand")
L = run(g, code)
ck(any("Test Ponder: Computer sieht sich die obersten 3 Karten der Bibliothek an und lässt sie oben." in l for l in L)
   and any("Test Ponder: Computer zieht 1 Karte." in l for l in L) and not any("mischt" in l for l in L), "Ponder: ansehen, nicht mischen, eine Karte ziehen", L)
code, g = setup(["Swamp"] * 3 + ["Forest"] * 2)
og = new(g, 0, "Test Ogre", "bf"); be = new(g, 0, "Test Bear", "bf")
new(g, 1, "Test Judgment", "hand")
L = run(g, code)
ck(og["id"] in H(g, "gy") and be["id"] in H(g, "bf"), "Windgrace's Judgment: je Gegner das gefährlichste Ziel", L)
code, g = setup(["Plains"] * 6)
og = new(g, 0, "Test Ogre", "bf"); bb = new(g, 0, "Test Bear", "bf"); bc = new(g, 0, "Test Brute", "bf")
tk = new(g, 1, "Test Bear", "bf"); tk["tok"] = True
new(g, 1, "Test Reckoning", "hand")
L = run(g, code)
ck(og["id"] in H(g, "gy") and tk["id"] in Z(g, "bf"), "Hour of Reckoning: Spielsteine bleiben", L)
code, g = setup(["Mountain"] * 2)
new(g, 0, "Test Golem", "bf")
w = new(g, 1, "Test Wear", "hand")
L = run(g, code)
ck(w["id"] not in Z(g, "hand") and any(l.startswith("Test Wear") or "Test Wear" in l for l in L), "Fuse-Zeile wird übergangen, eine Hälfte gewirkt", L)
code, g = setup(["Mountain"] * 5)
og = new(g, 0, "Test Ogre", "bf")
new(g, 1, "Test Spit", "hand")
L = run(g, code)
ck(og["id"] in H(g, "gy"), "Auslöser-Absatz im Spontanzauber gehört nicht zur Wirkung", L)
code, g = setup(["Swamp"] * 6)
og = new(g, 0, "Test Ogre", "bf")
hx = new(g, 1, "Test Hex", "hand")
run(g, code)
ck(hx["id"] in Z(g, "hand") and og["id"] in H(g, "bf"), "Sechs Ziele nötig (Regel 601.2c): mit einem Ziel nicht gewirkt")

# ---- Version 108: Landsuche nach Landtyp, weitere Zielarten, Ausgleich, Zählung mit Stärke, gemeinsames Ziehen
code, g = setup(["Forest"] * 2)
sh = new(g, 1, "Test Shockland", "lib"); fo = new(g, 1, "Forest", "lib")
new(g, 1, "Test Farseek", "hand")
L = run(g, code)
put = [g["cards"][x] for x in Z(g, "bf") if "Land" in g["cards"][x]["t"]][2:]
ck(len(put) == 1 and put[0]["tap"] and any(w in put[0]["t"] for w in ("Plains", "Island", "Swamp", "Mountain")) and fo["id"] in Z(g, "lib"),
   "Farseek: ein Land vom Typ Plains/Island/Swamp/Mountain getappt, kein Wald", L)
code, g = setup(["Forest"] * 2)
fs = new(g, 1, "Test Farseek", "hand")
for x in list(Z(g, "lib")):
    if "Land" in g["cards"][x]["t"] and any(w in g["cards"][x]["t"] for w in ("Plains", "Island", "Swamp", "Mountain")):
        Z(g, "lib").remove(x); Z(g, "gy").append(x)
run(g, code)
ck(fs["id"] in Z(g, "hand"), "Farseek ohne passendes Land bleibt auf der Hand")
code, g = setup(["Swamp"] * 2)
gl = new(g, 0, "Test Golem", "bf"); og = new(g, 0, "Test Ogre", "bf")
new(g, 1, "Test Throat", "hand")
L = run(g, code)
ck(og["id"] in H(g, "gy") and gl["id"] in H(g, "bf"), "Go for the Throat: Nicht-Artefakt-Kreatur zerstört", L)
code, g = setup(["Swamp"] * 2)
og = new(g, 0, "Test Ogre", "bf")
new(g, 1, "Test Feed", "hand")
L = run(g, code)
ck(og["id"] in H(g, "gy") and g["seats"][1]["life"] == 37 and any("Test Feed: Computer verliert 3 Leben (Manawert von Test Ogre), Leben 37." in l for l in L),
   "Feed the Swarm: Ziel zerstört, Lebensverlust nach Manawert", L)
code, g = setup(["Plains", "Swamp"])
og = new(g, 0, "Test Ogre", "bf")
dp = new(g, 1, "Test Despark", "hand")
run(g, code)
ck(og["id"] in H(g, "bf") and dp["id"] in Z(g, "hand"), "Despark ohne Ziel mit Manawert 4 oder mehr bleibt auf der Hand")
code, g = setup(["Island"] * 3)
og = new(g, 0, "Test Ogre", "bf")
new(g, 1, "Test Hybrid", "hand")
L = run(g, code)
ck(og["id"] in H(g, "gy") and any("Ausgleich laut Karte: That creature's controller creates a 3/3 green Frog Lizard creature token" in l for l in L),
   "Rapid Hybridization: Ausgleich wird dem Gegner angesagt", L)
code, g = setup(["Forest"] * 5)
new(g, 1, "Test Ogre", "bf"); new(g, 1, "Test Bear", "bf")
og = g["cards"][Z(g, "bf")[-2]]; og["cnt"] = 1  # 4/4 durch eine +1/+1-Marke
h0 = len(Z(g, "hand"))
new(g, 1, "Test Revelation", "hand")
L = run(g, code)
ck(any("Test Revelation: Computer zieht 2 Karten." in l for l in L) and g["seats"][1]["life"] == 44,
   "Fähigkeitswort Ferocious übergangen; 4 Leben je Kreatur mit Stärke 4 oder mehr", L)
code, g = setup(["Plains"] * 3)
h0, z0 = len(H(g, "hand")), len(Z(g, "hand"))
new(g, 1, "Test Rendezvous", "hand")
L = run(g, code)
ck(len(H(g, "hand")) == h0 + 4 and any("Test Rendezvous: Computer zieht 3 Karten, Mensch zieht 3." in l for l in L),
   "Du und ein Gegner zieht je drei Karten (+1 beim Zugbeginn des Menschen)", L)
code, g = setup(["Forest"] * 3)
new(g, 0, "Test Golem", "bf")
new(g, 1, "Test Gift Ritual", "hand")
L = run(g, code)
ck(any("opfert ein Artefakt oder eine Verzauberung eigener Wahl (Regel 701.21a)." in l for l in L),
   "Edikt „artifact or enchantment of their choice“", L)

# ---- Version 107: Aufdecken und Graben, freiwillige Zusatzwege, „For each …, create“, Kreaturentyp wählen
code, g = setup(["Forest"])
lib = [new(g, 1, n, "lib") for n in ("Forest", "Test Bear", "Forest", "Test Bear")]
new(g, 1, "Test Mulch", "hand")
L = run(g, code)
ck(all(x["id"] in Z(g, "gy") for x in lib if x["n"] == "Test Bear") and all(x["id"] in Z(g, "hand") for x in lib if x["n"] == "Forest")
   and any("Test Mulch: Computer sieht sich die obersten 4 Karten der Bibliothek an, nimmt 2 auf die Hand und legt 2 in den Friedhof." in l for l in L),
   "Mulch: alle aufgedeckten Länder auf die Hand, der Rest in den Friedhof", L)
code, g = setup(["Forest"])
lib = [new(g, 1, n, "lib") for n in ("Test Bolt", "Test Bolt", "Test Bear", "Test Bolt", "Test Bolt")]
new(g, 1, "Test Salvage", "hand")
L = run(g, code)
ck(lib[2]["id"] in Z(g, "hand") and sum(1 for x in lib if x["id"] in Z(g, "gy")) == 4,
   "Grisly Salvage: eine Kreatur oder ein Land auf die Hand, der Rest in den Friedhof", L)
code, g = setup(["Mountain"] * 3)
st = new(g, 1, "Test Stage", "hand")
L = run(g, code)
ck(st["id"] not in Z(g, "hand") and any(l.startswith("Test Stage:") for l in L), "Spectacle wird übergangen, der Zauber normal gewirkt", L)
code, g = setup(["Forest"] * 3)
new(g, 1, "Test Bounty", "hand")
L = run(g, code)
ck(any("Test Bounty: Computer erzeugt 3 × Token Treasure." in l for l in L), "For each land you control, create a Treasure token: 3 Schätze", L)
code, g = setup(["Island"])
for _ in range(3):
    new(g, 1, "Test Goblin", "bf")
new(g, 1, "Test Melody", "hand")
L = run(g, code)
ck(any("Test Melody: Computer wählt den Kreaturentyp Goblin." in l for l in L) and any("Test Melody: Computer zieht 3 Karten." in l for l in L),
   "Kreaturentyp wählen: häufigster eigener Typ, dann für jeden Goblin eine Karte", L)
ck(M.ot_bot_fx_plan(g, 1, {"n": "X", "id": "0", "t": "Sorcery", "m": ""},
                    "Choose a creature type. Creatures that aren't of the chosen type gain flying until end of turn.") is None,
   "Unbekannte Wirkung mit gewähltem Typ: weiter selbst ausführen")

# ---- Version 103: mehrere Ziele, alle ziehen, symmetrisches Edikt, zusätzlicher Landzug
code, g = setup(["Swamp"] * 3)
b1, b2, og = new(g, 0, "Test Bear", "bf"), new(g, 0, "Test Bear", "bf"), new(g, 0, "Test Ogre", "bf")
new(g, 1, "Test Twin Kill", "hand")
L = run(g, code)
ck(og["id"] in H(g, "gy") and sum(1 for x in (b1, b2) if x["id"] in H(g, "gy")) == 1, "Zwei Ziele: Oger und ein Bär zerstört", L)
code, g = setup(["Island"] * 2)
og = new(g, 0, "Test Ogre", "bf")
new(g, 1, "Test Twin Bounce", "hand")
L = run(g, code)
ck(og["id"] in H(g, "hand"), "Bis zu zwei Ziele: ein einziges Ziel geht auch", L)
code, g = setup(["Island"] * 2)
h0, z0 = len(H(g, "hand")), len(Z(g, "hand"))
new(g, 1, "Test Howl", "hand")
L = run(g, code)
ck(len(H(g, "hand")) == h0 + 3 and any("Test Howl: Computer zieht 2 Karten." in l for l in L)  # +1 beim eigenen Zugbeginn
   and any("Test Howl: Mensch zieht 2 Karten." in l for l in L), "Jeder Spieler zieht zwei Karten", L)
code, g = setup(["Swamp"] * 2)
new(g, 0, "Test Bear", "bf"); new(g, 0, "Test Bear", "bf")
new(g, 1, "Test Mutual", "hand")
L = run(g, code)
ck(any("Mensch opfert (1): Test Bear." in l for l in L), "Symmetrisches Edikt: der Mensch opfert selbst (Rückfrage, Version 155)", L)
code, g = setup(["Swamp"] * 2)
new(g, 1, "Test Ogre", "bf"); new(g, 0, "Test Bear", "bf")
mu = new(g, 1, "Test Mutual", "hand")
run(g, code)
ck(mu["id"] in Z(g, "hand"), "Symmetrisches Edikt lohnt nicht bei gleich vielen Kreaturen")
code, g = setup(["Forest"])
new(g, 1, "Test Extra Land", "hand"); f1 = new(g, 1, "Forest", "hand"); f2 = new(g, 1, "Forest", "hand")
L = run(g, code)
ck(sum(1 for x in Z(g, "bf") if M.otland_type(g["cards"][x]["t"])) == 2 and any("Test Extra Land: Computer darf in diesem Zug 1 zusätzliches Land spielen." in l for l in L),
   "Zusätzlicher Landzug: genau ein weiteres Land", L)

# ---- Version 102: freiwillige Schlüsselwörter, Undaunted, Commander-Kopien, Spielsteine mit Eile
code, g = setup(["Mountain"] * 4)
new(g, 1, "Test Daunt", "hand")
L = run(g, code)
ck(g["seats"][0]["life"] == 37, "Undaunted: {1} weniger je Gegner, mit 4 Ländern gewirkt", L)
code, g = setup(["Swamp"] * 2)
new(g, 1, "Test Present", "hand")
h1 = len(H(g, "hand"))
L = run(g, code)
ck(any("Test Present: Computer zieht 2 Karten." in l for l in L), "Gift: der Computer verspricht nichts, zieht 2 statt 3", L)
code, g = setup(["Island"] * 2)
k = new(g, 1, "Test Knight", "bf"); k["cmd"] = True; k["casts"] = 2
new(g, 1, "Test Legacy", "hand")
L = run(g, code)
ck(any("Test Legacy: 2 Kopien, so oft wie der Commander aus der Kommandozone gewirkt wurde." in l for l in L)
   and sum(1 for l in L if l == "Test Legacy: Computer zieht 1 Karte.") == 3, "Commander-Kopien: Original und zwei Kopien", L)
code, g = setup(["Mountain"] * 3)
new(g, 1, "Test Goblins", "hand")
L = run(g, code)
toks = [g["cards"][x] for x in Z(g, "bf") if g["cards"][x]["tok"]]
ck(len(toks) == 2 and all(not x.get("eot") for x in toks)  # Haste galt bis Zugende, beim Aufräumen entfernt
   and any("Die neuen Spielsteine erhalten Haste bis Zugende." in l for l in L), "Spielsteine mit Eile bis Zugende", L)
code, g = setup(["Island"] * 2)
new(g, 1, "Test Show", "hand")
L = run(g, code)
ck(any("Test Show: Computer zieht 1 Karte." in l for l in L), "Demonstrate: freiwillig, der Computer wirkt ohne Kopie", L)

# Seite: Anzeige „bis Zugende“ ohne Backslash, übersetzt
import base64, json, re, zlib
i = M.PAGE.index("if(c.eot){")
ck("\\" not in M.PAGE[i:i + 300], "Client-Anzeige ohne Backslash")
src = open(os.path.join(ROOT, "server", "commander_db.py"), encoding="utf-8").read()
EN = json.loads(zlib.decompress(base64.b64decode(re.search(r'I18N_Z = "([^"]*)"', src).group(1))))
rx = [re.compile(p) for p, _ in EN["r"]]
for t in ("Test Extra Land: Computer darf in diesem Zug 1 zusätzliches Land spielen.",
          "Test Extra Land: Computer darf in diesem Zug 2 zusätzliche Länder spielen.",
          "Test Mutual: Mensch opfert 2 Kreaturen eigener Wahl (Regel 701.21a).",
          "Test Legacy: 2 Kopien, so oft wie der Commander aus der Kommandozone gewirkt wurde.",
          "Test Legacy: 1 Kopie, so oft wie der Commander aus der Kommandozone gewirkt wurde – bitte selbst ausführen.",
          "Test Goblins: Die neuen Spielsteine erhalten Haste bis Zugende.", "Test Bite: Test Ogre (3) fügt Test Bear 3 Schaden zu.", "Test Fight: Test Ogre (3) kämpft gegen Test Bear (Regel 701.14).",
          "Test Fight: Test Bear bekommt 3 Schaden und kommt in den Friedhof.",
          "Test Ransack: Computer sieht sich die obersten 3 Karten der Bibliothek an, nimmt 1 auf die Hand und legt 2 in den Friedhof.",
          "Test Impulse: Computer legt 2 Karten aus der Bibliothek ins Exil: Mountain, Test Ogre (spielbar bis zum Ende des nächsten eigenen Zuges).",
          "Test Glimpse: Computer legt 1 Karte aus der Bibliothek ins Exil: Island (spielbar bis Zugende).", "Storm: 2 Kopien von Test Grapeshot (Regel 702.40a).", "Storm: 1 Kopie von Test Grapeshot (Regel 702.40a) – bitte selbst ausführen.",
          "Rebound: Test Rebound kommt beim Auflösen ins Exil und kann zu Beginn des nächsten eigenen Zuges ohne Manakosten gewirkt werden (Regel 702.88a).",
          "Computer wirkt Test Rebound aus dem Exil ohne Manakosten (Rebound, Regel 702.88a).", "Computer wirkt Test Rebound nicht (Rebound); die Karte bleibt im Exil.",
          "Test Cascader: Cascade – Computer legt 2 Karten ins Exil und wirkt Test Bear ohne Manakosten (Regel 702.85a).",
          "Test Cascader: Cascade – Computer legt 5 Karten ins Exil und wirkt nichts davon (Regel 702.85a).",
          "Computer opfert Test Bear (Zusatzkosten).", "Computer zahlt 3 Leben (Zusatzkosten), Leben 37.",
          "Computer wirkt Test Lieutenant ohne Manakosten (eigener Commander im Spiel).", "Test Blood: Computer zieht 2 Karten und verliert 2 Leben, Leben 38.",
          "Test Brainstorm: Computer legt 2 Karten von der Hand oben auf die Bibliothek.", "Test Explore: Computer legt Forest von der Hand aufs Spielfeld.",
          "Test Explore: Computer legt Forest von der Hand getappt aufs Spielfeld.", "Test Explore: keine Landkarte auf der Hand.",
          "Test Raise: Computer nimmt Test Dragon aus dem Friedhof auf die Hand.", "Test Zombify: Computer holt Test Herald aus dem Friedhof aufs Spielfeld.",
          "Test Ramp: Computer legt Island aus der Bibliothek getappt aufs Spielfeld.", "Test Cultivate: Computer nimmt Plains aus der Bibliothek auf die Hand.",
          "Test Ramp: Computer mischt die Bibliothek.", "Test Edict: Mensch opfert eine Kreatur eigener Wahl (Regel 701.21a).",
          "Test Edict: Computer opfert Test Bear.", "Test Surveil: Computer überwacht 2: 0 in den Friedhof, 2 bleiben oben.",
          "Test Bloom: Computer vermehrt Marken: Test Bear.", "Test Ramp: kein Grundland in der Bibliothek.", "Test Edict: kein Gegner mit passender Karte.",
          "Test Pump: Test Bear bekommt +3/+3 bis Zugende.", "+3/+3 bis Zugende", "Trample bis Zugende", "Computer wählt für Test Charm: Draw a card. (Regel 700.2a)."):
    ck(t in EN["t"] or any(r.match(t) for r in rx), "übersetzt: " + t)

sys.exit(1 if ck.done() else 0)
