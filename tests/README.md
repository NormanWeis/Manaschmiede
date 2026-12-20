# Tests

Server-Tests ohne Browser. Sie starten das Programm (`server/commander_db.py`) als eigenen Testserver auf einem
freien Port, mit einer kleinen erfundenen Kartendatenbank (`make_test_db.py`: Standardländer, Doppelländer,
Manasteine, Kreaturen mit Stärke/Widerstand, Entfernung, Massenentfernung, Tapländer, Auslöser, drei Precons zu je
100 Karten).
Es wird nichts aus dem Internet geladen und nichts an Dev oder dem Live-Server verändert.

```
python tests/alle.py              # alle Tests, Rückgabewert 0 = alles ok
python tests/test_tisch.py        # Online-Tisch: Stapel, Phasen, Computer-Gegner, Massenentfernung
python tests/test_sieg.py         # Sieg-Animation: entscheidende Kreatur, Commander bei Aufgabe, ohne Wertung, Gift (Infect/Toxic), Mill, Lebensverlust, Sieg durch Kartentext
python tests/test_deckbau.py      # Ersatzsuche mit Filtern, „Deck auffüllen“ aus der Wunschliste, Ramp-Gruppe
python tests/test_manifest.py     # verdeckte Karten mit 3 Spielern: Manifest, Manifest Dread, verdeckt angreifen/blocken, nichts verrät den Namen
python tests/test_morph.py        # Morph, Megamorph, Disguise, Cloak mit 3 Spielern: verdeckt für {3}, Aufdecken, Ward {2}, Auslöser
python tests/test_brackets.py     # Brackets nach dem Update vom 14.12.2026, Game-Changer-Kategorien, Bannliste, Suchfilter „Status“
python tests/test_preise.py       # Nachdruckrisiko im Preisbereich: Reserved List, hohes und normales Risiko
python tests/test_playgroup.py    # Spielstatistik von Playgroup.gg mit Ersatzserver: Werte, Quellenlink, Zwischenspeicher, ohne Verbindung
python tests/test_commanderfinder.py  # Commander-Finder: Farbmodi, Partner, Sammlung, Vergleich von bis zu vier Commandern
python tests/test_tischbild.py    # Übersicht am Tisch: Stapelkarte zur Rückfrage, getappte Länder, neue Seitenteile ohne Backslash
python tests/test_faehigkeiten.py # Fähigkeiten-Auswahl (Regel 702), Farbidentität in der Deckansicht, Arena-Export doppelseitiger Karten
python tests/test_cmdschaden.py   # Commander-Schaden je Commander getrennt (Commander-Paare, Regel 903.10a)
python tests/test_saga.py         # Sagas: Kapitelmarken, Kapitel im Protokoll, Opfern nach dem letzten Kapitel (Regel 714)
python tests/test_menue.py        # Menüführung: 5 Gruppen, Unterpunkte, Einsteiger-/Profi-Ansicht, Übersetzungen; Commander-Bild am Tisch
python tests/test_kosten.py       # Kostenregeln: Flashback, Jump-start, Retrace, Escape, Kicker, Buyback, Overload, Delve, Convoke, Foretell, Cycling
python tests/test_effekte.py      # Effektsprache: Modus-Wahl, bis Zugende, Zählungen, Friedhof, Ländersuche, Edikte, Surveil, Proliferate, Zusatzkosten, Bedingungen, Storm, Rebound, Cascade, Karten aus dem Exil spielen, Kampf/Biss, Karten aussuchen, Undaunted, Gift, Commander-Kopien, mehrere Ziele, zusätzlicher Landzug, Aufdecken und Graben, Kreaturentyp wählen, Landsuche nach Landtyp, Fähigkeitswörter, Chaos Warp, Ponder, je Gegner ein Ziel, X-Zauber, Gegner werfen ab, Thirst for Knowledge, Unzerstörbar, Schutz als Antwort, Time Wipe, Addendum, Earthquake, Decimate, Kopie-Spielstein, Affinity, Fumigate, Crackling Doom, Reanimate, Toxic Deluge, Chandra's Ignition, Fractured Identity, Windfall, Curse of the Swine, Phyrexian Rebirth, Victimize, Black Sun's Zenith, Arcane Denial, Lavalanche, Pest Infestation, Ezuri's Predation, Organic Extinction, Mutilate, Reckless Spite, Beacon of Unrest, Duneblast, Leadership Vacuum, Evacuation, Crippling Fear, Clone Legion, Echoing Truth, One with the Machine, Decimate, Tragic Arrogance, Expressive Iteration, Sevinne's Reclamation, Artifact Mutation, All Is Dust, Benevolent Offering, Ancient Excavation, Break Down, Damn, Desperate Ravings, Heal, Animist's Awakening, Commander's Insight, Call the Coppercoats, Threaten, Word of Seizing, Leadership Vacuum, Aether Snap, Prophetic Bolt, Dispatch, Living Death, Stitch Together, Far Wanderings, Commit, Consuming Vapors, Maelstrom Pulse, Relic Crush, Whipflare, Electrolyze, Heroic Reinforcements, Cobra Trap, Snuff Out, Rout, Kirtar's Wrath, Planar Outburst, Mutilate, Hour of Promise, Telling Time, Restore, Fact or Fiction, Promise of Loyalty, Divine Reckoning, Populate, Delirium, Mire in Misery, Necrotic Hex, Soul's Majesty, Rise of the Dark Realms, Second Harvest, Sever the Bloodline, Blood Money, Ceaseless Conflict, Borrowing 100,000 Arrows, Biomantic Mastery, Wave of Reckoning, Broken Wings, Breath Weapon, Banishing Stroke, Buried Alive, Terminus, Roiling Regrowth, Famine, Extinguish All Hope, Eyeblight Massacre, Exorcise, Diabolic Tutor, Fabricate, Diabolic Vision, Cruel Revival, Crypt Incursion, Defile, Ever After, Plummet, Assassinate, Smite the Monstrous, Hand neu ziehen, Ziele nach Stärke/Widerstandskraft, ungetappte Kreaturen, Inspiring Call, Dispatch, Rishkar's Expertise, Living Death, All Is Dust, Windfall, Necromantic Selection, Open the Vaults, Dredge the Mire, Inkshield, Entrapment Maneuver, Arachnogenesis, Oversimplify, Leadership Vacuum, Wake the Past, Disaster Radius, Painful Truths, Finale of Revelation, Harvest Season, Mass Mutiny, Occult Epiphany, Benevolent Offering, Intellectual Offering, Olivia's Wrath, Wave Goodbye, Suffer the Past, Zombie Apocalypse, Temur Battle Rage, Unholy Heat, Praetor's Counsel, Splendid Reclamation, Merciful Mandate, Spider Spawning, Crash the Party, Survival Cache, Notion Rain, Learn from the Past, Primal Might, Clash of Titans, Blustersquall, Unexpectedly Absent, Repeal, Peel from Reality, Momentary Blink, Ruinous Intrusion, Silkguard, Blood Curdle, Rally of Wings, Parting Thoughts, Perilous Research, Chart a Course, Volcanic Vision, Persist, Fated Return, Elven Farsight, Roots of Wisdom, Reign of the Pit, Healing Technique, Pact of the Serpent, Disrupt Decorum, Taunt from the Rampart, Spectacular Showdown, Disorder in the Court, Temporal Tribulation, Semester's End, Fists of Flame, Fresh Meat, Volcanic Torrent, Hunter's Prowess, Hunter's Insight, Biomass Mutation, Meteor Blast, Skyscribing, , Schaden an Planeswalkern, Spoils of Blood, Golden Ratio, Renegade Tactics, Slip Through Space, Unleash Fury, Iron Verdict, Street Spasm, Infectious Inquiry, Vraska's Fall, Feed the Infection, Phyresis Outbreak, Caress of Phyrexia, Flatline, Turn to Frog, Snakeform, Polymorphist's Jest, Tamiyo's Safekeeping, Invisible Force Field, Emergency Regeneration, Amass, Full Flowering, Expansion Algorithm, Blood Tribute, Consumed by Greed, Soul Shatter, Incremental Blight, Biogenic Upgrade, Calamity of Cinders, Let the Galaxy Burn, Spectral Deluge, Stolen by the Fae, Life from the Loam, Vengeful Regrowth, Traverse the Outlands, Run for Your Life, Whir of Invention, Ruination, Purify the Grave, Noxious Revival, Korrekturen aus den Testpartien, River's Rebuke, Whelming Wave, Iridian Maelstrom, Consign to Dust, Treason of Isengard, Footbottom Feast, Surreal Memoir, Primevals' Glorious Rebirth, Firemind's Foresight, Long-Term Plans, Worldsoul's Rage, Elemental Spectacle, Furcht/Einschüchterung, Dirge of Dread, Chant of Vitu-Ghazi, Cut Short, Legions to Ashes, Lost to Legend, Kontrolle bis Zugende: Act of Aggression, Malevolent Whispers, Call for Aid, Dauerhafte Kontrolle: Dominate, Entrancing Melody, Connive, Subjugate the Hobbits, In die Bibliothek: This Is How It Ends, Temporal Cleansing, Endless Detour, Savage Stomp, Swift Demise, Cleansing Beam, Aus dem Friedhof: Nurgle's Conscription, Aberrant Return, Back in Town, Haunting Voyage, Spielsteine: Here Comes a New Hero!, Wake the Dragon, White Sun's Twilight, Aus dem eigenen Friedhof: Incarnation Technique, Reunion of the House, Dance of the Manse, Reconstruct History, Cruel Ultimatum, Exterminatus, Ghostly Flicker; Absturz durch Milben behoben, Flicker of Fate, Charnel Serenade, Cloud's Limit Break, Aggressive Biomancy, Charnel Serenade mit Finalitätsmarke, Suspended Sentence, Lifestream's Blessing, Counterflux, Long River's Pull, Fireball, Goblin Negotiation, Enter the God-Eternals, Delayed Blast Fireball, Crash the Party, Skittering Invasion, Insurrection, Ray of Command, Wash Out, Dream Cache, Discover, Genesis Wave, Genesis Ultimatum, Wakanda Forever!, Eerie Interlude, Brought Back, Eerie Ultimatum, Too Greedily, Too Deep, Nova Flame, Mutational Advantage, Response // Resurgence, Hunting Wilds, Fiery Encore, Boneyard Parley, Aethermage's Touch, Prüfprogramm, Testrunde 5, Gravestorm, Reverse the Sands, Everybody Lives!, Epic Experiment, Muse Vortex, Memory Plunder, Flawless Forgery, Psionic Ritual, Villainous Wealth, Extract Brain, Diviner's Portent, Revivify, Retether, Volcanic Offering, Summons of Saruman, Manaquellen-Korrektur, Hellsicht, Schildmarken, Return to Dust, Return of the Wildspeaker, Farewell, Final Act, Crux of Fate, Perplexing Test, Nightmare Unmaking
python tests/test_kartenarten.py  # Räume (nur eine Tür bezahlen), Schlachten (keine Rückseiten-Auslöser), Schlüsselwort-Auslöser im Erinnerungstext, Kostenhilfe geteilter Karten
python tests/test_computer.py     # Computer-Gegner: Tapländer, Bedrohlich, „*“, Auslöser, Planeswalker (auch angreifen), Zauber, Auren, Ausrüstung, Reaktionen, Morph, Ixidron, Auslöser beim Wirken, Mill, Landfall, Anthems, leere Bibliothek, Kampf-/Endsegment-Auslöser, Kostensenkung, Tapp-Auslöser bei jedem Tappen, Bedrohung und Angriffsziel im Mehrspieler, Zielwahl, Massenentfernung (Schaden, -N/-N, nur Gegner)
python tests/test_computer_duelle.py  # ganze Partien gegen den Computer mit Regelprüfung jeder seiner Aktionen
```

