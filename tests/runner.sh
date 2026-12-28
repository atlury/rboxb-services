#!/bin/bash
# Shared setup. Each public test gets a fresh tree, even with a prebuilt driver.
set -euo pipefail
umask 077
export LC_ALL=C
[[ $EUID != 0 && $UID != 0 && $UID == "$EUID" ]] || { echo 'Run as an ordinary user' >&2; exit 1; }
RBD_TESTS=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
RBD_ROOT=$(cd -- "$1" && pwd -P)
RBD_TMP=$(mktemp -d "${TMPDIR:-/tmp}/rbd-test.XXXXXXXX")
RBD_TMP=$(cd "$RBD_TMP" && pwd -P)
trap 'rm -rf -- "$RBD_TMP"' EXIT
trap 'exit 1' HUP INT TERM
RBD_SEAT=$RBD_ROOT/rbd-seat
RBD_AUDIO=$RBD_ROOT/rbd-audio
if [[ -n ${RBD_TEST_DRIVER:-} ]]; then
    RBD_TEST_DRIVER=$(realpath -- "$RBD_TEST_DRIVER")
    [[ -f $RBD_TEST_DRIVER && -x $RBD_TEST_DRIVER ]] ||
        { echo 'Expected an executable test driver file' >&2; exit 1; }
else
    RBD_TEST_DRIVER=$RBD_TMP/driver
    bash "$RBD_TESTS/build_driver.sh" "$RBD_TEST_DRIVER"
fi
export RBD_TESTS RBD_ROOT RBD_TMP RBD_TEST_DRIVER RBD_SEAT RBD_AUDIO
provision() (
    cd "$RBD_TMP"
    local name
    for name in "$@"; do
        timeout 5 "$RBD_ROOT/rbd-stream" identity 3>"$name.seed" >"$name.pub"
    done
)
parallel_cases() (
    local seconds=$1 op=$2 mode pid result=0
    shift 2
    local pids=()
    trap 'for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || :; done; wait; exit 1' HUP INT TERM
    for mode in "$@"; do
        if (( seconds > 0 )); then
            timeout "$seconds" "$RBD_TEST_DRIVER" "$op" "$mode" &
        else
            "$RBD_TEST_DRIVER" "$op" "$mode" &
        fi
        pids+=("$!")
    done
    for pid in "${pids[@]}"; do
        wait "$pid" || result=$?
        pids=("${pids[@]:1}")
    done
    exit "$result"
)
