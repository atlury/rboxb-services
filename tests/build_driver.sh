#!/bin/bash
# Build once for a Linux test host, or cross-link with the same compiler
# and linker as the workers. The test harness is never installed with them.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd -P)
source "$here/../toolchain.sh"
[[ $# == 1 || $# == 2 ]] || fail_build 'usage: build_driver.sh OUTPUT [TARGET]'
driver_destination() {
    local parent=.
    if [[ $1 == */* ]]; then
        parent=${1%/*}
        parent=${parent:-/}
    fi
    [[ -n $1 && $1 != */ && ! -d $1 && -d $parent ]] ||
        fail_build "Expected a driver file path, got '$1'"
}
driver_destination "$1"
select_compiler
target=${2:-x86_64-unknown-linux-gnu}
tmp=$(mktemp -d "${TMPDIR:-/tmp}/rbd-driver.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
cp "$here"/driver/*.blood "$tmp/"
(cd "$tmp" && bounded 420 "$compiler" build --target "$target" --release --opt z -o driver) >&2
chmod 700 "$tmp/driver"
driver_destination "$1"
mv -f -- "$tmp/driver" "$1"
