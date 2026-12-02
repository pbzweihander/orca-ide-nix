case "${1:-}" in
  --help) echo "Usage: orca-ide-setup [--help]"; exit 0 ;;
  "") ;;
  *) echo "Unknown argument: $1" >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || exit 2
profile=$(nix profile list --json)
present=$(jq -r '.elements | has("orca-ide")' <<<"$profile")
if [[ "$present" == false ]]; then
  nix profile install github:pbzweihander/orca-ide-nix#orca-ide
fi
units="$HOME/.config/systemd/user"
mkdir -p "$units"
printf '%s\n' '[Unit]' 'Description=Update Orca IDE user profile' \
  '[Service]' 'Type=oneshot' \
  'ExecStart=/bin/sh -lc "exec nix run github:pbzweihander/orca-ide-nix#update"' \
  > "$units/orca-ide-update.service"
printf '%s\n' '[Unit]' 'Description=Daily Orca IDE update' \
  '[Timer]' 'OnCalendar=*-*-* 09:30:00' 'Persistent=true' \
  '[Install]' 'WantedBy=timers.target' > "$units/orca-ide-update.timer"
systemctl --user daemon-reload
systemctl --user enable --now orca-ide-update.timer
