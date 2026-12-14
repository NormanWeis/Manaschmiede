"""Erzeugt eine kleine, erfundene Kartendatenbank für die Tests (keine Daten von Scryfall nötig).

Aufruf: python tests/make_test_db.py ZIEL/cards.db
Enthält Standardländer, Doppelländer mit Farbwahl, Manasteine, Kreaturen mit Stärke/Widerstand,
Entfernung, eine Massenentfernung und zwei Precons mit je 100 Karten.
"""
import os, sqlite3, sys, uuid


CARDS = [
    # Name, Kosten, Typ, Text, Farbidentität, Stärke/Widerstand
    ("Plains", "", "Basic Land — Plains", "({T}: Add {W}.)", "W", ""),
    ("Island", "", "Basic Land — Island", "({T}: Add {U}.)", "U", ""),
    ("Swamp", "", "Basic Land — Swamp", "({T}: Add {B}.)", "B", ""),
    ("Mountain", "", "Basic Land — Mountain", "({T}: Add {R}.)", "R", ""),
    ("Forest", "", "Basic Land — Forest", "({T}: Add {G}.)", "G", ""),
    ("Test Fountain", "", "Land — Plains Island", "({T}: Add {W} or {U}.)", "WU", ""),
    ("Test Crypt", "", "Land — Swamp Mountain", "({T}: Add {B} or {R}.)", "BR", ""),
    ("Test Tower", "", "Land", "{T}: Add {C}.", "", ""),
    ("Test Ring", "{1}", "Artifact", "{T}: Add {C}{C}.", "", ""),
    ("Test Stone", "{2}", "Artifact", "{T}: Add {C}.", "", ""),
    ("Test Talisman", "{2}", "Artifact", "{T}: Add {R} or {G}.", "RG", ""),
    ("Test Boots", "{1}", "Artifact — Equipment", "Equipped creature has haste.", "", ""),
    ("Test Goblin", "{R}", "Creature — Goblin", "Haste", "R", "1/1"),
    ("Test Ogre", "{2}{R}", "Creature — Ogre", "", "R", "3/3"),
    ("Test Drake", "{1}{U}{R}", "Creature — Drake", "Flying", "UR", "2/3"),
    ("Test Wall", "{1}{W}", "Creature — Wall", "Defender", "W", "0/5"),
    ("Test Knight", "{3}{W}", "Creature — Human Knight", "Vigilance", "W", "3/4"),
    ("Test Bear", "{1}{G}", "Creature — Bear", "", "G", "2/2"),
    ("Test Giant", "{4}{G}{G}", "Creature — Giant", "Trample", "G", "6/6"),
    ("Test Shade", "{2}{B}", "Creature — Shade", "Deathtouch", "B", "1/3"),
    ("Test Dragon", "{4}{R}{R}", "Creature — Dragon", "Flying", "R", "5/5"),
    ("Test Bolt", "{R}", "Instant", "Test Bolt deals 3 damage to any target.", "R", ""),
    ("Test Terminate", "{B}{R}", "Instant", "Destroy target creature. It can't be regenerated.", "BR", ""),
    ("Test Exile", "{W}", "Instant", "Exile target creature. Its controller gains life equal to its power.", "W", ""),
    ("Test Wrath", "{2}{W}{W}", "Sorcery", "Destroy all creatures. They can't be regenerated.", "W", ""),
    ("Test Command", "{2}{W}{W}", "Sorcery", "Choose two —\n• Destroy all artifacts.\n• Destroy all enchantments.\n"
     "• Destroy all creatures with mana value 3 or less.\n• Destroy all creatures with mana value 4 or greater.", "W", ""),
    ("Test Growth", "{1}{G}", "Sorcery", "Search your library for a basic land card, put it onto the battlefield tapped.", "G", ""),
    ("Test Aura", "{1}{W}", "Enchantment — Aura", "Enchant creature. Enchanted creature gets +2/+2.", "W", ""),
    ("Test Study", "{2}{U}", "Enchantment", "Whenever an opponent casts a spell, you may draw a card.", "U", ""),
    ("Test Sorcerer", "{X}{R}", "Creature — Human Wizard", "Test Sorcerer enters with X +1/+1 counters.", "R", "0/0"),
]
COMMANDERS = [
    ("Test Dragonlord", "{2}{W}{U}{B}{R}{G}", "Legendary Creature — Dragon", "Flying", "WUBRG", "6/6"),
    ("Test Warleader", "{2}{R}{W}", "Legendary Creature — Human Warrior", "Vigilance", "RW", "4/4"),
]
DECKS = {
    "Test Dragons (Precon)": ("Test Dragonlord", {
        "Plains": 6, "Island": 6, "Swamp": 6, "Mountain": 7, "Forest": 6, "Test Fountain": 1, "Test Crypt": 1,
        "Test Tower": 1, "Test Ring": 1, "Test Stone": 2, "Test Talisman": 2, "Test Boots": 1, "Test Goblin": 6,
        "Test Ogre": 6, "Test Drake": 5, "Test Wall": 2, "Test Knight": 4, "Test Bear": 5, "Test Giant": 3,
        "Test Shade": 3, "Test Dragon": 4, "Test Bolt": 2, "Test Terminate": 2, "Test Exile": 2, "Test Wrath": 1,
        "Test Command": 1, "Test Growth": 2, "Test Aura": 1, "Test Study": 1}),
    "Test Warriors (Precon)": ("Test Warleader", {
        "Plains": 18, "Mountain": 17, "Test Ring": 1, "Test Stone": 3, "Test Boots": 1, "Test Goblin": 10,
        "Test Ogre": 10, "Test Wall": 4, "Test Knight": 10, "Test Bolt": 6, "Test Exile": 4, "Test Wrath": 2,
        "Test Command": 2, "Test Aura": 1}),
}


