# Optional desktop transports

Four single-session Linux executables use the [desktop's fd 7 handoff](https://github.com/atlury/rboxb-desktop/blob/main/platform/STREAM.md). All runtime code in this project is Blood. The launcher selects the transport, connects the sockets and starts both programs as an ordinary account. A missing provider ends the operation. There is no automatic switch to a different protocol.

These are experimental endpoint profiles. Keep the pinned desktop SSH channel inside every transport. Its peer authentication and encryption protect the desktop data. UDP headers, RIST feedback, routing metadata and the pre-authentication bytes of the SSH exchange can be observable outside that channel. A connected socket limits the peer address, but does not authenticate the sender. Do not expose a plaintext application on the local socket.

## Launcher contract

1. Make an AF_UNIX stream socket pair. Pass one end to rbd-stream as fd 7 and the other to exactly one worker as fd 3. Select the worker's **client** or **server** argument. For example, the receiving desktop can run **rbd-stream view fd 7 exact** with its own seed and pinned peer on 3 and 4. Descriptor numbers below are local to the worker process.
2. Supply the network descriptors below for that one peer. For QUIC and Homa, enqueue the one configuration record on a private AF_UNIX SOCK_SEQPACKET pair before starting the worker. Pass its read end as fd 5. Never place key bytes in the environment or on a command line.
3. Give each process only its listed descriptors and standard I/O. Close the launcher's copies, supervise both PIDs, enforce a session deadline and stop both on failure. Treat an unexpected EOF as failure. The workers reject root, set no-new-privileges and disable process dumps. These settings do not provide a system-wide sandbox. No worker opens a listening port.

| Worker | fd 4 | fd 5 |
|---|---|---|
| rbd-quic | Connected UDP | One record with 32 bytes of private ML-DSA seed followed by the peer's 1952-byte public key. Provision distinct identities for the outer and inner channels. |
| rbd-rist | Connected RTP UDP | Connected RTCP UDP on the adjacent port. Provision the corresponding port pairs at both endpoints. |
| rbd-homa | Fresh IPv4 SOCK_DGRAM protocol 146 socket bound to a dedicated server port on each side | One 16-byte Linux sockaddr_in for the peer. Both ports must be in 1–32767. |
| rbd-iwarp | Connected TCP at the start of MPA negotiation | Unused |

## Implemented scope

* **QUIC v1** uses [RFC 9000](https://www.rfc-editor.org/rfc/rfc9000.html) packet formats, [RFC 9001](https://www.rfc-editor.org/rfc/rfc9001.html) protection and a single strict [TLS 1.3](https://www.rfc-editor.org/rfc/rfc8446.html) handshake encoding. ALPN is rbd/1. Both peers authenticate pinned raw public keys. The clock and QUIC workers refuse pins with a blank payload after the 32-byte prefix. The private QUIC profile accepts a canonical first ClientHello segment and acknowledges identical retries without replacing the stored bytes or route. A delayed acknowledgement ends a credit wait for the same flight. The only [group and signature scheme](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml) are MLKEM768 (513) and mldsa65 (0x0905). Public Initial keys use AES-128-GCM and SHA-256. Private traffic uses AES-256-GCM and SHA-384. No PSK, 0-RTT, classical or hybrid negotiation. One bidirectional stream, 1200-byte datagrams at most, 256 MiB per direction and a per-key send cap of 2²³ packets. Retransmission after loss uses a fresh packet number. A locally blocked datagram waits for writability and retains its sealed bytes, credit and probe budget. A bounded history of up to ten transmissions accepts delayed ACKs for the same outstanding frame in the correct packet number space. Only unretried delivery supplies an RTT sample, measured from successful transmission to receipt of the acknowledgement. The final acknowledgement window is 1.4 seconds. Longer final packet loss can prevent clean completion. Protected acknowledgements update the smoothed round-trip time and variation using the [RFC 9002 estimator](https://www.rfc-editor.org/rfc/rfc9002.html#section-5.3), with a 20 ms scheduler floor, exponential backoff and a fixed session deadline. Each direction starts with one segment in flight, grows to eight on first-attempt deliveries and returns to one on retransmission. The receiver buffers up to eight segments and acknowledges contiguous bytes only after local delivery. One [ACK range](https://www.rfc-editor.org/rfc/rfc9000.html#section-19.3.1) covers each consecutive run of up to eight delivered packet numbers. Gaps require separate ACKs. Accepted work starts a fresh delivery or outbound budget even near idle expiry. Progress in one direction cannot extend outstanding deadlines in the other. Upgrade both endpoints together. No general frame negotiation, migration, key update, connection close exchange or full [RFC 9002](https://www.rfc-editor.org/rfc/rfc9002.html) recovery. Do not assume interoperability with other QUIC stacks.
* **RIST** uses unicast RTP, compound RTCP, Generic NACK and the retransmission SSRC bit from [VSF TR-06-1](https://static.vsf.tv/download/technical_recommendations/VSF_TR-06-1_2020_06_25.pdf). The desktop pair uses a private dynamic payload type 96, a 32-bit serial, a marker-only end record and RBD1 RTCP APP credit. The 32-packet window retains holes until recovery or failure. Reports can request repairs with up to two NACK entries. Deploy matching peers. Only the initial report may omit its target. Sequence numbers and report timers advance on successful sends. A queued end marker fences out later serials without skipping missing earlier records. Use on controlled links. No congestion controller, bonding, MPEG-TS gateway, standard media receiver compatibility or independent RIST conformance result.
* **Homa** uses the [Linux HomaModule socket ABI](https://github.com/PlatformLab/HomaModule/blob/05b66328e9054041b052d0035e6bf875dad2fdff/homa.h). Each endpoint can originate one RPC at a time. It verifies both server ports, keeps inbound data separate from queued requests and receives completions while sends are blocked. The receiver checks the source, RPC ID, page range, direction and serial, then replies after local delivery. Messages fit one buffer fragment and are at most 16 KiB. One lazily allocated 18 MiB receive region per process covers up to 256 kernel CPU IDs. The ABI requires little-endian LP64. The kernel implements Homa routing and grants. The worker never loads a module. The pinned module releases pages before waiting and copies its count back on error. A retry uses that count, including after an interruption.
* **Software iWARP** implements [MPA v1](https://www.rfc-editor.org/rfc/rfc5044.html), [untagged DDP](https://www.rfc-editor.org/rfc/rfc5041.html) and [RDMAP Send](https://www.rfc-editor.org/rfc/rfc5040.html) on queue zero. Require CRC32C, zero padding, no markers or private negotiation data, one segment per message and at most 8192 payload bytes. This path does not register remote memory or implement one-sided reads, writes, RoCE or hardware offload.

## Progress and resource limits

After both directions complete, a connected UDP peer may close its port first. RIST and QUIC treat a late Linux `ECONNREFUSED` as a lost linger packet and keep the original deadline. A refusal during an active transfer is fatal.

All four transports have 15-second progress limits. When data starts moving each way, successful writes in one direction cannot postpone an outstanding operation in the other indefinitely. The launcher still sets an absolute session deadline. These rules cover the worker event loops. They cannot force an unresponsive OS to schedule or return from a system call.

| Worker | Operation with an independent deadline |
|---|---|
| QUIC | Delivery of an accepted stream segment to the local socket, separate from outbound retries |
| RIST | Contiguous local delivery and cumulative transmit credit. Peer heartbeats do not count as progress. After both FINs and the final report, linger for 320 ms |
| Homa | Request submission through matching reply, and incoming delivery through reply submission |
| iWARP | Each partial record from the first length byte through local delivery, and each frame awaiting transmission. A clean half-close refreshes only the idle deadline |

Blood checks [the shared deadline selector](src/net/wire.blood) at compile time for every pair of operation deadlines and each idle deadline from 0 through 5, at times 0 through 6. The timeout model also checks zero, signed poll limits and the unsigned maximum. The guard cases include poll hangups, UDP refusal during linger and the final stream offset. Other models cover all 288 Homa page boundaries, a 19 by 19 clock correction grid, QUIC timing through saturation, iWARP padding even with a matching CRC and RIST report targets. [Guard tests](tests/guards.sh) require compiler and release build rejection and the exact failing case for every mutation listed in the worker guard table. These checks cover the declared models only.

## Kernel boundary

Keep transport state, keys, retransmission and authorization out of BPF. If measurement justifies it, a separately administered kernel policy can count bytes and drops, filter by interface or tuple, and steer packets to queues on supported devices. Keep counters bounded and exclude payloads, identities and keys. The launcher should refuse a session if a required site policy is missing. Ordinary desktop users receive no BPF privileges. No program is attached or needed by this build. The trial Pi had BPF JIT and cgroup BPF enabled, with AF_XDP sockets, the tc BPF classifier and InfiniBand disabled. See the [kernel BPF documentation](https://docs.kernel.org/bpf/index.html) and [AF_XDP requirements](https://docs.kernel.org/networking/af_xdp.html).

## Reproduce

Use the development compiler built from Blood commit `903c6ac5fe7e87ba199204ebc7547fa9962ae059` with its adjacent standard store. The builder checks both digests before testing a package. Put [rboxb](https://github.com/atlury/rboxb/tree/52b620236947399a30aed08e6121249a0c199e52) alongside this repository. Point RBD_BLOOD_SOURCE to the unmodified [Blood source archive](https://codeload.github.com/anomalyco/blood/tar.gz/903c6ac5fe7e87ba199204ebc7547fa9962ae059) used by rboxb verification. The builder verifies the archive hash before importing the standard AES block implementation with a namespace change. The [local QUIC codecs](src/net/quic/) came from [Blood pkg/quic at 3118b9b4](https://github.com/anomalyco/blood/tree/3118b9b4f3b4dc653c4e80c7a56d32129265ff2d/pkg/quic) under the [MIT license](BLOOD-LICENSE). We kept the header, connection ID and integer code, removed unused configuration and stream types, and added shared bounds checks. A compiler assertion in the worker covers all 256 first bytes and ID lengths, 1,000 offset/length/end triples and two integer endpoints. Runtime tests exercise [integer width transitions](https://www.rfc-editor.org/rfc/rfc9000.html#section-16), every truncated width and every prefix of a sample Initial header. The TLS handshake also imports rboxb's existing signature, KEM and identity sources by Git object. It links no OpenSSL, ngtcp2, librist or RDMA library.

On Linux x86-64 use the matching linker. Install the [rbd-stream test peer](https://github.com/atlury/rboxb-desktop/blob/main/platform/STREAM.md) in the same output directory. Run the tests in a disposable, isolated network namespace with loopback up. The Homa suite needs the matching kernel provider and dedicated test ports 25172 and 25173.

    bash build.sh bin
    bash build.sh bin --network
    bash tests/build_driver.sh "$PWD/bin/test-driver"
    export RBD_TEST_DRIVER="$PWD/bin/test-driver"
    bash tests/guards.sh
    bash tests/net_test.sh bin
    bash tests/net_test.sh bin --deadline
    bash tests/rist_test.sh bin --deadline
    bash tests/quic_test.sh bin
    bash tests/time_test.sh bin
    bash tests/worker_test.sh bin --network
    bash tests/net_test.sh bin --homa

For a local benchmark run `bash tests/net_test.sh bin --bench` as an ordinary user. It checks byte equality over established loopback connections. After one warmup per workload it reports the median and 95th percentile of 50 round trips with 128-byte messages and median throughput for five 256 KiB transfers. These timings include socket and test driver overhead.

The worker fixture uses ordinary Linux sockets and test-only system call doubles. It exercises blocked requests and replies in both directions without a Homa module, checks both port limits and return of unrelated receive pages, simulates a single authorized clock change with a full local socket, checks short writes, and delays RIST and QUIC sends. A simulated monotonic clock starts local work at 14.950 seconds and resumes after backpressure at 15.050 seconds for Homa, iWARP, RIST and QUIC. The separate **--homa** invocation uses the actual module.

For Pi cross-builds use the [desktop Cortex-A53 build environment](https://github.com/atlury/rboxb-desktop/blob/main/platform/PI.md) with its approved image ID. From this repository use the sibling desktop's existing linker.

    bash ../rboxb-desktop/platform/services.sh bin/arm64 --network

## December 29 Pass 16 service gate

The service build pinned rboxb `bf55e523c73aee7328538fcc1d9b7ec1946ad559` and Blood `11902ea066cac203fd4bf16db17514f1760ec324`. All 59 worker mutations failed both checking and compilation with their expected witnesses. The isolated x86-64 integration run passed filesystem repair, archive round trips, signed upgrade and rollback, clock refusal, private channels, and interrupted IPC. Its applet set used the newly published 300-program Linux release and package candidate `c346c1c1274e4bacf0a10c7a6e617d6ed2dc6986c1fc01d923f593203f2c14bd`. The file applet was rebuilt from the same root revision, passed its independent crypto and file checks, and had SHA-256 `f35a8190f4bfddd13cab36c03a7a36061fb6863341dd62aefafbf62973b35591`.

## December 28 qualification

The Bash and Blood [test drivers](tests/COVERAGE.md) ran against service revision `2e92551` and Blood `11902ea`. All 58 worker mutations failed both checking and compilation with the expected witnesses. The isolated x86-64 Linux run included byte comparisons, half-close, desktop frames and incorrect peer refusal with iWARP, RIST and QUIC. Loss, duplicate and ordering cases exercised the QUIC and RIST recovery paths. The signed time tests included three samples and controller revocation. The AArch64 guest completed its worker suite on Linux 6.1.0-59-arm64.

The network-isolated Linux 6.17.0-42-generic guest loaded the Homa module and exercised protocol 146 with the same desktop peer. Both directions, half-close and wrong-peer handling passed. A separate software iWARP test exchanged 17 bytes with an independent verbs peer over a dummy interface.

| Transport | Median 128 B round trip (µs) | p95 (µs) | 256 KiB transfer (MiB/s) |
|---|---:|---:|---:|
| iWARP | 1934.4 | 2729.3 | 9.21 |
| RIST | 1895.4 | 2796.3 | 6.99 |
| QUIC | 1932.4 | 3729.7 | 3.00 |
| Homa | 3762.0 | 9224.0 | 7.79 |

These are single-run loopback measurements from emulated x86-64 guests under concurrent build load. Homa ran in a different guest. Physical adapter performance and independent protocol review remain open.

## Earlier results

These results predate the Bash and Blood conversion.

| Test | Result |
|---|---|
| Linux x86-64 loopback and earlier Pi Zero 2 W baseline | QUIC, RIST and iWARP each passed simultaneous unequal transfers, half-close, three encrypted desktop frames and wrong inner pin refusal. All four refused the wrong socket type or protocol. |
| QUIC | RFC 9001 Appendix A client key, IV and header-mask checks passed. Lost Initial, damaged Handshake and application packets, duplicate delivery, server-first data and wrong outer pin were tested. |
| RIST | Recovered first, burst and final losses, reordering and duplicate delivery. An independent Python RBD1 peer checked credit, retransmission, NACK, sequence wrap and ordered FIN. |
| Linux x86-64 progress and recovery | A stalled iWARP length timed out despite reverse writes. RIST idle, missing-serial and missing-credit tests timed out with ongoing heartbeats or reverse traffic. QUIC accepted a delayed ACK after losing a retry and recovered a lost final ACK. |
| ARM64 | Cross-built all four transport workers and the clock worker. The new deadline cases ran on Linux x86-64. |
| Linux 6.17.0-42-generic in network-isolated x86 QEMU | Homa passed the same transfers, desktop frames and wrong-pin refusal using actual protocol-146 sockets. The temporary module build guarded the unused tt_parse_homa_pkt tracing callback with TT_KERNEL because the stock headers lack homa_pkt_info. |
| Linux siw in the same QEMU guest | A Blood client sent 17 bytes to an independent verbs peer and received the same message back on a dummy interface. No physical adapter was used. The two-worker tests also rejected truncated negotiation and a bad frame CRC. |

These checks do not establish universal correctness, physical link performance or production security. Blood's pinned crypto implementation is marked experimental. Independent review of the handshake, primitives and generated code remains necessary.

## Signed time reference

The optional rbd-time command runs separately from a desktop transport. It is a private signed time protocol. It does not implement [Network Time Security](https://www.rfc-editor.org/rfc/rfc8915.html). The existing ntpdig query remains informational.

Use **rbd-time server** and **rbd-time client** with a private Unix stream on 3, an already connected TCP socket on 4 and a prequeued private Unix sequenced packet on 5. Close all redundant copies. The administrator must provision a dedicated trusted authority with an accurate, disciplined clock. Supply the authority's 32-byte ML-DSA-65 seed only to the server. Supply the pinned 1952-byte public key only to the client. Keep these identities separate from file, package and transport keys. Anyone reaching the time service can request a signed time sample. Restrict the connected peers at the launcher. The sample is public.

The signature covers RBTIME01, a fresh 32-byte challenge and the server's Unix nanoseconds. The client requires a matching challenge, a valid signature, UTC between 2020 and 2100 and at most two seconds from request to verification, including suspend. Its 24-byte local report contains three big-endian u64s giving server UTC, local start and local finish, all in nanoseconds. Local stamps use CLOCK_BOOTTIME. The receiver can bound the time interval without assuming equal network delays. The bounds exclude drift and authority error.

The worker polls the controller while it waits for network data and rechecks the grant and deadline before signing or changing the clock. EOF or unexpected input cancels pending work. A concurrent disconnect after that final check cannot cancel a system call already in progress.

Only a trusted OS launcher can request a forward correction by appending the eight ASCII bytes ADVANCE1 to the provisioned public key on fd 5. This mode requires a separately authorized process with [CAP_SYS_TIME](https://man7.org/linux/man-pages/man7/capabilities.7.html) and exclusive clock management. Never grant file capabilities or set-ID permissions to the binary. A user who controls the pin controls the reference. The worker rejects root, rollback and steps over 60 seconds. It computes a positive delta from the signed lower bound and applies it once with [clock_adjtime](https://man7.org/linux/man-pages/man2/adjtimex.2.html) using ADJ_SETOFFSET and ADJ_NANO. The kernel adds the delta to its current clock. This avoids restoring an old absolute timestamp after a scheduling delay. It still requires a single clock manager. A lost report after a step leaves the outcome uncertain. Read the clock before any retry. No desktop process receives clock privileges.

For continuous read-only sampling, append **WATCH001** to the private server record and to the public client record. Keep the two local control streams open. The client issues a fresh random challenge each time, requires increasing signed UTC and emits one 24-byte report per accepted result. Two warm-up intervals last two seconds each. Subsequent intervals last 60 seconds. A new request arriving less than one second after the previous signature completes ends the server session. The server waits up to 80 seconds after each reply to allow for report delivery, the sampling interval and time in transit. Close the controller stream to revoke the session. Network exchanges have a two-second budget. Local report delivery has its own 15-second deadline and resumes partial writes without repeating an adjustment. Stop both workers and re-establish the session after any error.

Only an exclusive, privileged clock supervisor may substitute **SLEW0001** on the client. Use the same authority and capability restrictions as ADVANCE1. The worker rejects offsets outside ±60 seconds. Three consecutive observations must have uncertainty intervals wholly on the same side of a 1 ms dead band. It requests the smallest supported change, capped at ±10 ms, through [adjtime](https://man7.org/linux/man-pages/man3/adjtime.3.html). The kernel applies a gradual correction. A later request can replace a pending adjustment, so run a single clock manager. This is slow tracking for an already close local clock. It offers no frequency calibration, multi-source selection or bound on reference accuracy. See the [NTP deployment guidance](https://www.rfc-editor.org/rfc/rfc8633.html) on independent time sources.

Run **bash tests/time_test.sh bin** in the isolated transport test environment. This checks signed reports, replay, wrong pins, refusal to step backwards, three samples and controller revocation. The test requires no clock privilege.

A separate diskless QEMU test gave only the unprivileged client clock-management capability. The guest advanced or retarded its own reference by two seconds during signing and restored it before each response reached the client. The pending adjustments observed through adjtime were 0, 0, +10,000 microseconds and 0, 0, −10,000 microseconds. This was a manual guest test. No physical clock was adjusted.
