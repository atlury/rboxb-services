#!/bin/bash
# Build once for a Linux test host, or cross-link with the same compiler
# and linker as the workers. The test harness is never installed with them.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
source "$here/../toolchain.sh"
require_release_bash "$0" "$@"
[[ $# == 1 || $# == 2 ]] || fail_build 'usage: build_driver.sh OUTPUT [TARGET]'
umask 077
output=$(driver_destination "${1:-}")
select_compiler
tmp=
trap 'trap "" HUP INT TERM; if [[ $tmp ]]; then rm -rf -- "$tmp"; fi' EXIT
trap 'exit 1' HUP INT TERM
tmp=$(mktemp -d "${output%/*}/.driver.XXXXXXXX")
target=${2:-x86_64-unknown-linux-gnu}
cp "$here"/driver/*.blood "$tmp/"
(cd "$tmp" && bounded_child 420 "$compiler" build --target "$target" --release --opt z -o driver) >&2
driver_publish "$tmp/driver" "$output"
