"""Duelle mit vielen Kartentypen (Planeswalker, Spontanzauber, Hexereien, Auren, Ausrüstung …) gegen den Computer.

Nutzt die Partien und Regelprüfungen aus test_computer_duelle.py, wählt aber Precons mit möglichst vielen verschiedenen
Kartentypen und zählt je Kartentyp, was der Computer tut (gewirkt, abgeworfen, gemeldet, Fähigkeiten, Ausrüsten).
Braucht die echte Kartendatenbank (läuft nicht in tests/alle.py):

    CDB_TEST_DB=/pfad/cards.db python tests/duelle_vielfalt.py
    Optionen: DUELLE=16 (Anzahl Partien), DUELLE_LOG=/ordner (Protokolle und vielfalt.json)
Rückgabewert 0, wenn keine Regelverstöße oder Fehler gefunden wurden.
"""
import collections, json, os, re, sqlite3, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_computer_duelle as T  # noqa: E402

# Computer-Decks mit vielen Planeswalkern, Spontanzaubern, Auren, Ausrüstungen; Tester mit anderen Precons
BOT_DECKS = ["Planeswalker Party", "From Cute to Brute", "Aura of Courage", "Arm for Battle", "Seize Control",
             "Silverquill Influence", "Limit Break (FINAL FANTASY VII)", "Scrappy Survivors", "Arcane Maelstrom",
             "Prismari Artistry", "Exit from Exile", "Adaptive Enchantment", "Forged In Stone", "Heads I Win, Tails You Lose",
             "Graveyard Overdrive", "Virtue and Valor"]
ME_DECKS = ["Feline Ferocity", "Upgrades Unleashed", "Jeskai Striker", "Political Puppets", "Elven Council", "Nature of the Beast",
            "Open Hostility", "Goblin Storm", "Vampiric Bloodlust", "Evasive Maneuvers", "Mind Seize", "Entropic Uprising",
            "Rebellion Rising", "Tinker Time", "Blame Game", "Painbow"]
KINDS = ("Planeswalker", "Battle", "Instant", "Sorcery", "Aura", "Equipment", "Vehicle", "Saga", "Creature", "Artifact",
         "Enchantment", "Land")
OUT = os.environ.get("DUELLE_LOG", "")
ST = collections.defaultdict(collections.Counter)
PW, PERM, SEENATK = {}, {}, set()


def kind(name):
    T.tx([name])
    t = T.front(T.TX.get(name), "type")
    return next((k for k in KINDS if k in t), "?")


_check = T.check_bot


def spy(before, after):
    _check(before, after)
    B = T.GAME["bot"]
    nm = after["seats"][B]["name"]
    seen = {c["id"] for s in before["seats"] for k in ("bf", "gy", "ex", "cz") for c in s.get(k, [])} | \
           {c["id"] for c in before.get("stack", [])}
    milled = False
    for ver, turn, text, who in [l for l in after["log"] if l[0] > before["ver"]]:
        if who != B:
            continue
        m = re.match(re.escape(nm) + r" (?:spielt|wirkt)(?: den Commander)? (.+?)(?: \(Steuer \+\d+\))?(?: \(bezahlt mit .+\))?\.$", text)
        if m:
            ST["gespielt"][kind(m.group(1))] += 1
            ST["gespielt_namen"][f"{kind(m.group(1))}: {m.group(1)}"] += 1
        mm = re.search(r"Bitte selbst ausführen – (.+?): ", text)
        if mm:
            ST["gemeldet"][kind(mm.group(1))] += 1
        if re.match(re.escape(nm) + r" aktiviert ", text):
            ST["aktion"]["Planeswalker-Fähigkeit"] += 1
        if re.match(re.escape(nm) + r" rüstet ", text):
            ST["aktion"]["ausgerüstet"] += 1
        if re.match(re.escape(nm) + r": .+ verzaubert ", text):
            ST["aktion"]["Aura angelegt"] += 1
        if re.match(re.escape(nm) + r": Massenentfernung", text):
            ST["aktion"]["Massenentfernung"] += 1
        if re.match(re.escape(nm) + r" zielt auf ", text):
            ST["aktion"]["Ziel gewählt"] += 1
        if "aus der Bibliothek in den Friedhof" in text:
            milled = True
    if not milled:  # neu im Friedhof, vorher nirgends sichtbar: von der Hand abgeworfen oder als Zauber aufgelöst
        for c in after["seats"][B]["gy"]:
            if c["id"] not in seen and not c.get("tok"):
                ST["in_friedhof"][kind(c["n"])] += 1
    for c in after["seats"][B]["bf"]:
        k = kind(c["n"])
        if k == "Planeswalker":
            PW.setdefault((T.GAME["nr"], c["id"]), {"n": c["n"], "game": T.GAME["nr"], "cnts": []})["cnts"].append(c["cnt"])
        elif k in ("Aura", "Equipment"):
            PERM.setdefault((T.GAME["nr"], c["id"]), {"n": c["n"], "k": k, "game": T.GAME["nr"], "att": 0, "seen": 0})
            PERM[(T.GAME["nr"], c["id"])]["seen"] += 1
            PERM[(T.GAME["nr"], c["id"])]["att"] += 1 if c.get("att") else 0
    for p in after.get("prompts", []):
        if p["kind"] == "attack" and p["from"] == B and p["id"] not in SEENATK:
            SEENATK.add(p["id"])


