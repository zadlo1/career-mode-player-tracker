@echo off
rem Uruchamia Career Mode Tracker i otwiera go w przegladarce.
rem Okno trzeba zostawic otwarte; zamkniecie go wylacza aplikacje.
cd /d "%~dp0"
chcp 65001 >nul

where uv >nul 2>nul
if errorlevel 1 (
    echo Nie znaleziono programu uv. Zainstaluj go poleceniem:
    echo     winget install --id=astral-sh.uv -e
    echo i uruchom ten plik ponownie.
    pause
    exit /b 1
)

echo Uruchamiam Career Mode Tracker (http://127.0.0.1:8000)...
echo Zamknij to okno, zeby wylaczyc aplikacje.
uv run careertracker --open
if errorlevel 1 pause
