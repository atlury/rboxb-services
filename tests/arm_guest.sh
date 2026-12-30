#!/bin/bash
# Run the worker driver on an isolated arm64 kernel with loopback only.
set -euo pipefail
umask 077
suite=$(cd "$(dirname "$0")" && pwd -P)
source "$suite/../toolchain.sh"
require_release_bash "$0" "$@"
[[ $# == 2 && $(uname -sm) == 'Darwin arm64' ]] || fail_build 'Usage on Apple silicon is arm_guest.sh BIN FIXTURES'
[[ ${RBD_BUILD_IMAGE:-} =~ ^sha256:[0-9a-f]{64}$ ]] || fail_build 'Set RBD_BUILD_IMAGE to the pinned AArch64 cross-builder'
bin=$(cd -- "$1" && pwd -P)
fixtures=$(cd -- "$2" && pwd -P)
work=$(mktemp -d)
trap 'trap "" HUP INT TERM; rm -rf -- "$work"' EXIT
trap 'exit 1' HUP INT TERM
work=$(cd -- "$work" && pwd -P)
mkdir -p "$work/root"/{checks,bin,lib/aarch64-linux-gnu,proc,dev,sys,tmp,usr/bin,etc}
cd -- "$work/root"
cp -L "$fixtures"/{busybox,bash} bin/
cp -L "$fixtures/ld-linux-aarch64.so.1" lib/
cp -L "$fixtures"/{libc.so.6,libgcc_s.so.1,libm.so.6,libtinfo.so.6} lib/aarch64-linux-gnu/
cp "$bin"/rbd-{audio,stream,homa,rist,quic,iwarp,time} "$bin/driver" "$suite/launch.sh" checks/
# Only the simulated worker processes use the preload library. The guest
# also checks that the test account has no permitted or effective capabilities.
bash "$suite/worker_abi.sh" arm64 | bounded_child 120 docker run --rm -i --pull=never --network=none --read-only --cap-drop=ALL \
    --security-opt=no-new-privileges --user=65534:65534 --pids-limit=96 \
    --tmpfs=/tmp:rw,exec,nosuid,nodev,size=64m "$RBD_BUILD_IMAGE" sh -ec '
    cd /tmp
    echo "ALSA_0.9 { global: snd_pcm_*; };" >pcm.map
    aarch64-linux-gnu-gcc -shared -fPIC -Wall -Wextra -Werror -Wl,-soname,libasound.so.2 \
        -Wl,--version-script=pcm.map -x c - -o libasound.so.2 -ldl
    cat libasound.so.2
' >tmp/libasound.so.2
printf 'root:x:0:0:root:/root:/bin/sh\nnobody:x:65534:65534:nobody:/tmp:/bin/bash\n' >etc/passwd
printf 'root:x:0:\nnogroup:x:65534:\n' >etc/group
cat >init <<'INIT'
#!/bin/busybox sh
export PATH=/bin:/usr/bin LC_ALL=C TZ=UTC
set -e
/bin/busybox mount -t proc proc /proc
/bin/busybox mount -t sysfs sysfs /sys
/bin/busybox mount -t devtmpfs devtmpfs /dev
/bin/busybox --install -s /bin
trap 'trap "" HUP INT TERM; echo "ARM64 worker checks failed"; poweroff -f' EXIT
trap 'exit 1' HUP INT TERM
uname -srm
test "$(uname -m)" = aarch64
ip link set dev lo up
su -s /bin/bash nobody -c '/bin/bash /checks/test'
echo ARM64_WORKER_PASS
trap - EXIT
poweroff -f
INIT
cat >checks/test <<'TEST'
set -euo pipefail
export RBD_TMP=/tmp RBD_TESTS=/checks RBD_ROOT=/checks RBD_AUDIO=/checks/rbd-audio
cd /tmp
id
[[ $UID == 65534 && $EUID == 65534 ]]
for cap in CapPrm CapEff; do grep -Eq "^$cap:[[:space:]]+0+$" /proc/self/status; done
umask 077
for name in client server other; do /checks/rbd-stream identity 3>"$name.seed" >"$name.pub"; done
for op in audio negotiation network-workers signed-time iwarp rist; do
    echo "AArch64 $op"
    /checks/driver "$op"
done
for phase in setup delivery reorder split; do /checks/driver quic "$phase"; done
TEST
chmod 755 . bin lib lib/aarch64-linux-gnu checks usr usr/bin etc init bin/* checks/rbd-* checks/driver
chmod 644 etc/* checks/{test,launch.sh} lib/*.so.* lib/aarch64-linux-gnu/* tmp/libasound.so.2
chmod 755 lib/ld-linux-aarch64.so.1
chmod 1777 tmp
sha256sum "$fixtures/kernel" bin/* lib/*.so.* lib/aarch64-linux-gnu/* checks/driver checks/rbd-* tmp/libasound.so.2
export COPYFILE_DISABLE=1
find . | cpio -o -H newc >"$work/root.cpio"
bounded_child 180 qemu-system-aarch64 -M virt,highmem=off -accel hvf -cpu host -m 768M -smp 2 \
    -nic none -nodefaults -nographic -serial stdio -no-reboot -kernel "$fixtures/kernel" \
    -initrd "$work/root.cpio" -append 'console=ttyAMA0 rdinit=/init quiet panic=-1' |
    tr -d '\r' | tee "$work/serial"
grep -Fxq ARM64_WORKER_PASS "$work/serial"
