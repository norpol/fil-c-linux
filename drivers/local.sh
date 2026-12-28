#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/env.sh
export NIX_STORE_DIR="$work/nix/store"
export NIX_STATE_DIR="$work/nix/state"
export NIX_LOG_DIR="$work/nix/log"
export NIX_CONF_DIR="$work/nix/etc"
export NIX_DATA_DIR="$prefix/share"
export XDG_CACHE_HOME="$work/cache"
export TMPDIR="$work/nix/tmp"
mkdir -p "$TMPDIR"

nix-store --init
nix-build --no-out-link --option sandbox false --option substituters '' drivers/local.nix "$@"
