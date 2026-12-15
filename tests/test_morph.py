"""Server-Tests für Morph, Megamorph, Disguise, Cloak und Manifest am Online-Tisch (Version 90): verdeckt ausspielen
für {3}, aufdecken für die Morph-/Disguise-/Manakosten, +1/+1-Marke bei Megamorph, Auslöser beim Aufdecken, Ward {2}
beim Zielen – mit drei Spielern, damit geprüft wird, was jeder einzelne sieht.

Aufruf: python tests/test_morph.py   (startet einen eigenen Testserver, siehe ot_lib.py)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, act, view, precon, client_id, Check

start_server()
ck = Check("Morph")
A, B, C = client_id("anna"), client_id("bert"), client_id("carl")
PRE = precon("Test Faces")
code = P("/api/ot_create", client=A, name="Anna", seats=3, life0=40)["code"]
P("/api/ot_join", code=code, client=B, name="Bert")
P("/api/ot_join", code=code, client=C, name="Carl")
CL = [A, B, C]
for c in CL:
    act(code, c, "deck", kind="precon", id=PRE)
    act(code, c, "ready")
act(code, A, "start")
for c in CL:
    act(code, c, "keep")
v = view(code, A)
me = v["active"]
P1 = CL[me]
others = [k for k in range(3) if k != me]


def card_in(vw, seat, cid, zone="bf"):
    return next((x for x in vw["seats"][seat][zone] if x["id"] == cid), None)


def log_text(vw):
    return " ".join(str(x) for x in vw.get("log", []))


def fetch(client, name, n=1):
    """n Karten dieses Namens aus der Bibliothek auf die Hand holen (wie „Durchsuchen“)."""
    k = CL.index(client)
    got = [x["id"] for x in view(code, client)["seats"][k]["hand"] if x["n"] == name][:n]
    for x in act(code, client, "search")["peek"]:
        if x["n"] == name and len(got) < n:
            act(code, client, "move", id=x["id"], to="hand")
            got.append(x["id"])
    return got


def lands(client, seat, sub, n):
    """n Länder des Typs aus der Bibliothek aufs Spielfeld legen (Testaufbau, kein Ausspielen)."""
    ids = []
    for x in act(code, client, "search")["peek"]:
        if x["n"] == sub and len(ids) < n:
            act(code, client, "play", id=x["id"])
            ids.append(x["id"])
    return ids


ISL = lands(P1, me, "Island", 4)
SWP = lands(P1, me, "Swamp", 3)
FOR = lands(P1, me, "Forest", 3)

# 1. Morph-Karte in der Hand: Server liefert die Morph-Angaben nur dem Besitzer
mid = fetch(P1, "Test Morpher")[0]
hv = view(code, P1)
hc = next(x for x in hv["seats"][me]["hand"] if x["id"] == mid)
ck(hc.get("mo") and hc["mo"]["k"] == "Morph" and hc["mo"]["cost"] == "{1}{U}", "Morph-Angaben in der Hand", hc.get("mo"))
ck("draw two cards" in hc["mo"]["fx"], "Auslöser beim Aufdecken bekannt", hc["mo"])

# 2. Verdeckt ausspielen für {3} (mit drei Inseln bezahlt)
r = act(code, P1, "play", id=mid, fd=1, pay=ISL[:3])
ck(not r.get("error"), "Morph verdeckt ausspielen", r.get("error"))
own = view(code, P1)
cm = card_in(own, me, mid)
ck(cm and cm["fd"] and cm.get("fdk") == "morph" and not cm.get("w2"), "liegt verdeckt als Morph, ohne Ward", cm)
ck(sum(1 for x in own["seats"][me]["bf"] if x["id"] in ISL[:3] and x["tap"]) == 3, "{3} bezahlt: drei Inseln getappt")
for k in others:
    oc = card_in(view(code, CL[k]), me, mid)
    ck(oc and oc["n"] == "Verdeckte Karte" and "mo" not in oc and not oc.get("fdk"), f"Spieler {k} sieht nur „Verdeckte Karte“", oc)
    ck("Test Morpher" not in log_text(view(code, CL[k])), f"Protokoll verrät die Morph-Karte nicht (Spieler {k})")

# 3. Aufdecken für die Morph-Kosten {1}{U}: Auslöser „draw two cards“ wird ausgeführt
hand0 = len(view(code, P1)["seats"][me]["hand"])
r = act(code, P1, "unmorph", id=mid, pay=[ISL[3], SWP[0]])
ck(not r.get("error"), "Aufdecken für {1}{U}", r.get("error"))
own = view(code, P1)
cm = card_in(own, me, mid)
ck(cm and not cm["fd"] and not cm.get("fdk"), "Morph-Karte liegt offen", cm)
ck(len(own["seats"][me]["hand"]) == hand0 + 2, "Auslöser ausgeführt: zwei Karten gezogen", len(own["seats"][me]["hand"]) - hand0)
ck(not own["stack"], "Aufdecken geht nicht auf den Stapel")
ck("deckt Test Morpher auf (Morph {1}{U}" in log_text(view(code, CL[others[0]])), "alle sehen im Protokoll, was aufgedeckt wurde")
r = act(code, P1, "unmorph", id=mid)
ck(r.get("error"), "offene Karte lässt sich nicht noch einmal aufdecken")

# 4. Disguise: verdeckt mit Ward {2}, sichtbar für alle; Ziel-Hinweis; aufdecken lässt Gegner Leben verlieren
for x in view(code, P1)["seats"][me]["bf"]:
    if x["tap"]:
        act(code, P1, "tap", id=x["id"])
did = fetch(P1, "Test Masker")[0]
r = act(code, P1, "play", id=did, fd=1, pay=FOR[:3])
ck(not r.get("error"), "Disguise verdeckt ausspielen", r.get("error"))
cd = card_in(view(code, P1), me, did)
ck(cd and cd.get("fdk") == "disguise" and cd.get("w2"), "Disguise: verdeckt mit Ward {2}", cd)
ov = view(code, CL[others[0]])
oc = card_in(ov, me, did)
ck(oc and oc.get("w2") and oc["n"] == "Verdeckte Karte", "Mitspieler sehen Ward {2}, aber keinen Namen", oc)
r = act(code, CL[others[0]], "target", id=did, act="destroy", src="Test Bolt")
ck(not r.get("error"), "Mitspieler zielt auf die verdeckte Disguise-Karte", r.get("error"))
pt = next((p for p in view(code, P1)["prompts"] if p["kind"] == "target" and p.get("card") == did), None)
ck(pt and "Ward {2}" in (pt.get("note") or ""), "Ziel-Rückfrage nennt Ward {2}", pt)
ck(pt and pt.get("cn") == "Verdeckte Karte", "Ziel-Rückfrage verrät den Namen nicht", pt)
if pt:
    act(code, P1, "answer", pid=pt["id"], act="decline")  # Ward {2} nicht bezahlt: neutralisiert
lives = {k: view(code, A)["seats"][k]["life"] for k in others}
r = act(code, P1, "unmorph", id=did, pay=[SWP[1], SWP[2]])
ck(not r.get("error"), "Disguise aufdecken für {1}{B}", r.get("error"))
vv = view(code, A)
ck(all(vv["seats"][k]["life"] == lives[k] - 2 for k in others), "Auslöser: jeder Gegner verliert 2 Leben",
   {k: vv["seats"][k]["life"] for k in others})
ck(not card_in(vv, me, did)["fd"] and not card_in(vv, me, did).get("w2"), "aufgedeckt: kein Ward mehr")

# 5. Megamorph: +1/+1-Marke; Auslöser mit Ziel wird nur gemeldet
for x in view(code, P1)["seats"][me]["bf"]:
    if x["tap"]:
        act(code, P1, "tap", id=x["id"])
bid = fetch(P1, "Test Behemoth")[0]
act(code, P1, "play", id=bid, fd=1, pay=ISL[:3])
r = act(code, P1, "unmorph", id=bid, pay=FOR[:2])
ck(not r.get("error"), "Megamorph aufdecken für {G}{G}", r.get("error"))
cb = card_in(view(code, P1), me, bid)
ck(cb and not cb["fd"] and cb["cnt"] == 1, "Megamorph: eine +1/+1-Marke", cb)
ck("bitte selbst ausführen" in log_text(view(code, P1)) and "target creature gets +2/+2" in log_text(view(code, P1)),
   "Auslöser mit Ziel steht zum Selbst-Ausführen im Protokoll")

# 6. Cloak und Manifest: verdeckt von der Bibliothek, Kreaturenkarte für ihre Manakosten aufdecken
for x in view(code, P1)["seats"][me]["bf"]:
    if x["tap"]:
        act(code, P1, "tap", id=x["id"])
hulk = next(x for x in act(code, P1, "search")["peek"] if x["n"] == "Test Hulk")
act(code, P1, "move", id=hulk["id"], to="lib")  # oben auf die Bibliothek
r = act(code, P1, "manifest", cloak=1)
ck(not r.get("error"), "oberste Karte verhüllen (Cloak)", r.get("error"))
ch = card_in(view(code, P1), me, hulk["id"])
ck(ch and ch["fd"] and ch.get("fdk") == "cloak" and ch.get("w2"), "Cloak: verdeckt mit Ward {2}", ch)
ck("verhüllt die oberste Karte" in log_text(view(code, CL[others[1]])), "Protokoll: verhüllt")
r = act(code, P1, "unmorph", id=hulk["id"], how="morph")
ck(r.get("error"), "Cloak-Karte ohne Morph lässt sich nicht für Morph-Kosten aufdecken")
r = act(code, P1, "unmorph", id=hulk["id"], how="mana", pay=FOR[:3])
ck(not r.get("error"), "verhüllte Kreaturenkarte für ihre Manakosten {2}{G} aufdecken", r.get("error"))
ch = card_in(view(code, CL[others[1]]), me, hulk["id"])
ck(ch and ch["n"] == "Test Hulk" and not ch["fd"], "aufgedeckt: alle sehen Test Hulk", ch)

shroud = next(x for x in act(code, P1, "search")["peek"] if x["n"] == "Test Shroud")
act(code, P1, "move", id=shroud["id"], to="lib")
act(code, P1, "manifest")
cs = card_in(view(code, P1), me, shroud["id"])
ck(cs and cs.get("fdk") == "manifest" and not cs.get("w2"), "Manifest: verdeckt ohne Ward", cs)
r = act(code, P1, "unmorph", id=shroud["id"], how="mana")
ck(r.get("error"), "manifestierte Hexerei lässt sich nicht für Manakosten aufdecken")

# 7. Morph-Karte nicht für ihre Manakosten aufdecken
mid2 = fetch(P1, "Test Morpher")[0]
act(code, P1, "play", id=mid2, fd=1)
r = act(code, P1, "unmorph", id=mid2, how="mana")
ck(r.get("error"), "als Morph gespielte Karte nicht für Manakosten aufdecken")
sys.exit(1 if ck.done() else 0)
