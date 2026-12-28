#!/bin/bash
# Run explicitly as a non-root account in an isolated Linux test environment.
set -euo pipefail
[[ $# -ge 2 ]] || { echo 'usage: services_test.sh BIN storage|archives|clock|packages|desktop ...' >&2; exit 2; }
source "$(dirname "$0")/runner.sh" "$1"
shift
# Own the suite group while waiting, so a signal to this script alone also
# reaches the timed controller and the individual commands it supervises.
release_child bash -c 'source "$RBD_TESTS/../toolchain.sh"; bounded_child 150 bash "$RBD_TESTS/service_cases.sh" suite "$@"' suite "$@"
