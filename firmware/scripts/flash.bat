@echo off
rem Flash the redled firmware on Windows and store the chip's factory 8 MHz
rem oscillator calibration in EEPROM addresses 0 and 1 (value, inverted value);
rem the firmware loads it at boot.
rem
rem   flash.bat                     USBasp, prebuilt hex
rem   flash.bat usbasp
rem   flash.bat stk500v1 COM5       Arduino as ISP (19200 baud)
rem   flash.bat usbasp "" C:\path\redled.hex
rem
rem avrdude.exe must be on the PATH or in this folder.

setlocal
set PROG=%~1
if "%PROG%"=="" set PROG=usbasp
set PORTARG=
if not "%~2"=="" set PORTARG=-P %~2
if /i "%PROG%"=="stk500v1" set PORTARG=%PORTARG% -b 19200
set HEX=%~3
if "%HEX%"=="" set HEX=%~dp0..\prebuilt\redled.hex
if not exist "%HEX%" (echo no firmware file: %HEX% & exit /b 1)

set AVRDUDE=avrdude
where avrdude >nul 2>nul
if errorlevel 1 (
    if exist "%~dp0avrdude.exe" (set AVRDUDE="%~dp0avrdude.exe") else (
        echo avrdude.exe not found. Put it on the PATH or next to this script.
        exit /b 1
    )
)

set CALFILE=%TEMP%\redled_cal.txt
echo == reading the factory oscillator calibration
%AVRDUDE% -c %PROG% -p m8 %PORTARG% -U calibration:r:"%CALFILE%":h
if errorlevel 1 goto fail

rem four bytes: 1, 2, 4 and 8 MHz; the firmware runs at 8 MHz
set CAL=
for /f "usebackq tokens=4 delims=, " %%a in ("%CALFILE%") do set CAL=%%a
if "%CAL%"=="" (echo could not read the calibration bytes & goto fail)
echo    8 MHz calibration byte: %CAL%
set /a "INV=0xFF ^ %CAL%"

echo == flashing %HEX% and storing the calibration
%AVRDUDE% -c %PROG% -p m8 %PORTARG% -U flash:w:"%HEX%":i -U eeprom:w:%CAL%,%INV%:m
if errorlevel 1 goto fail

echo.
echo done. Connect the board over USB and start RedLED Control.
exit /b 0

:fail
echo.
echo FAILED - check the programmer cable, the board power and the programmer name.
exit /b 1
