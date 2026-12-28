#!/bin/bash
# Exercise the real desktop input thread on FIFOs, without seat devices.
set -euo pipefail
[[ $# == 2 ]] || { echo 'usage: seat_managed.sh RBD-SEAT DESKTOP-SOURCE' >&2; exit 2; }
app=$(realpath -- "$1")
desktop=$(realpath -- "$2")
source "$(dirname "$0")/runner.sh" "$(dirname "$app")"
export RBD_SEAT=$app
"$RBD_TEST_DRIVER" seat-refusals
cc -std=gnu11 -O2 -Wall -Wextra -Werror -I "$desktop" -x c - -o "$RBD_TMP/seat" <"$RBD_TESTS/seat_fixture.c"
cd "$RBD_TMP"
for failure in normal lost watch revoke A12345678x '?' X12345678; do
    mkdir input
    (cd input; exec "$RBD_TEST_DRIVER" managed "$failure")
    rm -rf input input-moved
done
echo 'Managed seat hotplug, switching, release, disconnect and malformed controls passed'
