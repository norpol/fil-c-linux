# Keep caches, previous builds and VM logs outside the input closure.
{ runner ? false }:
let
  root = toString ../. + "/";
  filter = path: type:
    let
      rel = builtins.substring (builtins.stringLength root) (-1) path;
    in builtins.match "(boot|kernel|tools|drivers|smp)(/.*)?" rel != null &&
       (runner || builtins.match "(smp|drivers)/.*[.]py|.*[.]nix" rel == null) &&
       builtins.match ".*(__pycache__|[.]pyc)(/.*)?" rel == null;
in builtins.path {
  name = "filinux-src";
  path = ../.;
  inherit filter;
}
