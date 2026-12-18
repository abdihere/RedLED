# Installing RedLED Control

## Windows 7, 8, 10, 11

1. Download `RedLED.exe` (and `redled-cli.exe` if you want the command line)
   from the releases page. They are single files; no installation and no
   Python are needed. Copy them anywhere, for example to the desktop.
2. **Windows 7 only:** Service Pack 1 and these updates must be installed
   (Windows Update installs them; on an offline lab PC install them by hand):
   - KB2533623, or KB3063858 which replaces it
   - KB2999226 (Universal C Runtime)

   Without them the program does not start ("api-ms-win-crt..." or
   "AddDllDirectory" errors).
3. Plug in the board. Windows needs a driver for the board's USB-serial chip:
   - **CH340 / CH341**: driver from the chip maker (WCH, "CH341SER")
   - **CP2102 / CP210x**: Silicon Labs "CP210x VCP" driver
   - **FTDI FT232**: FTDI "VCP" driver
   - Windows 10/11 usually install these by themselves.

   Afterwards the board shows up in *Device Manager > Ports (COM & LPT)* as
   COM3, COM4, ...
4. Start `RedLED.exe`, choose that COM port and press *Connect*.

Settings (last port, recording folder) are kept in
`%APPDATA%\redled\settings.json`. Recordings go to `Documents\redled` unless
you choose another folder.

### From source on Windows

Install Python 3.8.10 (the last version for Windows 7; any newer Python works
on Windows 10/11), then in a command prompt:

```
cd host
py -m pip install .
redled-gui
```

## Linux

### Binary

Download `RedLED` and `redled-cli` from the releases page, then:

```
chmod +x RedLED redled-cli
./RedLED
```

The binaries are built on Ubuntu 22.04 and run on distributions with the same
or a newer glibc (Ubuntu 22.04+, Debian 12+, Fedora 36+).

### From source

```
sudo apt install python3-tk python3-pip     # Debian / Ubuntu
cd host
pip install .
redled-gui
```

### NixOS

```
nix-shell                     # in the repository root
cd host && python -m redled   # the GUI
```

### Serial port permission

On most distributions the port (`/dev/ttyUSB0` for CH340/CP210x/FTDI chips,
`/dev/ttyACM0` for some others) belongs to the `dialout` group:

```
sudo usermod -aG dialout $USER     # then log out and in again
```

On NixOS add the user to `dialout` in `configuration.nix`
(`users.users.<name>.extraGroups = [ "dialout" ];`).

If the port vanishes a few seconds after plugging in, `brltty` (a braille
display service on Ubuntu) has claimed the CH340 chip: `sudo apt remove brltty`.
