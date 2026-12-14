#!/usr/bin/env bash
set -euo pipefail
out=$(nix build .#packages.x86_64-linux.orca-ide --no-link --print-out-paths)
test -x "$out/bin/orca-ide"
test "$(cat "$out/share/orca-ide/resources/package-type")" = deb
actual=$(env -u ORCA_CLI_COMMAND "$out/bin/orca-ide" --version)
expected=$(nix eval --raw .#orca-ide.version)
test "$actual" = "$expected"
nix eval --raw .#packages.aarch64-linux.orca-ide.drvPath >/dev/null
gui=$(sed -n 's/^Exec=\([^ ]*\).*/\1/p' "$out/share/applications/orca-ide.desktop")
test "$gui" = "$out/libexec/orca-ide/orca-ide-gui"
test -x "$gui"
# Run the desktop wrapper without host tools. Replace only the final
# Chromium arguments: Node mode rejects --disable-setuid-sandbox.
env -i PATH= ELECTRON_RUN_AS_NODE=1 "$BASH" -ec '
  expected=$2
  probe=$3
  exec() {
    test "$1" = "$expected"
    builtin exec "$1" -e "$probe"
  }
  source "$1"
  exit 1
' bash "$gui" "$out/share/orca-ide/orca-ide" '
  console.log(process.versions.node);
  const fs = require("node:fs");
  for (const tool of ["xdg-open", "gdbus", "secret-tool"]) {
    const path = process.env.PATH.split(":").map(dir => dir + "/" + tool).find(fs.existsSync);
    if (!path) throw new Error("Missing " + tool);
    fs.accessSync(path, fs.constants.X_OK);
    console.log(path);
  }
'
