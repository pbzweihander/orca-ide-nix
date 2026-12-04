# Orca IDE for Nix

Native Debian repackaging of [Orca IDE](https://github.com/stablyai/orca).
Linux x86_64 is build-tested; aarch64 is exposed but not runtime-tested.

## Install, update, remove

```sh
nix profile install github:pbzweihander/orca-ide-nix#orca-ide
nix profile upgrade orca-ide
nix profile remove orca-ide
```

Restart Orca after upgrading. Keep old generations until restart: the running
application and its generated CLI shim still reference the old store path.
Check `nix profile list` for the entry name if Nix assigned a different one.

## Automatic user updates

Run `nix run github:pbzweihander/orca-ide-nix#setup` to install Orca if absent
and enable a daily 08:30 local user timer (missed runs catch up at login).
Re-running setup replaces its two units without duplicating the timer.
The service uses a login shell to find Nix and resolves `#update` from GitHub;
it does not retain a disposable setup store path. Network access is required.
Inspect with `journalctl --user -u orca-ide-update.service`.
Disable with `systemctl --user disable --now orca-ide-update.timer`.
Updates never restart Orca. Quit both the GUI and `orca-daemon-*.scope`
before relaunching; keep old profile generations until then.

## Why native?

AppImage FHS/bubblewrap changes the environment inherited by terminals and agents,
including ownership checks on Nix-store-backed SSH configuration. Native ELF
fixups avoid that wrapper. Only local runtime ELFs are patched; copied and
hash-verified deployment payloads stay byte-identical. Chromium retains its
unprivileged namespace sandbox. Upstream deb assets remain upstream software.

## Updates and verification

CI is scheduled at 22:17 and 13:17 UTC (07:17 and 22:17 KST); GitHub may delay runs.
Each run executes `update.sh`, then tests and builds x86_64-linux with non-GUI CLI
and Electron Node-mode smoke checks before committing only `sources.json`.
Direct commits avoid requiring a PAT or relying on GITHUB_TOKEN-created PRs to
trigger another workflow. Token pushes do not trigger the push workflow; the
update workflow therefore runs its own build gate. Validation has read-only permissions and no persisted checkout credentials; a separate publish job receives only the validated metadata and never executes upstream binaries. Configure repository rules to
permit these bot updates or the push fails safely; no bypass is provisioned.
Concurrent branch changes reject the push without force. Pushes and PRs also
run the build workflow. Actions are pinned to full commit SHAs.

`flake.lock` is intentionally not updated by the release workflow. Maintainers
update it in a separate reviewed change with `nix flake update nixpkgs`, then run
`bash scripts/check.sh` and test on the target NixOS desktop before adoption.
The initial pin matches the source system root input, not a transitive node.
A previous mixed pin selected newer GLib requiring GLIBC_2.43 while host loader
checks used glibc 2.42. A coherent closure and Node-mode smoke test detect many
link errors, but cannot guarantee host graphics-driver, Wayland, sandbox or GUI
compatibility. CI success is not desktop runtime certification.

`update-profile.py` and its shell wrapper remain developer-only tools for local
checkout profiles; machines using the public flake need only `nix profile upgrade
orca-ide`. See [development](docs/development.md) and [migration](docs/migration.md).

## Licensing

The packaging code is licensed under the [MIT License](LICENSE).
Upstream assets retain their own licenses. The derivation metadata describes
upstream, not this repository.
