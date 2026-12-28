# Import into a NixOS configuration to install a command for the isolated demo.
{ config, lib, pkgs, ... }:
let
  cfg = config.programs.filinuxLab;
  src = import ./source.nix { runner = true; };
  guest = import ../default.nix { inherit pkgs; smp = cfg.parallel; };
  command = if cfg.parallel then ''python3 "$tmp/smp/run_smp.py" --parallel''
            else ''python3 "$tmp/drivers/run.py"'';
  runner = pkgs.writeShellApplication {
    name = "filinux-lab";
    runtimeInputs = [ pkgs.qemu pkgs.e2fsprogs pkgs.python3 ];
    text = ''
      dest="$PWD/filinux-results"
      tmp="$(mktemp -d)"
      trap 'rm -rf -- "$tmp"' EXIT
      mkdir -p "$tmp/drivers" "$tmp/smp"
      cp ${src}/drivers/*.py "$tmp/drivers/"
      cp ${src}/smp/*.py "$tmp/smp/"
      ${command} --images ${guest} --out "$dest"
      echo "Saved results to $dest"
    '';
  };
in {
  options.programs.filinuxLab.enable = lib.mkEnableOption "the Fil-C kernel lab in QEMU";
  options.programs.filinuxLab.parallel = lib.mkEnableOption "the parallel four-CPU Fil-C workload";
  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ runner ];
  };
}
