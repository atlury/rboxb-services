#!/bin/bash
# Exercise actual Linux worker processes with isolated, scripted system calls.
set -euo pipefail
(( $# > 0 )) || { echo 'usage: worker_test.sh BIN [--audio] [--network]' >&2; exit 2; }
source "$(dirname "$0")/runner.sh" "$1"
shift
audio=0 network=0
for option in "$@"; do
    case $option in
        --audio) audio=1 ;;
        --network) network=1 ;;
        *) exit 2 ;;
    esac
done
cd "$RBD_TMP"
guard_prebuilt_driver() (
    local path
    mkdir driver-check
    cd driver-check
    mkdir directory
    : >data
    mkfifo stream
    chmod 700 stream
    ln -s "$RBD_TEST_DRIVER" ./-driver
    for path in directory data stream; do
        if RBD_TEST_DRIVER=$path bash -c 'source "$1/runner.sh" "$2"' _ "$RBD_TESTS" "$RBD_ROOT" 2>failure; then
            echo "Accepted invalid test driver $path" >&2
            exit 1
        fi
        grep -Fq 'Expected an executable test driver file' failure
    done
    RBD_TEST_DRIVER=-driver bash -c 'source "$1/runner.sh" "$2"; [[ $RBD_TEST_DRIVER == "$3" ]]' \
        _ "$RBD_TESTS" "$RBD_ROOT" "$RBD_TEST_DRIVER"
)
guard_prebuilt_driver
printf 'ALSA_0.9 { global: snd_pcm_*; };\n' >pcm.map
bash "$RBD_TESTS/worker_abi.sh" "$(uname -m)" | gcc -shared -fPIC -Wall -Wextra -Werror -Wl,-soname,libasound.so.2 \
    -Wl,--version-script="$RBD_TMP/pcm.map" -x c - -o libasound.so.2 -ldl
mkdir grow
printf x >grow/Volume.img
chmod 600 grow/Volume.img
printf fixture >applet
"$RBD_TEST_DRIVER" startup
gcc -O2 -Wall -Wextra -Werror "$RBD_TESTS/seat_handoff.c" -o handoff
ln -s "$RBD_ROOT/rbd-services" service
timeout 12 ./handoff "$RBD_SEAT"
if (( audio )); then
    if [[ ! -e $RBD_AUDIO ]]; then
        if [[ $(uname -m) != x86_64 ]]; then
            echo 'Supply a prebuilt rbd-audio for this worker architecture' >&2
            exit 1
        fi
        # Link just this disposable test binary against the scripted PCM provider.
        cat >clang <<'WRAPPER'
#!/bin/bash
case $1 in @*) set -- "$@" "$AUDIO_FIXTURE/libasound.so.2" "-Wl,-rpath,$AUDIO_FIXTURE" ;; esac
exec /usr/bin/clang "$@"
WRAPPER
        chmod 700 clang
        BLOOD_CC="$RBD_TMP/clang" BLOOD_DIRECT_LD=0 AUDIO_FIXTURE="$RBD_TMP" \
            bash "$RBD_TESTS/../build.sh" "$RBD_TMP" --worker rbd-audio
        RBD_AUDIO=$RBD_TMP/rbd-audio
    fi
    "$RBD_TEST_DRIVER" audio
fi
if (( network )); then
    "$RBD_TEST_DRIVER" negotiation
    provision client server other
    while read -r key bits _; do
        case $key in
            CapPrm:|CapEff:)
                if (( (16#$bits & (1 << 25)) != 0 )); then
                    echo 'Refusing CAP_SYS_TIME' >&2
                    exit 1
                fi ;;
        esac
    done </proc/self/status
    "$RBD_TEST_DRIVER" network-workers
fi
