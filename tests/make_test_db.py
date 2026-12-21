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
    ("Test Sentence", "{1}{B}", "Instant", "Destroy target creature an opponent controls. That player loses 3 life. Exile Test Sentence with three time counters on it.", "B", ""),
    ("Test Terminate", "{B}{R}", "Instant", "Destroy target creature. It can't be regenerated.", "BR", ""),
    ("Test Exile", "{W}", "Instant", "Exile target creature. Its controller gains life equal to its power.", "W", ""),
    ("Test Wrath", "{2}{W}{W}", "Sorcery", "Destroy all creatures. They can't be regenerated.", "W", ""),
    ("Test Command", "{2}{W}{W}", "Sorcery", "Choose two —\n• Destroy all artifacts.\n• Destroy all enchantments.\n"
     "• Destroy all creatures with mana value 3 or less.\n• Destroy all creatures with mana value 4 or greater.", "W", ""),
    ("Test Growth", "{1}{G}", "Sorcery", "Search your library for a basic land card, put it onto the battlefield tapped.", "G", ""),
    ("Test Aura", "{1}{W}", "Enchantment — Aura", "Enchant creature. Enchanted creature gets +2/+2.", "W", ""),
    ("Test Study", "{2}{U}", "Enchantment", "Whenever an opponent casts a spell, you may draw a card.", "U", ""),
    ("Test Sorcerer", "{X}{R}", "Creature — Human Wizard", "Test Sorcerer enters with X +1/+1 counters.", "R", "0/0"),
    # für die Computer-Tests (Version 79): Tapländer, Einsatzverzögerung, Bedrohlich, Auslöser, */*
    ("Test Moor", "", "Land", "This land enters tapped.\n{T}: Add {B}.", "B", ""),
    ("Test Checkland", "", "Land", "This land enters tapped unless you control a Plains or an Island.\n{T}: Add {W} or {U}.", "WU", ""),
    ("Test Shockland", "", "Land — Swamp Forest", "({T}: Add {B} or {G}.)\nAs this land enters, you may pay 2 life. If you don't, it enters tapped.", "BG", ""),
    ("Test Elf", "{G}", "Creature — Elf Druid", "{T}: Add {G}.", "G", "1/1"),
    ("Test Brute", "{2}{R}", "Creature — Ogre Warrior", "Menace", "R", "4/2"),
    ("Test Herald", "{2}{B}", "Creature — Zombie", "When this creature enters, create two 2/2 black Zombie creature tokens.", "B", "1/1"),
    ("Test Arena", "{1}{B}{B}", "Enchantment", "At the beginning of your upkeep, you draw a card and you lose 1 life.", "B", ""),
    ("Test Merchant", "{3}{B}{B}", "Creature — Zombie Knight", "When this creature enters, each opponent loses X life, where X is your "
     "devotion to black. You gain life equal to the life lost this way. (Each {B} in the mana costs of permanents you control counts toward "
     "your devotion to black.)", "B", "2/4"),
    ("Test Crawler", "{5}", "Artifact Creature — Phyrexian Horror", "Test Crawler's power and toughness are each equal to the number of cards in your hand.\nWhenever you draw a card, each opponent loses 1 life.", "", "*/*"),
    ("Test Golem", "{3}", "Artifact Creature — Golem", "Test Golem's power and toughness are each equal to the number of artifacts you control.", "", "*/*"),
    ("Test Innkeeper", "{1}{G}", "Creature — Halfling Citizen", "When this creature enters, create a Treasure token. (It's an artifact with "
     "\"{T}, Sacrifice this token: Add one mana of any color.\")", "G", "3/2"),
    ("Test Seer", "{2}{U}", "Creature — Human Wizard", "When this creature enters, look at the top three cards of your library. Put one of "
     "them into your hand and the rest on the bottom of your library in any order.", "U", "1/3"),
    ("Test Beacon", "{2}{W}", "Enchantment", "Whenever another creature you control enters, you gain 1 life.", "W", ""),
    # für die Computer-Tests (Version 80): Planeswalker, doppelseitige Karte, Ausrüstung, Auren, Hexerei
    ("Test Walker", "{2}{W}{W}", "Legendary Planeswalker — Test", "+1: Create a 1/1 white Soldier creature token.\n"
     "−2: Destroy target creature an opponent controls.\n−6: Look at the top ten cards of your library.", "W", ""),
    ("Test Inversion // Test Skyruins", "{6}{W}{W}", "Sorcery // Land", "Destroy all nonland permanents.\n//\n"
     "This land enters tapped.\n{T}: Add {W}.", "W", ""),
    ("Test Blade", "{1}", "Artifact — Equipment", "Equipped creature gets +2/+0 and has first strike.\nEquip {2}", "", ""),
    ("Test Shackles", "{1}{W}", "Enchantment — Aura", "Enchant creature\nEnchanted creature can't attack or block.", "W", ""),
    ("Test Insight", "{1}{U}", "Sorcery", "Draw two cards.", "U", ""),
    ("Test Ruin", "", "Land", "This land enters tapped.\nAt the beginning of your upkeep, you may gain 1 life.\n{T}: Add {W}.", "W", ""),
    # für die Computer-Tests (Version 81): Reaktionen im Zug des Gegners
    ("Test Negate", "{U}{U}", "Instant", "Counter target spell.", "U", ""),
    ("Test Snipe", "{1}{B}", "Instant", "Destroy target attacking creature.", "B", ""),
    # für die Computer-Tests (Version 82): Teferi-Fähigkeiten, Morph, Ixidron, Gegenzauber mit Kartenziehen, Pongify
    ("Test Archmage", "{4}{U}{U}", "Legendary Planeswalker — Teferi", "+1: Look at the top two cards of your library. Put one of them into "
     "your hand and the other on the bottom of your library.\n−1: Untap up to four target permanents.\n−10: You get an emblem with "
     "\"You may activate loyalty abilities of planeswalkers you control on any player's turn any time you could cast an instant.\"", "U", ""),
    ("Test Morpher", "{2}{U}", "Creature — Illusion", "Morph {1}{U} (You may cast this card face down as a 2/2 creature for {3}. Turn it "
     "face up any time for its morph cost.)\nWhen this creature is turned face up, draw two cards.", "U", "1/1"),
    ("Test Ixidron", "{3}{U}{U}", "Creature — Illusion", "As this creature enters, turn all other nontoken creatures face down. (They're "
     "2/2 creatures.)\nTest Ixidron's power and toughness are each equal to the number of face-down creatures on the battlefield.", "U", "*/*"),
    ("Test Dismiss", "{2}{U}{U}", "Instant", "Counter target spell.\nDraw a card.", "U", ""),
    ("Test Interlude", "{2}{W}", "Instant", "Exile any number of target creatures you control. Return those cards to the battlefield under their owner's control at the beginning of the next end step.", "W", ""),
    ("Test Mutation", "{1}{G}{U}", "Instant", "Permanents you control with counters on them gain hexproof and indestructible until end of turn. Prevent all damage that would be dealt to those permanents this turn. Proliferate. (Choose any number of permanents and/or players, then give each another counter of each kind already there.)", "GU", ""),
    ("Test Everybody", "{1}{W}", "Instant", "All creatures gain hexproof and indestructible until end of turn. Players gain hexproof until end of turn. Players can't lose life this turn and players can't lose the game or win the game this turn.", "W", ""),
    ("Test Bequest", "{1}{G}", "Sorcery", "As an additional cost to cast this spell, sacrifice a creature. Draw cards equal to the sacrificed creature's power.", "G", ""),
    ("Test Reunion", "{1}{R}", "Sorcery", "As an additional cost to cast this spell, discard two cards. Draw three cards.", "R", ""),
    ("Test Assault", "{2}{R}{R}", "Sorcery", "Untap all creatures that attacked this turn. After this main phase, there is an additional combat phase followed by an additional main phase.", "R", ""),
    ("Test Tangle", "{1}{G}", "Instant", "Prevent all combat damage that would be dealt this turn. Each attacking creature doesn't untap during its controller's next untap step.", "G", ""),
    ("Test Respite", "{1}{G}", "Instant", "Prevent all combat damage that would be dealt this turn. You gain 1 life for each attacking creature.", "G", ""),
    ("Test Haze", "{2}{G}", "Instant", "If you control a commander, you may cast this spell without paying its mana cost. Prevent all damage that would be dealt this turn by creatures your opponents control.", "G", ""),
    ("Test Hindervines", "{2}{G}", "Instant", "Prevent all combat damage that would be dealt this turn by creatures with no +1/+1 counters on them.", "G", ""),
    ("Test Eliminate", "{4}{B}", "Sorcery", "As an additional cost to cast this spell, sacrifice X creatures.\nDestroy X target creatures.", "B", ""),
    ("Test Scrying", "{X}{B}", "Instant", "As an additional cost to cast this spell, exile X cards from your graveyard.\nYou draw X cards and you lose X life.", "B", ""),
    ("Test Strands", "{2}{W}", "Instant", "Prevent all damage that sources of the color of your choice would deal this turn.\nFlashback—Tap an untapped white creature you control.", "W", ""),
    ("Test Nemesis", "{4}{B}{B}", "Instant — Trap", "If a white creature is attacking, you may pay {B}{B} rather than pay this spell's mana cost.\nExile target attacking creature. Create a token that's a copy of that creature. Exile it at the beginning of the next end step.", "B", ""),
    ("Test Mandate", "{1}{W}", "Instant", "Cast this spell only during combat.\nYour opponents can't cast spells this turn.\nEnd the combat phase.", "W", ""),
    ("Test Monument", "{6}", "Artifact", "", "", ""),
    ("Test Clamp", "{1}", "Artifact — Equipment", "Equipped creature gets +1/-1.\nWhenever equipped creature dies, draw two cards.\nEquip {1}", "", ""),
    ("Test Outlaw", "{1}{B}", "Creature — Human Rogue", "Whenever one or more outlaws you control deal combat damage to a player, create a Treasure token.", "B", "2/2"),
    ("Test Team Leader", "{R}{W}{U}", "Legendary Creature — Human Soldier Hero", "Whenever another Hero you control enters, it gains vigilance and haste until end of turn. Put a +1/+1 counter on that Hero and a +1/+1 counter on Test Team Leader.", "RWU", "2/3"),
    ("Test Sidekick", "{1}{W}", "Creature — Human Hero", "", "W", "2/2"),
    ("Test Kaalia", "{1}{R}{W}{B}", "Legendary Creature — Human Cleric", "Flying\nWhenever Test Kaalia attacks an opponent, you may put an Angel, Demon, or Dragon creature card from your hand onto the battlefield tapped and attacking that opponent.", "RWB", "2/2"),
    ("Test Wyrm", "{6}{R}{R}", "Creature — Dragon", "Flying", "R", "6/6"),
    ("Test Heros Blade", "{2}", "Artifact — Equipment", "Equipped creature gets +3/+2.\nWhenever a legendary creature you control enters, you may attach this Equipment to it.\nEquip {4}", "", ""),
    ("Test Luminary", "{1}{U}{R}{W}", "Legendary Creature — Human Officer", "Whenever another historic permanent you control with mana value 3 or greater enters, draw a card.", "URW", "3/3"),
    ("Test Analyst", "{1}{G}{U}", "Legendary Creature — Human Wizard", "Whenever you cast your first spell with {X} in its mana cost each turn, put two +1/+1 counters on Test Analyst.", "GU", "1/3"),
    ("Test Theorist", "{1}{U}{B}", "Legendary Creature — Vampire Detective", "Flying\nWhenever you surveil, put a +1/+1 counter on Test Theorist.", "UB", "2/2"),
    ("Test Doom", "{2}{U}{B}{R}", "Legendary Creature — Human Noble Villain", "Whenever you discard one or more land cards, each opponent loses 1 life.", "UBR", "4/4"),
    ("Test Awakener", "{5}{U}", "Artifact Creature — Construct", "Flying\nOther artifact creatures you control have flying.", "U", "4/4"),
    ("Test Concealment", "{2}{W}{W}", "Instant", "Convoke\nAny number of target nonland permanents you control phase out. (Treat them and anything attached to them as though they don't exist until your next turn.)", "W", ""),
    ("Test Raid", "{W}", "Sorcery", "Spree (Choose one or more additional costs.)\n+ {1} — Destroy target artifact.\n+ {1} — Destroy target enchantment.\n+ {1} — Put a +1/+1 counter on each creature target player controls.", "W", ""),
    ("Test Shards", "{1}{W}{W}", "Instant", "Target player sacrifices an attacking creature of their choice.\nStorm (When you cast this spell, copy it for each spell cast before it this turn. You may choose new targets for the copies.)", "W", ""),
    ("Test Channel", "{2}{U}{R}", "Instant", "As an additional cost to cast this spell, discard X cards.\nTarget player draws X cards. Test Channel deals X damage to up to one target creature or planeswalker.", "UR", ""),
    ("Test Titan", "{5}", "Creature — Eldrazi", "Trample", "", "5/5"),
    ("Test Companion", "{3}", "Creature — Cat Nightmare", "Companion — Each permanent card in your starting deck has mana value 2 or less. (If this card is your chosen companion, you may put it into your hand from outside the game for {3} as a sorcery.)\nLifelink", "", "3/2"),
    ("Test Darkness", "{B}", "Instant", "Prevent all combat damage that would be dealt this turn.", "B", ""),
    ("Test Counterflux", "{U}{U}{R}", "Instant", "This spell can't be countered.\nCounter target spell you don't control.\nOverload {1}{U}{U}{R} (You may cast this spell for its overload cost. If you do, change \"target\" in its text to \"each.\")", "UR", ""),
    ("Test River Pull", "{U}{U}", "Instant", "Gift a card (You may promise an opponent a gift as you cast this spell. If you do, they draw a card before its other effects.)\nCounter target creature spell. If the gift was promised, instead counter target spell.", "U", ""),
    ("Test Pongify", "{U}", "Instant", "Destroy target creature. It can't be regenerated. Its controller creates a 3/3 green Ape creature token.", "U", ""),
    ("Test Pyromancer", "{1}{R}", "Creature — Human Shaman", "Whenever you cast an instant or sorcery spell, create a 1/1 red Elemental creature token.", "R", "2/1"),
    ("Test Scour", "{U}", "Sorcery", "Target player mills five cards.", "U", ""),
    ("Test Crab", "{U}", "Creature — Crab", "Landfall — Whenever a land you control enters, target player mills three cards.", "U", "0/3"),
    ("Test Anthem", "{1}{W}{W}", "Enchantment", "Creatures you control get +1/+1.", "W", ""),
    ("Test Voice", "{1}{G}{W}", "Legendary Creature — Dryad", "Whenever another creature you control enters, you gain life equal to that creature's toughness.", "GW", "1/3"),
    ("Test Corrosion", "{2}{U}{B}", "Enchantment", "Whenever you draw a card, each opponent mills two cards.", "UB", ""),
    ("Test Twice", "{1}{U}", "Instant", "Draw a card.\nFlashback {2}{U} (You may cast this card from your graveyard for its flashback cost. Then exile it.)", "U", ""),
    ("Test Captain", "{W}{W}", "Creature — Human Soldier", "First strike\nWhenever this creature deals combat damage to a player, create a 1/1 white Soldier creature token.", "W", "2/2"),
    ("Test Rally", "{2}{G}", "Enchantment", "Whenever a creature you control attacks, put a +1/+1 counter on it.", "G", ""),
    ("Test Raider", "{2}{B}", "Creature — Human Rogue", "Whenever you attack, each opponent loses 1 life.", "B", "1/1"),
    ("Test Banner", "{3}{W}", "Enchantment", "At the beginning of combat on your turn, create a 1/1 white Soldier creature token.", "W", ""),
    ("Test Archive", "{2}{U}", "Artifact", "At the beginning of your end step, draw a card.", "U", ""),
    ("Test Mizzix", "{2}{U}", "Legendary Creature — Goblin Wizard", "Whenever you cast an instant or sorcery spell with mana value greater "
     "than the number of experience counters you have, you get an experience counter.\nInstant and sorcery spells you cast cost {1} less "
     "to cast for each experience counter you have.", "U", "1/1"),
    ("Test Emmara", "{G}{W}", "Legendary Creature — Elf Cleric", "Whenever this creature becomes tapped, create a 1/1 white Soldier creature "
     "token with lifelink.", "GW", "0/3"),
    ("Test Ascension", "{2}{G}", "Enchantment", "Whenever a creature you control attacks, you may put a quest counter on this enchantment.\n"
     "As long as this enchantment has seven or more quest counters on it, creatures you control get +5/+5.", "G", ""),
    ("Test Ranger", "{3}{G}", "Creature — Human Knight", "Whenever another creature you control enters, put a +1/+1 counter on that "
     "creature and a +1/+1 counter on this creature.", "G", "2/2"),
    # Version 85: Gift im Kampf (nur in der Datenbank, in keinem Deck – Tests erzeugen sie als Token gleichen Namens)
    ("Test Plaguebearer", "{1}{B}", "Creature — Phyrexian Zombie", "Infect", "B", "3/3"),
    ("Test Viper", "{1}{G}", "Creature — Snake", "Toxic 2", "G", "1/1"),
    # Version 86: Massenentfernung durch Schaden, -N/-N, nur beim Gegner, mit eigener Kostensenkung (nur in der Datenbank)
    ("Test Pyroclasm", "{1}{R}", "Sorcery", "Test Pyroclasm deals 2 damage to each creature.", "R", ""),
    ("Test Blasphemy", "{8}{R}", "Sorcery", "This spell costs {1} less to cast for each creature on the battlefield.\n"
     "Test Blasphemy deals 13 damage to each creature.", "R", ""),
    ("Test Plague Wind", "{4}{B}", "Sorcery", "Destroy all creatures you don't control. They can't be regenerated.", "B", ""),
    ("Test Shrivel", "{1}{B}", "Sorcery", "All creatures get -1/-1 until end of turn.", "B", ""),
    ("Test Filterland", "", "Land", "{1}, {T}: Add {W}{U}.", "WU", ""),
    ("Test Path", "{W}", "Instant", "Exile target creature. Its controller may search their library for a basic land card, "
     "put that card onto the battlefield tapped, then shuffle.", "W", ""),
    ("Test Ritual", "{R}", "Instant", "Add {R}{R}{R}.", "R", ""),
    # Version 90: verdeckte Karten (Disguise, Cloak, Manifest für Manakosten), Extra-Züge, Massen-Landzerstörung
    ("Test Masker", "{3}{B}", "Creature — Human Rogue", "Disguise {1}{B} (You may cast this card face down for {3} as a 2/2 creature "
     "with ward {2}. Turn it face up any time for its disguise cost.)\nWhen this creature is turned face up, each opponent loses 2 life.", "B", "3/3"),
    ("Test Behemoth", "{1}{G}{G}{G}", "Creature — Beast", "Megamorph {G}{G}\nWhen this creature is turned face up, target creature gets +2/+2.", "G", "4/4"),
    ("Test Hulk", "{2}{G}", "Creature — Beast", "Trample", "G", "5/5"),
    ("Test Shroud", "{2}{U}", "Sorcery", "Cloak the top card of your library.", "U", ""),
    ("Test Time Walk", "{1}{U}", "Sorcery", "Take an extra turn after this one.", "U", ""),
    ("Test Timestretch", "{8}{U}{U}", "Sorcery", "Target player takes two extra turns after this one.", "U", ""),
    ("Test Armageddon", "{3}{W}", "Sorcery", "Destroy all lands.", "W", ""),
    ("Test Forbidden", "{1}{B}", "Sorcery", "Draw three cards.", "B", ""),
    ("Test Saga", "{2}{W}", "Enchantment — Saga", "(As this Saga enters and after your draw step, add a lore counter. "
     "Sacrifice after III.)\nI — You gain 3 life.\nII, III — Draw a card.", "W", ""),
    ("Test Pool // Test Locker", "{U} // {4}{U}", "Enchantment — Room // Enchantment — Room",
     "When you unlock this door, draw a card.\n(You may cast either half.)\n//\nWhenever you attack, draw a card.", "U", ""),
    ("Test Invasion // Test Reaper", "{B}{R}", "Battle — Siege // Creature — Zombie",
     "(As a Siege enters, choose an opponent to protect it.)\nWhen this Siege enters, you gain 2 life.\n//\n"
     "At the beginning of your end step, put a +1/+1 counter on this creature.", "BR", ""),
    ("Test Hero Gear", "{1}{U}", "Artifact — Equipment", "Job select (When this Equipment enters, create a 1/1 colorless Hero "
     "creature token, then attach this to it.)\nEquipped creature gets +1/+1.\nEquip {2}", "U", ""),
    ("Test Hatchling", "{1}{G}", "Creature — Sliver", "Replicate {1}{G} (When you cast this spell, copy it for each time you paid "
     "its replicate cost.)", "G", "1/1"),
    # für die Kostenregeln (Version 95): alternative und zusätzliche Kosten
    ("Test Rethink", "{1}{U}", "Instant", "Draw a card.\nFlashback {2}{U} (You may cast this card from your graveyard for its flashback cost. Then exile it.)", "U", ""),
    ("Test Lifelore", "{2}{U}", "Sorcery", "Draw two cards.\nFlashback—{1}{U}, Pay 3 life. (You may cast this card from your graveyard for its flashback cost. Then exile it.)", "U", ""),
    ("Test Idea", "{1}{U}", "Instant", "Draw a card.\nJump-start (You may cast this card from your graveyard by discarding a card in addition to paying its other costs. Then exile this card.)", "U", ""),
    ("Test Grace", "{2}{U}", "Sorcery", "Target player draws a card.\nRetrace (You may cast this card from your graveyard by discarding a land card in addition to paying its other costs.)", "U", ""),
    ("Test Blast", "{R}", "Sorcery", "Destroy target artifact you don't control.\nOverload {4}{R} (You may cast this spell for its overload cost. If you do, change \"target\" in its text to \"each.\")", "R", ""),
    ("Test Cruise", "{7}{U}", "Sorcery", "Delve (Each card you exile from your graveyard while casting this spell pays for {1}.)\nDraw three cards.", "U", ""),
    ("Test Multiverse", "{3}{U}", "Instant", "Scry 2, then draw two cards.\nForetell {1}{U} (During your turn, you may pay {2} and exile this card from your hand face down. Cast it on a later turn for its foretell cost.)", "U", ""),
    ("Test Sanctifier", "{2}{W}", "Creature — Kor Cleric", "Kicker {W} (You may pay an additional {W} as you cast this spell.)\nWhen this creature enters, if it was kicked, destroy target artifact or enchantment.", "W", "2/2"),
    ("Test Feast", "{3}{B}", "Sorcery", "Kicker {2} (You may pay an additional {2} as you cast this spell.)\nEach opponent loses 2 life. If this spell was kicked, each opponent loses 5 life instead.", "B", ""),
    ("Test Echo", "{2}{U}", "Sorcery", "Buyback {3} (You may pay an additional {3} as you cast this spell. If you do, put this card into your hand as it resolves.)\nDraw a card.", "U", ""),
    ("Test Meadow", "", "Land", "This land enters tapped.\n{T}: Add {W}.\nCycling {W} ({W}, Discard this card: Draw a card.)", "W", ""),
    ("Test Convoker", "{4}{G}{G}", "Creature — Elemental", "Convoke (Your creatures can help cast this spell. Each creature you tap while casting this spell pays for {1} or one mana of that creature's color.)", "G", "5/5"),
    ("Test Escapee", "{1}{U}", "Sorcery", "Draw a card.\nEscape—{U}, Exile two other cards from your graveyard. (You may cast this card from your graveyard for its escape cost.)", "U", ""),
    ("Test Army", "{5}{B}{B}{B}", "Sorcery", "Create thirteen tapped 2/2 black Zombie creature tokens.", "B", ""),
    ("Test Grip", "{2}{G}", "Instant", "Split second\nDestroy target artifact or enchantment.", "G", ""),
    ("Test Verse", "{W}{B}", "Sorcery", "Exile target monocolored permanent.", "WB", ""),
    ("Test Charm", "{1}{G}", "Sorcery", "Choose one —\n• Destroy target artifact.\n• Destroy target enchantment.\n• Draw a card.", "G", ""),
    ("Test Order", "{2}{W}{B}", "Sorcery", "Choose two —\n• You gain 4 life.\n• Draw a card.\n• Destroy target creature.\n• Counter target spell.", "WB", ""),
    ("Test Will", "{2}{W}", "Sorcery", "Choose one. If you control a commander as you cast this spell, you may choose both instead.\n• Draw two cards.\n• You gain 5 life.", "W", ""),
    ("Test Pump", "{G}", "Sorcery", "Target creature gets +3/+3 until end of turn.", "G", ""),
    ("Test Overrun", "{2}{G}{G}", "Sorcery", "Creatures you control get +2/+2 and gain trample until end of turn.", "G", ""),
    ("Test Wither", "{1}{B}", "Sorcery", "Target creature gets -3/-3 until end of turn.", "B", ""),
    ("Test Harvest", "{2}{G}", "Sorcery", "Draw a card for each creature you control.", "G", ""),
    ("Test Swarm", "{3}{G}", "Sorcery", "Create X 1/1 green Insect creature tokens, where X is the number of lands you control.", "G", ""),
    ("Test Raise", "{B}", "Sorcery", "Return target creature card from your graveyard to your hand.", "B", ""),
    ("Test Zombify", "{3}{B}", "Sorcery", "Return target creature card from your graveyard to the battlefield.", "B", ""),
    ("Test Ramp", "{1}{G}", "Sorcery", "Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.", "G", ""),
    ("Test Cultivate", "{2}{G}", "Sorcery", "Search your library for up to two basic land cards, reveal those cards, put one onto the battlefield tapped and the other into your hand, then shuffle.", "G", ""),
    ("Test Unsummon", "{U}", "Sorcery", "Return target creature to its owner's hand.", "U", ""),
    ("Test Edict", "{1}{B}", "Sorcery", "Each opponent sacrifices a creature.", "B", ""),
    ("Test Surveil", "{1}{U}", "Sorcery", "Surveil 2. Draw a card.", "U", ""),
    ("Test Bloom", "{1}{G}", "Sorcery", "Proliferate. Draw a card.", "G", ""),
    ("Test Slay", "{1}{B}{B}", "Sorcery", "Destroy target creature or planeswalker. This spell can't be countered.", "B", ""),
    ("Test Offering", "{1}{B}", "Sorcery", "As an additional cost to cast this spell, sacrifice a creature.\nDraw three cards.", "B", ""),
    ("Test Tribute", "{1}{R}", "Sorcery", "As an additional cost to cast this spell, discard a card.\nDraw two cards.", "R", ""),
    ("Test Toll", "{1}{B}", "Sorcery", "As an additional cost to cast this spell, discard a card or pay 3 life.\nDraw two cards.", "B", ""),
    ("Test Lieutenant", "{4}{U}{U}", "Sorcery", "If you control a commander, you may cast this spell without paying its mana cost.\nDraw two cards.", "U", ""),
    ("Test Echoes", "{1}{U}", "Sorcery", "Draw a card. If this spell was cast from a graveyard, draw two cards instead.\nFlashback {2}{U}", "U", ""),
    ("Test Blood", "{B}{B}", "Sorcery", "Target player draws two cards and loses 2 life.", "B", ""),
    ("Test Brainstorm", "{U}", "Sorcery", "Draw three cards, then put two cards from your hand on top of your library in any order.", "U", ""),
    ("Test Explore", "{1}{G}", "Sorcery", "You may put a land card from your hand onto the battlefield. Draw a card.", "G", ""),
    ("Test Twin Kill", "{2}{B}", "Sorcery", "Destroy two target creatures.", "B", ""),
    ("Test Twin Bounce", "{1}{U}", "Instant", "Return up to two target nonland permanents to their owners' hands.", "U", ""),
    ("Test Howl", "{1}{U}", "Sorcery", "Each player draws two cards.", "U", ""),
    ("Test Mutual", "{1}{B}", "Sorcery", "Each player sacrifices a creature of their choice.", "B", ""),
    ("Test Extra Land", "{G}", "Sorcery", "You may play an additional land this turn.\nDraw a card.", "G", ""),
    # Version 107: Aufdecken und Graben, freiwillige Zusatzwege, „For each …, create“, Kreaturentyp wählen
    ("Test Salvage", "{G}", "Sorcery", "Reveal the top five cards of your library. You may put a creature or land card from among them into your hand. Put the rest into your graveyard.", "G", ""),
    ("Test Mulch", "{G}", "Sorcery", "Reveal the top four cards of your library. Put all land cards revealed this way into your hand and the rest into your graveyard.", "G", ""),
    ("Test Stage", "{2}{R}", "Sorcery", "Spectacle {R}\nExile the top two cards of your library. Until the end of your next turn, you may play those cards.", "R", ""),
    ("Test Bounty", "{G}", "Sorcery", "For each land you control, create a Treasure token.", "G", ""),
    ("Test Melody", "{U}", "Sorcery", "Choose a creature type. Draw a card for each permanent you control of that type.", "U", ""),
    # Version 108: Landsuche nach Landtyp, weitere Zielarten, Ausgleich, Zählung mit Stärke, gemeinsames Ziehen
    ("Test Farseek", "{1}{G}", "Sorcery", "Search your library for a Plains, Island, Swamp, or Mountain card, put it onto the battlefield tapped, then shuffle.", "G", ""),
    ("Test Throat", "{1}{B}", "Sorcery", "Destroy target nonartifact creature.", "B", ""),
    ("Test Feed", "{1}{B}", "Sorcery", "Destroy target creature or enchantment an opponent controls. You lose life equal to that permanent's mana value.", "B", ""),
    ("Test Despark", "{W}{B}", "Instant", "Exile target permanent with mana value 4 or greater.", "WB", ""),
    ("Test Hybrid", "{2}{U}", "Sorcery", "Destroy target creature. It can't be regenerated. That creature's controller creates a 3/3 green Frog Lizard creature token.", "U", ""),
    ("Test Revelation", "{3}{G}{G}", "Sorcery", "Draw a card for each creature you control.\nFerocious — You gain 4 life for each creature you control with power 4 or greater.", "G", ""),
    ("Test Rendezvous", "{1}{W}{W}", "Sorcery", "You and target opponent each draw three cards.", "W", ""),
    ("Test Gift Ritual", "{2}{G}", "Sorcery", "Each opponent sacrifices an artifact or enchantment of their choice.", "G", ""),
    # Version 109: Chaos Warp, Ponder, Condemn, je Gegner ein Ziel, Kreaturen außer Spielsteinen, Fuse, Auslöser-Absatz, sechs Ziele
    ("Test Warp", "{2}{R}", "Sorcery", "The owner of target permanent shuffles it into their library, then reveals the top card of their library. If it's a permanent card, they put it onto the battlefield.", "R", ""),
    ("Test Ponder", "{U}", "Sorcery", "Look at the top three cards of your library, then put them back in any order. You may shuffle.\nDraw a card.", "U", ""),
    ("Test Condemn", "{W}", "Instant", "Put target attacking creature on the bottom of its owner's library. Its controller gains life equal to its toughness.", "W", ""),
    ("Test Aetherize", "{3}{U}", "Instant", "Return all attacking creatures to their owner's hand.", "U", ""),
    ("Test Inkshield", "{3}{W}{B}", "Instant", "Prevent all combat damage that would be dealt to you this turn. For each 1 damage prevented this way, create a 2/1 white and black Inkling creature token with flying.", "WB", ""),
    ("Test Spiders", "{2}{G}", "Instant", "Create X 1/2 green Spider creature tokens with reach, where X is the number of creatures attacking you. Prevent all combat damage that would be dealt this turn by non-Spider creatures.", "G", ""),
    ("Test Entrap", "{3}{W}", "Instant", "Target player sacrifices an attacking creature of their choice. You create X 1/1 white Soldier creature tokens, where X is that creature's toughness.", "W", ""),
    ("Test Spouts", "{3}{U}{U}", "Instant", "For each attacking creature, its owner puts it on their choice of the top or bottom of their library.", "U", ""),
    ("Test Judgment", "{3}{B}{G}", "Sorcery", "For any number of opponents, destroy target nonland permanent that player controls.", "BG", ""),
    ("Test Reckoning", "{4}{W}{W}", "Sorcery", "Destroy all nontoken creatures.", "W", ""),
    ("Test Wear", "{1}{R}", "Sorcery", "Destroy target artifact.\nFuse", "R", ""),
    ("Test Spit", "{4}{R}", "Sorcery", "Test Spit deals 4 damage to target creature.\nWhenever a Dragon you control enters, you may pay {R}. If you do, return this card from your graveyard to your hand.", "R", ""),
    ("Test Hex", "{4}{B}{B}", "Sorcery", "Destroy six target creatures.", "B", ""),
    # Version 110: Zauber mit X in den Kosten
    ("Test Stroke", "{X}{U}", "Sorcery", "Target player draws X cards.", "U", ""),
    ("Test Zenith", "{X}{W}{W}{W}", "Sorcery", "Create X 2/2 white Cat creature tokens. Shuffle Test Zenith into its owner's library.", "W", ""),
    ("Test Pact", "{X}{B}{B}{B}", "Sorcery", "Target player draws X cards and loses X life.", "B", ""),
    ("Test Coup", "{X}{W}{W}", "Sorcery", "Create X 1/1 white Soldier creature tokens. If X is 5 or more, destroy all other creatures.", "W", ""),
    # Version 111: Gegner werfen ab, „this way“, Thirst for Knowledge, Gegenzauber mit Ausgleich
    ("Test Syphon", "{3}{B}", "Sorcery", "Each other player discards a card. You draw a card for each card discarded this way.", "B", ""),
    ("Test Flesh", "{4}{B}", "Sorcery", "Each other player sacrifices a creature of their choice. You create a 2/2 black Zombie creature token for each creature sacrificed this way.", "B", ""),
    ("Test Thirst", "{2}{U}", "Sorcery", "Draw three cards. Then discard two cards unless you discard an artifact card.", "U", ""),
    ("Test Offer", "{1}{U}", "Instant", "Counter target noncreature spell. Its controller creates two Treasure tokens.", "U", ""),
    # Version 112: Unzerstörbar, Schutz als Antwort, Time Wipe, Addendum
    ("Test Maneuver", "{1}{W}", "Instant", "Creatures you control gain indestructible until end of turn.", "W", ""),
    ("Test Safekeeping", "{G}", "Instant", "Target permanent you control gains hexproof and indestructible until end of turn. You gain 2 life.", "G", ""),
    ("Test Forcefield", "{1}{W}", "Instant", "Up to four target permanents you control gain indestructible until end of turn.", "W", ""),
    # Version 175: Chant of Vitu-Ghazi
    ("Test Chant", "{3}{W}", "Instant", "Prevent all damage that would be dealt by creatures this turn. You gain life equal to the damage prevented this way.", "W", ""),
    ("Test Timewipe", "{2}{W}{W}", "Sorcery", "Return a creature you control to its owner's hand, then destroy all creatures.", "W", ""),
    ("Test Formation", "{2}{W}", "Sorcery", "Creatures you control gain indestructible until end of turn.\nAddendum — If you cast this spell during your main phase, put a +1/+1 counter on each of those creatures and they gain vigilance until end of turn.", "W", ""),
    ("Test Colossus", "{4}", "Artifact Creature — Golem", "Indestructible", "", "4/4"),
    # Version 114: Affinity
    ("Test Thoughtcast", "{4}{U}", "Sorcery", "Affinity for artifacts\nDraw two cards.", "U", ""),
    # Version 115: Toxic Deluge
    ("Test Deluge", "{2}{B}", "Sorcery", "As an additional cost to cast this spell, pay X life.\nAll creatures get -X/-X until end of turn.", "B", ""),
    # Version 117: Arcane Denial
    ("Test Denial", "{1}{U}", "Instant", "Counter target spell. Its controller may draw up to two cards at the beginning of the next turn's upkeep.\nYou draw a card at the beginning of the next turn's upkeep.", "U", ""),
    ("Test Daunt", "{4}{R}", "Sorcery", "Undaunted (This spell costs {1} less to cast for each opponent you have.)\nTest Daunt deals 3 damage to each opponent.", "R", ""),
    ("Test Present", "{1}{B}", "Sorcery", "Gift a card (You may promise an opponent a gift as you cast this spell. If you do, they draw a card before its other effects.)\nDraw two cards. If the gift was promised, instead draw three cards.", "B", ""),
    ("Test Legacy", "{1}{U}", "Sorcery", "When you cast this spell, copy it for each time you've cast your commander from the command zone this game. You may choose new targets for the copies.\nDraw a card.", "U", ""),
    ("Test Goblins", "{2}{R}", "Sorcery", "Create two 1/1 red Goblin creature tokens. They gain haste until end of turn.", "R", ""),
    ("Test Show", "{1}{U}", "Sorcery", "Demonstrate (When you cast this spell, you may copy it. If you do, choose an opponent to also copy it. Copies of the spell may have new targets.)\nDraw a card.", "U", ""),
    ("Test Bite", "{G}", "Instant", "Target creature you control deals damage equal to its power to target creature you don't control.", "G", ""),
    ("Test Fight", "{1}{G}", "Sorcery", "Target creature you control fights target creature you don't control.", "G", ""),
    ("Test Dig", "{1}{G}", "Sorcery", "Look at the top four cards of your library. You may reveal a creature card from among them and put it into your hand. Put the rest on the bottom of your library in a random order.", "G", ""),
    ("Test Ransack", "{1}{U}", "Sorcery", "Look at the top three cards of your library. Put one of them into your hand and the rest into your graveyard.", "U", ""),
    ("Test Divination", "{2}{U}", "Sorcery", "Target player draws two cards.", "U", ""),
    ("Test Tide", "{1}{U}", "Sorcery", "Each player mills three cards.", "U", ""),
    ("Test Impulse", "{1}{R}", "Sorcery", "Exile the top two cards of your library. Until the end of your next turn, you may play those cards.", "R", ""),
    ("Test Glimpse", "{R}", "Instant", "Exile the top card of your library. You may play that card this turn.", "R", ""),
    ("Test Grapeshot", "{1}{R}", "Sorcery", "Test Grapeshot deals 1 damage to any target.\nStorm (When you cast this spell, copy it for each spell cast before it this turn. You may choose new targets for the copies.)", "R", ""),
    ("Test Rebound", "{2}{U}", "Sorcery", "Draw two cards.\nRebound (If you cast this spell from your hand, exile it as it resolves. At the beginning of your next upkeep, you may cast this card from exile without paying its mana cost.)", "U", ""),
    ("Test Cascader", "{3}{G}", "Creature — Beast", "Cascade (When you cast this spell, exile cards from the top of your library until you exile a nonland card that costs less. You may cast it without paying its mana cost. Put the exiled cards on the bottom in a random order.)", "G", "3/3"),
    ("Test Stalk // Test Steps", "{2}{G} // {G}", "Creature — Giant // Sorcery — Adventure",
     "Trample\n//\nSearch your library for a basic land card, put it onto the battlefield, then shuffle.", "G", "4/4"),
]
# Echte Namen nur als Platzhalter für die Game-Changer-Liste vom 14.12.2026 (Text erfunden, nicht in Decks).
REAL_GC = [
    ("Mana Vault", "{1}", "Artifact", "{T}: Add {C}{C}{C}.", "", ""),
    ("Chrome Mox", "{0}", "Artifact", "{T}: Add {C}.", "", ""),
    ("Mox Diamond", "{0}", "Artifact", "{T}: Add {C}.", "", ""),
    ("Grim Monolith", "{2}", "Artifact", "{T}: Add {C}{C}{C}.", "", ""),
    ("Demonic Tutor", "{1}{B}", "Sorcery", "Search your library for a card, put that card into your hand, then shuffle.", "B", ""),
    ("Vampiric Tutor", "{B}", "Instant", "Search your library for a card, then shuffle and put that card on top.", "B", ""),
    ("Mana Drain", "{U}{U}", "Instant", "Counter target spell.", "U", ""),
    ("Griselbrand", "{4}{B}{B}{B}{B}", "Legendary Creature — Demon", "Flying, lifelink", "B", "7/7"),
    ("Biorhythm", "{6}{G}{G}", "Sorcery", "Each player's life total becomes the number of creatures they control.", "G", ""),
]
BANNED = ["Test Forbidden", "Griselbrand"]  # Griselbrand ist seit 14.12.2026 wieder erlaubt (die Manaschmiede entfernt ihn)
LOYALTY = {"Test Walker": "3", "Test Archmage": "5"}
COMMANDERS = [
    ("Test Dragonlord", "{2}{W}{U}{B}{R}{G}", "Legendary Creature — Dragon", "Flying", "WUBRG", "6/6"),
    ("Test Warleader", "{2}{R}{W}", "Legendary Creature — Human Warrior", "Vigilance", "RW", "4/4"),
    ("Test Partner Mage", "{1}{U}{R}", "Legendary Creature — Human Wizard", "Partner (You can have two commanders if both have partner.)", "UR", "2/2"),
]
DECKS = {
    "Test Dragons (Precon)": ("Test Dragonlord", {
        "Plains": 6, "Island": 6, "Swamp": 6, "Mountain": 7, "Forest": 6, "Test Fountain": 1, "Test Crypt": 1,
        "Test Tower": 1, "Test Ring": 1, "Test Stone": 2, "Test Talisman": 2, "Test Boots": 1, "Test Goblin": 6,
        "Test Ogre": 6, "Test Drake": 5, "Test Wall": 2, "Test Knight": 4, "Test Bear": 5, "Test Giant": 3,
        "Test Shade": 3, "Test Dragon": 4, "Test Bolt": 2, "Test Terminate": 2, "Test Exile": 2, "Test Wrath": 1,
        "Test Command": 1, "Test Growth": 2, "Test Aura": 1, "Test Study": 1}),
    "Test Faces (Precon)": ("Test Dragonlord", {
        "Island": 10, "Swamp": 10, "Forest": 10, "Test Ring": 1, "Test Stone": 2, "Test Morpher": 6, "Test Masker": 6, "Test Behemoth": 4,
        "Test Hulk": 6, "Test Shroud": 4, "Test Bear": 6}),
    "Test Warriors (Precon)": ("Test Warleader", {
        "Plains": 18, "Mountain": 17, "Test Ring": 1, "Test Stone": 3, "Test Boots": 1, "Test Goblin": 10,
        "Test Ogre": 10, "Test Wall": 4, "Test Knight": 10, "Test Bolt": 6, "Test Exile": 4, "Test Wrath": 2,
        "Test Command": 2, "Test Aura": 1}),
    "Test Mechanics (Precon)": ("Test Dragonlord", {
        "Plains": 6, "Island": 5, "Swamp": 5, "Forest": 2, "Mountain": 2, "Test Moor": 2, "Test Checkland": 2, "Test Shockland": 2,
        "Test Elf": 3, "Test Brute": 4, "Test Herald": 3, "Test Arena": 1, "Test Merchant": 1, "Test Golem": 2, "Test Ring": 1,
        "Test Stone": 2, "Test Innkeeper": 1, "Test Seer": 1, "Test Beacon": 1, "Test Bear": 3, "Test Ogre": 2, "Test Drake": 2,
        "Test Terminate": 2, "Test Knight": 2, "Test Walker": 2, "Test Inversion // Test Skyruins": 1, "Test Blade": 1,
        "Test Shackles": 1, "Test Insight": 2, "Test Aura": 2, "Test Exile": 1, "Test Wrath": 1, "Test Ruin": 1,
        "Test Negate": 1, "Test Condemn": 1, "Test Snipe": 1, "Test Archmage": 1, "Test Morpher": 1, "Test Ixidron": 1, "Test Dismiss": 1, "Test Pongify": 1,
        "Test Pyromancer": 1, "Test Scour": 1, "Test Crab": 1, "Test Anthem": 1, "Test Voice": 1, "Test Corrosion": 1, "Test Twice": 1, "Test Bolt": 1,
        "Test Captain": 1, "Test Rally": 1, "Test Raider": 1, "Test Banner": 1, "Test Archive": 1,
        "Test Mizzix": 1, "Test Emmara": 1, "Test Ascension": 1, "Test Ranger": 1,
        "Test Aetherize": 1, "Test Spouts": 1, "Test Inkshield": 1, "Test Entrap": 1, "Test Spiders": 1}),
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
    for i, (n, m, t, tx, ci, pt) in enumerate(CARDS + COMMANDERS + REAL_GC):
        legend = int("Legendary" in t and "Creature" in t)
        cmc = sum(int(p) if p.isdigit() else 0 if p == "X" else 1 for p in m.replace("}", "").split("{")[1:])
        con.execute("INSERT INTO cards VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(uuid.uuid5(uuid.NAMESPACE_DNS, n)), n, m, cmc, t, tx, ci, "", "common", 1000 + i,
                     int(n not in BANNED), int(n in ("Biorhythm",) or (n, m, t, tx, ci, pt) in REAL_GC[:7]), legend, 0.1 + i / 10, "", "", ""))
        if pt or n in LOYALTY:
            con.execute("INSERT INTO card_stats VALUES(?,?,?)", (n, pt, LOYALTY.get(n, "")))
    con.execute("CREATE TABLE card_reserved(name TEXT PRIMARY KEY)")  # Reserved List (Nachdruckrisiko)
    con.execute("INSERT INTO card_reserved VALUES('Mox Diamond')")
    con.execute("CREATE TABLE card_banned(name TEXT PRIMARY KEY)")
    con.executemany("INSERT INTO card_banned VALUES(?)", [(n,) for n in BANNED])
    con.executescript("""CREATE TABLE precons(id INTEGER PRIMARY KEY, name TEXT, set_name TEXT, release_date TEXT, commander TEXT, color_identity TEXT);
      CREATE TABLE precon_cards(precon_id INTEGER, name TEXT, qty INTEGER, is_commander INTEGER);
      CREATE INDEX idx_pc ON precon_cards(precon_id);""")
    for pid, (name, (cmd, cards)) in enumerate(DECKS.items(), 1):
        basic = next(b for b in ("Mountain", "Plains", "Island") if b in cards)
        cards[basic] += 99 - sum(cards.values())  # auf 99 Karten plus Commander auffüllen
        ci = next(c[4] for c in COMMANDERS if c[0] == cmd)
        con.execute("INSERT INTO precons VALUES(?,?,?,?,?,?)", (pid, name, "Testset", "2026-01-01", cmd, ci))
        con.execute("INSERT INTO precon_cards VALUES(?,?,?,?)", (pid, cmd, 1, 1))
        for n, q in cards.items():
            con.execute("INSERT INTO precon_cards VALUES(?,?,?,?)", (pid, n, q, 0))
    # Ausschnitt aus Regel 702 (Schlüsselwort-Fähigkeiten) für die Fähigkeiten-Auswahl in „Neu hier“
    con.execute("CREATE TABLE IF NOT EXISTS rules(idx INTEGER PRIMARY KEY, num TEXT, text TEXT)")
    con.executemany("INSERT INTO rules(num, text) VALUES(?,?)", [
        ("702", "Keyword Abilities"), ("702.1", "General"), ("702.1a", "Most abilities describe exactly what they do."),
        ("702.9", "Flying"), ("702.9a", "Flying is an evasion ability."),
        ("702.25", "Flanking"), ("702.25a", "Flanking is a triggered ability that triggers during the declare blockers step."),
        ("702.25b", "If a creature has multiple instances of flanking, each triggers separately."),
        ("702.196", "Beam me up")])
    con.execute("UPDATE cards SET keywords = 'Flying' WHERE oracle_text LIKE 'Flying%'")
    con.execute("UPDATE cards SET keywords = 'Flanking' WHERE name = 'Test Knight'")
    con.execute("UPDATE cards SET keywords = 'Partner' WHERE name = 'Test Partner Mage'")
    con.execute("CREATE TABLE IF NOT EXISTS name_alias(alias TEXT PRIMARY KEY COLLATE NOCASE, name TEXT, lang TEXT)")
    con.execute("INSERT OR REPLACE INTO name_alias VALUES('Hero-Man, Champion of Testernia', 'Test Bear', 'flavor')")  # Sonderdruck-Name (Version 241)
    con.execute("INSERT OR REPLACE INTO meta VALUES('imported', '2026-01-01T00:00:00')")
    con.commit()
    con.close()
    print("Testdatenbank:", path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "cards.db")
