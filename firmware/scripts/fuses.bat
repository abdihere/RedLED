@echo off
rem Set the fuses once per chip.
rem   lfuse 0x24  internal RC 8 MHz, brown-out reset at 4.0 V
rem   hfuse 0xD1  ISP enabled, EEPROM kept on chip erase
rem
rem   fuses.bat usbasp
rem   fuses.bat stk500v1 COM5
setlocal
set PROG=%~1
if "%PROG%"=="" set PROG=usbasp
set PORTARG=
if not "%~2"=="" set PORTARG=-P %~2
if /i "%PROG%"=="stk500v1" set PORTARG=%PORTARG% -b 19200
set AVRDUDE=avrdude
where avrdude >nul 2>nul
if errorlevel 1 if exist "%~dp0avrdude.exe" set AVRDUDE="%~dp0avrdude.exe"
%AVRDUDE% -c %PROG% -p m8 %PORTARG% -U lfuse:w:0x24:m -U hfuse:w:0xD1:m
