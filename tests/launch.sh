#!/bin/bash
# Invoked only by the Blood driver after remapping all inherited descriptors.
set -euo pipefail
name=$1 role=$2 fixture=$3
case $name in
    check-grow) shopt -s nullglob dotglob
        files=("$RBD_TMP"/grow/*)
        [[ ${#files[@]} == 1 && ${files[0]} == "$RBD_TMP/grow/Volume.img" ]]
        exit 0 ;;
    service)
        case $role in
            updates) exec 4<"$RBD_ROOT/rboxb/zpk" ;;
            devices) exec 4<"$RBD_ROOT/rboxb/ntpdig" ;;
            archives) exec 4<"$RBD_ROOT/rboxb/tar" 5<"$RBD_ROOT/rboxb/zip" 6<"$RBD_ROOT/rboxb/unzip" 7<"$RBD_ROOT/rboxb/rb-seal" ;;
            drives) ;;
            *) exit 126 ;;
        esac
        exec env -i LC_ALL=C PATH=/usr/bin:/bin "$RBD_ROOT/rbd-services" "$role" ;;
    controller) exec bash "$RBD_TESTS/service_cases.sh" "$role" ;;
    session) export HOME="$PWD" RBD_SERVICES=1 RBD_FILE_KEYS=1
        exec "$RBD_ROOT/rbd-session" "$role" ;;
    seat) [[ -n $fixture ]] || exec "$RBD_SEAT" "$role" ;;
    managed) if [[ $role == revoke ]]; then export FAIL_REVOKE=1; fi
        exec "$RBD_TMP/seat" 3 4 ;;
    stream) exec "$RBD_ROOT/rbd-stream" "$role" fd 7 "$fixture" ;;
esac
app=$RBD_ROOT/rbd-$name
if [[ -n $fixture ]]; then
    if [[ $name == audio ]]; then app=$RBD_AUDIO; fi
    if [[ $fixture == grow ]]; then cd "$RBD_TMP/grow"; fi
    exec 15<&0
    exec env -i FIXTURE="$fixture" LD_PRELOAD="$RBD_TMP/libasound.so.2" ALSA_CONFIG_PATH=/dev/null "$app" "$role"
fi
exec "$app" "$role"
