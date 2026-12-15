"""Server-Tests für die Sieg-Animation am Online-Tisch (Version 78): Welche Karte zeigt der Tisch am Ende?

Aufruf:  python tests/test_sieg.py
Ende mit Rückgabewert 0, wenn alles stimmt.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, act, view, precon, client_id, Check

start_server()
A, B = client_id("anna"), client_id("bert")
PRE = precon(os.environ.get("CDB_TEST_PRECON", "Test Dragons"))


def table():
    code = P("/api/ot_create", client=A, name="Anna", seats=2, life0=40)["code"]
    P("/api/ot_join", code=code, client=B, name="Bert")
    for c in (A, B):
        act(code, c, "deck", kind="precon", id=PRE)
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


ck = Check("Sieg-Animation")

# 1) Tödlicher Angriff: die angreifende Kreatur ist die entscheidende Karte
code = table()
v = view(code, A)
me = v["active"]; cl = (A, B); att, dfd = cl[me], cl[1 - me]
ck(v.get("finale") is None, "während der Partie keine Sieg-Daten")
cr = [x for x in act(code, att, "search")["peek"] if "Creature" in x["t"]][0]
act(code, att, "move", id=cr["id"], to="bf")
act(code, dfd, "life", d=-37)  # Verteidiger auf 3 Leben
r = act(code, att, "attack", target=1 - me, atk=[{"id": cr["id"], "p": 5}])
ck(not r.get("error"), "Angriff angenommen", r.get("error"))
for _ in range(6):
    if not answer_all(code):
        break
v = view(code, A)
f = v.get("finale") or {}
ck(v["status"] == "done" and v["winner"] == me, "Partie endet mit Sieg des Angreifers", (v["status"], v.get("winner")))
ck(f.get("kind") == "hit", "entscheidender Schlag erkannt", f)
ck(f.get("n") == cr["n"], "Karte ist die angreifende Kreatur", (f.get("n"), cr["n"]))
ck(f.get("w") == me and f.get("wn") == v["seats"][me]["name"], "Sieger in den Sieg-Daten")
ck(f.get("lost") == v["seats"][1 - me]["name"] and f.get("why") == "0 Leben", "Verlierer und Grund", f)
ck(view(code, B).get("finale") == f, "beide Mitspieler bekommen dieselben Sieg-Daten")

# 2) Aufgabe: ersatzweise der Commander des Siegers
code = table()
act(code, B, "concede")
v = view(code, A)
f = v.get("finale") or {}
ck(v["status"] == "done" and v["winner"] == 0, "Aufgabe beendet die Partie", v["status"])
ck(f.get("kind") == "cmd" and f.get("n") and f.get("why") == "Aufgabe", "bei Aufgabe der Commander des Siegers", f)
ck(f.get("n") in [c["n"] for c in v["seats"][0]["cz"] + v["seats"][0]["bf"]], "Commander gehört dem Sieger", f.get("n"))

# 3) Partie von Hand beenden (Gastgeber wählt den Sieger)
code = table()
act(code, A, "end", winner=1)
v = view(code, A)
f = v.get("finale") or {}
ck(f.get("w") == 1 and f.get("kind") == "cmd", "„Partie beenden“ liefert Sieg-Daten", f)
code = table()
act(code, A, "end", winner=-1)
ck(view(code, A).get("finale") is None, "ohne Wertung keine Sieg-Animation")

# ---- Version 85: Siegarten


def token(code, who, name):
    act(code, who, "token", name=name, type="Creature")
    return [c for c in view(code, who)["seats"][cl.index(who)]["bf"] if c["n"] == name][-1]


def fight(code, att, dfd, me, cid, p):
    r = act(code, att, "attack", target=1 - me, atk=[{"id": cid, "p": p}])
    ck(not r.get("error"), "Angriff angenommen", r.get("error"))
    for _ in range(6):
        if not answer_all(code):
            break


# 4) Infect: Kampfschaden als Giftmarken, 10 Gift -> Sieg mit Gift-Animation und der Infect-Kreatur
code = table()
v = view(code, A); me = v["active"]; att, dfd = cl[me], cl[1 - me]
pb = token(code, att, "Test Plaguebearer")
act(code, dfd, "poison", d=8)
fight(code, att, dfd, me, pb["id"], 3)
v = view(code, A); f = v.get("finale") or {}
ck(v["seats"][1 - me]["life"] == 40 and v["seats"][1 - me]["poison"] == 11, "Infect: kein Lebensverlust, 3 Giftmarken",
   (v["seats"][1 - me]["life"], v["seats"][1 - me]["poison"]))
ck(v["status"] == "done" and f.get("fx") == "poison" and f.get("n") == "Test Plaguebearer" and f.get("why") == "10 Giftmarken",
   "Sieg durch Gift: Animation zeigt die Infect-Kreatur", f)

# 5) Toxic 2: normaler Schaden plus 2 Giftmarken
code = table()
v = view(code, A); me = v["active"]; att, dfd = cl[me], cl[1 - me]
vp = token(code, att, "Test Viper")
fight(code, att, dfd, me, vp["id"], 1)
v = view(code, A)
ck(v["seats"][1 - me]["life"] == 39 and v["seats"][1 - me]["poison"] == 2, "Toxic 2: 1 Schaden und 2 Giftmarken",
   (v["seats"][1 - me]["life"], v["seats"][1 - me]["poison"]))
ck(any(x[2].endswith("bekommt 2 Giftmarken, jetzt 2.") for x in v["log"][-6:]), "Protokoll nennt die Giftmarken")

# 6) Leere Bibliothek: Mill-Animation
code = table()
v = view(code, A); me = v["active"]; att, dfd = cl[me], cl[1 - me]
for _ in range(5):
    act(code, dfd, "mill", n=30)
act(code, dfd, "draw", n=1)
v = view(code, A); f = v.get("finale") or {}
ck(v["status"] == "done" and v["winner"] == me and f.get("fx") == "mill" and f.get("why") == "leere Bibliothek" and f.get("n"),
   "Sieg durch leere Bibliothek: Mill-Animation mit Quelle", f)

# 7) Lebensverlust ohne Kampf: Lebens-Animation (Quelle ersatzweise der Commander des Spielers am Zug)
code = table()
v = view(code, A); me = v["active"]; att, dfd = cl[me], cl[1 - me]
act(code, dfd, "life", d=-40)
v = view(code, A); f = v.get("finale") or {}
ck(v["status"] == "done" and f.get("fx") == "life" and f.get("kind") == "src" and f.get("by") == v["seats"][me]["name"],
   "Sieg durch Lebensverlust ohne Kampf: Lebens-Animation", f)

# 8) Sieg durch Kartentext
code = table()
v = view(code, A); me = v["active"]; att, dfd = cl[me], cl[1 - me]
other = [x for x in act(code, dfd, "search")["peek"] if "Creature" in x["t"]][0]
act(code, dfd, "move", id=other["id"], to="bf")
r = act(code, att, "wincard", id=other["id"])
ck(bool(r.get("error")), "fremde Karte wird abgelehnt", r.get("error"))
oc = [x for x in act(code, att, "search")["peek"] if "Creature" in x["t"]][0]
act(code, att, "move", id=oc["id"], to="bf")
act(code, att, "wincard", id=oc["id"])
v = view(code, A); f = v.get("finale") or {}
ck(v["status"] == "done" and v["winner"] == me and f.get("fx") == "alt" and f.get("n") == oc["n"] and f.get("why") == "Sieg durch Kartentext",
   "Sieg durch Kartentext: Animation zeigt diese Karte", f)

# 9) Aufgabe: ruhige Variante
code = table()
act(code, B, "concede")
ck((view(code, A).get("finale") or {}).get("fx") == "concede", "Aufgabe: Variante „concede“")

sys.exit(1 if ck.done() else 0)
