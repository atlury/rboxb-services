# rboxb-services

Small, separately installed Linux workers for [rboxb-desktop](https://github.com/atlury/rboxb-desktop). [rboxb](https://github.com/atlury/rboxb) owns the applets, signed transactions, archive formats and cryptographic primitives. No compiler, kernel, system image or third-party daemon is bundled.

## Worker isolation

All eight workers drop new privileges and disable core dumps before handling requests. The [filter](src/policy.blood) checks the target architecture and grants only calls selected from the [Linux syscall table](src/syscalls.tsv). Installation failure stops the worker. The network workers use inherited sockets. The audio worker needs filesystem and device access for ALSA. Neither profile can launch programs. Workers cannot add executable permission with mprotect.

The session and service launchers grant both execution calls because the session, its panels and service providers inherit their filters. The seat controller commands omit those calls. The launcher filters restrict process controls to status checks, process naming, a parent-death signal of SIGKILL, disabling dumps, enabling no-new-privileges and adding another filter. Only the session launcher permits a caller to adjust its own scheduling priority. An architecture mismatch terminates the worker.

The seat launcher and action broker need broader profiles because the filter survives exec. Their children inherit it. The trusted launcher still chooses the files, devices and executables. Syscall filtering alone cannot confine paths or prove that an external program will finish.

## Optional network workers

[QUIC, RIST, Homa and software iWARP](NETWORK.md) run in separate unprivileged processes behind the existing encrypted desktop handoff. Build them explicitly with **--network**. No network worker starts with the local desktop. The profiles are experimental.

## Per-window workers

An ordinary local user starts one worker on a private Unix sequenced-packet socket. The launcher selects a private 0700 working directory and passes the socket as descriptor 3. Each request is one printable ASCII packet up to 160 bytes. Reports are at most 4096 bytes. No shell, arbitrary program names, signing keys or privilege grants are part of this interface. The worker refuses root and mismatched real and effective UIDs. It sets no-new-privileges, disables dumps, closes descriptors beyond the selected role and verifies both ends of the anonymous socket pair. A truncated request is fatal. Interrupted packet operations retry without splitting messages. A virtual desktop gets no hardware capabilities.

| Role | Authority supplied by the trusted launcher | Operations |
|---|---|---|
| devices | Existing OS account permissions, optional ntpdig on fd 4 | NetworkManager profiles, Bluetooth, USBGuard, printer queues, Print.pdf, Scan.png and a loopback clock observation |
| drives | Existing account and device policy | Enumerate volumes, ask UDisks to mount or unmount by UUID, build Volume.img or repair to a new Repaired.img |
| archives | tar, zip and unzip on fds 4 through 6. Optional rb-seal on 7 | Pack Source into Outbox.tar or Outbox.zip. Extract Inbox.tar or Inbox.zip to new FromTar or FromZip directories. |
| updates | zpk on fd 4, preprovisioned local trust and repository | Review, apply a matching plan once, audit and roll back a private tree |

Install the tools independently, under root-owned directories. The desktop pins executable descriptors before dropping them into each worker. An optional provider can be missing. The worker checks each supplied applet for read-only access, a single link, executable regular-file mode, no set-ID bits and no group or world write access. It accepts root ownership or the calling account's own copy for direct unprivileged launches. The desktop requires root ownership. A missing response after submission calls for inspecting the actual state before retrying. The worker has the permissions of its user. Its interface limits what a window can request, while OS policy still controls each provider.

File encryption requires a separate launcher grant. The worker can ask the [experimental file applet](https://github.com/atlury/rboxb/blob/main/linux/SEAL.md) to sign and encrypt Message to Outbox.rbs, or verify and decrypt Inbox.rbs to Received. Only the pre-provisioned File.key and Peer.pub are used. Never place these keys under Source. The desktop disables this grant by default. No key bytes cross the GUI protocol.

Signed updates use the existing ML-DSA-65 verifier. Signing and distribution of trust material stay outside the worker. Local IPC uses inherited descriptors. The Preferences time query goes to a local [NTP](https://www.rfc-editor.org/rfc/rfc5905.html) responder, is marked unauthenticated and cannot set the clock. The separate [signed clock worker](NETWORK.md#signed-time-reference) supports one-shot reports, continuous observation and explicitly authorized gradual correction. System Wi-Fi and Bluetooth retain their own link security. These workers do not open a remote management listener or replace the running OS.

## Build and check

On macOS, make sure `sha256sum` and GNU `timeout` or `gtimeout` are on PATH. Compiler selection checks the supported host, compiler and adjacent standard store. A test host can stage target declarations from the local sources without selecting a compiler.

The [verification record](RESULTS.txt) lists the Linux x86-64 and ARM64 worker hashes and the checks run on each target. It covers the worker and fixture revisions named in that record.

Use the [pinned Blood development source](https://github.com/anomalyco/blood/tree/903c6ac5fe7e87ba199204ebc7547fa9962ae059) and the matching Linux linker. The builder checks the compiler digest and a complete list of file digests in its adjacent `std-store`. The 0.0.28 release is used only to bootstrap the development compiler. Run from the repository root.

    bash build.sh bin
    bash verify.sh

The [test runners](tests/COVERAGE.md) use Bash for setup and a separate [Blood driver](tests/driver/) for sockets, binary fixtures and UI messages. On Linux x86-64 they build the driver in a private temporary directory. For repeated runs, build it once with `bash tests/build_driver.sh /absolute/path/to/test-driver` and export `RBD_TEST_DRIVER=/absolute/path/to/test-driver`. On a host without Blood, copy the matching driver from the builder and set the same variable. For ARM64, supply the desktop cross-linker environment and pass `aarch64-unknown-linux-gnu` as the builder's second argument. Keep the driver and fixtures out of the installation.

The offline test uses a locally installed Linux builder image and the read-only `rbd-linux-blood` volume. Set `RBD_BLOOD_CACHE` to a Docker-visible absolute host directory to use a read-only bind mount instead. It expects the development toolchain in `blood-903c6ac5fe7e87ba199204ebc7547fa9962ae059` at the cache root. Run **bash verify.sh /absolute/path/to/tools** to add archive, loopback and signed transaction checks. Use a directory shared with the Docker VM. Its unprivileged test user needs read access to disposable copies of zpk, tar, zip, unzip, rb-seal and ntpdig. The smoke tests also check the actual worker process controls, invalid descriptors, truncation and interrupted IPC. No host devices or live user files are needed. For the ARM64 cross-build and local session installation see [the desktop guide](https://github.com/atlury/rboxb-desktop/blob/main/platform/SERVICES.md).

The Linux archive tools use the kernel’s `openat2` system call to reject symlinks in path components. The child policy allows it. These operations require Linux 5.6 or newer with the call enabled.

The archive worker also accepts **sealpack** and **openpack** with the private file grant. They use rb-seal's stream format for Outbox.tar → Outbox.rbs and Inbox.rbs → Inbox.tar. Each step creates a new output and preserves its inputs, including plaintext archives. Review the [signed time worker](NETWORK.md#signed-time-reference) separately from local NTP observations.

### Rebuild the Linux compiler

The Linux x86-64 compiler is cross-built with the macOS arm64 development compiler. In the sibling [rboxb checkout](https://github.com/atlury/rboxb), run `./verify.sh` to bootstrap and verify the host toolchain. Use an isolated, unprivileged Linux linker container with the image pinned in [linux/verify.sh](https://github.com/atlury/rboxb/blob/main/linux/verify.sh). Set `RBOX_GUEST` to its ID. The linker needs writable scratch space in `/tmp`. In a private empty directory on the host, set `CLI` to the absolute rboxb checkout path and run the following in Bash.

    set -euo pipefail
    umask 077
    export CLI RBOX_GUEST BLOOD_JOBS=6 SOURCE_DATE_EPOCH=0
    revision=903c6ac5fe7e87ba199204ebc7547fa9962ae059
    source="$HOME/Library/Caches/rboxb/source-$revision.tgz"
    echo "d0d6caa1629dea65960e733226c4e84d4cbf058e02590c10c34f4eb743fa2056  $source" | shasum -a 256 -c -
    mkdir src
    tar -xzf "$source" --strip-components=1 -C src
    bash src/tools/stage-bootstrap-ws.sh "$PWD/ws" "$PWD/src"
    source "$CLI/linux/verify.sh"
    toolchain "$PWD"
    export RBOX_LINK_TIMEOUT=480
    (cd ws; blood build --target "$TARGET" --release blood.drive.main -o compiler-linux)

In a fresh x86-64 container with the Clang image pinned in [verify.sh](verify.sh), provide 4 GiB of writable scratch at `/tmp`. Copy the same verified archive to `/tmp/source.tgz` and the executable to `/tmp/dev/blood`. As an unprivileged user, stage a fresh workspace and seal the standard store using the new compiler.

    set -eu
    export HOME=/tmp BLOOD_CACHE_DIR=/tmp/cache SOURCE_DATE_EPOCH=0 BLOOD_JOBS=4 LC_ALL=C
    export BLOOD_TOOLCHAIN=local BLOOD_TOOLCHAIN_AUTO=0 BLOOD_CALLS=off
    cd /tmp
    echo "d0d6caa1629dea65960e733226c4e84d4cbf058e02590c10c34f4eb743fa2056  source.tgz" | sha256sum -c -
    echo "68172f00c27bc1dcdd6ad660219e6f92a481f7146df242a2f69ae32e942fc8ec  dev/blood" | sha256sum -c -
    mkdir src
    tar -xzf source.tgz --strip-components=1 -C src
    bash src/tools/stage-bootstrap-ws.sh /tmp/ws /tmp/src
    cd /tmp/ws
    BLOOD_STD_STORE=0 /tmp/dev/blood build --std-store /tmp/dev/std-store
    cd /tmp/dev
    find std-store -type f -exec sha256sum {} + | LC_ALL=C sort > SHA256SUMS
    echo "db689316f96b9b8d708e85a65089c2e8147db29a5376fb423749e69c177be395  SHA256SUMS" | sha256sum -c -
    cp /tmp/src/LICENSE /tmp/src/THIRD-PARTY-NOTICES.md /tmp/src/UNICODE-LICENSE.txt .

Install the contents of `/tmp/dev` in a new versioned directory at the cache root. The builder checks the binary and the full store against [the pinned digests](toolchain.sh). Keep the volume read-only during verification.

## Physical seats

Both `physical` and `managed` start the session with a fixed environment. The trusted launcher can explicitly set `RBD_SERVICES=1` to request desktop workers and, with that grant, `RBD_FILE_KEYS=1` for file operations. For a one-shot clock report set `RBD_TIME_REPORT=8` and provide an anonymous connected Unix stream socket on descriptor 8. The launcher checks both endpoints and the socket type. Only this explicit grant preserves descriptor 8. Other environment variables are discarded. Managed mode adds its own controller marker.

A trusted local launcher can run **rbd-seat physical 3</absolute/path/to/rbd-session** with a private working directory, clean environment, local operator pipes and an unprivileged account already authorized for the hardware. The worker requires a root-owned, executable session file without set-ID bits or group or world write access. It closes unrelated descriptors, sets no-new-privileges and hands off card0 and accessible event0 through event15 on descriptors 10 through 26. The session validates the devices again. There is no switching users or virtual terminals. The physical mode uses a fixed snapshot. The launcher confers no new privileges and cannot revoke a user's independent device permissions.

For hotplug and session input switching use **rbd-seat managed** with fd 3 as above and fd 4 connected to an anonymous Unix SOCK_SEQPACKET socket pair. Managed input starts suspended. The trusted launcher keeps the peer and lends it on fd 3 to **rbd-seat activate**, **rbd-seat suspend** or **rbd-seat release**, serially. An interrupted request or full socket retains its original three-second deadline. Wait for successful suspension before activating another input session. A timeout or disconnect leaves the outcome uncertain. A release permanently closes the input directory grant. The session validates event0 through event15 relative to fd 9, watches that directory through /proc/self/fd/9 and revokes its open evdev descriptions before acknowledging suspension. The root-owned /dev/input directory must be readable and searchable and have no group or world write bits. Control loss stops delivery. Stdin remains a separate trusted input. No DRM or virtual terminal transfer occurs.

    bash tests/seat_managed.sh bin/rbd-seat ../rboxb-desktop

The integration fixture exercises the real input thread and controller with simulated device metadata and evdev ioctls.

## Dedicated PCM output

The direct presenter owns its reset helper. The ARM64 rbd-audio worker accepts **hdmi**, **null** or **local**. Use null for silent testing. In local mode send a single route byte before any PCM. Codes 4, 5 and 6 choose HDMI, headphones and the ALSA default. The worker reports 0xffffffff if the selected device cannot open. Reset closes the device and permits a new selection even before the first PCM packet. Launch it as an ordinary local user with a clean ALSA configuration. Connect fd 3 to the isolated presenter's fd 4 through a private Unix SOCK_SEQPACKET pair. In local mode the route byte opens the sink. Other modes open it on the first PCM packet. An open sink has a five-second receive deadline. One packet contains 240 through 4,800 frames of 48 kHz stereo S16LE, or a single command byte. 1 starts a queued stream, 2 reports progress and 3 drops queued samples and resets the device. Replies are four little-endian bytes, zero for acknowledgements or the played frame count for progress. Close the socket to retire the worker. Use a supervisor to bound worker lifetime. Hardware delay is an estimate of playback progress. Each write has a 250 ms budget and permits up to four preparations after an underrun or suspension. A reset of the device can discard buffered audio. The worker continues with the first unaccepted frame and restarts playback if needed.

The desktop's pinned ARM64 builder builds these workers alongside rbd-services. Run **bash tests/seat_audio.sh /path/to/install** with the ALSA null plugin to exercise device-free audio, invalid sequences and missing seat authority. The x86 build script builds the action worker and seat launcher only.


On an isolated Linux x86-64 builder use **bash tests/worker_test.sh bin --audio** to test partial writes, underruns, suspension, reset before playback and invalid timestamps with a scripted PCM implementation. If the directory lacks rbd-audio the test builds a temporary worker against this fixture with the pinned compiler and Clang. The test fixture is never linked into a release.

On Linux ARM64, provide the matching prebuilt driver in `RBD_TEST_DRIVER` and put the ARM64 rbd-services, rbd-seat and rbd-audio executables in the supplied directory. The same command uses GCC for the scripted fixture and for checking the staged architecture and syscall constants against the target headers. Blood is needed only on the builder.

The [audio model](src/audio.blood) checks every packet length through 19,204 bytes, including the first oversized whole frame, and the largest four-byte-aligned unsigned 64-bit length. The [audio-limit guard](tests/guards.sh) raises the upper bound by one frame and expects counterexample 26,204.
