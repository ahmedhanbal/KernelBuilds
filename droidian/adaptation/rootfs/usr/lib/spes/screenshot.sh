#!/bin/sh
# Save a screenshot in Pictures/Screenshots.
folder="$(xdg-user-dir PICTURES 2>/dev/null || echo "$HOME/Pictures")/Screenshots"
mkdir -p "$folder"
gdbus call --session -d org.gnome.Shell.Screenshot -o /org/gnome/Shell/Screenshot \
	-m org.gnome.Shell.Screenshot.Screenshot false true \
	"$folder/Screenshot $(date '+%Y-%m-%d %H-%M-%S').png" >/dev/null
