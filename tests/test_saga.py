"""Server-Tests für Sagas am Online-Tisch (Version 93, Regel 714).

Eine Saga kommt mit einer Kapitelmarke ins Spiel und löst Kapitel I aus, zu Beginn jeder eigenen ersten Hauptphase
kommt eine Marke dazu, und nach dem letzten Kapitel wird sie geopfert. Menschen bekommen die Kapitel zum
Selbst-Ausführen ins Protokoll.

Aufruf:  python tests/test_saga.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, act, view, client_id, Check

start_server()
A, B = client_id("anna"), client_id("bert")
LIST = "\n".join(["1 Test Saga", "1 Test Bear"] + ["49 Plains", "48 Mountain"])
ck = Check("Saga")

code = P("/api/ot_create", client=A, name="Anna", seats=2, life0=40)["code"]
P("/api/ot_join", code=code, client=B, name="Bert")
for c in (A, B):
    r = act(code, c, "deck", kind="list", name="Saga", list=LIST, commander="Test Warleader")
    assert not r.get("error"), r
    act(code, c, "ready")
act(code, A, "start")
for c in (A, B):
    act(code, c, "keep")
v = view(code, A)
me = v["active"]; cl = (A, B); cur, oth = cl[me], cl[1 - me]


def saga():
    v = view(code, A)
    for z in ("bf", "gy"):
        for c in v["seats"][me][z]:
            if c["n"] == "Test Saga":
                return z, c
    return None, None


def log_has(txt):
    return any(txt in l[2] for l in view(code, A)["log"])


pk = [x for x in act(code, cur, "search")["peek"] if x["n"] == "Test Saga"]
sg = pk[0] if pk else [x for x in view(code, cur)["seats"][me]["hand"] if x["n"] == "Test Saga"][0]  # schon auf der Starthand
act(code, cur, "move", id=sg["id"], to="bf")
z, c = saga()
ck(z == "bf" and c.get("lore") == 1, "Saga kommt mit einer Kapitelmarke ins Spiel", c)
ck(log_has("Test Saga, Kapitel I: You gain 3 life. – der Tisch bietet die Wirkung an."), "Kapitel I steht im Protokoll")

# Nächster eigener Zug: Kapitel II in der ersten Hauptphase
act(code, cur, "pass")
act(code, oth, "pass")
z, c = saga()
ck(z == "bf" and c.get("lore") == 2, "eigener Zug: zweite Kapitelmarke", (z, c and c.get("lore"), view(code, A).get("phase")))
ck(log_has("Test Saga, Kapitel II: Draw a card."), "Kapitel II steht im Protokoll")
act(code, cur, "phase", p="main2")
z, c = saga()
ck(c.get("lore") == 2, "nur eine Marke je Zug")

# Übernächster Zug: Kapitel III, danach geopfert
act(code, cur, "pass")
act(code, oth, "pass")
z, c = saga()
ck(z == "gy" and not c.get("lore"), "nach dem letzten Kapitel geopfert (Friedhof)", (z, c))
ck(log_has("Test Saga hat das letzte Kapitel erreicht und wird geopfert"), "Opfern steht im Protokoll")
ck(log_has("Test Saga, Kapitel III: Draw a card."), "Kapitel III steht im Protokoll")

# Seite enthält die Kapitelanzeige
html = __import__("urllib.request").request.build_opener(__import__("urllib.request").request.ProxyHandler({})) \
    .open(__import__("ot_lib").BASE + "/", timeout=30).read().decode("utf-8")
ck("bd.push('📜'+c.lore)" in html, "Kapitelmarken werden an der Karte angezeigt")

sys.exit(1 if ck.done() else 0)
