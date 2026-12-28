# Evaluate a NixOS machine with the optional runner. No activation or rebuild.
{ nixpkgs ? <nixpkgs>, parallel ? false }:
let
  host = import (nixpkgs + "/nixos/lib/eval-config.nix") {
    system = "x86_64-linux";
    modules = [ ./nixos.nix {
      programs.filinuxLab.enable = true;
      programs.filinuxLab.parallel = parallel;
      system.stateVersion = "25.11";
    } ];
  };
in builtins.head (builtins.filter (p: p.name == "filinux-lab")
  host.config.environment.systemPackages)