`duelle_vielfalt.py` (nicht in `alle.py`, braucht die echte Datenbank) spielt 16 Partien mit Precons voller
Planeswalker, Spontanzauber, Hexereien, Auren und Ausrüstungen und zählt je Kartentyp, was der Computer tut:
`CDB_TEST_DB=/pfad/cards.db DUELLE_LOG=/ordner python tests/duelle_vielfalt.py`.

`duelle_mehrspieler.py` (nicht in `alle.py`, braucht die echte Datenbank) spielt Partien mit 3–6 Plätzen: Tester und
2–5 Computer, jede Aktion jedes Computers wird mit denselben Regeln geprüft wie im 1:1-Duell. Zählt außerdem, wen die
Computer angreifen und warum. `CDB_TEST_DB=/pfad/cards.db DUELLE=8 SPIELER=4 DUELLE_LOG=/ordner python tests/duelle_mehrspieler.py`

`test_computer_duelle.py` spielt mit der Testdatenbank 3 Partien. Mit einer Kopie der echten Datenbank und
`DUELLE=10` (Anzahl), `SEED=…` (Deckauswahl) und `DUELLE_LOG=/ordner` (Protokolle je Partie) werden es echte
Simulationsduelle mit allen Precons; Regelverstöße lassen den Test fehlschlagen, Hinweise werden nur ausgegeben.

Optionen über Umgebungsvariablen:

| Variable | Wirkung |
|---|---|
| `CDB_TEST_DB=/pfad/cards.db` | statt der erfundenen Datenbank eine Kopie der echten benutzen |
| `CDB_TEST_URL=http://127.0.0.1:8505` | einen schon laufenden Server ohne Anmeldung testen statt einen zu starten |
| `CDB_TEST_PRECON=Name` | Precon für die Tisch-Tests (Standard „Test Dragons“) |

Neue Funktionen bekommen neue Prüfungen in der passenden Datei oder eine neue `test_*.py`, die `ot_lib.Check`
benutzt und mit `sys.exit(1 if ck.done() else 0)` endet. `alle.py` findet sie selbst.

Noch nicht wieder aufgebaut: die Oberflächentests mit Playwright (Handygröße, Englisch ohne deutsche Reste,
Kostenhilfe im Browser). Bis dahin Oberfläche auf Dev im Browser prüfen.
