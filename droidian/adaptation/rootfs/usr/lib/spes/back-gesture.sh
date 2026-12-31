#!/bin/sh
# Swipe in from the left or right edge to go back. Sends Alt+Left, which GTK
# apps and Firefox use for back.
command -v lisgd >/dev/null && command -v wtype >/dev/null || exit 0
for device in /sys/class/input/event*; do
	[ "$(cat "$device/device/name")" = fts_ts ] || continue
	back='wtype -M alt -k Left -m alt'
	while :; do
		lisgd -d "/dev/input/${device##*/}" -g "1,LR,L,*,R,$back" -g "1,RL,R,*,R,$back"
		sleep 5
	done
done
