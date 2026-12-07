@echo off
rem Manaschmiede - Testumgebung (Dev) mit Docker Desktop starten
cd /d "%~dp0"
docker version >nul 2>&1
if errorlevel 1 (
  echo Docker Desktop laeuft nicht. Bitte Docker Desktop starten, kurz warten und diese Datei erneut oeffnen.
  pause
  exit /b 1
)
if not exist .env (
  copy env-dev-vorlage.txt .env >nul
  echo Beim ersten Start: Bitte in der Datei .env ein eigenes Admin-Passwort eintragen, speichern und Notepad schliessen.
  notepad .env
)
echo Lade die aktuelle Testversion ...
docker compose -f docker-compose.dev.yml pull
docker compose -f docker-compose.dev.yml up -d
echo.
echo Testumgebung laeuft: http://localhost:8100
echo Beim allerersten Start werden die Kartendaten geladen, das dauert einige Minuten.
echo Am Handy im Heimnetz: http://IP-DIESES-PCS:8100  (IP mit "ipconfig" nachsehen)
timeout /t 5 >nul
start http://localhost:8100
pause
