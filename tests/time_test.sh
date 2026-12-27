#!/bin/bash
set -euo pipefail
[[ $# == 1 ]] || { echo 'usage: time_test.sh BIN' >&2; exit 2; }
source "$(dirname "$0")/runner.sh" "$1"
cd "$RBD_TMP"
provision client server other
"$RBD_TEST_DRIVER" signed-time
