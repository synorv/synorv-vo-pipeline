@echo off
rem Jalankan UI SYNORV VO Pipeline (launcher lengkap menyusul di Fase 5)
cd /d "%~dp0"
".venv\Scripts\python.exe" -m app.ui %*
if errorlevel 1 pause
