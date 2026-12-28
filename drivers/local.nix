# Offline replay on the Debian development host. Paths to host GCC, libc,
# etc. are intentionally impure. For NixOS see ../default.nix.
{ smp ? false }:
let
  input = path: builtins.path { inherit path; };
in builtins.derivation {
  name = if smp then "filinux-smp-6.12" else "filinux-lab-6.12";
  FIL_SMP = if smp then "1" else "0";
  system = "x86_64-linux";
  builder = "/bin/bash";
  PATH = "/usr/local/bin:/usr/bin:/bin";
  project = import ./source.nix {};
  linuxArchive = input ../.work/linux-6.12.tar.xz;
  filArchive = input ../.work/filc.tar.xz;
  packages = input ../.work/local;
  args = [ "-ec" ''
    cp -R "$project" demo
    chmod -R u+w demo
    cd demo
    mkdir -p .work
    cp -R "$packages" .work/local
    chmod -R u+w .work/local
    bash drivers/package.sh
  '' ];
}
