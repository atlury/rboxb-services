# Service test source map

Line ranges refer to the former programs at commit `d1c4ef842ae1345b7197cb1e5a9b8d98b963cfb2`. Each test keeps its basename and arguments in a Bash launcher. Blood routine names below refer to [driver](driver/). The map records where checks moved. It makes no claim about a new regression run.

[runner.sh](runner.sh) checks the account, resolves paths, arranges a private temporary tree and driver, and removes the tree on exit. [launch.sh](launch.sh) selects worker arguments and environments. [process.blood](driver/process.blood) maps descriptors above the target range before duplication, closes the rest, kills children on parent loss, checks raw wait statuses and compares event bytes. [io.blood](driver/io.blood) supplies socket and pipe operations, packet boundaries, byte comparisons and monotonic deadlines. Blood assertions remain active in the release driver.

[worker_abi.sh](worker_abi.sh) compiles the generated syscall numbers and argument checks against target Linux headers on default and ARM64 runs. The default worker test launches a [session fixture](seat_handoff.c) through the real seat worker on descriptor 3. The fixture substitutes only device and file metadata at startup. It checks the report stream and environment, then runs a panel and the real archive service. That service installs its own filter and executes a descriptor-pinned test provider.

## Isolated arm64 worker run

On Apple silicon, [arm_guest.sh](arm_guest.sh) boots an arm64 Linux kernel with two virtual CPUs, loopback, and a temporary initramfs. No host filesystem, disk, external network or physical audio device is attached. The driver runs as UID 65534 with empty permitted and effective capability sets. The fixture simulates Homa and the PCM device. The clock checks run without permission to set the system clock.

Prepare a trusted fixture directory with an arm64 Linux kernel named kernel, a static BusyBox named busybox, Bash named bash, and matching ld-linux-aarch64.so.1, libc.so.6, libm.so.6, libgcc_s.so.1 and libtinfo.so.6. Debian bookworm arm64 packages supply these files. The run prints input hashes. Use the same verified Blood compiler, standard store, immutable RBD_BUILD_IMAGE and Cortex-A53 worker builds as the desktop Pi instructions. From this repository, with ARM_BIN and FIXTURES set to absolute paths, run the following in Bash.

