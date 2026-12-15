"""Server-Tests für die Brackets nach dem Update vom 14.12.2026 (Exhibition, Battlecruiser, Clash, High-Power, Unlimited),
die offizielle Game-Changer-Liste mit Kategorien, die Bannliste und den Suchfilter „Status“.

Aufruf: python tests/test_brackets.py   (startet einen eigenen Testserver, siehe ot_lib.py)
"""
import datetime, os, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, G, Check

start_server()
ck = Check("Brackets")
ACTIVE = datetime.date.today().isoformat() < "2027-02-14"  # bis dahin gelten die eingebauten Listen vom 14.12.2026


def br(*cards):
    r = P("/api/bracket", commander="Test Dragonlord", list="\n".join(["1 Test Bear"] + [f"1 {c}" for c in cards]))
    ck(not r.get("error"), "Einstufung ohne Fehler: " + ", ".join(cards), r.get("error"))
    return r


def rule(r, key):
    return next(x for x in r["rules"] if x["key"] == key)


r = br()
ck(r["bracket"] == "1–2" and "Battlecruiser" in r["name"], "ohne eingeschränkte Karten: Bracket 1–2 (Exhibition oder Battlecruiser)", r["name"])
names = {k: v["name"] for k, v in r["brackets"].items()}
ck(names == {"1": "Exhibition", "2": "Battlecruiser", "3": "Clash", "4": "High-Power", "5": "Unlimited"}, "neue Bracket-Namen", names)

r = br("Demonic Tutor", "Vampiric Tutor")
ck(r["bracket"] == "3", "2 Game Changer ohne Fast Mana: Bracket 3", r["bracket"])
ck(any("(Tutor)" in x for x in rule(r, "gc")["cards"]), "Game Changer mit Kategorie genannt", rule(r, "gc")["cards"])

r = br("Mana Vault")
ck(r["bracket"] == "4–5" and rule(r, "gc")["min"] == 4, "ein Fast-Mana-Game-Changer: nicht mehr Bracket 3, sondern 4", r["bracket"])

r = br("Demonic Tutor", "Vampiric Tutor", "Mana Drain", "Griselbrand" if ACTIVE else "Mana Vault")
ck(r["bracket"] == "4–5" and rule(r, "gc")["min"] == 4, "4 Game Changer: Bracket 4 (High-Power)", r["bracket"])

r = br("Demonic Tutor", "Vampiric Tutor", "Mana Drain", "Mana Vault", "Chrome Mox", "Mox Diamond", "Grim Monolith")
ck(r["bracket"] == "5" and rule(r, "gc")["min"] == 5, "7 Game Changer, davon 4 Fast Mana: Bracket 5 (Unlimited)", r["bracket"])

r = br("Mana Vault", "Chrome Mox", "Mox Diamond", "Grim Monolith")
ck(r["bracket"] == "5", "4 Fast Mana (nur 4 Game Changer): Bracket 5", r["bracket"])

r = br("Mana Vault", "Chrome Mox", "Mox Diamond", "Demonic Tutor", "Vampiric Tutor", "Mana Drain")
ck(r["bracket"] == "4–5" and rule(r, "gc")["min"] == 4, "6 Game Changer, davon 3 Fast Mana: noch Bracket 4", r["bracket"])

r = br("Test Armageddon")
ck(r["bracket"] == "5" and rule(r, "mld")["min"] == 5, "Massen-Landzerstörung: erst Bracket 5", r["bracket"])

r = br("Test Time Walk")
ck(r["bracket"] == "1–2", "eine Extra-Zug-Karte: Bracket 1–3 möglich", r["bracket"])
r = br("Test Time Walk", "Test Timestretch")
ck(rule(r, "extra")["min"] == 4 and r["bracket"] == "4–5", "zwei Extra-Zug-Karten: ab Bracket 4", r["bracket"])

r = br("Biorhythm")
if ACTIVE:
    ck(r["bracket"] == "1–2" and not rule(r, "gc")["count"], "Biorhythm ist seit 14.12.2026 kein Game Changer mehr", rule(r, "gc"))
    r = br("Griselbrand")
    ck(rule(r, "gc")["count"] == 1 and r["bracket"] == "3", "Griselbrand ist jetzt Game Changer (Bracket 3)", rule(r, "gc"))
    ck(not r.get("illegal"), "Griselbrand ist in Commander wieder erlaubt", r.get("illegal"))

# Suchfilter „Status“
S = lambda **kw: G("/api/search?" + urllib.parse.urlencode(dict({"legal": "1"}, **kw)))
names = lambda l: {x["name"] for x in l}
gc = S(status="gc")
ck({"Mana Vault", "Demonic Tutor", "Mana Drain"} <= names(gc), "Status Game Changer findet die Game Changer", names(gc))
ck(not ({"Test Bear", "Test Ogre"} & names(gc)), "Status Game Changer zeigt keine normalen Karten")
if ACTIVE:
    ck("Griselbrand" in names(gc) and "Biorhythm" not in names(gc), "Game-Changer-Suche nach Stand 14.12.2026", names(gc))
fm = S(status="gc:Fast Mana")
ck(names(fm) == {"Mana Vault", "Chrome Mox", "Mox Diamond", "Grim Monolith"}, "Kategorie Fast Mana", names(fm))
ck(all(x["gccat"] == "Fast Mana" for x in fm), "Treffer tragen ihre Kategorie", [x["gccat"] for x in fm])
tu = S(status="gc:Tutor")
ck(names(tu) == {"Demonic Tutor", "Vampiric Tutor"}, "Kategorie Tutor", names(tu))
bn = S(status="banned")
ck("Test Forbidden" in names(bn) and all(x["banned"] for x in bn), "Status gebannt findet gebannte Karten (auch mit „Commander-legal“)", names(bn))
if ACTIVE:
    ck("Griselbrand" not in names(bn), "Griselbrand steht nicht mehr auf der Bannliste", names(bn))
ck(names(S(status="mld")) == {"Test Armageddon"}, "Status Massen-Landzerstörung", names(S(status="mld")))
ck(names(S(status="extra")) == {"Test Time Walk", "Test Timestretch"}, "Status Extra-Züge", names(S(status="extra")))
ng = S(status="nogc", q="Test Bear")
ck("Test Bear" in names(ng) and not any(x["gc"] for x in ng), "kein Game Changer, mit Namenssuche kombiniert", names(ng))
ck(names(S(status="gc:Tutor", ci="U")) == set(), "Status mit Farbidentität kombiniert (blau: keine schwarzen Tutoren)")

sys.exit(1 if ck.done() else 0)
