#!/bin/bash
set -euo pipefail
[[ $# == 1 ]] || { echo 'usage: quic_test.sh BIN' >&2; exit 2; }
source "$(dirname "$0")/runner.sh" "$1"
cd "$RBD_TMP"
for phase in setup delivery reorder split; do
    provision client server other
    "$RBD_TEST_DRIVER" quic "$phase"
done
