# Development environment for NixOS / Nix:  nix-shell
#   firmware:  cd firmware && make && make test
#   PC:        cd host && python -m redled        (GUI)
#              cd host && pytest
{ pkgs ? import <nixpkgs> { } }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyserial ps.tkinter ps.pytest ]);
in
pkgs.mkShell {
  packages = [
    pkgs.pkgsCross.avr.buildPackages.gcc   # avr-gcc with avr-libc
    pkgs.pkgsCross.avr.buildPackages.binutils
    pkgs.avrdude
    pkgs.simavr
    pkgs.libelf
    pkgs.pkg-config
    pkgs.gnumake
    python
  ];
  shellHook = ''
    export PYTHONPATH="$PWD/host''${PYTHONPATH:+:$PYTHONPATH}"
  '';
}
