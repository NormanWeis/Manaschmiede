@echo off
rem Manaschmiede - Testumgebung (Dev) anhalten. Die Testdaten bleiben erhalten.
cd /d "%~dp0"
docker compose -f docker-compose.dev.yml stop
echo Testumgebung angehalten. Neu starten mit "Manaschmiede-Dev starten.bat".
pause
