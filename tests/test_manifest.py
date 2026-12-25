"""Server-Tests für verdeckte Karten am Online-Tisch: Manifest, Manifest Dread, verdeckte Länder, Angriff und Blocken
mit verdeckten 2/2 – mit drei Spielern, damit geprüft wird, was jeder einzelne sieht.

Aufruf: python tests/test_manifest.py   (startet einen eigenen Testserver, siehe ot_lib.py)
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, act, view, precon, client_id, Check

start_server()
ck = Check("Manifest")
A, B, C = client_id("anna"), client_id("bert"), client_id("carl")
PRE = precon(os.environ.get("CDB_TEST_PRECON", "Test Dragons"))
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
P1 = CL[me]                       # Spieler am Zug
others = [k for k in range(3) if k != me]


def card_in(vw, seat, cid, zone="bf"):
    return next((x for x in vw["seats"][seat][zone] if x["id"] == cid), None)


def log_text(vw, after=0):
    """Protokoll als Text; after: nur Einträge danach (eine gleichnamige Karte kann vorher offen gespielt worden sein)."""
    return " ".join(str(x) for x in vw.get("log", []) if not after or x[0] > after)


def leaks(name, text):
    """Steht der Kartenname als ganzer Name im Text? („Test Dragon“ steckt auch in „Test Dragons (Precon)“.)"""
    return name not in ("Plains", "Island", "Swamp", "Mountain", "Forest") and re.search(re.escape(name) + r"(?!\w)", text) is not None


def answer_reacts():
    for k, c in enumerate(CL):
        for p in view(code, c)["prompts"]:
            if p["state"] == "open" and p["kind"] == "react" and p["from"] != k and not p["answers"].get(str(k)):
                act(code, c, "reply", pid=p["id"], r="pass")


# 1. Oberste Karte manifestieren
top = act(code, P1, "peek", n=1)["peek"][0]
r = act(code, P1, "manifest")
ck(not r.get("error"), "Manifest ohne Fehler", r.get("error"))
own = view(code, P1)
c1 = card_in(own, me, top["id"])
ck(c1 and c1["fd"] and c1["n"] == top["n"], "Besitzer sieht die manifestierte Karte verdeckt mit Namen", c1)
ck(not own["stack"], "Manifest geht nicht über den Stapel")
for k in others:
    ov = view(code, CL[k])
    oc = card_in(ov, me, top["id"])
    ck(oc and oc["n"] == "Verdeckte Karte" and not oc["i"] and not oc["t"], f"Spieler {k} sieht nur „Verdeckte Karte“", oc)
    ck(not leaks(top["n"], log_text(ov)),
       f"Protokoll verrät den Namen nicht (Spieler {k})")
ck("manifestiert die oberste Karte" in log_text(own), "Protokollzeile Manifest")

# 2. Manifest Dread: oberste 2 ansehen, eine verdeckt aufs Spielfeld, die andere in den Friedhof
two = act(code, P1, "peek", n=2)["peek"]
ck(len(two) == 2, "zwei oberste Karten angesehen")
land = next((x for x in act(code, P1, "search")["peek"] if "Land" in x["t"] and "Creature" not in x["t"]), None)
ck(land is not None, "Testdeck hat ein Land in der Bibliothek")
r = act(code, P1, "play", id=land["id"], fd=1)
ck(not r.get("error"), "Land aus der Bibliothek verdeckt aufs Spielfeld", r.get("error"))
r = act(code, P1, "move", id=two[1]["id"] if two[1]["id"] != land["id"] else two[0]["id"], to="gy")
ck(not r.get("error"), "andere Karte in den Friedhof")
own = view(code, P1)
cl_ = card_in(own, me, land["id"])
ck(cl_ and cl_["fd"] and not cl_["tap"], "verdecktes Land liegt ungetappt und verdeckt", cl_)
ck(not own["stack"], "verdecktes Land nicht auf dem Stapel")
ck("eine Karte verdeckt" in log_text(own) and land["n"] + " kommt getappt" not in log_text(own),
   "Protokoll: „spielt eine Karte verdeckt“, kein „kommt getappt“")
for k in others:
    oc = card_in(view(code, CL[k]), me, land["id"])
    ck(oc and oc["n"] == "Verdeckte Karte" and not oc["t"], f"Spieler {k} sieht beim verdeckten Land keinen Typ", oc)

# 3. Verdeckter Planeswalker bekommt keine Loyalitätsmarken (falls im Deck)
pw = next((x for x in act(code, P1, "search")["peek"] if "Planeswalker" in x["t"]), None)
if pw:
    act(code, P1, "play", id=pw["id"], fd=1)
    cp = card_in(view(code, P1), me, pw["id"])
    ck(cp and cp["fd"] and cp["cnt"] == 0, "verdeckter Planeswalker ohne Loyalitätsmarken", cp)

# 4. Angriff mit einem verdeckten 2/2 im nächsten Zug dieses Spielers, Blocken mit einem verdeckten 2/2
tgt = others[0]
blk = next((x for x in act(code, CL[tgt], "search")["peek"] if "Land" not in x["t"]), None)
act(code, CL[tgt], "play", id=blk["id"], fd=1)
answer_reacts()
for _ in range(3):  # einmal um den Tisch, damit die Einsatzsperre vorbei ist
    vv = view(code, A)
    act(code, CL[vv["active"]], "pass")
    answer_reacts()
vv = view(code, A)
ck(vv["active"] == me, "wieder am Zug", vv["active"])
n_att = max((x[0] for x in vv.get("log", [])), default=0)
r = act(code, P1, "attack", target=tgt, atk=[{"id": land["id"], "p": 2}])
ck(not r.get("error"), "Angriff mit dem verdeckten Land (2/2)", r.get("error"))
tv = view(code, CL[tgt])
pa = next((p for p in tv["prompts"] if p["kind"] == "attack" and p["state"] == "open" and p["to"] == tgt), None)
ck(pa and pa["atk"][0]["n"] == "Verdeckte Karte" and pa["total"] == 2, "Verteidiger sieht „Verdeckte Karte (2)“", pa)
ck(not leaks(land["n"], log_text(tv)),
   "Angriffsprotokoll verrät das Land nicht")
life0 = tv["seats"][tgt]["life"]
if pa:
    r = act(code, CL[tgt], "answer", pid=pa["id"], blocks={land["id"]: blk["id"]})
    ck(not r.get("error"), "Blocken mit eigenem verdeckten 2/2", r.get("error"))
answer_reacts()
blog = log_text(view(code, CL[others[1]]), n_att)
ck(not leaks(blk["n"], blog),
   "Block-Protokoll verrät den verdeckten Blocker nicht")
if pa:
    r = act(code, P1, "combat", pid=pa["id"])
    ck(not r.get("error"), "Kampfschaden verrechnet", r.get("error"))
end = view(code, CL[others[1]])
ck(end["seats"][tgt]["life"] == life0, "geblockt: kein Schaden an den Verteidiger", end["seats"][tgt]["life"])
pf = next((p for p in end["prompts"] if p.get("id") == (pa or {}).get("id")), None)
f0 = (pf or {}).get("fights") or [{}]
ck(f0[0].get("bn") == "Verdeckte Karte" and f0[0].get("an") == "Verdeckte Karte" and f0[0].get("bp") == 2 and f0[0].get("ap") == 2,
   "Zweikampf: beide verdeckt, 2 gegen 2, Namen geheim", f0)
ck(not leaks(blk["n"], log_text(end, n_att).split("Kampfschaden")[-1].split("]")[0]),
   "Kampfprotokoll verrät den verdeckten Blocker nicht")

# 5. Aufdecken und wieder umdrehen auf dem Spielfeld
r = act(code, P1, "fd", id=top["id"])
ck(not r.get("error") and not card_in(view(code, P1), me, top["id"])["fd"], "Aufdecken klappt")
ck(card_in(view(code, CL[others[1]]), me, top["id"])["n"] == top["n"], "aufgedeckt: alle sehen den Namen")

sys.exit(1 if ck.done() else 0)