~~~bash
(
    set -euo pipefail
    source ../rboxb-desktop/platform/arm64.sh
    select_compiler
    pkg=$(mktemp -d)
    trap 'trap "" HUP INT TERM; rm -rf -- "$pkg"' EXIT
    trap 'exit 1' HUP INT TERM
    cp tests/driver/*.blood "$pkg/"
    arm_link "$pkg" "$ARM_BIN/driver" driver '' payload
)
bash ../rboxb-desktop/platform/link.sh "$ARM_BIN" --pi --stream
bash tests/arm_guest.sh "$ARM_BIN" "$FIXTURES"
~~~

A successful run requires ARM64_WORKER_PASS after the audio, negotiation, network worker, signed time, iWARP, RIST and four QUIC cases. The preload fixture keeps both Homa peers under send pressure through the first writable poll even when the worker recycles unrelated receive pages immediately.

## Build and verification

| Former source | Lines | Replacement and checks |
|---|---|---|
| build | 1–40 | [build.sh](../build.sh) and [toolchain.sh](../toolchain.sh) validate the host when selecting the pinned compiler and reject a mismatched binary, store or links. Prebuilt ARM64 runners can stage target constants. |
| build | 41–58 | `stage_service` reads four pinned Git objects with 20-second limits, hashes the archive, checks the unique AES namespace and stages the three codecs. |
| build | 59–104 | `stage_service` selects network, audio, seat and action sources, target constants, service wiring, capabilities and symbol lists. |
| build | 105–127 | `prepare_service`, `build_worker` and CLI dispatch require complete tests within 120 seconds, build within 420 seconds and publish the executable from a disposable directory. |
| guards | 1–55 | [guards.sh](guards.sh) keeps all 47 original changes and their witnesses. The endpoint retry case compiles the shared module with the pinned applet wait functions and checks witness 7302. Additional cases cover post-delivery refusal, poll hangup, the final offset, Homa scratch layout, PCM alignment and size, MAC separators, optional providers and seat commands. `guard_driver_output` rejects directories, links to directories, trailing slashes and missing parents before compiler selection, including paths beginning with a dash. |
| guards | 56–84 | `replace_once`, `check_guard` and `refuse` require unique replacements, refusal at check and build, both diagnostics, no binary, then the exact witness under the 120-second limits. |
| verify.sh | 1–30 | [verify.sh](../verify.sh) keeps the offline container restrictions, tool copies and role selection and builds a single test driver. |
| README | 32–65, 85–104 | [Build instructions](../README.md) use the sibling Linux toolchain and linker with the 480-second override and invoke Bash runners. |
| NETWORK | 40–79, 111 | [Transport instructions](../NETWORK.md) use the Bash launchers and the desktop ARM64 services adapter. |

## Actions, desktop and seats

| Former source | Lines | Replacement and checks |
|---|---|---|
| services_test | 1–34 | [service_cases.sh](service_cases.sh) `zpk` and `setup_updates` check 60-second operations, two package versions, signing, ticket lifetime, trust and key removal. |
| services_test | 35–64 | [services.blood](driver/services.blood) `service_case`, `service_request` and `launch.sh` provide fd 3, role-specific fds 4–7, a minimal environment, 100-second requests, 1–4096 UTF-8 bytes and exit 0. |
| services_test | 65–83 | `packages` checks role refusal, plan contents, unchanged and activated values, replay, audit, exact current reply and rollback. |
| services_test | 84–111 | `archives`, `ustar` and `sequence` check traversal and symlink rejection, tar and ZIP bytes, mode 0640, input preservation and exclusive outputs. |
| services_test | 112–132 | `archives` and `file_keys` check missing keys, both 10-second key operations, sealed tar and file round trips, truncated signature and duplicate output refusal. |
| services_test | 133–153 | `clock_test` and `service_request` check target refusals, the 5-second loopback NTP exchange, nonce, timestamps, stratum, warning and absence. |
| services_test | 154–169 | `storage` checks volume output, oversize refusal, ext4 size and magic, second writes, distinct inodes, original bytes and the 30-second independent check. |
| services_test | 170–211 | `desktop`, `await_line`, `controls`, `click` and `open_app` prepare each mode and check the four initial windows, bounded line search, parsed JSON, frame IDs, actionable controls and replies. |
| services_test | 212–235 | `update_controls` checks cancel, changed local state, disabled update, approval, audit, rollback and virtual restrictions. |
| services_test | 236–270 | `archive_controls`, `preference` and `desktop` check all three outputs, hidden and disabled controls, the five device queries, drives, key repeat and 5-second exit. |
| services_test | 271–280 | [services_test.sh](services_test.sh) and the suite loop run both desktop modes and each selected role under a single 150-second limit. |
| seat_managed | 1–82 | [seat_managed.sh](seat_managed.sh) compiles the existing [fixture](seat_fixture.c), extracted verbatim from lines 15–79. |
| seat_managed | 83–132 | [seat.blood](driver/seat.blood) `seat_command`, `marker` and `managed` exercise 4-second channel reads, 6-second commands, activation, FIFO input, control loss, rename, failed revoke, malformed controls, cancellation and 5-second exit. |
| seat_managed | 133–164 | `managed` checks suspend, reactivation without shift, permission loss and recovery, unlink, wrong minor, symlink, release, EOF, surviving operator input and empty final output. |
| seat_managed | 165–192 | `seat_refusals` and the launcher cover all five missing-grant modes, stream and datagram refusal, both invalid responses and all seven sessions. |
| seat_audio | 1–27 | `null_audio` and `pcm` check exact little-endian replies, EOF, exit 0 or 1 and 12-second limits. |
| seat_audio | 28–38 | [seat_audio.sh](seat_audio.sh) and `seat_audio` exercise two null cycles, seven bad inputs, a stream socket and missing seat authority. |

## Scripted worker processes

| Former worker_test lines | Replacement and checks |
|---|---|
| 1–46 | [worker_test.sh](worker_test.sh), `worker`, `finished`, `pair` and `config` provide the fixture, fd 15, 6-second checks, exact logs and cleanup. `guard_prebuilt_driver` checks executable file selection, including a link beginning with a dash. The fixture checks file, socket, polling, process control and error constants and layouts against Linux headers. |
| 47–81 | [workers.blood](driver/workers.blood) `startup_role` and `startup` cover valid role counts, exact replies for disabled providers and operations sent to another role, interrupted IPC, USB bounds, path-only mode, a growing image with no output, and both wrong channels. |
| 82–115 | `startup`, `invalid_applet` and `interrupted_seat` cover every bad applet slot, both file modes, truncation, a stale packet, nonce echo and late suspension. |
| 116–146 | `scripted_audio` checks the auto-start and recovery counts, both reset sequences, partial writes, XRUN, suspension, invalid timestamps and a late write. The runner checks staged audio constants against the local Linux headers, including with a prebuilt driver and worker. |
| 147–200 | The launcher refuses effective or permitted clock privilege. `worker_clock` checks filled output, marker, preserved padding, exact reports, revocation, closed link and both suspended grants. |
| 201–255 | `iwarp_worker`, `rist_shutdown` and `udp_shutdown` test both half-closes, linger, early and late refusal, lost report, QUIC queue pressure and final ACK. |
| 256–289 | `iwarp_worker` and `homa_fixture` check late negotiation, both invalid ports, 64-port search, peer records, crossed payloads and both page-return logs. |
| 290–315 | `inbound_quic` and `pressure` check both inbound modes and duplex pressure on three transports, comparing event multisets only for pressure. |
| 316–354 | The launcher builds the versioned fixture and optional temporary PCM worker. `network_workers` dispatches the clock and all network scenarios. |

## Transport peers

| Former source | Lines | Replacement and checks |
|---|---|---|
| net_test | 1–49 | [links.blood](driver/links.blood) and `process.blood` establish TCP and UDP loopback, isolate each worker, map each side's links and close endpoints. |
| net_test | 50–63 | [network.blood](driver/network.blood) `transfer` runs four concurrent jobs with 360829 and 202003 random bytes, 8-second I/O, 12-second joins, both EOFs and 5-second exits. |
| net_test | 64–97 | [bench.blood](driver/bench.blood) `benchmark` verifies all echoes and bulk bytes, excludes one warmup each, and emits the same JSON metrics over 50 round trips and five transfers. |
| net_test | 98–122 | `iwarp` and `iwarp_invalid` check the request, incomplete reply, bad CRC and both out-of-range lengths without data or EOF. |
| net_test | 123–165 | `loss_relay` and `loss` drop first, burst, later and FIN packets, hold and duplicate a packet and require all three RIST observations. |
| net_test | 166–194 | [encrypted.blood](driver/encrypted.blood) `encrypted` and `communicate` use fd 7, three exact frames, both pins, matching host and viewer exit codes and output equality. A single 10-second deadline covers both peers. The fixture requests one-page pipes and drains both peers while writing host input. |
| net_test | 195–225 | `provision`, `pins`, `links` and `homa_peer` check 5-second identities, sequenced key grants, protocol 146 and ports 25172/25173. |
| net_test | 226–262 | `loss_relay` and `loss` require a lost 1200-byte Initial, both damaged levels, duplication and a 2-second relay join. |
| net_test | 263–311 | `partial_record`, `wrong_links` and `quic_first` check single and coalesced cutoffs at 14–18 seconds, all four wrong links and server-first data. |
| net_test | 312–340 | [net_test.sh](net_test.sh) runs the four command paths, parallel deadline cases, all transfers and desktop pairs, and the wrong outer pin. |
| rist_test | 1–62 | [rist.blood](driver/rist.blood) `rtp`, `report`, `ports` and `rist_session` build independent wire packets, try 32 adjacent port pairs, check worker identity and the initial report, and use 3-second reads. |
| rist_test | 63–115 | `next_report`, `original` and `interop` check 12 report attempts, 32 original packets, 40 ms credit stall, exact retries 0/2/16, wrap, gaps, ordered delivery, FIN and exit. |
| rist_test | 116–158 | `pacing` tests six repeats with 4 ms probes and a 160 ms lower bound. `rist_limit` drives seven events, then requires refusal strictly between 14 and 20 seconds. |
| rist_test | 159–172 | [rist_test.sh](rist_test.sh) and `parallel_cases` run idle, gap and credit concurrently with 25-second limits. |
| quic_test | 1–30 | [quic.blood](driver/quic.blood) `setup_loss` drops server Initials 3–5 and checks at least six plus delivery within the 14-second setup window. |
| quic_test | 31–84 | `delivery` checks the first large packet, delayed ACK, dropped retry, ten-packet progress limit, tail bytes, both FINs, lost final ACK and clean exits. |
| quic_test | 85–134 | `reordered_window` delays the opener, grows the window through seven segments, reverses and duplicates a flight and checks the 7700-byte prefix. |
| quic_test | 135–172 | `reordered_window` and [quic_test.sh](quic_test.sh) check the remaining 8800 bytes, two or three retries, one or three 34-byte ACKs and the final bytes under the 12-second relay deadline. |
| time_test | 1–43 | [time.blood](driver/time.blood) `exchange` checks the 40-byte nonce, 3357-byte signed response, 24-byte report, real-time bounds, two-second interval and 4-second exits. |
| time_test | 44–61 | `reject_blank` and `signed_time` reject blank and prefix-only pins for all four grant modes before output and test good, wrong, replayed and backward-step cases. |
| time_test | 62–75 | `signed_time` checks three increasing signed samples, 1.99-second cadence, both live children, control loss and both refusals within 3 seconds. |
