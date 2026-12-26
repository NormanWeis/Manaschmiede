"""Tests für den Computer-Gegner und getappt ins Spiel kommende Länder (Version 79).

Läuft ohne Webserver: lädt server/commander_db.py als Modul mit der erfundenen Testdatenbank und baut gezielte
Spielsituationen direkt im Tisch-Zustand auf (z. B. „Computer hat einen frisch gespielten Manaelf“).
Aufruf:  python tests/test_computer.py      Ende mit Rückgabewert 0, wenn alles stimmt.
"""
import re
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
    for x in g["seats"]:  # beginnt der Computer, hat er schon gehandelt (z. B. 2 Leben für ein Schockland)
        x["life"] = 40
    return code, g


def setup(g, seat, hand=(), bf=(), fresh=()):
    """Hand und Spielfeld eines Platzes neu belegen (Karten aus der Bibliothek). fresh = in diesem Zug ins Spiel gekommen."""
    z = g["seats"][seat]["z"]
    for k in ("hand", "bf", "gy", "st", "ex"):
        for cid in list(z.get(k, [])):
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
code, g = table()
setup(g, 0, hand=["Test Ruin"])
act(code, "play", id=card(g, 0, "Test Ruin", "hand")["id"])
ck(card(g, 0, "Test Ruin")["tap"], "„you may“ in einer anderen Fähigkeit hebt „enters tapped“ nicht auf (Emeria)")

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
ck("Test Seer: Computer sieht sich die obersten 3 Karten der Bibliothek an, nimmt 1 auf die Hand und legt 2 unter die Bibliothek." in L,
   "„look at the top three … put one into your hand“ wird ausgeführt (Version 82)", L[-8:])
ck(not any(t.startswith("Computer: Bitte selbst ausführen – Test Beacon") for t in L),
   "„Whenever another creature you control enters“ wird ausgeführt statt gemeldet (Version 83)", L[-8:])
be, se = card(g, 1, "Test Beacon"), card(g, 1, "Test Seer")
ck((any(t.startswith("Test Beacon: Computer gewinnt 1 Leben") for t in L)) == bool(be and se and be.get("seq", 0) < se.get("seq", 0)),
   "Test Beacon löst nur für Kreaturen aus, die nach ihm ins Spiel kamen", L[-8:])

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
ck(f"Test Arena: Computer verliert 1 Leben, Leben {life0 - 1}." in L, "Leben des Computers um 1 gesunken",
   [t for t in L if t.startswith("Test Arena")])

# ------------------------------------------------------------------ Version 80: Planeswalker
code, g = table()
setup(g, 0, hand=["Test Walker"], bf=["Plains", "Plains", "Plains", "Plains"])
w = card(g, 0, "Test Walker", "hand")
act(code, "play", id=w["id"], pay=[x for x in g["seats"][0]["z"]["bf"]])
drive(g, code)
ck(card(g, 0, "Test Walker") and card(g, 0, "Test Walker")["cnt"] == 3, "Planeswalker des Menschen kommt mit 3 Loyalitätsmarken",
   card(g, 0, "Test Walker"))
ck("Test Walker kommt mit 3 Loyalitätsmarken ins Spiel." in logs(g), "Protokoll nennt die Loyalität", logs(g)[-5:])

code, g = table()
setup(g, 1, bf=["Test Walker"])
setup(g, 0)
card(g, 1, "Test Walker")["cnt"] = 3
bot_turn(g, code)
L = logs(g, 60)
ck(card(g, 1, "Test Walker")["cnt"] == 4 and any(t.startswith("Test Walker: Computer erzeugt 1 × Token Soldier 1/1") for t in L),
   "ohne Ziel nutzt der Computer +1 und erzeugt den Soldaten", L[-8:])
ck(sum(1 for t in L if t.startswith("Computer aktiviert Test Walker")) == 1, "nur eine Loyalitätsfähigkeit je Zug")

code, g = table()
setup(g, 1, bf=["Test Walker"])
setup(g, 0, bf=["Test Ogre"])
card(g, 1, "Test Walker")["cnt"] = 3
bot_turn(g, code)
ck(card(g, 1, "Test Walker")["cnt"] == 1 and card(g, 0, "Test Ogre", "gy") is not None, "mit Ziel nutzt er −2 und zerstört den Oger",
   (card(g, 1, "Test Walker")["cnt"], logs(g, 12)))

# ------------------------------------------------------------------ doppelseitige Karte „Hexerei // Land“
code, g = table()
setup(g, 1, hand=["Test Inversion // Test Skyruins", "Test Bear"], bf=["Forest"])
setup(g, 0)
bot_turn(g, code)
ck(card(g, 1, "Test Inversion // Test Skyruins", "hand") is not None, "Hexerei // Land wird nicht als Landdrop gratis gewirkt", logs(g, 10))

# ------------------------------------------------------------------ Spontanzauber und Hexereien
code, g = table()
setup(g, 1, hand=["Test Insight"], bf=["Island", "Island"])
setup(g, 0)
bot_turn(g, code)
ck(card(g, 1, "Test Insight", "gy") is not None and "Test Insight: Computer zieht 2 Karten." in logs(g, 40), "Hexerei „Draw two cards“ wird gewirkt und ausgeführt",
   logs(g, 10))

code, g = table()
setup(g, 1, hand=["Test Exile"], bf=["Plains"])
setup(g, 0, bf=["Test Ogre"])
bot_turn(g, code)
ck(card(g, 1, "Test Exile", "hand") is not None, "Entfernung als Spontanzauber bleibt gegen einen kleinen Gegner für Angreifer auf der Hand",
   logs(g, 8))

code, g = table()
setup(g, 1, hand=["Test Exile"], bf=["Plains"])
setup(g, 0, bf=["Test Brute"])
bot_turn(g, code)
L = logs(g, 40)
ck(card(g, 0, "Test Brute", "ex") is not None, "gegen eine große Bedrohung (Stärke 4) wirkt er sie im eigenen Zug", L[-8:])
ck(any("Ausgleich laut Karte: Its controller gains life equal to its power" in t for t in L), "Ausgleich für den Gegner wird genannt")

code, g = table()
setup(g, 1, hand=["Test Wrath"], bf=["Plains"] * 4 + ["Test Knight"])
setup(g, 0, bf=["Test Bear"])
bot_turn(g, code)
ck(card(g, 1, "Test Wrath", "hand") is not None, "keine Massenentfernung, wenn der Computer selbst mehr verliert")

code, g = table()
setup(g, 1, hand=["Test Wrath"], bf=["Plains"] * 4)
setup(g, 0, bf=["Test Ogre", "Test Drake"])
bot_turn(g, code)
ck(card(g, 0, "Test Ogre") is None and card(g, 0, "Test Drake") is None, "Massenentfernung gegen ein starkes Feld", logs(g, 10))

c_ = {"n": "Probe", "o": 1, "id": "x", "m": "", "cmd": False, "t": "Sorcery"}
ck(not M.ot_bot_fx_ok(g, 1, c_, "Return target creature card from your graveyard to your hand."), "unbekannter Zauber bleibt auf der Hand")

# ------------------------------------------------------------------ Auren und Ausrüstung
code, g = table()
setup(g, 1, hand=["Test Aura"], bf=["Plains", "Plains"])
setup(g, 0)
bot_turn(g, code)
ck(card(g, 1, "Test Aura", "hand") is not None, "Aura ohne passendes Ziel wird nicht gewirkt")

code, g = table()
setup(g, 1, hand=["Test Aura"], bf=["Plains", "Plains", "Test Bear"])
setup(g, 0)
bot_turn(g, code)
aura, bear = card(g, 1, "Test Aura"), card(g, 1, "Test Bear")
ck(aura and aura.get("att") == bear["id"], "Aura verzaubert die eigene Kreatur", logs(g, 10))
ck(M.ot_bot_pt(g, bear) == (4, 4), "+2/+2 der Aura wird eingerechnet", M.ot_bot_pt(g, bear))
ck("Computer: Test Aura verzaubert Test Bear." in logs(g, 40), "Protokoll nennt das Ziel der Aura")
M.ot_move(g, 1, bear, "bf", "gy")
M.ot_bot_run(g, code)
ck(card(g, 1, "Test Aura", "gy") is not None, "Aura ohne verzauberte Karte kommt in den Friedhof", logs(g, 5))

code, g = table()
setup(g, 1, hand=["Test Shackles"], bf=["Plains", "Plains"])
setup(g, 0, bf=["Test Ogre"])
bot_turn(g, code)
sh = card(g, 1, "Test Shackles")
ck(sh and sh.get("att") == card(g, 0, "Test Ogre")["id"], "schädliche Aura kommt auf die gegnerische Kreatur")
ck(any("zielt auf Test Ogre von Mensch mit Test Shackles: Enchanted creature can't attack or block" in t for t in logs(g, 40)),
   "der Besitzer wird über die Wirkung informiert", logs(g, 8))

code, g = table()
setup(g, 1, bf=["Test Blade", "Test Bear", "Swamp", "Swamp"])
setup(g, 0)
bot_turn(g, code)
blade, bear = card(g, 1, "Test Blade"), card(g, 1, "Test Bear")
ck(blade.get("att") == bear["id"] and "Computer rüstet Test Bear mit Test Blade aus (bezahlt mit 2× Swamp)." in logs(g, 40),
   "Ausrüstung wird gegen Bezahlung angelegt", logs(g, 10))
ck(M.ot_bot_pt(g, bear)[0] == 4 and M.ot_bot_has(g, bear, "First strike"), "Bonus und Erstschlag der Ausrüstung zählen")

# ------------------------------------------------------------------ Commander-Schaden beim Blocken
code, g = table()
setup(g, 1, bf=["Test Bear"])
setup(g, 0, bf=["Test Ogre"])
ogre = card(g, 0, "Test Ogre")
g["seats"][1]["cdmg"] = {"0": 18}
pairs = M.ot_bot_blocks(g, 1, {"from": 0, "atk": [{"id": ogre["id"], "p": 3, "n": "Test Ogre", "cmd": True}]})
ck(ogre["id"] in pairs, "Computer blockt, bevor ihn 21 Commander-Schaden besiegen", pairs)
g["seats"][1]["cdmg"] = {"0": 0}
pairs = M.ot_bot_blocks(g, 1, {"from": 0, "atk": [{"id": ogre["id"], "p": 3, "n": "Test Ogre", "cmd": True}]})
ck(ogre["id"] not in pairs, "ohne Gefahr opfert er den Bären nicht", pairs)

# ------------------------------------------------------------------ Version 81: Planeswalker angreifen
def settle(g, code, n=12):
    """Computer und Mensch abwechselnd handeln lassen, bis nichts mehr offen ist."""
    for _ in range(n):
        M.ot_bot_run(g, code)
        drive(g, code)


