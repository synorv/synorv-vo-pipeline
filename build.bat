@echo off
rem Bangun installer Windows: PyInstaller (dist\SYNORV VO Pipeline\) lalu Inno Setup (dist\*Setup*.exe).
rem Butuh: .venv dari requirements.txt + requirements-build.txt; Inno Setup 6 (iscc) untuk langkah 2.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pyinstaller.exe" (
  echo [!] PyInstaller belum ada. Jalankan: .venv\Scripts\pip install -r requirements-build.txt
  exit /b 1
)
echo === 1/2 PyInstaller ===
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --distpath dist --workpath build packaging\synorv.spec || exit /b 1

echo === 2/2 Inno Setup ===
set "ISCC="
for %%I in (iscc.exe) do if not "%%~$PATH:I"=="" set "ISCC=%%~$PATH:I"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  echo [!] Inno Setup 6/7 tidak ditemukan. Folder siap-pakai ada di dist\SYNORV VO Pipeline\ ^(bisa di-zip^).
  echo     Pasang Inno Setup dari https://jrsoftware.org/isdl.php lalu jalankan build.bat lagi.
  exit /b 0
)
"%ISCC%" packaging\installer.iss || exit /b 1
echo Selesai: lihat folder dist\
