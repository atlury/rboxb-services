#!/bin/bash
# Shared setup. Each public test gets a fresh tree, even with a prebuilt driver.
set -euo pipefail
umask 077
export LC_ALL=C
[[ $EUID != 0 && $UID != 0 && $UID == "$EUID" ]] || { echo 'Run as an ordinary user' >&2; exit 1; }
RBD_TESTS=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
source "$RBD_TESTS/../toolchain.sh"
RBD_ROOT=$(cd -- "$1" && pwd -P)
RBD_TMP=$(mktemp -d "${TMPDIR:-/tmp}/rbd-test.XXXXXXXX")
RBD_TMP=$(cd "$RBD_TMP" && pwd -P)
trap 'trap "" HUP INT TERM; rm -rf -- "$RBD_TMP"' EXIT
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
provision() {
    local name
    for name in "$@"; do
        bounded 5 "$RBD_ROOT/rbd-stream" identity 3>"$RBD_TMP/$name.seed" >"$RBD_TMP/$name.pub"
    done
}
parallel_cases() {
    local seconds=$1 op=$2 mode
    shift 2
    workers_init
    # Wait in the script itself so a signal sent to this PID reaches the pool.
    trap 'trap "" HUP INT TERM; workers_cancel; rm -rf -- "$RBD_TMP"' EXIT
    trap 'exit 1' HUP INT TERM
    for mode in "$@"; do
        if (( seconds > 0 )); then
            worker_start "$RBD_TMP" bounded "$seconds" "$RBD_TEST_DRIVER" "$op" "$mode"
        else
            worker_start "$RBD_TMP" exec "$RBD_TEST_DRIVER" "$op" "$mode"
        fi
    done
    workers_wait
}
