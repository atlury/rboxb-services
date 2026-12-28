#!/bin/bash
# Linux loopback only. Parallel deadline cases use independent processes.
set -euo pipefail
[[ $# == 1 || $# == 2 ]] || { echo 'usage: net_test.sh BIN [--homa|--deadline|--bench]' >&2; exit 2; }
source "$(dirname "$0")/runner.sh" "$1"
cd "$RBD_TMP"
encrypted_desktop() {
    provision host view
    "$RBD_TEST_DRIVER" encrypted "$1"
}
case ${2:-default} in
    --homa)
        "$RBD_TEST_DRIVER" transfer homa
        encrypted_desktop homa ;;
    --bench)
        "$RBD_TEST_DRIVER" bench iwarp
        "$RBD_TEST_DRIVER" bench rist
        provision client server other
        "$RBD_TEST_DRIVER" bench quic ;;
    --deadline) parallel_cases 0 partial single coalesced ;;
    default)
        [[ $# == 1 ]]
        "$RBD_TEST_DRIVER" wrong-links
        "$RBD_TEST_DRIVER" iwarp
        "$RBD_TEST_DRIVER" transfer rist
        "$RBD_TEST_DRIVER" loss rist
        encrypted_desktop iwarp
        encrypted_desktop rist
        provision client server other
        "$RBD_TEST_DRIVER" quic-refusals
        "$RBD_TEST_DRIVER" transfer quic
        "$RBD_TEST_DRIVER" loss quic
        "$RBD_TEST_DRIVER" server-first
        encrypted_desktop quic
        "$RBD_TEST_DRIVER" wrong-pin ;;
    *) echo 'usage: net_test.sh BIN [--homa|--deadline|--bench]' >&2; exit 2 ;;
esac
