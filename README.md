# rboxb-services

Small, separately installed Linux workers for [rboxb-desktop](https://github.com/atlury/rboxb-desktop). [rboxb](https://github.com/atlury/rboxb) owns the applets, signed transactions, archive formats and cryptographic primitives. No compiler, kernel, system image or third-party daemon is bundled.

## Optional network workers

[QUIC, RIST, Homa and software iWARP](NETWORK.md) run in separate unprivileged processes behind the existing encrypted desktop handoff. Build them explicitly with **--network**. No network worker starts with the local desktop. The profiles are experimental.

## Per-window workers

An ordinary local user starts one worker on a private Unix sequenced-packet socket. The launcher selects a private 0700 working directory and passes the socket as descriptor 3. Each request is one printable ASCII packet up to 160 bytes. Reports are at most 4096 bytes. No shell, arbitrary program names, signing keys or privilege grants are part of this interface. The worker refuses root. A virtual desktop gets no hardware capabilities.

| Role | Authority supplied by the trusted launcher | Operations |
|---|---|---|
| devices | Existing OS account permissions, optional ntpdig on fd 4 | NetworkManager profiles, Bluetooth, USBGuard, printer queues, Print.pdf, Scan.png and a loopback clock observation |
| drives | Existing account and device policy | Enumerate volumes, ask UDisks to mount or unmount by UUID, build Volume.img or repair to a new Repaired.img |
| archives | tar, zip and unzip on fds 4 through 6. Optional rb-seal on 7 | Pack Source into Outbox.tar or Outbox.zip. Extract Inbox.tar or Inbox.zip to new FromTar or FromZip directories. |
| updates | zpk on fd 4, preprovisioned local trust and repository | Review, apply a matching plan once, audit and roll back a private tree |

Install the tools independently, under root-owned directories. The desktop pins executable descriptors before dropping them into each worker. An optional provider can be missing. A missing response after submission calls for inspecting the actual state before retrying. The worker has the permissions of its user. Its interface limits what a window can request, while OS policy still controls each provider.

File encryption requires a separate launcher grant. The worker can ask the [experimental file applet](https://github.com/atlury/rboxb/blob/main/linux/SEAL.md) to sign and encrypt Message to Outbox.rbs, or verify and decrypt Inbox.rbs to Received. Only the pre-provisioned File.key and Peer.pub are used. Never place these keys under Source. The desktop disables this grant by default. No key bytes cross the GUI protocol.

Signed updates use the existing ML-DSA-65 verifier. Signing and distribution of trust material stay outside the worker. Local IPC uses inherited descriptors. The Preferences time query goes to a local [NTP](https://www.rfc-editor.org/rfc/rfc5905.html) responder, is marked unauthenticated and cannot set the clock. The separate [signed clock worker](NETWORK.md#signed-time-reference) supports one-shot reports, continuous observation and explicitly authorized gradual correction. System Wi-Fi and Bluetooth retain their own link security. These workers do not open a remote management listener or replace the running OS.

## Build and check

Use Blood with the matching standard library and Linux linker. Run from the repository root.

    python3 -IB build.py bin
    sh verify.sh

The offline test uses a locally installed Linux builder image and the rbd-linux-blood volume. A second argument to the shell command, e.g. **sh verify.sh /absolute/path/to/tools**, adds archive, loopback and signed transaction checks. The tools directory must contain only disposable copies of the six named applets. No host devices or live user files are needed. For the ARM64 cross-build and local session installation see [the desktop guide](https://github.com/atlury/rboxb-desktop/blob/main/platform/SERVICES.md).

The archive worker also accepts **sealpack** and **openpack** with the private file grant. They use rb-seal's stream format for Outbox.tar → Outbox.rbs and Inbox.rbs → Inbox.tar. Each step creates a new output and preserves its inputs, including plaintext archives. Review the [signed time worker](NETWORK.md#signed-time-reference) separately from local NTP observations.

## Physical seats

A trusted local launcher can run **rbd-seat physical 3</absolute/path/to/rbd-session** with a private working directory, clean environment, local operator pipes and an unprivileged account already authorized for the hardware. The worker requires a root-owned, executable session file without set-ID bits or group or world write access. It closes other descriptors, sets no-new-privileges and hands off card0 and accessible event0 through event15 on descriptors 10 through 26. The session validates the devices again. There is no switching users or virtual terminals. The physical mode uses a fixed snapshot. The launcher confers no new privileges and cannot revoke a user's independent device permissions.

For hotplug and session input switching use **rbd-seat managed** with fd 3 as above and fd 4 connected to an anonymous Unix SOCK_SEQPACKET socket pair. Managed input starts suspended. The trusted launcher keeps the peer and lends it on fd 3 to **rbd-seat activate**, **rbd-seat suspend** or **rbd-seat release**, serially. Wait for successful suspension before activating another input session. A timeout or disconnect leaves the outcome uncertain. A release permanently closes the input directory grant. The session validates event0 through event15 relative to fd 9, watches that directory through /proc/self/fd/9 and revokes its open evdev descriptions before acknowledging suspension. The root-owned /dev/input directory must be readable and searchable and have no group or world write bits. Control loss stops delivery. Stdin remains a separate trusted input. No DRM or virtual terminal transfer occurs.

    python3 -IB tests/seat_managed.py bin/rbd-seat ../rboxb-desktop

The integration fixture exercises the real input thread and controller with simulated device metadata and evdev ioctls.

## Dedicated PCM output

The ARM64 rbd-audio worker accepts **hdmi**, **null** or **local**. Use null for silent testing. In local mode send a single route byte before any PCM. Codes 4, 5 and 6 choose HDMI, headphones and the ALSA default. The worker reports 0xffffffff if the selected device cannot open. Reset closes the device and permits a new selection. Launch it as an ordinary local user with a clean ALSA configuration. Connect fd 3 to the isolated presenter's fd 4 through a private Unix SOCK_SEQPACKET pair. The first PCM packet opens the selected sink. One packet contains 240 through 4,800 frames of 48 kHz stereo S16LE, or a single command byte. 1 starts a queued stream, 2 reports progress and 3 drops queued samples and resets the device. Replies are four little-endian bytes, zero for acknowledgements or the played frame count for progress. Close the socket to retire the worker. Use a supervisor to bound worker lifetime. Hardware delay is an estimate of playback progress.

The desktop's pinned ARM64 builder builds these workers alongside rbd-services. Run **python3 -IB tests/seat_audio.py /path/to/install** with the ALSA null plugin to exercise device-free audio, invalid sequences and missing seat authority. The x86 build script builds the action worker and seat launcher only.
