# Manaschmiede – Arbeitsanleitung für Claude

Fan-Werkzeug für Magic: The Gathering Commander (Deckbau, Sammlung, Preise, Online-Tisch, Forge-Duelle).
Auftraggeber: Norman. Sprache im Gespräch, in Texten der App und in Commit-Nachrichten: **Deutsch**.

## Aufbau des Repositorys

| Pfad | Inhalt |
|---|---|
| `server/commander_db.py` | **das Programm** (eine Datei: Python-Server, HTML, CSS und JavaScript). Hier wird entwickelt. |
| `windows/commander_db_vNN.py` | dieselbe Datei als aktuelle Version für Windows (identisch mit `server/commander_db.py`) |
| `archiv/alte-versionen/` | frühere Programmstände |
| `i18n/` | englische Fassung: `tsv/*.tsv` (Deutsch⇥Englisch), `rx.tsv` (Muster), `build_dict.py`, `embed.py` |
| `tests/` | Server-Tests (siehe `tests/README.md`) |
| `tools/neue-version.sh` | neue Version vorbereiten, einchecken, Docker-Image für Dev bauen |
| `docs/Funktionsvergleich-und-Versionsverlauf.md` | Versionsverlauf (eine Tabellenzeile je Version) |
| `dev/` | Testumgebung auf Normans PC (Docker, http://localhost:8100, Watchtower alle 5 Minuten) |
| `server/` (Dockerfile, compose) | Live-Server bei Jörn: https://manaschmiede.chama-excursor.de (Watchtower täglich) |
| `.github/workflows/` | `docker.yml` (Image bauen), `freigabe.yml` (Version als `:latest` freigeben), `android.yml`, `release.yml` |

## Ablauf für eine neue Version NN

1. Änderung in `server/commander_db.py` umsetzen. Versionsnummer an drei Stellen erhöhen:
   `APP_VERSION = "NN"`, `<title>Manaschmiede (Version NN)</title>`, `const PAGE_VERSION='NN';`
   und oben im Änderungsverlauf eine Zeile „Version NN: …“ ergänzen.
2. Neue deutsche Texte, die Nutzer sehen, in `i18n/tsv/x*.tsv` übersetzen (Hilfe-Blöcke mit `B:`), Sätze mit
   Zahlen oder Namen als Muster in `i18n/rx.tsv`. Dann
   `cd i18n && python3 build_dict.py && python3 embed.py ../server/commander_db.py`
3. Tests laufen lassen (`tests/README.md`); neue Funktionen bekommen neue Tests.
4. Zeile im Versionsverlauf `docs/Funktionsvergleich-und-Versionsverlauf.md` ergänzen
   (Version und Titel | was sich ändert | wie geprüft).
5. `bash tools/neue-version.sh NN "Version NN: Kurzbeschreibung"` – kopiert das Programm nach `windows/`,
   archiviert die alte Datei, setzt die Versionsnummer in Startdateien, READMEs, Android und Workflows, macht den
   Commit, pusht und baut das Docker-Image als `:NN` und `:dev`.
6. Nach dem Bauen spielt Watchtower die Version auf Dev ein (bis zu ~10 Minuten). Prüfen:
   http://localhost:8100/api/version muss `"version": "NN"` liefern.
7. Normans Windows-Dateien: `windows/commander_db_vNN.py` und die drei `.bat` in `C:\Users\norma\Downloads` legen,
   wenn eine Verbindung zu seinem PC besteht.
8. **Live-Server nur auf Normans ausdrückliches „Release“**: Workflow „Version freigeben“
   (`freigabe.yml`, Eingaben `version=NN`, `ziel=latest`). Jörns Watchtower holt `:latest` dann beim nächsten Lauf.

## Regeln

- Immer zuerst Dev, nie direkt `:latest`. Freigabe nur, wenn Norman „Release“ sagt.
- Keine Passwörter, Tokens oder Zugangsdaten in Chat, Code oder Commits. Zugangsdaten, die Norman einmal geschickt
  hat (Portainer, SFTP), nicht verwenden. Seine private E-Mail-Adresse nicht weitergeben.
- Auf Dev darf nur das lokale Konto „Test-Benutzer“ benutzt werden, nie auf dem Live-Server; dessen Passwort nicht
  wiederholen oder speichern.
- Die offizielle Kartenrückseite nicht drucken. Proxys tragen „PROXY – keine echte Karte“.
- Bei Testpartien die Magic-Regeln einhalten (z. B. Kosten mit getapptem Mana bezahlen, Stapel, Phasen).
- Texte, die im Namen von Norman verschickt werden, vorher zeigen und bestätigen lassen.
- Im eingebetteten JavaScript/CSS (`PAGE`-String ist kein Raw-String) **keine Backslashes** verwenden:
  `String.fromCharCode(10)` statt `"\n"`, Zeichenklassen ohne `\d` usw.

## Online-Tisch (Kurzüberblick)

Server: `OT`-Dict, `ot_act(code, client, op, a, uid, con_factory)` mit Operationen wie `play`, `move`, `pass`,
`attack`, `answer`, `reply`, `phase`, `wipe`, `addbot`; Stapel in `g["stack"]`, Phasen in `g["phase"]`,
Rückfragen in `g["prompts"]` (`react`, `attack`, `target`, `damage`, `wipe`). Der Computer-Gegner (`ot_bot_*`)
handelt nach jeder Aktion in `ot_bot_run`. Client: `OTC`, `otRender`, `otAsk`, `otAct`.
Der Tisch prüft keine Regeln und führt keine Kartentexte aus; Ausnahmen sind ausdrücklich gebaut
(Stapel, Massenentfernung, Kostenhilfe).

## Ideen für später

- Sieg-Animation am Online-Tisch (Kartenbild der entscheidenden Kreatur, später eigene Figuren je Kreaturtyp).
  Vorschlagen, wenn es in den Ablauf passt.
