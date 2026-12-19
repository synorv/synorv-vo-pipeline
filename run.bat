@echo off
rem SYNORV VO Pipeline (dari kode sumber). Pertama kali: membuat .venv dan memasang dependensi.
rem Argumen diteruskan, mis.: run.bat --lan   (bisa dibuka dari HP di WiFi yang sama)
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Persiapan pertama: membuat .venv ^(butuh Python 3.11 dan internet, beberapa menit^) ...
  py -3.11 -m venv .venv || goto :gagal
  ".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :gagal
  ".venv\Scripts\pip.exe" install torch --index-url https://download.pytorch.org/whl/cpu || goto :gagal
  ".venv\Scripts\pip.exe" install -r requirements.txt || goto :gagal
)
".venv\Scripts\python.exe" -m app.ui %*
if errorlevel 1 pause
exit /b

:gagal
echo.
echo [!] Persiapan gagal. Pastikan Python 3.11 terpasang (py -3.11 --version) dan ada internet.
pause
exit /b 1
