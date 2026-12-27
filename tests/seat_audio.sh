#!/bin/bash
# Run with a private home, no physical hardware and no root privileges.
set -euo pipefail
[[ $# == 1 ]] || { echo 'usage: seat_audio.sh BIN' >&2; exit 2; }
source "$(dirname "$0")/runner.sh" "$1"
export ALSA_CONFIG_PATH=$RBD_TMP/test.conf
printf 'pcm.null { type null }\n' >"$ALSA_CONFIG_PATH"
"$RBD_TEST_DRIVER" seat-audio