def main(path):
    import re
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server", "commander_db.py"), encoding="utf-8").read()
    schema = re.search(r'SCHEMA = """(.*?)"""', src, re.S).group(1)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path)
    con.executescript(schema)
    con.execute("CREATE TABLE IF NOT EXISTS card_stats(name TEXT PRIMARY KEY, pt TEXT, loyalty TEXT)")
    for i, (n, m, t, tx, ci, pt) in enumerate(CARDS + COMMANDERS):
        legend = int("Legendary" in t and "Creature" in t)
        cmc = sum(int(p) if p.isdigit() else 0 if p == "X" else 1 for p in m.replace("}", "").split("{")[1:])
        con.execute("INSERT INTO cards VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(uuid.uuid5(uuid.NAMESPACE_DNS, n)), n, m, cmc, t, tx, ci, "", "common", 1000 + i,
                     1, 0, legend, 0.1 + i / 10, "", "", ""))
        if pt:
            con.execute("INSERT INTO card_stats VALUES(?,?,?)", (n, pt, ""))
    con.executescript("""CREATE TABLE precons(id INTEGER PRIMARY KEY, name TEXT, set_name TEXT, release_date TEXT, commander TEXT, color_identity TEXT);
      CREATE TABLE precon_cards(precon_id INTEGER, name TEXT, qty INTEGER, is_commander INTEGER);
      CREATE INDEX idx_pc ON precon_cards(precon_id);""")
    for pid, (name, (cmd, cards)) in enumerate(DECKS.items(), 1):
        basic = next(b for b in ("Mountain", "Plains") if b in cards)
        cards[basic] += 99 - sum(cards.values())  # auf 99 Karten plus Commander auffüllen
        ci = next(c[4] for c in COMMANDERS if c[0] == cmd)
        con.execute("INSERT INTO precons VALUES(?,?,?,?,?,?)", (pid, name, "Testset", "2026-01-01", cmd, ci))
        con.execute("INSERT INTO precon_cards VALUES(?,?,?,?)", (pid, cmd, 1, 1))
        for n, q in cards.items():
            con.execute("INSERT INTO precon_cards VALUES(?,?,?,?)", (pid, n, q, 0))
    con.execute("INSERT OR REPLACE INTO meta VALUES('imported', '2026-01-01T00:00:00')")
    con.commit()
    con.close()
    print("Testdatenbank:", path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "cards.db")
