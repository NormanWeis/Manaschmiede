"""Server-Tests für Commander-Schaden bei zwei Commandern (Version 93, Regel 903.10a).

21 Commander-Schaden zählen nur vom selben Commander. Mit einem Commander-Paar (Partner, Hintergrund, Begleiter des
Doctors) wird der Schaden je Commander getrennt gezählt: 11 + 10 von zwei Commandern lassen den Spieler im Spiel,
21 vom selben Commander nicht.

Aufruf:  python tests/test_cmdschaden.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, act, view, client_id, Check

start_server()
A, B = client_id("anna"), client_id("bert")
LIST = "\n".join(["1 Test Bear", "1 Test Ogre", "1 Test Knight"] + ["30 Mountain", "30 Plains", "35 Island"])


def table():
    code = P("/api/ot_create", client=A, name="Anna", seats=2, life0=40)["code"]
    P("/api/ot_join", code=code, client=B, name="Bert")
    for c in (A, B):
        r = act(code, c, "deck", kind="list", name="Paar", list=LIST, commander="Test Dragonlord + Test Warleader")
        assert not r.get("error"), r
        act(code, c, "ready")
    act(code, A, "start")
    for c in (A, B):
        act(code, c, "keep")
    return code


def answer_all(code):
    n = 0
    for k, c in enumerate((A, B)):
        for p in view(code, c)["prompts"]:
            if p["state"] != "open":
                continue
            if p["kind"] == "react" and p["from"] != k and not p["answers"].get(str(k)):
                act(code, c, "reply", pid=p["id"], r="pass"); n += 1
            elif p.get("to") == k and p["kind"] in ("target", "damage", "attack", "wipe"):
                act(code, c, "answer", pid=p["id"]); n += 1
    return n


def fight(code, att, me, atk):
    r = act(code, att, "attack", target=1 - me, atk=atk)
    ck(not r.get("error"), "Angriff angenommen", r.get("error"))
    for _ in range(6):
        if not answer_all(code):
            break


ck = Check("Commander-Schaden")
code = table()
v = view(code, A)
me = v["active"]; cl = (A, B); att, dfd = cl[me], cl[1 - me]
cz = v["seats"][me]["cz"]
ck(len(cz) == 2, "zwei Commander in der Kommandozone", [c["n"] for c in cz])
dl = next(c for c in cz if c["n"] == "Test Dragonlord")
wl = next(c for c in cz if c["n"] == "Test Warleader")
for c in (dl, wl):
    act(code, att, "move", id=c["id"], to="bf")

fight(code, att, me, [{"id": dl["id"], "p": 11}, {"id": wl["id"], "p": 10}])
v = view(code, A)
s = v["seats"][1 - me]
ck(v["status"] == "play", "11 + 10 von zwei Commandern: Spieler bleibt im Spiel", (v["status"], s.get("cdmgc")))
ck(s["cdmg"].get(str(me)) == 11, "angezeigt wird der höchste Wert eines Commanders", s["cdmg"])
ck(s.get("cdmgc", {}).get(str(me)) == {"Test Dragonlord": 11, "Test Warleader": 10}, "Schaden je Commander getrennt", s.get("cdmgc"))
ck(s["life"] == 19, "Leben 40 - 21", s["life"])
ck(any("Test Dragonlord 11, Test Warleader 10" in l[2] for l in v["log"]), "Protokoll nennt beide Commander")

act(code, att, "untapall")
fight(code, att, me, [{"id": wl["id"], "p": 11}])
v = view(code, A)
ck(v["status"] == "done" and (v.get("finale") or {}).get("why") == "21 Commander-Schaden",
   "21 vom selben Commander: Spieler scheidet aus", (v["status"], v["seats"][1 - me].get("cdmgc")))

# von Hand eingetragener Commander-Schaden zählt beim Commander mit dem meisten Schaden
code = table()
v = view(code, A)
me = v["active"]; att, dfd = cl[me], cl[1 - me]
act(code, dfd, "cdmg", **{"from": me, "d": 5})
s = view(code, A)["seats"][1 - me]
ck(s["cdmg"].get(str(me)) == 5 and s["life"] == 35, "Eintrag von Hand: 5 Schaden, Leben 35", (s["cdmg"], s["life"]))
act(code, dfd, "cdmg", **{"from": me, "d": -2})
s = view(code, A)["seats"][1 - me]
ck(s["cdmg"].get(str(me)) == 3 and s["life"] == 37, "Korrektur −2: Schaden 3, Leben 37", (s["cdmg"], s["life"]))

sys.exit(1 if ck.done() else 0)
