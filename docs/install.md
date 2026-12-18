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

### From source on Windows, in a virtual environment

Install Python 3.8.10 (the last version for Windows 7; on Windows 10/11 any
newer Python works; tick "tcl/tk" in the installer, it is on by default).
Then in a command prompt:

```
cd host
py -3.8 -m venv .venv
.venv\Scripts\activate
pip install .
redled-gui
```

Later: `host\.venv\Scripts\redled-gui.exe` starts it directly (make a desktop
shortcut to it).

## Linux

### Binary

Download `RedLED` and `redled-cli` from the releases page, then:

```
chmod +x RedLED redled-cli
./RedLED
```

The binaries are built on Ubuntu 22.04 and run on distributions with the same
or a newer glibc (Ubuntu 22.04+, Debian 12+, Fedora 36+).

### From source, in a virtual environment

A virtual environment keeps the program and pyserial in one folder,
separate from the system Python.

```
sudo apt install python3-venv python3-tk      # Debian / Ubuntu
# Fedora: sudo dnf install python3-tkinter     Arch: sudo pacman -S tk
cd host
python3 -m venv .venv
. .venv/bin/activate
pip install .
redled-gui                                    # or: python -m redled
```

Later, to start it again:

```
cd host
. .venv/bin/activate
redled-gui
```

Or without activating: `host/.venv/bin/redled-gui`. To update after pulling
new code: activate and run `pip install .` again. To remove: delete
`host/.venv`.

### NixOS

The repository is a flake.

```
nix run github:abdihere/RedLED            # the GUI (or: nix run . in a checkout)
nix run github:abdihere/RedLED#cli -- --list
```

Installed system-wide from your NixOS flake:

```nix
{
  inputs.redled.url = "github:abdihere/RedLED";
  outputs = { nixpkgs, redled, ... }: {
    nixosConfigurations.<host> = nixpkgs.lib.nixosSystem {
      modules = [
        redled.nixosModules.default
        { programs.redled.enable = true; }
      ];
    };
  };
}
```

This installs RedLED Control (with a desktop entry), `redled-cli` and avrdude,
and adds udev rules so the logged-in user can open CH340, CP2102, FTDI and
Arduino serial ports and a USBasp programmer without joining `dialout`.

A venv does not work on NixOS with the default Python, which has no tkinter;
use the flake instead.

### Serial port permission

On most distributions the port (`/dev/ttyUSB0` for CH340/CP210x/FTDI chips,
`/dev/ttyACM0` for some others) belongs to the `dialout` group:

```
sudo usermod -aG dialout $USER     # then log out and in again
```

If the port vanishes a few seconds after plugging in, `brltty` (a braille
display service on Ubuntu) has claimed the CH340 chip: `sudo apt remove brltty`.
