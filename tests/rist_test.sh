#!/bin/bash
set -euo pipefail
[[ $# == 1 || ( $# == 2 && $2 == --deadline ) ]] || { echo 'usage: rist_test.sh BIN [--deadline]' >&2; exit 2; }
source "$(dirname "$0")/runner.sh" "$1"
"$RBD_TEST_DRIVER" rist
if [[ $# == 2 ]]; then
    parallel_cases 25 rist-limit idle gap credit
    echo 'rist progress cutoffs with heartbeats and with opposite-direction traffic passed'
fi
