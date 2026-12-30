# mytop-plugin-host

Shared code for droidtop, Pythia, Enginehost and droidtop-agent: the plugin host for desktop and Linux (sandboxed native plugins, bundled CPython) and the Android adapter (AIDL).

One of the shared libraries of mytop-project/tracker#867, in the split the owner approved on 2026-11-21
(mytop-project/tracker#960, step 1.0). Where its code comes from: new.

**Shared code with versions, not releases** (owner, 2026-11-21: "these libraries aren't standalone… They're shared
code", then "we still make pinned versions, we just don't make releases. We can build them for testing and stuff, we
wanna be able to use versioning"). Programs pin a version tag (vX.Y.Z). CI here builds and tests the library and
builds the programs that pin it against each change; it publishes no releases or release builds.

- **Platform-neutral:** no Android-only code; an Android adapter, where one is needed, is a separate, marked module.
  The programs also target mobile Linux.
- **Replace in place:** code moves here in the change that deletes the copy it replaces in a program.
- Licence: GPL-3.0 (see `LICENSE`).

## Desktop CPython ABI conformance

`python/worker.py` is the internal, single-plugin process adapter for the same
contract-2 `handle(call_json) -> reply_json` and `droidtop.host.call(api, op,
args, version)` used by the Android bundled CPython host. It forwards host
calls to its parent rather than implementing independent network, filesystem
or credential services. This is the first bounded desktop-host slice, not a
plugin installer or an enabled Pythia runtime. It does not implement file
descriptor transfer, asynchronous jobs, native AOT or Flutter views.

The native conformance fixture uses a synthetic `library.updates@1` provider
whose only metadata answer is locally fabricated. Run on Linux with Python 3
and bubblewrap:

    python3 -m unittest discover -s tests -v

The fixture launches an actual isolated process and proves exact extension
routing, denied capabilities and denied direct network/filesystem access.
Its synthetic grant decisions are test inputs, not a production permission
implementation. The production caller must reuse Rainbow's existing
mytop-net trust chain (trusted origin anchors, signed manifest and payload
hashes, revocation checks) and the approved per-plugin grants. It must select
the extension before invocation, manage a contained process with a bounded
deadline, and broker calls against those grants. Do not point this worker at
unverified plugin bundles or expose it as a standalone command. The current
Android AOT artifacts are not Linux executables; Linux payload variants
require native builds. This source does not yet enable third-party plugins
on Pythia.

An optional second fixture can exercise the existing public
`mytop-project/droidtop-plugin-template` source at
`9ab85267099c2e589e2e2d752e86ea5a6d7eab4f`. Supply its unmodified
`src/plugin.py` as `RAINBOW_ABI_TEMPLATE`. This tests the actual template's
settings facets through the identical worker. It is source conformance, not a
signed plugin package or a production install.
