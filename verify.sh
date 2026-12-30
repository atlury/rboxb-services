#!/bin/bash
# Offline x86 Linux. Optional applet tree contains zpk, tar, zip, unzip, rb-seal and ntpdig.
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd -P)
image=sha256:cc082a4f361a2860c78b194f7fa186546e3d09e1988b8711f970425793a1c4ed
case $# in
  0) set -- ;;
  1) set -- -v "$(cd -- "$1" && pwd -P):/tools:ro" ;;
  *) exit 2 ;;
esac
docker run --pull=never --rm --network=none --read-only --cap-drop=ALL --security-opt no-new-privileges \
    --pids-limit 96 --memory 1g --user 65534:65534 --tmpfs /tmp:rw,exec,nosuid,nodev,size=512m,mode=1777 \
    -e HOME=/tmp -v "${RBD_BLOOD_CACHE:-rbd-linux-blood}:/cache:ro" -v "$root:/work:ro" "$@" --entrypoint /bin/bash "$image" -ec '
    # build.sh verifies the binary and full standard store before invoking Blood.
    compiler=/cache/blood-903c6ac5fe7e87ba199204ebc7547fa9962ae059
    export BLOOD_CACHE_DIR=/tmp/cache BLOOD_JOBS=2 BLOOD_THREADS=2
    export BLOOD_TOOLCHAIN=local BLOOD_TOOLCHAIN_AUTO=0 BLOOD_CALLS=off
    export PATH="$compiler:$PATH" BLOOD_STD_STORE="$compiler/std-store"
    cd /tmp
    bash /work/build.sh /tmp
    export RBD_TEST_DRIVER=/tmp/test-driver
    bash /work/tests/build_driver.sh "$RBD_TEST_DRIVER"
    set -- storage
    if test -d /tools; then
        mkdir rboxb
        for f in zpk tar zip unzip ntpdig rb-seal; do cp /tools/$f rboxb/; done
        chmod 700 rboxb/*
        set -- "$@" archives clock packages
    fi
    bash /work/tests/services_test.sh /tmp "$@"
    bash /work/tests/worker_test.sh /tmp
'
