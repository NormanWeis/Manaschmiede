# Testumgebung (Dev) und Freigabe (Prod)

| | Dev (eigener PC) | Prod (Server) |
|---|---|---|
| Image | `ghcr.io/normanweis/manaschmiede:dev` | `ghcr.io/normanweis/manaschmiede:latest` |
| Neue Version | innerhalb von 5 Minuten nach dem Build | erst nach der Freigabe, dann beim nächsten Watchtower-Lauf |
| Daten | eigene Testdaten | echte Daten |

## Ablauf
1. Neue Version bauen: Actions → „Docker-Image bauen“ (veröffentlicht `:NN` und `:dev`, **nicht** `:latest`).
2. Testen in der Testumgebung: http://localhost:8100, am Handy `http://<IP des PCs>:8100`.
3. Freigeben: Actions → „Version freigeben“ → Versionsnummer, Ziel `latest`. Es wird nichts neu gebaut, der Server bekommt genau das getestete Image.
4. Zurück auf eine ältere Version: „Version freigeben“ mit der alten Nummer.

## Einrichten (einmalig, Windows)
1. Docker Desktop installieren (https://www.docker.com/products/docker-desktop/), dabei WSL 2 verwenden, neu starten.
2. Diesen Ordner `dev` an einen festen Platz kopieren (z. B. `C:\Manaschmiede-Dev`).
3. `Manaschmiede-Dev starten.bat` doppelklicken. Beim ersten Start wird aus `env-dev-vorlage.txt` die Datei `.env` angelegt und geöffnet: eigenes Admin-Passwort eintragen, speichern, Notepad schließen.
4. Windows fragt eventuell nach der Firewall für Docker: „Private Netzwerke“ erlauben, damit das Handy im Heimnetz zugreifen kann.

Port 8100 ist absichtlich gewählt, damit die normale Manaschmiede (`Commander-DB starten.bat`, Port 8000) parallel laufen kann.
