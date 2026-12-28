# Evaluation fixture only. Never activate this example hardware configuration.
{ nixpkgs ? <nixpkgs>, parallel ? false }:
let
  evaluate = enable: (import (nixpkgs + "/nixos/lib/eval-config.nix") {
    system = "x86_64-linux";
    modules = [ ./drivers/nixos.nix {
      programs.filinuxLab.enable = enable;
      programs.filinuxLab.parallel = parallel;
      services.desktopManager.gnome.enable = true;
      services.displayManager.gdm.enable = true;
      networking.networkmanager.enable = true;
      fileSystems."/" = { device = "/dev/vda"; fsType = "ext4"; };
      boot.loader.grub.devices = [ "nodev" ];
      system.stateVersion = "25.11";
    } ];
  }).config;
  stock = evaluate false;
  lab = evaluate true;
  hasLab = os: builtins.any (p: p.name == "filinux-lab") os.environment.systemPackages;
  kernel = os: os.boot.kernelPackages.kernel;
in
assert !(hasLab stock) && hasLab lab;
assert (kernel stock).drvPath == (kernel lab).drvPath;
{
  scope = "NixOS configuration evaluation only";
  nixos = lab.system.nixos.version;
  arch = "x86_64-linux";
  gnome = lab.services.desktopManager.gnome.enable;
  networkManager = lab.networking.networkmanager.enable;
  rootFs = lab.fileSystems."/".fsType;
  hostKernel = (kernel lab).version;
  hostKernelUnchanged = true;
  guestRunnerSelected = true;
  inherit parallel;
  systemDerivation = builtins.baseNameOf lab.system.build.toplevel.drvPath;
}