code, g = table()
setup(g, 1, bf=["Test Walker"])
setup(g, 0, bf=["Test Ogre"])
walker, ogre = card(g, 1, "Test Walker"), card(g, 0, "Test Ogre")
walker["cnt"] = 3
life1 = g["seats"][1]["life"]
r = act(code, "attack", target=1, pw=walker["id"], atk=[{"id": ogre["id"], "p": 3}])
ck(not (r or {}).get("error"), "Mensch kann den Planeswalker des Computers angreifen", r)
ck(any(t.startswith("Mensch greift Test Walker von Computer an: Test Ogre (3)") for t in logs(g, 5)), "Protokoll nennt den Planeswalker",
   logs(g, 5))
settle(g, code)
ck(card(g, 1, "Test Walker", "gy") is not None and g["seats"][1]["life"] == life1, "3 Schaden besiegen den Planeswalker, Leben bleiben gleich",
   logs(g, 6))
ck("Kampfschaden: Test Walker von Computer verliert 3 Loyalität, jetzt 0." in logs(g, 10) and "Test Walker hat keine Loyalität mehr und kommt in den Friedhof." in logs(g, 10),
   "Protokoll: Loyalität verloren, Planeswalker im Friedhof", logs(g, 6))
r = act(code, "attack", target=1, pw=walker["id"], atk=[{"id": card(g, 0, "Test Ogre")["id"], "p": 3}])
ck((r or {}).get("error"), "ein Planeswalker im Friedhof ist kein Angriffsziel", r)

code, g = table()
setup(g, 0, bf=["Test Walker"])
setup(g, 1, bf=["Test Ogre", "Test Bear"])
card(g, 0, "Test Walker")["cnt"] = 2
life0 = g["seats"][0]["life"]
bot_turn(g, code)
settle(g, code)
L = logs(g, 40)
ck(card(g, 0, "Test Walker", "gy") is not None and any(t.startswith("Computer greift Test Walker von Mensch an: Test Ogre (3)") for t in L),
   "Computer greift den besiegbaren Planeswalker mit dem Oger an", L[-10:])
ck(g["seats"][0]["life"] == life0 - 2, "der Bär greift danach den Spieler an", (g["seats"][0]["life"], L[-6:]))

code, g = table()
setup(g, 1, bf=["Test Walker"])
setup(g, 0, bf=["Test Ogre"])
card(g, 1, "Test Walker")["cnt"] = 5
setup(g, 1, bf=["Test Walker", "Test Knight"])
card(g, 1, "Test Walker")["cnt"] = 5
pairs = M.ot_bot_blocks(g, 1, {"from": 0, "pw": card(g, 1, "Test Walker")["id"],
                                "atk": [{"id": card(g, 0, "Test Ogre")["id"], "p": 3, "n": "Test Ogre", "cmd": False}]})
ck(isinstance(pairs, dict), "Blocken beim Angriff auf einen Planeswalker funktioniert", pairs)

# ------------------------------------------------------------------ Version 81: Reaktionen im Zug des Gegners
code, g = table()
setup(g, 1, hand=["Test Negate"], bf=["Island", "Island"])
setup(g, 0, hand=["Test Bear", "Test Walker"], bf=["Plains"] * 4 + ["Forest"] * 2)
act(code, "play", id=card(g, 0, "Test Bear", "hand")["id"], pay=[])
settle(g, code)
ck(card(g, 0, "Test Bear") is not None and card(g, 1, "Test Negate", "hand") is not None, "billiger Zauber (Manawert 2) wird nicht neutralisiert",
   logs(g, 6))
act(code, "play", id=card(g, 0, "Test Walker", "hand")["id"], pay=[])
settle(g, code)
L = logs(g, 30)
ck(card(g, 0, "Test Walker", "gy") is not None and "Computer: Test Negate neutralisiert Test Walker." in L,
   "Computer neutralisiert den Planeswalker (Manawert 4) mit Test Negate", L[-8:])
ck(card(g, 1, "Test Negate", "gy") is not None and sum(1 for x in g["seats"][1]["z"]["bf"] if g["cards"][x]["tap"]) == 2,
   "Test Negate ist bezahlt (2 Inseln getappt) und liegt im Friedhof")
ck(not g.get("stack"), "der Stapel ist danach leer", g.get("stack"))

code, g = table()
setup(g, 1, hand=["Test Snipe"], bf=["Swamp", "Swamp"])
setup(g, 0, bf=["Test Bear", "Test Brute"])
life1 = g["seats"][1]["life"]
act(code, "attack", target=1, atk=[{"id": card(g, 0, "Test Bear")["id"], "p": 2}])
settle(g, code)
ck(card(g, 1, "Test Snipe", "hand") is not None and g["seats"][1]["life"] == life1 - 2, "kleiner Angreifer: keine Entfernung, Schaden genommen",
   logs(g, 6))
life1 = g["seats"][1]["life"]
act(code, "attack", target=1, atk=[{"id": card(g, 0, "Test Brute")["id"], "p": 4}])
settle(g, code)
L = logs(g, 30)
ck(card(g, 0, "Test Brute", "gy") is not None and card(g, 1, "Test Snipe", "gy") is not None, "großer Angreifer wird vor dem Blocken zerstört",
   L[-10:])
ck(g["seats"][1]["life"] == life1, "der zerstörte Angreifer macht keinen Kampfschaden", (g["seats"][1]["life"], life1, L[-4:]))
ck("Nicht mehr im Spiel, kein Kampfschaden: Test Brute." in L, "Protokoll nennt den entfernten Angreifer", L[-4:])

code, g = table()
setup(g, 1, hand=["Test Negate", "Test Herald"], bf=["Island", "Island", "Swamp", "Swamp", "Swamp"])
setup(g, 0)
bot_turn(g, code)
isl = [g["cards"][x] for x in g["seats"][1]["z"]["bf"] if g["cards"][x]["n"] == "Island"]
ck(card(g, 1, "Test Herald") is not None and not any(x["tap"] for x in isl), "Herald mit den Sümpfen bezahlt, beide Inseln bleiben für Test Negate offen",
   logs(g, 6))

code, g = table()
setup(g, 1, hand=["Test Negate", "Test Herald"], bf=["Island", "Island", "Swamp", "Swamp"])
setup(g, 0)
bot_turn(g, code)
ck(card(g, 1, "Test Herald", "hand") is not None, "ohne genug Mana für beides hält er die Inseln für den Gegenzauber offen", logs(g, 6))

code, g = table()
setup(g, 1, hand=["Test Snipe", "Test Negate"], bf=["Swamp", "Swamp", "Island", "Island"])
setup(g, 0, bf=["Test Brute"])
bot_turn(g, code)
ck(card(g, 1, "Test Snipe", "hand") is not None and card(g, 1, "Test Negate", "hand") is not None,
   "„target attacking creature“ und Gegenzauber wirkt er nicht im eigenen Zug", logs(g, 8))

# ------------------------------------------------------------------ Version 82: Teferi, Morph, Ixidron, Dismiss, Pongify
def bot_turn_tapped(g, code, names):
    """Wie bot_turn, aber die genannten eigenen Karten sind schon getappt."""
    g["tn"] = g.get("tn", 0) + 1
    for x in g["seats"][1]["z"]["bf"]:
        g["cards"][x]["tap"] = g["cards"][x]["n"] in names
    g["active"], g["phase"] = 1, "main1"
    M.ot_bot_run(g, code)
    drive(g, code)


code, g = table()
setup(g, 1, bf=["Test Archmage", "Island", "Island"])
setup(g, 0)
arch = card(g, 1, "Test Archmage")
arch["cnt"] = 5
lib0, hand0 = len(g["seats"][1]["z"]["lib"]), len(g["seats"][1]["z"]["hand"])
bot_turn(g, code)
L = logs(g, 20)
ck(arch["cnt"] == 6 and any(t.startswith("Computer aktiviert Test Archmage: +1.") for t in L), "Teferi +1 wird aktiviert", (arch["cnt"], L[-6:]))
mehr_ = sum(int(m_.group(1)) for t in L for m_ in [re.search(r": Computer zieht ([0-9]+) Karte", t)] if m_)  # danach gewirkte Ziehzauber (zufällige Hand)
ck("Test Archmage: Computer sieht sich die obersten 2 Karten der Bibliothek an, nimmt 1 auf die Hand und legt 1 unter die Bibliothek." in L
   and len(g["seats"][1]["z"]["hand"]) + sum(1 for t in L[max(i for i, t in enumerate(L) if t.startswith("Computer aktiviert Test Archmage")):]
                                                    if t.startswith(("Computer spielt ", "Computer wirkt "))) == hand0 + 1 + mehr_  # auch gewirkte Karten verlassen die Hand
   and len(g["seats"][1]["z"]["lib"]) == lib0 - 1 - mehr_,  # ein gezogenes Land darf er danach noch spielen (Version 100)
   "Teferi +1 wird ausgeführt: eine Karte auf die Hand, eine unter die Bibliothek", L[-6:])
ck(not any("Bitte selbst ausführen – Test Archmage" in t for t in L), "Teferi +1 wird nicht mehr nur gemeldet", L[-6:])

code, g = table()
setup(g, 1, hand=["Test Herald"], bf=["Test Archmage", "Swamp", "Swamp", "Swamp"])
setup(g, 0)
arch = card(g, 1, "Test Archmage")
arch["cnt"] = 5
bot_turn_tapped(g, code, ["Swamp"])
L = logs(g, 20)
ck(arch["cnt"] == 4 and any(t.startswith("Test Archmage: Computer enttappt Swamp, Swamp, Swamp") for t in L), "Teferi −1 enttappt die Sümpfe",
   (arch["cnt"], L[-6:]))
ck(card(g, 1, "Test Herald") is not None, "mit dem enttappten Mana wirkt er danach Test Herald", L[-6:])

code, g = table()
setup(g, 1, hand=["Test Morpher"], bf=["Island", "Island", "Island"])
setup(g, 0)
bot_turn(g, code)
mo = card(g, 1, "Test Morpher")
ck(mo is not None and mo["fd"] and any(t.startswith("Computer spielt eine Karte verdeckt (bezahlt mit") for t in logs(g, 8)),
   "Morph-Kreatur wird verdeckt für {3} gewirkt", logs(g, 8))
ck(M.ot_public_card(mo, 0)["n"] == "Verdeckte Karte" and M.ot_bot_pt(g, mo) == (2, 2), "verdeckt: für den Gegner unbekannt, 2/2")
hand0 = len(g["seats"][1]["z"]["hand"])
bot_turn(g, code)
L = logs(g, 20)
ck(not mo["fd"] and any(t.startswith("Computer deckt Test Morpher auf (Morph {1}{U}, bezahlt mit") for t in L), "Morph-Kreatur wird aufgedeckt", L[-8:])
ck("Test Morpher: Computer zieht 2 Karten." in L and len(g["seats"][1]["z"]["hand"]) + sum(t.startswith("Computer spielt") for t in L) >= hand0 + 2, "Auslöser beim Aufdecken wird ausgeführt",
   L[-8:])
ck(M.ot_bot_triggers(g, mo) == ([], []), "„turned face up“ wird beim offenen Wirken nicht gemeldet", M.ot_bot_triggers(g, mo))

