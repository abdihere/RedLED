@echo off
rem Builds dist\RedLED.exe (GUI) and dist\redled-cli.exe on Windows.
rem
rem For Windows 7 support build with Python 3.8 (the last version that runs on
rem Windows 7). The 32-bit Python 3.8 gives executables that run on both 32-bit
rem and 64-bit Windows 7, 8, 10 and 11.
rem
rem   cd host
rem   py -3.8-32 -m venv .venv-build
rem   .venv-build\Scripts\activate
rem   packaging\build_windows.bat

setlocal
cd /d "%~dp0.."

python -c "import sys; assert sys.version_info[:2] == (3, 8), 'use Python 3.8 for Windows 7 support'" || exit /b 1
python -m pip install --upgrade "pip<24.1" || exit /b 1
python -m pip install -r packaging\requirements-build.txt || exit /b 1
python -m pip install . || exit /b 1

pyinstaller --noconfirm --clean --onefile --windowed --name RedLED ^
    --icon packaging\redled.ico packaging\redled_gui.py || exit /b 1
pyinstaller --noconfirm --clean --onefile --console --name redled-cli ^
    --icon packaging\redled.ico packaging\redled_cli.py || exit /b 1

echo.
echo built: dist\RedLED.exe and dist\redled-cli.exe
