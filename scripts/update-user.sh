notify() { if command -v notify-send >/dev/null; then notify-send "Orca IDE" "$1" || true; fi; }
store_path() { nix profile list --json | jq -er '.elements["orca-ide"].storePaths[0] // ""'; }
old=$(store_path)
if [[ -z "$old" ]]; then echo "Orca IDE is not installed; skipping."; exit 0; fi
if nix profile upgrade orca-ide; then
  new=$(store_path)
else
  notify "Orca IDE update failed. See journalctl --user -u orca-ide-update.service."
  exit 1
fi
if [[ "$old" != "$new" ]]; then
  if command -v kbuildsycoca6 >/dev/null; then
    ( cache_builder=$(readlink -f "$(command -v kbuildsycoca6)")
      cache_builder="${cache_builder%/*}/.kbuildsycoca6-wrapped"
      # Bypass NixOS data-dir prefixes and use the current desktop manager environment.
      if [[ -x "$cache_builder" ]] && command -v systemd-run >/dev/null; then
        systemd-run --user --wait --collect "$cache_builder" --noincremental
      else
        kbuildsycoca6
      fi ) || true
  fi
  old=${old##*-orca-ide-}; new=${new##*-orca-ide-}
  notify "Orca $old -> $new installed. Quit Orca and its daemon (orca-daemon-*.scope) and start it again to use the new version. https://github.com/stablyai/orca/releases/tag/v$new"
fi