# Version 90: Disguise (verdeckt mit Ward {2}) und Cloak (als Effekt)
code, g = table()
setup(g, 1)  # Starthand zurück in die Bibliothek, sonst fehlt dort zufällig ein Test Bear
for nm_, t_, m_ in (("Test Masker", "Creature — Human Rogue", "{3}{B}"), ("Test Shroud", "Sorcery", "{2}{U}")):
    x = next(g["cards"][cid] for cid in g["seats"][1]["z"]["lib"] if g["cards"][cid]["n"] == "Test Bear")
    x.update(n=nm_, t=t_, m=m_)  # Karte der Bibliothek umbenennen (nicht im Testdeck)
setup(g, 1, hand=["Test Masker"], bf=["Swamp", "Swamp", "Swamp"])
setup(g, 0)
bot_turn(g, code)
dm = card(g, 1, "Test Masker")
ck(dm is not None and dm["fd"] and dm.get("fdk") == "disguise" and M.ot_public_card(dm, 0).get("w2"),
   "Disguise-Kreatur wird verdeckt mit Ward {2} gewirkt", logs(g, 8))
life0 = g["seats"][0]["life"]
bot_turn(g, code)
ck(not dm["fd"] and "Test Masker: Mensch verliert 2 Leben, Leben " + str(life0 - 2) + "." in logs(g, 10), "Disguise wird aufgedeckt, Auslöser: Gegner verliert 2 Leben", logs(g, 10))
code, g = table()
setup(g, 1)
x = next(g["cards"][cid] for cid in g["seats"][1]["z"]["lib"] if g["cards"][cid]["n"] == "Test Bear")
x.update(n="Test Shroud", t="Sorcery", m="{2}{U}")
setup(g, 1, bf=["Island"])
plan = M.ot_bot_fx_plan(g, 1, x, "Cloak the top card of your library.")
ck(plan is not None, "Computer kennt „Cloak the top card of your library“")
bf0 = len(g["seats"][1]["z"]["bf"])
with M.OT_LOCK:
    for st in plan or []:
        st()
top = g["cards"][g["seats"][1]["z"]["bf"][-1]]
ck(len(g["seats"][1]["z"]["bf"]) == bf0 + 1 and top["fd"] and top.get("fdk") == "cloak", "Cloak: oberste Karte verdeckt mit Ward {2}", top)

code, g = table()
setup(g, 1, hand=["Test Ixidron"], bf=["Island"] * 5)
setup(g, 0, bf=["Test Knight", "Test Ogre"])
bot_turn(g, code)
ix = card(g, 1, "Test Ixidron")
L = logs(g, 20)
ck(ix is not None and card(g, 0, "Test Knight")["fd"] and card(g, 0, "Test Ogre")["fd"], "Ixidron dreht die gegnerischen Kreaturen um", L[-6:])
ck("Test Ixidron: 2 Kreaturen werden verdeckt (2/2): Test Knight, Test Ogre." in L and M.ot_bot_pt(g, ix) == (2, 2),
   "Ixidron meldet die verdeckten Kreaturen und ist 2/2", (M.ot_bot_pt(g, ix) if ix else None, L[-6:]))

code, g = table()
setup(g, 1, hand=["Test Ixidron"], bf=["Island"] * 5 + ["Test Knight"])
setup(g, 0, bf=["Test Bear"])
bot_turn(g, code)
ck(card(g, 1, "Test Ixidron", "hand") is not None, "Ixidron bleibt auf der Hand, wenn er selbst mehr verlieren würde", logs(g, 6))

code, g = table()
setup(g, 1, bf=["Test Ixidron", "Island"])
setup(g, 0)
bot_turn(g, code)
ck(card(g, 1, "Test Ixidron", "gy") is not None and "Test Ixidron hat Widerstand 0 und kommt in den Friedhof." in logs(g, 10),
   "Ixidron ohne verdeckte Kreaturen ist 0/0 und kommt in den Friedhof (704.5f)", logs(g, 6))

code, g = table()
setup(g, 1, hand=["Test Dismiss"], bf=["Island"] * 4)
setup(g, 0, hand=["Test Walker"], bf=["Plains"] * 4)
hand1 = len(g["seats"][1]["z"]["hand"])
act(code, "play", id=card(g, 0, "Test Walker", "hand")["id"], pay=[])
settle(g, code)
L = logs(g, 20)
ck("Computer: Test Dismiss neutralisiert Test Walker." in L and "Test Dismiss: Computer zieht 1 Karte." in L,
   "Gegenzauber mit „Draw a card.“: neutralisiert und zieht", L[-8:])
ck(len(g["seats"][1]["z"]["hand"]) == hand1, "Hand: Dismiss weg, eine Karte gezogen", (len(g["seats"][1]["z"]["hand"]), hand1))

