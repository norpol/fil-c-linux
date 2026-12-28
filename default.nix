# QEMU guest artifacts only. This derivation never changes the host kernel.
{ pkgs ? import <nixpkgs> {}, smp ? false }:
assert pkgs.stdenv.hostPlatform.system == "x86_64-linux";
pkgs.stdenv.mkDerivation {
  pname = if smp then "filinux-smp" else "filinux-guest";
  FIL_SMP = if smp then "1" else "0";
  version = "6.12";
  src = import ./drivers/source.nix {};
  linuxArchive = pkgs.fetchurl {
    url = "https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.12.tar.xz";
    sha256 = "b1a2562be56e42afb3f8489d4c2a7ac472ac23098f1ef1c1e40da601f54625eb";
  };
  filArchive = pkgs.fetchurl {
    url = "https://github.com/pizlonator/fil-c/releases/download/v0.682/filc-0.682-linux-x86_64.tar.xz";
    sha256 = "cfa49af8090053dfa1be69656f0ca521f5e5b4e145652f37a33688b096764292";
  };
  nativeBuildInputs = with pkgs; [
    bc bison flex m4 perl python3 pkg-config openssl patchelf elfutils zlib
    cpio zstd xz gzip patch gnutar rsync
  ];
  buildInputs = [ pkgs.glibc.static ];
  glibcLib = pkgs.lib.getLib pkgs.glibc;
  hardeningDisable = [ "all" ];
  dontConfigure = true;
  dontStrip = true;
  dontPatchELF = true;
  dontInstall = true;
  buildPhase = ''
    runHook preBuild
    export JOBS="$NIX_BUILD_CORES"
    source drivers/package.sh
    runHook postBuild
  '';
}
