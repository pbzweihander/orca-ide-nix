# Local profile migration (operator runbook; not executed)

Pause the existing daily updater first. Record `nix profile list --json` and
`nix profile history`; identify the exact local git+file entry and generation.
Preserve its store path before removal:

```sh
mkdir -p ~/.local/state/orca-migration
nix-store --add-root ~/.local/state/orca-migration/running --indirect -r /nix/store/REPLACE-WITH-RUNNING-ORCA
nix profile remove orca-ide
nix profile install github:pbzweihander/orca-ide-nix#orca-ide
```

Use the actual running app store path, not merely the newest profile entry.
Keep the old profile generations and this GC root until restart and CLI/shim
verification. If installation fails, roll back to the recorded generation with
`nix profile rollback --to GENERATION` (restores the whole profile). Pause updates
during deliberate rollback. Do not delete the root until the old process exits.

When migrating an existing scheduled local updater:
replace the local update-profile.sh invocation with `nix profile upgrade orca-ide`.
Compare the selected entry store path before/after to distinguish unchanged from
updated; report failures, and request restart after a change. This implementation
does not modify that automation, the real profile, or the running application.
