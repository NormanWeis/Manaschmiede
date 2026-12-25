"""Decks durch andere umstellen lassen (Version 400): Rechte, Original bleibt erhalten, übernehmen, Kopie, ablehnen; Impressum.

Aufruf: python tests/test_umstellen.py
"""
import os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from ot_lib import Check

TMP = tempfile.mkdtemp(prefix="cdbumst-")
subprocess.run([sys.executable, os.path.join(ROOT, "tests", "make_test_db.py"), os.path.join(TMP, "cards.db")], check=True, stdout=subprocess.DEVNULL)
os.environ["CDB_DATA_DIR"] = TMP
os.environ.pop("CDB_SERVER", None)
sys.path.insert(0, os.path.join(ROOT, "server"))
import commander_db as M  # noqa: E402

ck = Check("Umstellen")
con = M.db()
M.users_tables(con)
for i_, n_ in ((1, "anna"), (2, "bert"), (3, "cora")):
    con.execute("INSERT INTO users(id, name, pw, admin, created) VALUES(?,?,'',0,'')", (i_, n_))
con.commit()
ALT = "1 Test Ring\n5 Forest\n1 Test Bear"
NEU = "1 Test Ring\n6 Forest"


def deck(uid=1, name="Annas Deck"):
    return next((d for d in M.deck_list(con, uid) if d["name"] == name), None)


M.deck_save({"name": ["Annas Deck"], "commander": ["Test Dragonlord"], "list": [ALT], "extra": ['{"notes":"geheim"}']}, 1)
D = deck()["id"]
ck(not deck()["mit"] and M.mit_laden(con, D, 2).get("error") and M.mit_speichern(con, D, NEU, "", 2, "bert").get("error"), "ohne Freigabe darf niemand umstellen")
ck(M.mit_setzen(con, D, "alle", [], 2).get("error") and M.mit_stand(con, D, 2).get("error"), "nur der Besitzer gibt frei")
ck(M.mit_setzen(con, D, "wahl", [], 1).get("error"), "Auswahl ohne Person: Hinweis")
r = M.mit_setzen(con, D, "wahl", ["bert"], 1)
ck(r["modus"] == "wahl" and [x["name"] for x in r["leute"] if x["an"]] == ["bert"] and deck()["mit"], "Freigabe für eine Person", r)
ck([d["name"] for d in M.mit_liste(con, 2)["darf"]] == ["Annas Deck"] and not M.mit_liste(con, 3)["darf"], "nur Bert sieht das Deck")
ck(M.mit_laden(con, D, 3).get("error"), "Cora darf nicht")
l = M.mit_laden(con, D, 2)
ck(l["original"] == ALT and "extra" not in l and "geheim" not in str(l), "Notizen bleiben privat", l)
ck(M.mit_speichern(con, D, ALT, "", 2, "bert").get("error"), "ohne Änderung nichts speichern")
r = M.mit_speichern(con, D, NEU, "mehr Länder", 2, "bert")
ck(r.get("ok") and r["plus"] == ["1 Forest"] and r["minus"] == ["1 Test Bear"], "Fassung gespeichert mit Unterschieden", r)
ck(M.deck_get(con, D, 1)["list"] == ALT, "Original unverändert")
n = M.mit_liste(con, 1)["neu"]
ck(len(n) == 1 and n[0]["von"] == "bert" and n[0]["msg"] == "mehr Länder" and not n[0]["alt"], "Anna sieht die Fassung", n)
M.mit_speichern(con, D, NEU + "\n1 Island", "", 2, "bert")
n = M.mit_liste(con, 1)["neu"]
ck(len(n) == 1 and "1 Island" in n[0]["plus"], "weiter umstellen: eine Fassung je Person", n)
ck(M.mit_entscheiden(con, n[0]["id"], "nehmen", 2).get("error") and M.mit_entscheiden(con, n[0]["id"], "quatsch", 1).get("error"), "nur der Besitzer entscheidet")
r = M.mit_entscheiden(con, n[0]["id"], "kopie", 1)
ck(r["name"] == "Annas Deck (von bert)" and deck(1, r["name"]) and M.deck_get(con, D, 1)["list"] == ALT and not M.mit_liste(con, 1)["neu"], "als neues Deck: Original unverändert", r)
M.mit_speichern(con, D, NEU, "", 2, "bert")
r = M.mit_entscheiden(con, M.mit_liste(con, 1)["neu"][0]["id"], "nehmen", 1)
v = M.deck_versions(con, D, 1)
ck(r.get("ok") and v["deck"]["list"] == NEU and v["versions"][0]["note"] == "Original vor der Umstellung durch bert" and v["deck"]["extra"], "übernommen, Original unter Versionen", v)
for k in range(35):
    M.deck_save({"name": ["Annas Deck"], "commander": ["Test Dragonlord"], "list": [f"1 Test Ring\n{k + 7} Forest"]}, 1)
v = M.deck_versions(con, D, 1)["versions"]
o = [x for x in v if x["note"].startswith("Original vor")]
ck(len(o) == 1 and len(v) == 31, "Original bleibt auch nach 35 weiteren Fassungen", len(v))
M.deck_restore(con, D, o[0]["vid"], 1)
ck(M.deck_get(con, D, 1)["list"] == ALT, "Original wiederhergestellt")
M.mit_speichern(con, D, NEU, "", 2, "bert")
M.deck_save({"name": ["Annas Deck"], "commander": ["Test Dragonlord"], "list": [ALT + "\n1 Swamp"]}, 1)
n = M.mit_liste(con, 1)["neu"]
ck(n[0]["alt"] and "1 Swamp" in n[0]["minus"], "Hinweis: Deck wurde seitdem geändert", n)
M.mit_entscheiden(con, n[0]["id"], "weg", 1)
ck(not M.mit_liste(con, 1)["neu"] and M.deck_get(con, D, 1)["list"].endswith("Swamp"), "abgelehnt: nichts geändert")
M.mit_setzen(con, D, "alle", [], 1)
ck(M.mit_laden(con, D, 3).get("ok", True) and not M.mit_laden(con, D, 3).get("error") and M.mit_laden(con, D, 1).get("error") and M.mit_laden(con, D, 0).get("error"), "alle Benutzer, aber weder Besitzer noch Unangemeldete")
M.mit_speichern(con, D, NEU, "", 3, "cora")
M.mit_zurueck(con, D, 3)
ck(not M.mit_liste(con, 1)["neu"], "eigene Fassung zurückgezogen")
M.mit_setzen(con, D, "aus", [], 1)
ck(M.mit_laden(con, D, 3).get("error"), "Freigabe beendet")

s = M.legal_page("impressum")
ck("Norman Weis" in s and "href='https://www.chama-excursor.de/'" in s and "Chama Excursor" in s, "Impressum nennt Ersteller und Gruppe")
s = M.legal_page("datenschutz")
ck("Decks umstellen lassen" in s and "chama-excursor.de" in s, "Datenschutz nennt die Deck-Freigabe")
i = M.PAGE.index("// ---- Deck durch andere umstellen lassen")
ck("\\" not in M.PAGE[i:M.PAGE.index("// ---- Combos (Commander Spellbook)")], "keine Backslashes im neuen Seitenteil")
con.close()
sys.exit(1 if ck.done() else 0)
