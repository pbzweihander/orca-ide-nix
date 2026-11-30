#!/usr/bin/env bash
set -euo pipefail
out=$(nix build .#packages.x86_64-linux.orca-ide --no-link --print-out-paths)
test -x "$out/bin/orca-ide"
test "$(cat "$out/share/orca-ide/resources/package-type")" = deb
actual=$(env -u ORCA_CLI_COMMAND "$out/bin/orca-ide" --version)
expected=$(nix eval --raw .#orca-ide.version)
test "$actual" = "$expected"
nix eval --raw .#packages.aarch64-linux.orca-ide.drvPath >/dev/null
ELECTRON_RUN_AS_NODE=1 "$out/share/orca-ide/orca-ide" -e 'console.log(process.versions.node)'