T.check_bot = spy


def decks():
    con = sqlite3.connect(os.environ["CDB_TEST_DB"])
    ids = {n: i for i, n in con.execute("SELECT id, name FROM precons")}
    con.close()
    miss = [n for n in BOT_DECKS + ME_DECKS if n not in ids]
    if miss:
        sys.exit("Precons fehlen in der Datenbank: " + ", ".join(miss))
    return [({"id": ids[b], "name": b}, {"id": ids[m], "name": m}) for b, m in zip(BOT_DECKS, ME_DECKS)]


def main():
    if not os.environ.get("CDB_TEST_DB"):
        sys.exit("Bitte CDB_TEST_DB auf eine Kopie der echten Kartendatenbank setzen.")
    T.start_server()
    pairs = decks()
    results = []
    for nr in range(1, int(os.environ.get("DUELLE", len(pairs))) + 1):
        bot_deck, my_deck = pairs[(nr - 1) % len(pairs)]
        print(f"Partie {nr}: Tester ({my_deck['name']}) gegen Computer ({bot_deck['name']})", flush=True)
        res = T.play_game(nr, my_deck, bot_deck)
        print("  ->", json.dumps({k: res[k] for k in ("winner", "rounds", "life", "secs")}, ensure_ascii=False), flush=True)
        results.append(res)
    pw_ok = sum(1 for p in PW.values() if min(p["cnts"]) > 0)
    att = sum(1 for p in PERM.values() if p["att"] == p["seen"])
    summary = {k: dict(v) for k, v in ST.items() if not k.endswith("namen")}
    if OUT:
        with open(os.path.join(OUT, "vielfalt.json"), "w", encoding="utf-8") as f:
            json.dump({"results": results, "findings": T.FIND, "stats": {k: dict(v) for k, v in ST.items()},
                       "pw": list(PW.values()), "perm": list(PERM.values())}, f, ensure_ascii=False, indent=1)
    bad = [f for f in T.FIND if f["kind"] in ("regel", "fehler")]
    won = sum(1 for r in results if r["winner"] == "Computer")
    print("Je Kartentyp:", json.dumps(summary, ensure_ascii=False))
    print(f"Planeswalker mit Loyalität: {pw_ok}/{len(PW)}; Auren/Ausrüstungen immer angelegt: {att}/{len(PERM)}")
    print(f"Vielfalt-Duelle: {len(results)} Partien, Computer gewinnt {won}; {len(bad)} Regelverstöße/Fehler, {len(T.FIND) - len(bad)} Hinweise")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
