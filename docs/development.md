# Developer-only local checkout updater

Not the public-flake machine update path. Historical local workflow follows.

# Orca IDE user package

Native upstream Debian repackaging, with local ELF fixups only. Deployment
payloads stay byte-identical. Both Linux architectures are exposed; x86_64 is
the locally tested platform. `flake.lock` uses nixos-config's **root** nixpkgs
input (26.05, `2ced669bc364aaadc953d5891c0d3edb6f521a00`), resolved through
`nodes.root.inputs.nixpkgs`. The original pin accidentally copied the node named
`nixpkgs`, which belongs to nix-citizen; R1 corrected it. The updater does not
change the pin automatically.

Initial installation:

```sh
nix build --no-link .#orca-ide
nix profile install "$PWD#orca-ide"
```

Daily update (from any working directory):

```sh
./update-profile.sh
```

Requires Nix, bash, readlink, and ssh-keygen on PATH, plus the intended user's
HOME/git configuration and signing key. On this host `/run/current-system/sw/bin`
provides bootstrap/signing tools. Other tools come from the pinned development
shell. Git identity/signing must work unattended. A remote is not required for this developer workflow.
`update.sh [version]` only refreshes metadata; use `update-profile.sh` for the
complete build/commit/install transaction. It discovers the exact installed
entry by repository origin and package attribute, and never upgrades other
profile entries. `--profile /absolute/path` selects another profile;
`ORCA_IDE_NIX_PROFILE` supplies the default, with the CLI option taking precedence.
Relative paths resolve against the repository. A repository lock prevents
concurrent runs; contention exits 0 with `SKIPPED Orca IDE update: another update
is running` and should not notify. Dirty trees fail and require inspection.

Exit 0 prints `UNCHANGED Orca IDE <version>` or
`UPDATED Orca IDE <old> -> <new>; restart Orca to apply`. Failures exit nonzero;
the Python transaction prints `ERROR Orca IDE update: ...` (bootstrap failures
may instead come directly from Nix). Notify on UPDATED or nonzero exit only.
Build/download failures restore sources without a commit. A profile-upgrade
failure after commit leaves that commit available for retry: the next run
compares the actual installed store path and finishes the upgrade even when
release metadata has not changed. Git and profile updates cannot be one atomic
transaction. SIGTERM/SIGHUP/SIGINT exit 128+signal without a traceback. During
`git add` through successful commit recording, these signals are deferred until
Git finishes (including signing); a signer waiting for interaction delays shutdown.
Elsewhere the child process group gets SIGTERM and two seconds to clean up before
SIGKILL. Recovery compares HEAD with its initial SHA: an existing new commit is
retained for the next upgrade retry, while pre-commit sources are restored.
The parent owns the metadata scratch directory and removes it on handled signals.
SIGKILL/power loss can still leave a dirty tree or Git lock requiring inspection.
Same-version source metadata changes fail closed as a possible
release asset replacement; changing the package pin with unchanged sources is allowed.
When a redirect release lacks Linux manifests (HTTP 404), the updater uses the
filtered releases API. Other HTTP/network failures remain errors.

After a nixos-config lock update, resync the root pin explicitly from this repo:

```sh
python3 -c 'import json,pathlib; src=json.load(open(pathlib.Path.home()/"nixos-config/flake.lock")); p=pathlib.Path("flake.lock"); dst=json.loads(p.read_text()); dst["nodes"]["nixpkgs"]=src["nodes"][src["nodes"]["root"]["inputs"]["nixpkgs"]]; p.write_text(json.dumps(dst,indent=2)+"\n")'
```

If the root input's original branch/ref changed, also update `inputs.nixpkgs.url`
in `flake.nix` to match that original input. Inspect the root mapping and diff,
run the checks below, commit the pin changes, then run `./update-profile.sh`.
Its store-path comparison rebuilds/upgrades even when the Orca version stays
the same. Never infer root identity from a lock node's name.

Rollback the user profile with `nix profile rollback` (whole profile generation;
check `nix profile history` first). Pause daily updates before a deliberate
rollback or the next run will reinstall the newest release. Keep system/profile
generations until Orca has restarted: its generated session shim points into
the running version's store path. The updater never restarts Orca.

Verification:

```sh
nix fmt -- --check flake.nix default.nix
nix flake check --all-systems
nix develop --command python3 test-update.py
nix develop --command python3 test-integration.py
env -u ORCA_CLI_COMMAND ~/.nix-profile/bin/orca-ide --version
```

Inside an existing Orca session, upstream honors `ORCA_CLI_COMMAND` and hands
off to the running session's older CLI. This is expected until restart.
Unit tests use mocked Nix/Git operations plus the actual metadata updater with
fake GitHub responses for mobile/latest-without-manifests selection. Integration
tests use a temporary git repository, real Nix builds of a trivial package, and a
disposable profile, including actual TERM/HUP/INT during builds, TERM/HUP during
slow SSH signing (Git index lock present), subsequent retry, and interruption of
the real metadata updater inside curl with scratch cleanup.
