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

* **QUIC v1** uses [RFC 9000](https://www.rfc-editor.org/rfc/rfc9000.html) packet formats, [RFC 9001](https://www.rfc-editor.org/rfc/rfc9001.html) protection and a single strict [TLS 1.3](https://www.rfc-editor.org/rfc/rfc8446.html) handshake encoding. ALPN is rbd/1. Both peers authenticate pinned raw public keys. The only [group and signature scheme](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml) are MLKEM768 (513) and mldsa65 (0x0905). Public Initial keys use AES-128-GCM and SHA-256. Private traffic uses AES-256-GCM and SHA-384. No PSK, 0-RTT, classical or hybrid negotiation. One bidirectional stream, 1200-byte datagrams at most, 256 MiB per direction and a per-key send cap of 2²³ packets. Retries use fresh packet numbers. Protected acknowledgements update the smoothed round-trip time and variation using the [RFC 9002 estimator](https://www.rfc-editor.org/rfc/rfc9002.html#section-5.3), with a 20 ms scheduler floor, exponential backoff and a fixed session deadline. A single outstanding segment limits throughput to roughly one payload per round trip per direction. No general frame negotiation, migration, key update, connection close exchange or full [RFC 9002](https://www.rfc-editor.org/rfc/rfc9002.html) recovery. Do not assume interoperability with other QUIC stacks.
* **RIST** uses unicast RTP, compound RTCP, Generic NACK and the retransmission SSRC bit from [VSF TR-06-1](https://static.vsf.tv/download/technical_recommendations/VSF_TR-06-1_2020_06_25.pdf). The desktop pair uses a private dynamic payload type 96, a 32-bit serial, a marker-only end record and RBD1 RTCP APP credit. The 32-packet window retains holes until recovery or failure. Use on controlled links. No congestion controller, bonding, MPEG-TS gateway, standard media receiver compatibility or independent RIST conformance result.
* **Homa** uses the [Linux HomaModule socket ABI](https://github.com/PlatformLab/HomaModule/blob/05b66328e9054041b052d0035e6bf875dad2fdff/homa.h). Each endpoint can originate one RPC at a time. The receiver checks the source, RPC ID, page range, direction and serial, then replies after local delivery. Messages fit one buffer fragment and are at most 16 KiB. One lazily allocated 18 MiB receive region per process covers up to 256 kernel CPU IDs. The ABI requires little-endian LP64. The kernel implements Homa routing and grants. The worker never loads a module.
* **Software iWARP** implements [MPA v1](https://www.rfc-editor.org/rfc/rfc5044.html), [untagged DDP](https://www.rfc-editor.org/rfc/rfc5041.html) and [RDMAP Send](https://www.rfc-editor.org/rfc/rfc5040.html) on queue zero. Require CRC32C, no markers or private negotiation data, one segment per message and at most 8192 payload bytes. This path does not register remote memory or implement one-sided reads, writes, RoCE or hardware offload.

## Kernel boundary

Keep transport state, keys, retransmission and authorization out of BPF. If measurement justifies it, a separately administered kernel policy can count bytes and drops, filter by interface or tuple, and steer packets to queues on supported devices. Keep counters bounded and exclude payloads, identities and keys. The launcher should refuse a session if a required site policy is missing. Ordinary desktop users receive no BPF privileges. No program is attached or needed by this build. The trial Pi had BPF JIT and cgroup BPF enabled, with AF_XDP sockets, the tc BPF classifier and InfiniBand disabled. See the [kernel BPF documentation](https://docs.kernel.org/bpf/index.html) and [AF_XDP requirements](https://docs.kernel.org/networking/af_xdp.html).

## Reproduce

Use the pinned Blood development compiler and its standard store. Put [rboxb](https://github.com/atlury/rboxb/tree/b1792859e9a660383ebff212717296084564f1d2) alongside this repository. Point RBD_BLOOD_SOURCE to the unmodified [Blood source archive](https://codeload.github.com/anomalyco/blood/tar.gz/3118b9b4f3b4dc653c4e80c7a56d32129265ff2d) used by rboxb verification. The builder verifies the archive hash before importing the AES block implementation and the pure QUIC type, header and integer codecs. Only namespace declarations change. The TLS handshake also imports rboxb's existing signature, KEM and identity sources by Git object. It links no OpenSSL, ngtcp2, librist or RDMA library.

On Linux x86-64 use the matching linker. Install the [rbd-stream test peer](https://github.com/atlury/rboxb-desktop/blob/main/platform/STREAM.md) in the same output directory. Run the tests in a disposable, isolated network namespace with loopback up. The Homa suite needs the matching kernel provider and dedicated test ports 25172 and 25173.

    python3 -IB build.py bin --network
    python3 -IBu tests/net_test.py bin
    python3 -IBu tests/net_test.py bin --homa

For Pi cross-builds use the [desktop Cortex-A53 build environment](https://github.com/atlury/rboxb-desktop/blob/main/platform/PI.md) with its approved image ID. From this repository use the sibling desktop's existing linker.

    python3 -IB - <<'PY'
    import runpy, sys
    from pathlib import Path
    sys.path.insert(0, str(Path('../rboxb-desktop/platform').resolve()))
    from arm64 import program
    service=runpy.run_path('build.py')
    out=Path('bin/arm64').resolve()
    out.mkdir(parents=True,exist_ok=True)
    for worker in service['NETWORK']:
        program(worker,out,lambda p,n:service['package'](p,n,True),help_only=True)
    PY

## Observed results

| Test | Result |
|---|---|
| Linux x86-64 and physical Pi Zero 2 W ARM64, loopback | QUIC, RIST and iWARP each passed simultaneous unequal transfers, half-close, three encrypted desktop frames and wrong inner pin refusal. All four refused the wrong socket type or protocol. |
| QUIC | RFC 9001 Appendix A client key, IV and header-mask checks passed. Lost Initial, damaged Handshake and application packets, duplicate delivery, server-first data and wrong outer pin were tested. |
| RIST | Recovered first, burst and final losses, reordering and duplicate delivery. A Blood test covers sequence rollover. |
| Linux 6.17.0-42-generic in network-isolated x86 QEMU | Homa passed the same transfers, desktop frames and wrong-pin refusal using actual protocol-146 sockets. The temporary module build guarded the unused tt_parse_homa_pkt tracing callback with TT_KERNEL because the stock headers lack homa_pkt_info. |
| Linux siw in the same QEMU guest | A Blood client sent 17 bytes to an independent verbs peer and received the same message back on a dummy interface. No physical adapter was used. The two-worker tests also rejected truncated negotiation and a bad frame CRC. |

These checks do not establish universal correctness, physical link performance or production security. Blood's pinned crypto implementation is marked experimental. Independent review of the handshake, primitives and generated code remains necessary.

## Signed time reference

The optional rbd-time command runs separately from a desktop transport. It is a private signed time protocol. It does not implement [Network Time Security](https://www.rfc-editor.org/rfc/rfc8915.html). The existing ntpdig query remains informational.

Use **rbd-time server** and **rbd-time client** with a private Unix stream on 3, an already connected TCP socket on 4 and a prequeued private Unix sequenced packet on 5. Close all redundant copies. The administrator must provision a dedicated trusted authority with an accurate, disciplined clock. Supply the authority's 32-byte ML-DSA-65 seed only to the server. Supply the pinned 1952-byte public key only to the client. Keep these identities separate from file, package and transport keys. Anyone reaching the time service can request a signed time sample. Restrict the connected peers at the launcher. The sample is public.

The signature covers RBTIME01, a fresh 32-byte challenge and the server's Unix nanoseconds. The client requires a matching challenge, a valid signature, UTC between 2020 and 2100 and at most two seconds from request to verification, including suspend. Its 24-byte local report contains three big-endian u64s giving server UTC, local start and local finish, all in nanoseconds. Local stamps use CLOCK_BOOTTIME. The receiver can bound the time interval without assuming equal network delays. The bounds exclude drift and authority error.

Only a trusted OS launcher can request a forward correction by appending the eight ASCII bytes ADVANCE1 to the provisioned public key on fd 5. This mode requires a separately authorized process with [CAP_SYS_TIME](https://man7.org/linux/man-pages/man7/capabilities.7.html) and exclusive clock management. Never grant file capabilities or set-ID permissions to the binary. A user who controls the pin controls the reference. The worker rejects root, rollback and steps over 60 seconds. It uses the signed lower bound and calls [clock_settime](https://man7.org/linux/man-pages/man2/clock_settime.2.html) once. A lost report after a step leaves the outcome uncertain. Read the clock before any retry. No desktop process receives clock privileges. Multi-source discipline, drift estimation and continuous synchronization remain separate work.

Run **python3 -Bu tests/time_test.py bin** in the isolated transport test environment. This checks signed reports, replay, wrong pins and refusal to move a clock backwards. The test requires no clock privilege.
