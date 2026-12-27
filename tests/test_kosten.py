"""Tests für die Kostenregeln (Version 95): alternative und zusätzliche Kosten nach der Kurzfassung der Regeln 702.x.

Der Computer wirkt mit Flashback, Jump-start, Retrace, Escape aus dem Friedhof, nutzt Kicker, Buyback, Overload, Delve,
Convoke, Foretell und Cycling. Der Tisch prüft jede Nutzung gegen die Tabelle OT_KOSTEN (Zone, Schlüsselwort im
Kartentext) und legt Flashback-/Jump-start-Zauber danach ins Exil, Buyback-Zauber zurück auf die Hand.

Aufruf:  python tests/test_kosten.py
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
ck = Check("Kosten")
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

# Text mit gewählten Kosten
ck(M.ot_alt_text("Each opponent loses 2 life. If this spell was kicked, each opponent loses 5 life instead.") == "Each opponent loses 2 life.",
   "ohne Kicker fällt der Kicker-Satz weg")
ck(M.ot_alt_text("Each opponent loses 2 life. If this spell was kicked, each opponent loses 5 life instead.", {"kicked": True})
   == "Each opponent loses 5 life.", "mit Kicker ersetzt „instead“ den Satz davor")
ck(M.ot_alt_text("Destroy target artifact you don't control.", {"overload": True}) == "destroy all artifacts you don't control.".capitalize(),
   "Overload: „target“ wird „each“ (702.96b)", M.ot_alt_text("Destroy target artifact you don't control.", {"overload": True}))
ck(M.ot_kw_cost("Flashback—{1}{U}, Pay 3 life. (x)", "Flashback") == {"mana": "{1}{U}", "rest": "Pay 3 life"}, "Flashback-Kosten mit Zusatz erkannt")
ck(M.ot_kw_list("Draw a card.\nJump-start (x)") == {"Jump-start"}, "Jump-start erkannt")
ck(all(e["r"].startswith(("702.", "207.2c")) and e["kurz"] for e in M.OT_KOSTEN.values()), "jede Kostenregel hat Regelnummer und Kurzfassung")

# Flashback aus dem Friedhof, danach ins Exil
code, g = setup(["Island"] * 3)
c = new(g, 1, "Test Rethink", "gy")
L = run(g, code)
ck(c["id"] in Z(g, "ex") and len(Z(g, "hand")) == 1, "Flashback: gewirkt, Karte gezogen, danach im Exil", L)
ck(any(l.startswith("Flashback (Regel 702.34a)") for l in L), "Kostenregel im Protokoll", L)
ck(any("wird aufgelöst und geht ins Exil" in l for l in L), "Auflösen ins Exil", L)
# Flashback mit Lebenspunkten als Zusatz nutzt der Computer nicht
code, g = setup(["Island"] * 4)
c = new(g, 1, "Test Lifelore", "gy")
run(g, code)
ck(c["id"] in Z(g, "gy"), "Flashback mit „Pay 3 life“ bleibt liegen")

# Jump-start: eine Karte abwerfen, danach ins Exil
code, g = setup(["Island"] * 2)
c = new(g, 1, "Test Idea", "gy")
o = new(g, 1, "Test Dragon", "hand")
L = run(g, code)
ck(c["id"] in Z(g, "ex") and o["id"] in Z(g, "gy"), "Jump-start: Drache abgeworfen, Zauber im Exil", L)

# Retrace: Landkarte abwerfen, danach wieder in den Friedhof
code, g = setup(["Island"] * 3)
c = new(g, 1, "Test Grace", "gy")
ld = new(g, 1, "Island", "hand")
L = run(g, code)
ck(c["id"] in Z(g, "gy") and ld["id"] in Z(g, "gy") and any(l.startswith("Retrace (Regel 702.81a)") for l in L), "Retrace", L)

# Escape: zwei andere Friedhofskarten ins Exil
code, g = setup(["Island"])
c = new(g, 1, "Test Escapee", "gy")
a1, a2 = new(g, 1, "Test Ogre", "gy"), new(g, 1, "Test Bear", "gy")
L = run(g, code)
ck(a1["id"] in Z(g, "ex") and a2["id"] in Z(g, "ex") and c["id"] in Z(g, "gy"), "Escape: Kosten bezahlt, Hexerei wieder im Friedhof", L)

# Overload: alle Artefakte der Gegner
code, g = setup(["Mountain"] * 5)
x1, x2 = new(g, 0, "Test Stone", "bf"), new(g, 0, "Test Ring", "bf")
c = new(g, 1, "Test Blast", "hand")
L = run(g, code)
ck(x1["id"] in g["seats"][0]["z"]["gy"] and x2["id"] in g["seats"][0]["z"]["gy"], "Overload zerstört beide Artefakte", L)

# Delve
code, g = setup(["Island"] * 4)
for _ in range(4):
    new(g, 1, "Test Ogre", "gy")
c = new(g, 1, "Test Cruise", "hand")
L = run(g, code)
ck(c["id"] in Z(g, "gy") and len(Z(g, "ex")) == 4 and len(Z(g, "hand")) == 3, "Delve: vier Karten ins Exil, drei gezogen", L)

# Convoke
code, g = setup(["Forest"] * 4)
b1, b2 = new(g, 1, "Test Bear", "bf"), new(g, 1, "Test Bear", "bf")
c = new(g, 1, "Test Convoker", "hand")
L = run(g, code)
ck(c["id"] in Z(g, "bf") and b1["tap"] and b2["tap"], "Convoke: zwei Bären helfen beim Bezahlen", L)

# Kicker: Kreatur mit Betreten-Auslöser, Hexerei mit „instead“
code, g = setup(["Plains"] * 4)
en = new(g, 0, "Test Study", "bf")
c = new(g, 1, "Test Sanctifier", "hand")
L = run(g, code)
ck(c["id"] in Z(g, "bf") and en["id"] in g["seats"][0]["z"]["gy"], "Kicker: Verzauberung zerstört", L)
code, g = setup(["Swamp"] * 6)
c = new(g, 1, "Test Feast", "hand")
run(g, code)
ck(g["seats"][0]["life"] == 35, "Kicker-Hexerei: Gegner verliert 5", g["seats"][0]["life"])
code, g = setup(["Swamp"] * 4)
c = new(g, 1, "Test Feast", "hand")
run(g, code)
ck(g["seats"][0]["life"] == 38, "ohne Kicker: Gegner verliert 2", g["seats"][0]["life"])

# Buyback: zurück auf die Hand
code, g = setup(["Island"] * 6)
c = new(g, 1, "Test Echo", "hand")
L = run(g, code)
ck(c["id"] in Z(g, "hand") and any("geht zurück auf die Hand" in l for l in L), "Buyback: Zauber wieder auf der Hand", L)

# Foretell: verdeckt ins Exil, im nächsten Zug günstiger wirken
code, g = setup(["Island"] * 2)
c = new(g, 1, "Test Multiverse", "hand")
tn0 = g["tn"]
L = run(g, code)
ck(c["id"] in Z(g, "ex") and c["fd"] and c.get("foretold") == tn0, "Foretell: verdeckt ins Exil", L)
ck(not any("Test Multiverse" in l for l in L), "der Name bleibt verborgen", L)
r = act(code, "play", id=c["id"])
ck(r.get("error"), "Mensch kann die fremde Karte nicht wirken", r)
g["active"], g["phase"] = 1, "main1"
for x in Z(g, "bf"):
    g["cards"][x]["tap"] = False
g["seats"][1]["bot_land"] = g["seats"][1]["bot_atk"] = g["tn"]
L = run(g, code)
ck(c["id"] in Z(g, "gy") and any(l.startswith("Foretell (Regel 702.143a)") for l in L), "Foretell-Karte im späteren Zug gewirkt", L)

# Cycling: überzählige Landkarte
code, g = setup(["Plains"] * 6)
c = new(g, 1, "Test Meadow", "hand")
L = run(g, code)
ck(c["id"] in Z(g, "gy") and "Computer zieht eine Karte (Cycling)." in L, "Cycling: abgeworfen und eine Karte gezogen", L)

# Wortschatz: Zahlwörter, Split second
code, g = setup(["Swamp"] * 8)
c = new(g, 1, "Test Army", "hand")
run(g, code)
ck(sum(1 for x in Z(g, "bf") if g["cards"][x]["tok"]) == 13, "„thirteen“ Zombies", sum(1 for x in Z(g, "bf") if g["cards"][x]["tok"]))
ck(M.ot_bot_fx_plan(g, 1, c, "Split second\nDestroy target artifact or enchantment.") is not None, "Split second stört nicht")

# Farbangaben beim Ziel
code, g = setup(["Plains", "Swamp"])
gold, mono = new(g, 0, "Test Drake", "bf"), new(g, 0, "Test Ogre", "bf")
c = new(g, 1, "Test Verse", "hand")
L = run(g, code)
ck(mono["id"] in g["seats"][0]["z"]["ex"] and gold["id"] in g["seats"][0]["z"]["bf"], "„monocolored“: nur der einfarbige Oger", L)

# Prüfung für Spieler
code, g = table()
g["active"], g["phase"] = 0, "main1"
c = new(g, 0, "Test Insight", "gy")
r = act(code, "play", id=c["id"], alt="Flashback")
ck("hat kein Flashback" in (r.get("error") or ""), "Flashback ohne Schlüsselwort abgelehnt", r)
c = new(g, 0, "Test Rethink", "hand")
r = act(code, "play", id=c["id"], alt="Flashback")
ck("nur aus dem Friedhof" in (r.get("error") or ""), "Flashback aus der Hand abgelehnt", r)
c2 = new(g, 0, "Test Rethink", "gy")
isl = [new(g, 0, "Island", "bf") for _ in range(3)]
r = act(code, "play", id=c2["id"], pay=[x["id"] for x in isl])
drive(g, code)
ck(c2["id"] in g["seats"][0]["z"]["ex"], "Spieler wirkt Flashback aus dem Friedhof: danach im Exil", r)

# Regel-Seite: Kurzfassung sichtbar und übersetzt
import base64, json, re, zlib
ck("class=kosttab" in M.PAGE and all(f"<b>{k}</b>" in M.PAGE for k in M.OT_KOSTEN), "Tabelle der Kostenregeln auf der Regel-Seite")
ck("\\" not in M.PAGE[M.PAGE.index("class=kostenregeln"):M.PAGE.index("</details>", M.PAGE.index("class=kostenregeln"))], "keine Backslashes")
src = open(os.path.join(ROOT, "server", "commander_db.py"), encoding="utf-8").read()
EN = json.loads(zlib.decompress(base64.b64decode(re.search(r'I18N_Z = "([^"]*)"', src).group(1))))
ck(all(M.ot_kosten_note(k) in EN["t"] and e["kurz"] in EN["t"] for k, e in M.OT_KOSTEN.items()), "alle Kostenregeln übersetzt",
   [k for k, e in M.OT_KOSTEN.items() if M.ot_kosten_note(k) not in EN["t"]])

sys.exit(1 if ck.done() else 0)