# Version 188: Gegenzauber-Varianten (Counterflux, Long River's Pull)
code, g = table()
next(g["cards"][x] for x in g["seats"][1]["z"]["lib"] if g["cards"][x]["n"] == "Plains").update(n="Test Counterflux", t="Instant", m="{U}{U}{R}")
setup(g, 1, hand=["Test Counterflux"], bf=["Island", "Island", "Mountain"])
setup(g, 0, hand=["Test Walker"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Walker", "hand")["id"], pay=[])
settle(g, code)
L = logs(g, 20)
ck("Computer: Test Counterflux neutralisiert Test Walker." in L, "Counterflux: „spell you don't control“ neutralisiert den Planeswalker", L[-8:])
code, g = table()
next(g["cards"][x] for x in g["seats"][1]["z"]["lib"] if g["cards"][x]["n"] == "Plains").update(n="Test River Pull", t="Instant", m="{U}{U}")
setup(g, 1, hand=["Test River Pull"], bf=["Island", "Island"])
setup(g, 0, hand=["Test Walker"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Walker", "hand")["id"], pay=[])
settle(g, code)
ck(card(g, 0, "Test Walker") is not None and card(g, 1, "Test River Pull", "hand") is not None,
   "Long River's Pull ohne Geschenk: Planeswalker (keine Kreatur) bleibt", logs(g, 8))
# Version 195: Eerie Interlude als Antwort auf eine Massenentfernung
code, g = table()
next(g["cards"][x] for x in g["seats"][1]["z"]["lib"] if g["cards"][x]["n"] == "Plains").update(n="Test Interlude", t="Instant", m="{2}{W}")
setup(g, 1, hand=["Test Interlude"], bf=["Plains", "Plains", "Plains", "Test Ogre", "Test Knight"])
setup(g, 0, hand=["Test Wrath"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Wrath", "hand")["id"], pay=[])
settle(g, code)
L = logs(g, 30)
ck(card(g, 1, "Test Ogre", "ex") is not None and card(g, 1, "Test Knight", "ex") is not None and len(g.get("returns") or []) == 2,
   "Eerie Interlude: Oger und Ritter weichen der Massenentfernung ins Exil aus", L[-8:])
# Version 259: Clever Concealment – eigene bleibende Karten phasen vor einer Massenentfernung aus
code, g = table()
next(g["cards"][x] for x in g["seats"][1]["z"]["lib"] if g["cards"][x]["n"] == "Plains").update(n="Test Concealment", t="Instant", m="{2}{W}{W}")
setup(g, 1, hand=["Test Concealment"], bf=["Plains", "Plains", "Plains", "Plains", "Test Ogre", "Test Knight"])
card(g, 1, "Test Ogre")["cnt"] = 2
setup(g, 0, hand=["Test Wrath"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Wrath", "hand")["id"], pay=[])
settle(g, code)
L = logs(g, 30)
og_ = card(g, 1, "Test Ogre", "ex")
ck(og_ is not None and og_.get("phased") and card(g, 1, "Test Knight", "ex") is not None, "Clever Concealment: Oger und Ritter phasen vor der Massenentfernung aus", L[-8:])
with M.OT_LOCK:
    M.ot_phase_in(g, 1)
ck(card(g, 1, "Test Ogre", "bf") is not None and card(g, 1, "Test Ogre", "bf")["cnt"] == 2 and card(g, 1, "Test Knight", "bf") is not None,
   "Phasing: beim Enttappen wieder im Spiel, Marken bleiben", logs(g, 4))
# Version 251: Monarch wechselt durch Kampfschaden (Regel 724.2)
code, g = table()
setup(g, 1, bf=["Swamp"])
setup(g, 0, bf=["Test Bear"])
g["monarch"] = 1
act(code, "attack", target=1, atk=[{"id": card(g, 0, "Test Bear")["id"], "p": 2}])
settle(g, code)
ck(g.get("monarch") == 0, "Monarch: Kampfschaden an den Monarchen macht den Angreifer zum Monarchen", logs(g, 6))

# Version 197: Mutational Advantage schützt Kreaturen mit Marken
code, g = table()
next(g["cards"][x] for x in g["seats"][1]["z"]["lib"] if g["cards"][x]["n"] == "Plains").update(n="Test Mutation", t="Instant", m="{1}{G}{U}")
setup(g, 1, hand=["Test Mutation"], bf=["Forest", "Island", "Island", "Test Ogre", "Test Knight"])
card(g, 1, "Test Ogre")["cnt"] = 1; card(g, 1, "Test Knight")["cnt"] = 2
setup(g, 0, hand=["Test Wrath"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Wrath", "hand")["id"], pay=[])
settle(g, code)
L = logs(g, 30)
ck(card(g, 1, "Test Ogre") is not None and card(g, 1, "Test Knight") is not None and card(g, 1, "Test Knight")["cnt"] == 3,
   "Mutational Advantage: Oger und Ritter mit Marken überleben, Proliferate", L[-10:])
# Version 202: Everybody Lives! als Antwort auf eine Massenentfernung
code, g = table()
next(g["cards"][x] for x in g["seats"][1]["z"]["lib"] if g["cards"][x]["n"] == "Plains").update(n="Test Everybody", t="Instant", m="{1}{W}")
setup(g, 1, hand=["Test Everybody"], bf=["Plains", "Plains", "Test Ogre", "Test Knight"])
setup(g, 0, hand=["Test Wrath"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Wrath", "hand")["id"], pay=[])
settle(g, code)
L = logs(g, 30)
ck(card(g, 1, "Test Ogre") is not None and card(g, 1, "Test Knight") is not None and
   any("kein Spieler kann in diesem Zug Leben verlieren" in l for l in L), "Everybody Lives!: Oger und Ritter überleben Test Wrath", L[-10:])
code, g = table()  # Version 212: Schildmarken (Regel 122.1c)
setup(g, 1, bf=["Plains"] * 2 + ["Test Knight", "Test Ogre"])
setup(g, 0, hand=["Test Wrath"], bf=["Plains"] * 4 + ["Test Bear"])
kn_ = card(g, 1, "Test Knight"); be_ = card(g, 0, "Test Bear")
kn_["kwc"] = ["Schild"]
r_ = act(code, "shield", id=be_["id"], d=1)
ck(be_.get("kwc") == ["Schild"], "Schildmarke per Knopf auf eigene Kreatur", r_ if isinstance(r_, dict) and r_.get("error") else "")
act(code, "play", id=card(g, 0, "Test Wrath", "hand")["id"], pay=[])
settle(g, code)
act(code, "wipe", what=["creature"], src="Test Wrath")
settle(g, code)
L = logs(g, 30)
ck(card(g, 1, "Test Knight") is not None and not kn_.get("kwc") and card(g, 1, "Test Ogre") is None and card(g, 0, "Test Bear") is not None
   and sum("Schildmarke wird entfernt" in l for l in L) == 2, "Schildmarken: Ritter und Bär überleben Test Wrath, Marken weg, Oger geht", L[-10:])

ck(M.ot_counter_norm("Gift a card\nCounter target creature spell. If the gift was promised, instead counter target spell.") == "Counter target creature spell.",
   "Long River's Pull: ohne Geschenk nur Kreaturenzauber")

code, g = table()
setup(g, 1, hand=["Test Dismiss"], bf=["Plains"] * 2 + ["Test Knight", "Test Ogre"])
card(g, 1, "Test Dismiss", "hand").update(n="Test Maneuver", m="{1}{W}")  # Test Maneuver steht nicht im Testdeck
setup(g, 0, hand=["Test Wrath"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Wrath", "hand")["id"], pay=[])
settle(g, code)
act(code, "wipe", what=["creature"], src="Test Wrath")
settle(g, code)
L = logs(g, 30)
ck("Computer antwortet auf Test Wrath mit Test Maneuver." in L and card(g, 1, "Test Knight") is not None and card(g, 1, "Test Ogre") is not None
   and any("ist unzerstörbar und bleibt liegen (Regel 702.12b)." in l for l in L),
   "Schutzzauber als Antwort auf die Massenentfernung des Gegners: Kreaturen bleiben liegen", L[-12:])

code, g = table()  # Version 165: Tamiyo's Safekeeping rettet die wertvollste Karte
setup(g, 1, hand=["Test Dismiss"], bf=["Plains"] * 2 + ["Test Knight", "Test Ogre"])
card(g, 1, "Test Dismiss", "hand").update(n="Test Safekeeping", m="{W}")
setup(g, 0, hand=["Test Wrath"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Wrath", "hand")["id"], pay=[])
settle(g, code)
act(code, "wipe", what=["creature"], src="Test Wrath")
settle(g, code)
L = logs(g, 30)
ck("Computer antwortet auf Test Wrath mit Test Safekeeping." in L and card(g, 1, "Test Knight") is not None and card(g, 1, "Test Ogre") is None,
   "Safekeeping: der Ritter (Manawert 4) bleibt, der Oger geht", L[-12:])

code, g = table()  # Version 165: Invisible Force Field schützt bis zu vier Karten
setup(g, 1, hand=["Test Dismiss"], bf=["Plains"] * 2 + ["Test Knight", "Test Ogre"])
card(g, 1, "Test Dismiss", "hand").update(n="Test Forcefield", m="{1}{W}")
setup(g, 0, hand=["Test Wrath"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Wrath", "hand")["id"], pay=[])
settle(g, code)
act(code, "wipe", what=["creature"], src="Test Wrath")
settle(g, code)
L = logs(g, 30)
ck("Computer antwortet auf Test Wrath mit Test Forcefield." in L and card(g, 1, "Test Knight") is not None and card(g, 1, "Test Ogre") is not None,
   "Forcefield: Ritter und Oger bleiben liegen", L[-12:])

code, g = table()  # ein Oger allein ist keinen Schutzzauber wert
setup(g, 1, hand=["Test Dismiss"], bf=["Plains"] * 2 + ["Test Ogre"])
card(g, 1, "Test Dismiss", "hand").update(n="Test Safekeeping", m="{W}")
setup(g, 0, hand=["Test Wrath"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Wrath", "hand")["id"], pay=[])
settle(g, code)
ck(not any("mit Test Safekeeping" in l for l in logs(g, 30)), "Safekeeping: nicht für einen Oger (Manawert 3)")

code, g = table()
setup(g, 1, hand=["Test Dismiss"], bf=["Island"] * 2)
card(g, 1, "Test Dismiss", "hand").update(n="Test Offer", m="{1}{U}")  # Test Offer steht nicht im Testdeck
setup(g, 0, hand=["Test Walker"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Walker", "hand")["id"], pay=[])
settle(g, code)
L = logs(g, 20)
ck("Computer: Test Offer neutralisiert Test Walker." in L and "Test Offer: Mensch erhält 2 × Token Treasure (Ausgleich laut Karte)." in L
   and sum(1 for x in g["seats"][0]["z"]["bf"] if g["cards"][x]["n"] == "Treasure") == 2,
   "Gegenzauber mit Ausgleich: neutralisiert, der Gegner erhält zwei Schätze", L[-8:])

code, g = table()  # Version 117: Arcane Denial, verzögertes Ziehen in der Versorgungsphase des nächsten Zuges
setup(g, 1, hand=["Test Dismiss"], bf=["Island"] * 2)
card(g, 1, "Test Dismiss", "hand").update(n="Test Denial", m="{1}{U}")  # Test Denial steht nicht im Testdeck
setup(g, 0, hand=["Test Walker"], bf=["Plains"] * 4)
act(code, "play", id=card(g, 0, "Test Walker", "hand")["id"], pay=[])
settle(g, code)
L = logs(g, 20)
ok1 = "Computer: Test Denial neutralisiert Test Walker." in L and len(g.get("delayed") or []) == 1
h1 = len(g["seats"][1]["z"]["hand"])
act(code, "pass")
L = logs(g, 10)
ck(ok1 and "Test Denial: Mensch darf bis zu 2 Karten ziehen." in L and any(p_["kind"] == "choice" and p_["to"] == 0 for p_ in g["prompts"])
   and "Test Denial: Computer zieht 1 Karte (verzögerter Auslöser)." in L and not g.get("delayed"),
   "Arcane Denial: neutralisiert, im nächsten Zug zieht der Computer 1, der Mensch darf 2", L[-6:])

code, g = table()
setup(g, 1, hand=["Test Pongify"], bf=["Island"])
setup(g, 0, bf=["Test Brute"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, "Test Brute")["id"], "p": 4}])
settle(g, code)
L = logs(g, 20)
ck(card(g, 0, "Test Brute", "gy") is not None and card(g, 1, "Test Pongify", "gy") is not None, "Pongify zerstört den großen Angreifer", L[-8:])
ck(any("Its controller creates a 3/3 green Ape creature token" in t for t in L), "der Affe für den Gegner wird mitgeteilt", L[-8:])

code, g = table()  # Version 109: Condemn gegen den großen Angreifer
setup(g, 1, hand=["Test Condemn"], bf=["Plains"])
setup(g, 0, bf=["Test Brute"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, "Test Brute")["id"], "p": 4}])
settle(g, code)
L = logs(g, 20)
ck(card(g, 0, "Test Brute", "bf") is None and card(g, 1, "Test Condemn", "gy") is not None
   and any("Its controller gains life equal to its toughness" in t for t in L), "Condemn: Angreifer unter die Bibliothek, Ausgleich angesagt", L[-8:])

code, g = table()  # Version 139: Aetherize gegen einen großen Angriff
setup(g, 1, hand=["Test Aetherize"], bf=["Island"] * 4)
setup(g, 0, bf=["Test Brute", "Test Ogre", "Test Bear"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3), ("Test Bear", 2))])
settle(g, code)
L = logs(g, 20)
ck(all(card(g, 0, n, "hand") is not None for n in ("Test Brute", "Test Ogre", "Test Bear")) and card(g, 1, "Test Aetherize", "gy") is not None
   and g["seats"][1]["life"] == 40, "Aetherize: alle drei Angreifer zurück auf die Hand, kein Schaden", L[-8:])

code, g = table()  # kleiner Angriff: Aetherize bleibt auf der Hand
setup(g, 1, hand=["Test Aetherize"], bf=["Island"] * 4)
setup(g, 0, bf=["Test Bear"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, "Test Bear")["id"], "p": 2}])
settle(g, code)
ck(card(g, 1, "Test Aetherize", "hand") is not None, "Aetherize: gegen einen Bären nicht verschwendet", logs(g, 8))

code, g = table()  # Aetherspouts: Angreifer oben auf die Bibliothek
setup(g, 1, hand=["Test Spouts"], bf=["Island"] * 5)
setup(g, 0, bf=["Test Brute", "Test Ogre", "Test Bear"])
lib0 = len(g["seats"][0]["z"]["lib"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3), ("Test Bear", 2))])
settle(g, code)
ck(len(g["seats"][0]["z"]["lib"]) == lib0 + 3 and card(g, 0, "Test Brute", "bf") is None, "Aetherspouts: drei Angreifer oben auf die Bibliothek", logs(g, 8))

code, g = table()  # Version 142: Inkshield verhindert den Kampfschaden und erzeugt Inklings
setup(g, 1, hand=["Test Inkshield"], bf=["Plains", "Plains", "Plains", "Swamp", "Swamp"])
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
ink = [x for x in g["seats"][1]["z"]["bf"] if g["cards"][x]["n"] == "Inkling 2/1"]
ck(g["seats"][1]["life"] == 40 and len(ink) == 7 and card(g, 1, "Test Inkshield", "gy") is not None,
   "Inkshield: 7 Schaden verhindert, 7 Inklings", (g["seats"][1]["life"], len(ink), L[-8:]))

code, g = table()  # Entrapment Maneuver: der Angreifer opfert eine Kreatur, Soldaten nach ihrer Widerstandskraft
setup(g, 1, hand=["Test Entrap"], bf=["Plains"] * 4)
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
sold = [x for x in g["seats"][1]["z"]["bf"] if g["cards"][x]["n"] == "Soldier 1/1"]
ck(card(g, 1, "Test Entrap", "gy") is not None and (card(g, 0, "Test Brute", "bf") is None or card(g, 0, "Test Ogre", "bf") is None) and len(sold) >= 2,
   "Entrapment Maneuver: ein Angreifer geopfert, Soldaten nach Widerstandskraft", (len(sold), L[-8:]))

code, g = table()  # Version 273: Schutz verhindert Schaden, aber keine „Destroy all“-Massenentfernung (Regel 702.16)
setup(g, 1, bf=["Test Ogre", "Test Knight"])
for n_ in ("Test Ogre", "Test Knight"):
    card(g, 1, n_)["eot"] = {"p": 0, "t": 0, "kw": ["Protection From Each Color"]}
act(code, "wipe", what=["t5"], src="Test Wrath", dmg=True)
settle(g, code)
ck(card(g, 1, "Test Ogre") is not None and card(g, 1, "Test Knight") is not None, "Schutz vor jeder Farbe: Schaden einer weißen Quelle trifft nicht", logs(g, 6))
act(code, "wipe", what=["creature"], src="Test Wrath")
settle(g, code)
ck(card(g, 1, "Test Ogre") is None and card(g, 1, "Test Knight") is None, "Schutz vor jeder Farbe: „Destroy all creatures“ zerstört trotzdem", logs(g, 6))

code, g = table()  # Version 272: Channeled Force – X Karten abwerfen, X ziehen, X Schaden an die gefährlichste Kreatur
next(g["cards"][x] for x in g["seats"][1]["z"]["lib"] if g["cards"][x]["n"] == "Plains").update(n="Test Channel", t="Instant", m="{2}{U}{R}")
setup(g, 1, hand=["Test Channel", "Plains", "Plains", "Plains", "Plains"], bf=["Island", "Mountain", "Island", "Island", "Island", "Island"])
setup(g, 0, bf=["Test Ogre"])
bot_turn(g, code)
L = logs(g, 30)
ck(any("wählt für Test Channel X = 3 und wirft" in l for l in L) and card(g, 0, "Test Ogre", "bf") is None and card(g, 1, "Test Channel", "gy") is not None,
   "Channeled Force: X = 3 abgeworfen, Oger durch 3 Schaden zerstört", L[-10:])

code, g = table()  # Version 268: Wing Shards – ein Angreifer wird geopfert, keine Spielsteine
next(g["cards"][x] for x in g["seats"][1]["z"]["lib"] if g["cards"][x]["n"] == "Plains").update(n="Test Shards", t="Instant", m="{1}{W}{W}")
setup(g, 1, hand=["Test Shards"], bf=["Plains"] * 3)
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
ck(card(g, 1, "Test Shards", "gy") is not None and (card(g, 0, "Test Brute", "bf") is None or card(g, 0, "Test Ogre", "bf") is None)
   and not any(g["cards"][x]["n"] == "Soldier 1/1" for x in g["seats"][1]["z"]["bf"]), "Wing Shards: ein Angreifer geopfert, keine Soldaten", L[-8:])

code, g = table()  # Version 143: Arachnogenesis – Spinnen je Angreifer, kein Kampfschaden
setup(g, 1, hand=["Test Spiders"], bf=["Forest", "Forest", "Plains"])
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
spi = [x for x in g["seats"][1]["z"]["bf"] if g["cards"][x]["n"] == "Spider 1/2"]
ck(g["seats"][1]["life"] == 40 and len(spi) == 2, "Arachnogenesis: 2 Spinnen, kein Schaden", (g["seats"][1]["life"], len(spi), L[-8:]))

code, g = table()  # Version 145: Psychosis Crawler – Stärke = Handkarten des Besitzers, auch als Blocker
setup(g, 1, bf=["Test Ogre"])
setup(g, 0, hand=["Plains", "Island", "Swamp", "Forest"])
crid = M.ot_newcard(g, 0, {"name": "Test Crawler", "type": "Artifact Creature — Phyrexian Horror", "mana": "{5}"}, etb=0)
g["seats"][0]["z"]["bf"].append(crid)
cr = g["cards"][crid]
ck(M.ot_bot_pt(g, cr) == (len(g["seats"][0]["z"]["hand"]),) * 2, "Crawler: Stärke/Widerstand = Handkarten des Besitzers", M.ot_bot_pt(g, cr))
g["active"], g["phase"], g["tn"] = 1, "combat", g.get("tn", 0) + 1
h0 = len(g["seats"][0]["z"]["hand"])
og = card(g, 1, "Test Ogre")
M.ot_act(code, g["seats"][1]["client"], "attack", {"target": 0, "atk": [{"id": og["id"], "p": 3}]}, 0, M.db)
pa = next(p_ for p_ in g["prompts"] if p_["kind"] == "attack" and p_["state"] == "open")
act(code, "answer", pid=pa["id"], blocks={og["id"]: crid})
settle(g, code)
f_ = (pa.get("fights") or [{}])[0]
ck(f_.get("bp") == h0 and card(g, 1, "Test Ogre", "gy") is not None and crid in g["seats"][0]["z"]["bf"],
   "Crawler blockt: festgehaltene Stärke = Handkarten, der 3/3-Angreifer stirbt, Crawler (4/4) überlebt", (f_, logs(g, 8)))
ck(len(g["seats"][0]["z"]["hand"]) != h0, "Crawler: Handgröße ändert sich nach dem Kampf (darum zählt die beim Kampf festgehaltene Stärke)", len(g["seats"][0]["z"]["hand"]))

code, g = table()  # Version 147: dieselbe Kreatur betritt zweimal im selben Zug, beide Male lösen Betreten-Auslöser aus (Whitemane Lion)
setup(g, 1, bf=["Plains"])
setup(g, 0)
g["active"], g["phase"] = 1, "main1"
g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g.get("tn", 0)
hr = M.ot_newcard(g, 1, {"name": "Test Innkeeper", "type": "Creature — Halfling Citizen", "mana": "{1}{G}"}, etb=0)
hc = g["cards"][hr]
g["seats"][1]["z"]["hand"].append(hr)
nx = []
for _ in range(2):
    M.ot_move(g, 1, hc, "hand", "bf")
    nx.append(M.ot_bot_next(g, 1))
    M.ot_move(g, 1, hc, "bf", "hand")
ck(all(x_ and x_[0] == "botfx" and x_[1].get("kind") == "etb" and hr in x_[1].get("ids", []) for x_ in nx),
   "Zweimal Betreten im selben Zug: der Computer führt den Auslöser beide Male aus", nx)

code, g = table()  # Crawler beim Computer: „Whenever you draw a card, each opponent loses 1 life“
setup(g, 1, hand=["Island", "Swamp"], bf=["Plains"])
setup(g, 0)
crid = M.ot_newcard(g, 1, {"name": "Test Crawler", "type": "Artifact Creature — Phyrexian Horror", "mana": "{5}"}, etb=0)
g["seats"][1]["z"]["bf"].append(crid)
l0 = g["seats"][0]["life"]
g["tn"] = g.get("tn", 0) + 1
g["active"], g["phase"] = 1, "upkeep"
M.ot_bot_run(g, code)
ck(sum(1 for l in g["log"] if l[2].startswith("Test Crawler: Mensch verliert 1 Leben")) >= 1, "Crawler des Computers: Ziehen im Zug kostet den Gegner 1 Leben",
   (g["seats"][0]["life"], logs(g, 6)))  # Version 175: unabhängig von zufällig gezogenen Schadenszaubern

code, g = table()  # verwaister Stapeleintrag hängt den Zugwechsel nicht auf
setup(g, 0, bf=["Plains"])
g["stack"] = ["gibtesnicht"]
M.ot_resolve(g, "gibtesnicht")
ck(not g["stack"], "Stapel: verwaister Eintrag wird beim Auflösen entfernt", g["stack"])

# ------------------------------------------------------------------ Version 83: Spellslinger, Mill, Tokens/Anthems, leere Bibliothek
code, g = table()
setup(g, 1, hand=["Test Insight"], bf=["Test Pyromancer", "Island", "Island"])
setup(g, 0)
bot_turn(g, code)
L = logs(g, 20)
ck(any(t.startswith("Test Pyromancer: Computer erzeugt 1 × Token Elemental 1/1") for t in L) and card(g, 1, "Test Insight", "gy") is not None,
   "Auslöser beim Wirken eines Spontanzaubers/einer Hexerei erzeugt den Token", L[-8:])
ck(not any("Bitte selbst ausführen – Test Pyromancer" in t for t in L), "Pyromancer-Auslöser wird nicht mehr nur gemeldet", L[-8:])
ck(M.ot_bot_triggers(g, card(g, 1, "Test Pyromancer")) == ([], []), "Auslöser beim Wirken wird beim Betreten nicht gemeldet")

code, g = table()
setup(g, 1, hand=["Test Scour"], bf=["Island"])
setup(g, 0)
lib0 = len(g["seats"][0]["z"]["lib"])
bot_turn(g, code)
ck(lib0 - len(g["seats"][0]["z"]["lib"]) in (5, 6, 10, 11) and any(t.startswith("Test Scour: Mensch legt 5 Karten aus der Bibliothek in den Friedhof") for t in logs(g, 10)),
   "Mill-Hexerei trifft die Bibliothek des Gegners", logs(g, 8))

code, g = table()
setup(g, 1, hand=["Island"], bf=["Test Crab"])
setup(g, 0)
lib0 = len(g["seats"][0]["z"]["lib"])
bot_turn(g, code)
ck(len(g["seats"][0]["z"]["lib"]) in (lib0 - 3, lib0 - 4) and any(t.startswith("Test Crab: Mensch legt 3 Karten") for t in logs(g, 10)),
   "Landfall: Land gespielt, Gegner legt 3 Karten in den Friedhof", logs(g, 8))

code, g = table()
setup(g, 1, bf=["Test Corrosion", "Island"])
setup(g, 0)
lib0 = len(g["seats"][0]["z"]["lib"])
g["tn"] = g.get("tn", 0) + 1
g["active"], g["phase"] = 1, "draw"
M.ot_bot_run(g, code)
drive(g, code)
ck(lib0 - len(g["seats"][0]["z"]["lib"]) >= 2 and any(l[2].startswith("Test Corrosion: Mensch legt 2 Karten") for l in g["log"]),  # Version 176: weitere Züge erlaubt
   "„Whenever you draw a card“: Gegner legt 2 Karten in den Friedhof", logs(g, 8))

code, g = table()
g["seats"][0]["z"]["gy"] += g["seats"][0]["z"]["lib"]
g["seats"][0]["z"]["lib"] = []
r = act(code, "draw")
ck(g["status"] == "done" and g["winner"] == 1 and any("Mensch scheidet aus (leere Bibliothek)." in t for t in logs(g, 6)),
   "Ziehen aus leerer Bibliothek: der Spieler verliert (704.5b)", logs(g, 6))

code, g = table()
setup(g, 1, bf=["Test Anthem", "Test Bear"])
ck(M.ot_bot_pt(g, card(g, 1, "Test Bear")) == (3, 3), "„Creatures you control get +1/+1“ wird eingerechnet", M.ot_bot_pt(g, card(g, 1, "Test Bear")))
setup(g, 0, bf=["Test Bear"])
ck(M.ot_bot_pt(g, card(g, 0, "Test Bear")) == (2, 2), "Anthem gilt nicht für Kreaturen des Gegners")

code, g = table()
setup(g, 1, hand=["Test Knight"], bf=["Test Voice"] + ["Plains"] * 5)
setup(g, 0)
life0 = g["seats"][1]["life"]
bot_turn(g, code)
kn = card(g, 1, "Test Knight")
L = logs(g, 20)
ck(kn is not None and g["seats"][1]["life"] == life0 + M.ot_bot_pt(g, kn)[1] and any(t.startswith("Test Voice: Computer gewinnt") for t in L),
   "Trostani-Auslöser: Leben in Höhe des Widerstands der neuen Kreatur", (g["seats"][1]["life"], life0, L[-6:]))

code, g = table()
setup(g, 1, hand=["Test Twice"], bf=["Island", "Island"])
c_ = card(g, 1, "Test Twice", "hand")
ck(M.ot_bot_fx_plan(g, 1, c_, "Draw a card.\nFlashback {2}{U}") is not None, "Rückblende-Zeile verhindert das Wirken nicht mehr")
setup(g, 1, bf=["Test Archmage"])
c_ = card(g, 1, "Test Archmage")
ck(M.ot_bot_fx_plan(g, 1, c_, "Put a +1/+1 counter on up to one target creature") is not None, "Ajani +1: Marke auf eigene Kreatur")

code, g = table()
setup(g, 1, hand=["Test Bolt"], bf=["Mountain"])
setup(g, 0, bf=["Test Brute"])
life0 = g["seats"][0]["life"]
bot_turn(g, code)
first_ = next((t for t in logs(g, 12) if "mit Test Bolt" in t and "zielt auf" in t), "")  # Version 247: eine nachgezogene zweite Bolt darf den Spieler treffen
ck(card(g, 0, "Test Brute", "gy") is not None and "Test Brute" in first_,
   "„any target“: Brennschaden tötet die gefährliche Kreatur statt den Spieler zu treffen", logs(g, 8))

code, g = table()
setup(g, 1, hand=["Test Bolt"], bf=["Mountain"])
setup(g, 0, bf=["Test Bear"])
life0 = g["seats"][0]["life"]
bot_turn(g, code)
ck(card(g, 0, "Test Bear") is not None and g["seats"][0]["life"] == life0 - 3, "kleine Kreatur: Brennschaden geht an den Spieler", logs(g, 8))

code, g = table()
setup(g, 0, bf=["Plains"], hand=["Test Insight"])
setup(g, 1, bf=["Test Study"] if False else [])
deck_ok = M.ot_spell_fits(card(g, 0, "Test Insight", "hand"), "instant or sorcery") and not M.ot_spell_fits(card(g, 0, "Test Insight", "hand"), "creature")
ck(deck_ok, "Zauberart für Auslöser beim Wirken wird erkannt")

# ------------------------------------------------------------------ Version 84: Auslöser bei Angriff, Kampfschaden, Kampfbeginn, Endsegment
code, g = table()
setup(g, 1, bf=["Test Captain"])
setup(g, 0)
bot_turn(g, code)
L = logs(g, 30)
ck(any(t.startswith("Test Captain: Computer erzeugt 1 × Token Soldier 1/1") for t in L) and card(g, 1, "Soldier 1/1") is not None,
   "Kampfschaden an einem Spieler: Precinct-Captain-Auslöser erzeugt den Token", L[-10:])
ck(M.ot_bot_triggers(g, card(g, 1, "Test Captain")) == ([], []), "Kampfschaden-Auslöser wird beim Betreten nicht gemeldet")

code, g = table()
setup(g, 1, bf=["Test Rally", "Test Bear"])
setup(g, 0)
life0 = g["seats"][0]["life"]
bot_turn(g, code)
L = logs(g, 30)
ck(card(g, 1, "Test Bear")["cnt"] == 1 and g["seats"][0]["life"] == life0 - 3 and any(t.startswith("Test Rally: Test Bear bekommt 1 +1/+1-Marke") for t in L),
   "„Whenever a creature you control attacks“: Marke auf den Angreifer, zählt im Kampfschaden", (g["seats"][0]["life"], life0, L[-10:]))

code, g = table()
setup(g, 1, bf=["Test Raider"])
setup(g, 0)
life0 = g["seats"][0]["life"]
bot_turn(g, code)
L = logs(g, 30)
ck(g["seats"][0]["life"] == life0 - 2 and any(t.startswith("Test Raider: Mensch verliert 1 Leben") for t in L),
   "„Whenever you attack“: Gegner verliert 1 Leben, dazu 1 Kampfschaden", (g["seats"][0]["life"], life0, L[-10:]))

code, g = table()
setup(g, 1, bf=["Test Banner"])
setup(g, 0)
bot_turn(g, code)
L = logs(g, 30)
ck(any("Beginn des Kampfes" in t for t in L) and any(t.startswith("Test Banner: Computer erzeugt 1 × Token Soldier 1/1") for t in L),
   "Kampfbeginn-Auslöser erzeugt den Token", L[-10:])
ck(M.ot_bot_triggers(g, card(g, 1, "Test Banner")) == ([], []), "Kampfbeginn-Auslöser wird beim Betreten nicht gemeldet")

code, g = table()
setup(g, 1, bf=["Test Archive"])
setup(g, 0)
hand0 = len(g["seats"][1]["z"]["hand"])
bot_turn(g, code)
L = logs(g, 30)
ck(any(t.startswith("Test Archive: Computer zieht 1 Karte") for t in L) and g["active"] == 0,
   "Endsegment-Auslöser: Computer zieht eine Karte und beendet dann den Zug", L[-10:])
i_end = max(k for k, t in enumerate(L) if t.startswith("Test Archive"))
ck(not any("wirkt" in t for t in L[i_end:]), "nach dem Endsegment wirkt der Computer nichts mehr", L[i_end:])

code, g = table()
setup(g, 1, hand=["Test Insight", "Test Bear"], bf=["Test Mizzix", "Island"])
setup(g, 0)
g["seats"][1]["exp"] = 1
ins, bear = card(g, 1, "Test Insight", "hand"), card(g, 1, "Test Bear", "hand")
ck(M.ot_cost_less(g, 1, ins) == 1 and M.ot_cost_less(g, 1, bear) == 0, "Mizzix: Spontanzauber/Hexereien kosten 1 weniger je Erfahrungsmarke")
bot_turn(g, code)
L = logs(g, 30)
ck(card(g, 1, "Test Insight", "gy") is not None and g["seats"][1]["exp"] == 2
   and any("Computer bekommt eine Erfahrungsmarke (jetzt 2)" in t for t in L),
   "Test Insight ({1}{U}) mit einem Island gewirkt (1 weniger), danach Erfahrungsmarke", L[-10:])
ck(M.ot_bot_triggers(g, card(g, 1, "Test Mizzix")) == ([], []), "Erfahrungs-Auslöser wird beim Betreten nicht gemeldet")

code, g = table()
setup(g, 1, bf=["Test Emmara", "Test Ascension"])
setup(g, 0)
bot_turn(g, code)
L = logs(g, 30)
ck(any(t.startswith("Test Emmara: Computer erzeugt 1 × Token Soldier 1/1 (Lifelink)") for t in L),
   "„Whenever this creature becomes tapped“: Angriff tappt Emmara, Token mit Lebensverknüpfung", L[-10:])
asc = card(g, 1, "Test Ascension")
ck(asc["cnt"] == 1 and any(t.startswith("Test Ascension: bekommt 1 Quest-Marke") for t in L), "Beastmaster: Quest-Marke beim Angriff", L[-10:])
asc["cnt"] = 7
ck(M.ot_bot_pt(g, card(g, 1, "Test Emmara")) == (5, 8), "Beastmaster ab 7 Quest-Marken: +5/+5", M.ot_bot_pt(g, card(g, 1, "Test Emmara")))

# Version 85: „becomes tapped“ auch außerhalb des Angriffs (Normans Hinweis), nicht beim Enttappen
code, g = table()
setup(g, 1, bf=["Test Emmara"])
setup(g, 0)
g["active"] = 1
bc, em = g["seats"][1]["client"], card(g, 1, "Test Emmara")
n0 = len(g["seats"][1]["z"]["bf"])
M.ot_act(code, bc, "tap", {"id": em["id"]}, 0, M.db)
ck(len(g["seats"][1]["z"]["bf"]) == n0 + 1 and any(t.startswith("Test Emmara: Computer erzeugt 1 × Token Soldier") for t in logs(g, 10)),
   "„becomes tapped“: Tappen durch einen Effekt (nicht im Angriff) löst aus", logs(g, 6))
M.ot_act(code, bc, "tap", {"id": em["id"]}, 0, M.db)  # enttappen
ck(len(g["seats"][1]["z"]["bf"]) == n0 + 1, "Enttappen löst nicht aus", logs(g, 4))
bot_turn(g, code)
ck(sum(t.startswith("Test Emmara: Computer erzeugt") for t in logs(g, 40)) == 2, "beim Angriff genau einmal ausgelöst", logs(g, 20))

code, g = table()
setup(g, 1, hand=["Test Bear"], bf=["Test Ranger", "Forest", "Forest"])
setup(g, 0)
bot_turn(g, code)
ck(card(g, 1, "Test Bear")["cnt"] == 1 and card(g, 1, "Test Ranger")["cnt"] == 1, "Juniper Order Ranger: Marke auf neue Kreatur und auf sich selbst",
   logs(g, 10))

code, g = table()
setup(g, 1, hand=["Test Walker"], bf=["Test Walker"] + ["Plains"] * 4)
setup(g, 0)
bot_turn(g, code)
ck(card(g, 1, "Test Walker", "hand") is not None and sum(g["cards"][x]["n"] == "Test Walker" for x in g["seats"][1]["z"]["bf"]) == 1,
   "Legendenregel: kein zweiter gleichnamiger legendärer Planeswalker", logs(g, 10))

# ------------------------------------------------------------------ unbekannte Muster werden nicht halb ausgeführt
c_ = {"n": "Probe", "o": 1, "id": "x"}
ck(not M.ot_bot_fx_plan(g, 1, c_, "If you control a Swamp, draw a card") and M.ot_bot_fx_plan(g, 1, c_, "If the moon is full, draw a card") is None,
   "nicht erfüllte und unbekannte Bedingungen werden nicht ausgeführt")
ck(M.ot_bot_fx_plan(g, 1, c_, "draw a card, then predict the weather of next week") is None, "unbekannter Teil: ganz melden")
ck(M.ot_bot_fx_plan(g, 1, c_, "you draw a card and you lose 1 life") is not None, "zusammengesetzter Satz wird erkannt")
ck(M.ot_bot_fx_plan(g, 1, c_, "you draw a card and lose 1 life.") is not None, "„and lose“ ohne zweites „you“ (Phyrexian Arena)")

# ------------------------------------------------------------------ Version 86: Bedrohung, Zielwahl, Massenentfernung
def extra(g, seat, name, typ, mana, zone="hand"):
    """Karte aus der Testdatenbank, die in keinem Deck steckt, in eine Zone legen."""
    cid = M.ot_newcard(g, seat, {"name": name, "type": typ, "mana": mana}, etb=g.get("tn", 0) - 1)
    g["seats"][seat]["z"][zone].append(cid)
    return g["cards"][cid]


code, g = table()  # Version 175: Chant of Vitu-Ghazi verhindert allen Kreaturenschaden, Leben dafür (bei tödlichem Angriff)
setup(g, 1, bf=["Plains"] * 4)
extra(g, 1, "Test Chant", "Instant", "{3}{W}")
g["seats"][1]["life"] = 6
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
ck(g["seats"][1]["life"] == 13 and card(g, 1, "Test Chant", "gy") is not None, "Chant of Vitu-Ghazi: 7 Schaden verhindert, 7 Leben", (g["seats"][1]["life"], L[-6:]))

code, g = table()  # Version 234: Mandate of Peace – Kampfphase endet, kein Schaden
setup(g, 1, bf=["Plains", "Plains"])
extra(g, 1, "Test Mandate", "Instant", "{1}{W}")
g["seats"][1]["life"] = 6
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
ck(g["seats"][1]["life"] == 6 and card(g, 1, "Test Mandate", "gy") is not None and any("beendet die Kampfphase" in str(l) for l in L)
   and any("keine Zauber wirken" in str(l) for l in L), "Mandate of Peace: Kampfphase beendet", (g["seats"][1]["life"], L[-6:]))

code, g = table()  # Version 233: Prismatic Strands – Rot gewählt, beide roten Angreifer verursachen keinen Schaden
setup(g, 1, bf=["Plains", "Plains", "Plains"])
extra(g, 1, "Test Strands", "Instant", "{2}{W}")
g["seats"][1]["life"] = 6
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
ck(g["seats"][1]["life"] == 6 and card(g, 1, "Test Strands", "gy") is not None and any("wählt Rot" in str(l) for l in L),
   "Prismatic Strands: Rot gewählt, kein Schaden", (g["seats"][1]["life"], L[-6:]))

code, g = table()  # Version 233: Nemesis Trap – größten Angreifer ins Exil, Kopie bis zum Endsegment
setup(g, 1, bf=["Swamp", "Swamp", "Plains", "Plains", "Plains", "Plains"])
extra(g, 1, "Test Nemesis", "Instant — Trap", "{4}{B}{B}")
g["seats"][1]["life"] = 6
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 30)
tk_ = [g["cards"][x] for x in g["seats"][1]["z"]["bf"] if g["cards"][x]["n"] == "Test Brute" and g["cards"][x]["tok"]]
ck(g["seats"][1]["life"] >= 3 and card(g, 0, "Test Brute", "ex") is not None and len(tk_) == 1 and tk_[0].get("exend"),
   "Nemesis Trap: Brute im Exil, Kopie beim Computer", (g["seats"][1]["life"], L[-8:]))
with M.OT_LOCK:
    M.ot_end_step(g)
ck(not any(g["cards"][x].get("exend") for x in g["seats"][1]["z"]["bf"]), "Nemesis Trap: Kopie zum Endsegment ins Exil")

code, g = table()  # Version 232: Eliminate the Competition – Elf opfern, stärkste gegnerische Kreatur zerstören
setup(g, 1, bf=["Swamp", "Swamp", "Swamp", "Plains", "Plains"])
extra(g, 1, "Test Eliminate", "Sorcery", "{4}{B}")
extra(g, 1, "Test Elf", "Creature — Elf Druid", "{G}", zone="bf")
extra(g, 0, "Test Giant", "Creature — Giant", "{4}{G}{G}", zone="bf")
bot_turn(g, code)
settle(g, code)
L = logs(g, 40)
ck(card(g, 1, "Test Eliminate", "gy") is not None and card(g, 1, "Test Elf", "gy") is not None and card(g, 0, "Test Giant", "gy") is not None,
   "Eliminate the Competition: Elf geopfert, Riese zerstört", L[-10:])

code, g = table()  # Version 232: Skeletal Scrying – X Karten aus dem Friedhof ins Exil, X ziehen, X Leben
setup(g, 1, bf=["Swamp", "Swamp", "Swamp", "Plains"])
extra(g, 1, "Test Scrying", "Instant", "{X}{B}")
for _ in range(3):
    x_ = g["seats"][1]["z"]["lib"].pop()
    g["seats"][1]["z"]["gy"].append(x_)
l0 = g["seats"][1]["life"]
bot_turn(g, code)
settle(g, code)
L = logs(g, 40)
ck(card(g, 1, "Test Scrying", "gy") is not None and any("Test Scrying: Computer verliert 3 Leben" in str(l) for l in L) and len(g["seats"][1]["z"]["ex"]) >= 3
   and any("3 Karten aus dem Friedhof ins Exil (Zusatzkosten)" in str(l) for l in L), "Skeletal Scrying: X = 3", (l0 - g["seats"][1]["life"], L[-10:]))

code, g = table()  # Version 231: Hindervines – nur der Angreifer mit +1/+1-Marke verursacht Schaden
setup(g, 1, bf=["Forest", "Forest", "Plains"])
extra(g, 1, "Test Hindervines", "Instant", "{2}{G}")
g["seats"][1]["life"] = 6
setup(g, 0, bf=["Test Brute", "Test Ogre"])
card(g, 0, "Test Brute")["cnt"] = 1
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
ck(g["seats"][1]["life"] == 2 and card(g, 1, "Test Hindervines", "gy") is not None, "Hindervines: nur 4 Schaden vom Angreifer mit Marke", (g["seats"][1]["life"], L[-6:]))

code, g = table()  # Version 226: Tangle – Nebel, Angreifer enttappen im nächsten Zug nicht
setup(g, 1, bf=["Forest", "Forest"])
extra(g, 1, "Test Tangle", "Instant", "{1}{G}")
g["seats"][1]["life"] = 6
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
ck(g["seats"][1]["life"] == 6 and card(g, 1, "Test Tangle", "gy") is not None and card(g, 0, "Test Ogre").get("nountap"),
   "Tangle: Schaden verhindert, Angreifer eingefroren", (g["seats"][1]["life"], L[-6:]))

code, g = table()  # Version 226: Respite – Nebel und 1 Leben je Angreifer
setup(g, 1, bf=["Forest", "Forest"])
extra(g, 1, "Test Respite", "Instant", "{1}{G}")
g["seats"][1]["life"] = 6
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
ck(g["seats"][1]["life"] == 8 and card(g, 1, "Test Respite", "gy") is not None, "Respite: Schaden verhindert, 2 Leben", (g["seats"][1]["life"], L[-6:]))

code, g = table()  # Version 226: Obscuring Haze – Schaden der gegnerischen Kreaturen verhindert
setup(g, 1, bf=["Forest", "Forest", "Plains"])
extra(g, 1, "Test Haze", "Instant", "{2}{G}")
g["seats"][1]["life"] = 6
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
ck(g["seats"][1]["life"] == 6 and card(g, 1, "Test Haze", "gy") is not None, "Obscuring Haze: Schaden verhindert", (g["seats"][1]["life"], L[-6:]))

code, g = table()  # Version 225: Relentless Assault – Angriff, in Hauptphase 2 enttappen, zweiter Angriff
setup(g, 1, bf=["Mountain", "Mountain", "Plains", "Plains", "Test Ogre"])
extra(g, 1, "Test Assault", "Sorcery", "{2}{R}{R}")
l0 = g["seats"][0]["life"]
bot_turn(g, code)
settle(g, code)
L = logs(g, 40)
na_ = sum(1 for l in L if str(l).startswith("Computer greift Mensch an"))
ck(card(g, 1, "Test Assault", "gy") is not None and na_ == 2 and g["seats"][0]["life"] == l0 - 6,
   "Relentless Assault: zwei Angriffe mit dem Oger", (na_, l0 - g["seats"][0]["life"], L[-12:]))

code, g = table()  # Version 222: Life's Legacy – Oger (3/3) opfern, 3 Karten ziehen
setup(g, 1, bf=["Forest", "Forest", "Test Ogre"])
extra(g, 1, "Test Bequest", "Sorcery", "{1}{G}")
h0 = len(g["seats"][1]["z"]["hand"])
bot_turn(g, code)
L = logs(g, 25)
ck(card(g, 1, "Test Ogre", "gy") is not None and card(g, 1, "Test Bequest", "gy") is not None and any("Test Bequest: Computer zieht 3 Karten." in str(l) for l in L),
   "Life's Legacy: Oger geopfert, 3 Karten gezogen", (len(g["seats"][1]["z"]["hand"]) - h0, L[-6:]))

code, g = table()  # Version 222: Cathartic Reunion – zwei Karten abwerfen, drei ziehen
setup(g, 1, hand=["Plains", "Plains", "Test Bear", "Test Bear"], bf=["Mountain", "Mountain", "Plains", "Plains", "Plains"])
extra(g, 1, "Test Reunion", "Sorcery", "{1}{R}")
bot_turn(g, code)
L = logs(g, 30)
ck(card(g, 1, "Test Reunion", "gy") is not None and sum(1 for l in L if "(Zusatzkosten)" in str(l)) == 2,
   "Cathartic Reunion: zwei Karten abgeworfen", L[-8:])

code, g = table()  # Version 217: Darkness verhindert allen Kampfschaden (ohne Leben)
setup(g, 1, bf=["Swamp"] * 2)
extra(g, 1, "Test Darkness", "Instant", "{B}")
g["seats"][1]["life"] = 6
setup(g, 0, bf=["Test Brute", "Test Ogre"])
act(code, "attack", target=1, atk=[{"id": card(g, 0, n)["id"], "p": p} for n, p in (("Test Brute", 4), ("Test Ogre", 3))])
settle(g, code)
L = logs(g, 25)
ck(g["seats"][1]["life"] == 6 and card(g, 1, "Test Darkness", "gy") is not None, "Darkness: 7 Kampfschaden verhindert", (g["seats"][1]["life"], L[-6:]))

P = M.ot_bot_wipe_parse
ck(P("Destroy all creatures. They can't be regenerated.") == (["creature"], "destroy", False), "Wrath erkannt", P("Destroy all creatures."))
ck(P("Destroy all creatures you don't control.") == (["creature"], "destroy", True), "nur beim Gegner (Plague Wind)")
ck(P("Exile all creatures with mana value 3 or less.") == (["mvle3"], "exile", False), "Manawert-Grenze")
ck(P("Blasphemous Act deals 13 damage to each creature.") == (["t13"], "destroy", False), "Schaden an jeder Kreatur")
ck(P("All creatures get -2/-2 until end of turn.") == (["t2"], "destroy", False), "-N/-N für alle Kreaturen")
ck(P("Destroy target creature.") is None, "Einzelentfernung ist keine Massenentfernung")

code, g = table()
setup(g, 1, bf=["Mountain"] * 2 + ["Test Knight"])
extra(g, 1, "Test Pyroclasm", "Sorcery", "{1}{R}")
setup(g, 0, bf=["Test Bear"] * 3)
bot_turn(g, code)
ck(card(g, 0, "Test Bear") is None and card(g, 1, "Test Knight") is not None,
   "Pyroclasm: 2 Schaden räumt die Bären ab, der eigene 3/4-Ritter bleibt", logs(g, 12))

code, g = table()
setup(g, 1, bf=["Mountain"] * 2 + ["Test Bear"] * 2)
extra(g, 1, "Test Pyroclasm", "Sorcery", "{1}{R}")
setup(g, 0, bf=["Test Knight"])
bot_turn(g, code)
ck(card(g, 1, "Test Pyroclasm", "hand") is not None, "Pyroclasm bleibt auf der Hand, wenn nur eigene Kreaturen sterben", logs(g, 8))

code, g = table()
setup(g, 1, bf=["Mountain"] + ["Plains"] * 4)
extra(g, 1, "Test Blasphemy", "Sorcery", "{8}{R}")
setup(g, 0, bf=["Test Ogre", "Test Drake", "Test Knight", "Test Bear"])
bot_turn(g, code)
ck(card(g, 1, "Test Blasphemy", "gy") is not None and not any("Creature" in g["cards"][x]["t"] for x in g["seats"][0]["z"]["bf"]),
   "Blasphemous Act: kostet 4 weniger (4 Kreaturen) und wird mit 5 Mana gewirkt", logs(g, 12))

code, g = table()
setup(g, 1, bf=["Swamp"] * 5 + ["Test Bear"])
extra(g, 1, "Test Plague Wind", "Sorcery", "{4}{B}")
setup(g, 0, bf=["Test Ogre", "Test Bear"])
bot_turn(g, code)
L = logs(g, 12)
ck(card(g, 0, "Test Ogre") is None and card(g, 1, "Test Bear") is not None and any("(nur bei den Gegnern)" in t for t in L),
   "Plague Wind trifft nur die Kreaturen der Gegner", L)

code, g = table()
setup(g, 1, bf=["Swamp"] * 2 + ["Test Elf"])
extra(g, 1, "Test Shrivel", "Sorcery", "{1}{B}")
setup(g, 0, bf=["Test Elf"] * 3)
extra(g, 0, "Test Viper", "Creature — Snake", "{1}{G}", "bf")
bot_turn(g, code)
ck(card(g, 1, "Test Shrivel", "gy") is not None and card(g, 0, "Test Viper") is None, "-1/-1 bis Ende des Zuges tötet die 1/1-Kreaturen",
   logs(g, 12))

for life, want in ((40, False), (8, True)):
    code, g = table()
    setup(g, 1, hand=["Test Wrath"], bf=["Plains"] * 4 + ["Test Knight"])
    setup(g, 0, bf=["Test Ogre", "Test Bear"])
    g["seats"][1]["life"] = life
    bot_turn(g, code)
    ck((card(g, 1, "Test Wrath", "hand") is None) == want,
       f"Wrath bei {life} Leben: {'gewirkt (in Gefahr)' if want else 'nicht gewirkt (nicht in Gefahr, verliert selbst viel)'}", logs(g, 8))

code, g = table()
setup(g, 1, hand=["Test Terminate"], bf=["Swamp", "Mountain"])
setup(g, 0, bf=["Test Knight"])
pb = extra(g, 0, "Test Plaguebearer", "Creature — Phyrexian Zombie", "{1}{B}", "bf")
ck(M.ot_bot_card_threat(g, pb) > M.ot_bot_card_threat(g, card(g, 0, "Test Knight")), "Infect-Kreatur gilt als gefährlicher als ein 3/4-Ritter",
   (M.ot_bot_card_threat(g, pb), M.ot_bot_card_threat(g, card(g, 0, "Test Knight"))))
g["seats"][1]["bot_atk"] = g.get("tn", 0) + 1  # Entfernung als Spontanzauber nach dem eigenen Angriff
bot_turn(g, code)
ck(card(g, 0, "Test Plaguebearer") is None and card(g, 0, "Test Knight") is not None, "Entfernung trifft die gefährlichste Karte (Infect)",
   logs(g, 10))


def table3():
    """Mensch (Platz 0), Computer (Platz 1) und ein zweiter Computer (Platz 2); Partie läuft."""
    code = M.ot_create(HUMAN, "Mensch", 3, 40, 0)["code"]
    act(code, "deck", kind="precon", id=MECH)
    act(code, "ready")
    act(code, "addbot", id=MECH)
    act(code, "addbot", id=MECH)
    act(code, "start")
    g = M.OT[code]
    while g["status"] == "mull":
        act(code, "keep")
        if g["seats"][0]["bottom"]:
            act(code, "bottom", id=g["seats"][0]["z"]["hand"][0])
    g["active"], g["phase"], g["prompts"], g["stack"] = 0, "main1", [], []
    for x in g["seats"]:
        x["life"] = 40
    return code, g


def atk_target(g):
    return next((p["to"] for p in g["prompts"] if p["kind"] == "attack" and p["from"] == 1), None)


code, g = table3()
setup(g, 1, bf=["Test Ogre"])
setup(g, 0, bf=["Test Brute", "Test Brute", "Test Knight", "Test Drake"] + ["Plains"] * 5)
setup(g, 2)
for x in g["seats"][0]["z"]["bf"]:
    g["cards"][x]["tap"] = True  # Angriff gefahrlos gegen beide
g["seats"][0]["life"], g["seats"][2]["life"] = 40, 30
g["tn"] = g.get("tn", 0) + 1
g["active"], g["phase"] = 1, "main1"
M.ot_bot_run(g, code)
ck(atk_target(g) == 0 and any("als Angriffsziel: größte Bedrohung." in t for t in logs(g, 20)),
   "Mehrspieler: Angriff auf den gefährlichsten Gegner, nicht auf den mit den wenigsten Leben", (atk_target(g), logs(g, 10)))

code, g = table3()
setup(g, 1, bf=["Test Ogre"])
setup(g, 0, bf=["Test Brute", "Test Brute", "Test Knight", "Test Drake"])
setup(g, 2)
for x in g["seats"][0]["z"]["bf"]:
    g["cards"][x]["tap"] = True
g["seats"][2]["life"] = 3
g["tn"] = g.get("tn", 0) + 1
g["active"], g["phase"] = 1, "main1"
M.ot_bot_run(g, code)
ck(atk_target(g) == 2 and any("Angriff ist wohl tödlich." in t for t in logs(g, 20)), "tödlicher Angriff geht vor Bedrohung",
   (atk_target(g), logs(g, 10)))

code, g = table3()
setup(g, 0, bf=["Test Bear"])
setup(g, 2, bf=["Test Bear"])
t0, t2 = M.ot_bot_threat(g, 1, 0), M.ot_bot_threat(g, 1, 2)
g["seats"][1]["hitby"] = {"0": 6}
ck(M.ot_bot_threat(g, 1, 0) > t2 and t0 == t2, "wer den Computer angegriffen hat, gilt als gefährlicher", (t0, t2, M.ot_bot_threat(g, 1, 0)))

# ------------------------------------------------------------------ Version 87: Mehrspieler
code, g = table3()
setup(g, 2, bf=["Test Bear", "Test Ogre", "Plains"])
setup(g, 1, bf=["Test Knight"])
g["seats"][2]["life"] = 0
act(code, "dice", sides=2)
L = logs(g, 20)
ck(g["status"] == "play" and g["seats"][2]["conceded"] and not g["seats"][2]["z"]["bf"]
   and any(t.startswith("Die Karten von Computer 2 verlassen das Spiel (3)") for t in L),
   "Ausgeschiedener Spieler: seine Karten verlassen das Spiel, die Partie geht weiter (800.4a)", L[-4:])
ck(card(g, 1, "Test Knight") is not None, "die Karten der anderen bleiben liegen")

code, g = table3()
setup(g, 1, bf=["Test Ogre"])
setup(g, 2, bf=["Test Ogre"])
tok = M.ot_newcard(g, 2, {"name": "Spirit 1/1", "type": "Token Creature — Spirit"}, tok=True, etb=0)
g["seats"][2]["z"]["bf"].append(tok)
pr = M.ot_prompt(g, kind="attack", **{"from": 2}, to=1, atk=[{"id": tok, "n": "Spirit 1/1", "p": 3, "cmd": False}], total=3, pw=None, pwn=None)
pr.update(state="done", pairs={tok: card(g, 1, "Test Ogre")["id"]}, blocked=[tok],
          fights=[{"a": tok, "an": "Spirit 1/1", "ap": 3, "b": card(g, 1, "Test Ogre")["id"], "bn": "Test Ogre", "bp": 3, "bdt": False, "adt": False}])
M.ot_move(g, 2, g["cards"][tok], "bf", "gy")  # das Token stirbt zuerst und verschwindet
step = M.ot_bot_cleanup(g, 1)
ck(step == ("move", {"id": card(g, 1, "Test Ogre")["id"], "to": "gy"}),
   "Kampf zweier Computer: der Blocker stirbt auch, wenn das Token schon verschwunden ist", step)

fl = extra(g, 1, "Test Filterland", "Land", "", zone="bf")
ck(M.ot_bot_mana(g, fl) == [(1, "WU")], "Filterland {1}, {T}: Add {W}{U} bringt netto nur 1 Mana", M.ot_bot_mana(g, fl))


# ------------------------------------------------------------------ Version 275/276: Zufällig abwerfen, Begleiter
code = M.ot_create(HUMAN, "Mensch", 2, 40, 0)["code"]
act(code, "deck", kind="precon", id=MECH)
r = act(code, "companion", name="Test Bear")
ck("kein Begleiter-Schlüsselwort" in (r.get("error") or ""), "Begleiter: Karte ohne Companion wird abgelehnt", r)
act(code, "companion", name="Test Companion")
g = M.OT[code]
ck(g["seats"][0]["deck"].get("comp") == "Test Companion", "Begleiter in der Lobby gewählt", g["seats"][0]["deck"])
act(code, "ready")
act(code, "addbot", id=MECH)
act(code, "start")
while g["status"] == "mull":
    act(code, "keep")
    if g["seats"][0]["bottom"]:
        act(code, "bottom", id=g["seats"][0]["z"]["hand"][0])
g["active"], g["phase"], g["prompts"], g["stack"] = 0, "main1", [], []
cp = card(g, 0, "Test Companion", "cz")
ck(cp is not None and cp.get("comp") and not cp["cmd"], "Begleiter liegt zu Beginn in der Kommandozone, nicht als Commander", cp)
r = act(code, "move", id=cp["id"], to="hand")
ck("für {3}" in (r.get("error") or ""), "Begleiter lässt sich nicht frei auf die Hand legen", r)
g["phase"] = "combat"
r = act(code, "companion", id=cp["id"])
ck("Hauptphase" in (r.get("error") or ""), "Begleiter nur in der Hauptphase (wie eine Hexerei)", r)
g["phase"] = "main1"
setup(g, 0, bf=["Plains", "Plains", "Plains"])
lands = [x for x in g["seats"][0]["z"]["bf"]]
act(code, "companion", id=cp["id"], pay=lands)
ck(cp["id"] in g["seats"][0]["z"]["hand"] and all(g["cards"][x]["tap"] for x in lands)
   and any("nimmt den Begleiter Test Companion für {3} auf die Hand (bezahlt mit Plains, Plains, Plains)" in t for t in logs(g, 5)),
   "Begleiter für {3} auf die Hand, Länder getappt", logs(g, 5))
n0 = len(g["seats"][0]["z"]["hand"])
act(code, "rdisc", n=1)
ck(len(g["seats"][0]["z"]["hand"]) == n0 - 1 and len(g["seats"][0]["z"]["gy"]) == 1
   and logs(g, 3)[-1].startswith("Mensch wirft zufällig ab: "), "Zufällig abwerfen: eine Handkarte in den Friedhof", logs(g, 3))
g["seats"][0]["z"]["gy"] += g["seats"][0]["z"]["hand"]
g["seats"][0]["z"]["hand"] = []
r = act(code, "rdisc")
ck("keine Handkarten" in (r.get("error") or ""), "Zufällig abwerfen ohne Handkarten wird abgelehnt", r)

sys.exit(1 if ck.done() else 0)
