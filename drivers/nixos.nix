# Import into a NixOS configuration to install a command for the isolated demo.
{ config, lib, pkgs, ... }:
let
  guest = import ../default.nix { inherit pkgs; };
  runner = pkgs.writeShellApplication {
    name = "filinux-lab";
    runtimeInputs = [ pkgs.qemu pkgs.e2fsprogs pkgs.python3 ];
    text = ''
      dest="$PWD/filinux-results"
      tmp="$(mktemp -d)"
      trap 'rm -rf -- "$tmp"' EXIT
      mkdir -p "$tmp/drivers"
      cp ${./run.py} "$tmp/drivers/run.py"
      cp ${./verify.py} "$tmp/drivers/verify.py"
      python3 "$tmp/drivers/run.py" --images ${guest} --out "$dest"
      echo "Saved results to $dest"
    '';
  };
in {
  options.programs.filinuxLab.enable = lib.mkEnableOption "the Fil-C kernel lab in QEMU";
  config = lib.mkIf config.programs.filinuxLab.enable {
    environment.systemPackages = [ runner ];
  };
}
