# rboxb-services

Optional Linux services for rboxb and rboxb-desktop. Each service has a fixed job and can be installed separately. The desktop remains usable without them.

## Ownership

* [rboxb](https://github.com/atlury/rboxb) owns reusable Blood code, standalone tools, cryptographic primitives and zpk transactions.
* This repository owns the operating system workers and their tests. A user session may submit only bounded operations under its own authority. A privileged service must own its device handles and enforce its own policy.
* [rboxb-desktop](https://github.com/atlury/rboxb-desktop) owns windows, presentation, input interpretation and private IPC clients. Virtual sessions do not inherit physical hardware access.

## Implementation order

1. Move the existing device, drive and private update worker and keep its socket contract working.
2. Separate seat ownership, clock observations and audio output from the desktop.
3. Use the shared network and archive modules from the pinned applets. Keep connections authenticated with pure post-quantum identities and key establishment.
4. Test in disposable environments. Record exactly which device and transport paths have run. Never treat a provider name or a compiled adapter as evidence of hardware support.

Keep credentials, private data, toolchains, kernel images and boot configuration outside this source tree.
