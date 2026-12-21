{
  description = "redled flicker LED stimulator: firmware, PC software (GUI + CLI) and hardware";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forAll (pkgs: rec {
        # RedLED Control (redled-gui) and redled-cli
        redled = pkgs.python3Packages.buildPythonApplication {
          pname = "redled";
          version = "1.0.0";
          src = ./host;
          pyproject = true;
          build-system = [ pkgs.python3Packages.setuptools ];
          dependencies = [ pkgs.python3Packages.pyserial pkgs.python3Packages.tkinter ];
          nativeCheckInputs = [ pkgs.python3Packages.pytestCheckHook ];
          enabledTestPaths = [ "tests/test_protocol.py" ];
          postInstall = ''
            install -Dm644 packaging/redled.ico $out/share/redled/redled.ico
            mkdir -p $out/share/applications
            cat > $out/share/applications/redled.desktop <<EOF
            [Desktop Entry]
            Type=Application
            Name=RedLED Control
            Comment=Control and record the redled flicker LED stimulator
            Exec=$out/bin/redled-gui
            Categories=Science;Electronics;
            Terminal=false
            EOF
          '';
          meta = {
            description = "Control, monitoring and recording for the redled flicker LED stimulator";
            license = pkgs.lib.licenses.mit;
            mainProgram = "redled-gui";
            platforms = pkgs.lib.platforms.linux;
          };
        };

        # firmware/build/redled.hex, built with the AVR cross toolchain
        firmware = pkgs.stdenvNoCC.mkDerivation {
          pname = "redled-firmware";
          version = "6";
          src = ./firmware;
          nativeBuildInputs = [ pkgs.pkgsCross.avr.buildPackages.gcc pkgs.pkgsCross.avr.buildPackages.binutils pkgs.gnumake ];
          buildPhase = "make";
          installPhase = "install -Dm644 build/redled.hex build/redled.elf -t $out";
        };

        default = redled;
      });

      apps = forAll (pkgs: {
        default = { type = "app"; program = "${self.packages.${pkgs.system}.redled}/bin/redled-gui"; };
        cli = { type = "app"; program = "${self.packages.${pkgs.system}.redled}/bin/redled-cli"; };
      });

      # everything for working on the project: nix develop
      devShells = forAll (pkgs: {
        default = pkgs.mkShell {
          packages = [
            (pkgs.python3.withPackages (ps: [ ps.pyserial ps.tkinter ps.pytest ]))
            pkgs.pkgsCross.avr.buildPackages.gcc
            pkgs.pkgsCross.avr.buildPackages.binutils
            pkgs.avrdude
            pkgs.simavr
            pkgs.libelf
            pkgs.pkg-config
            pkgs.gnumake
          ];
          shellHook = ''
            export PYTHONPATH="$PWD/host''${PYTHONPATH:+:$PYTHONPATH}"
            echo "redled dev shell: make -C firmware test | cd host && pytest | python -m redled"
          '';
        };
        # the hardware design scripts need KiCad 7's Python module (large)
        hardware = pkgs.mkShell { packages = [ pkgs.kicad-small pkgs.librsvg pkgs.zip ]; };
      });

      # NixOS: programs.redled.enable = true;
      nixosModules.default = { config, lib, pkgs, ... }: {
        options.programs.redled.enable = lib.mkEnableOption "RedLED Control and access to USB-serial adapters";
        config = lib.mkIf config.programs.redled.enable {
          environment.systemPackages = [ self.packages.${pkgs.stdenv.hostPlatform.system}.redled pkgs.avrdude ];
          # the logged-in user may open the board's port without being in 'dialout'
          services.udev.extraRules = ''
            SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="7523", TAG+="uaccess"
            SUBSYSTEM=="tty", ATTRS{idVendor}=="10c4", ATTRS{idProduct}=="ea60", TAG+="uaccess"
            SUBSYSTEM=="tty", ATTRS{idVendor}=="0403", ATTRS{idProduct}=="6001", TAG+="uaccess"
            SUBSYSTEM=="tty", ATTRS{idVendor}=="2341", TAG+="uaccess"
            SUBSYSTEM=="usb", ATTRS{idVendor}=="16c0", ATTRS{idProduct}=="05dc", TAG+="uaccess"
          '';
        };
      };
    };
}
