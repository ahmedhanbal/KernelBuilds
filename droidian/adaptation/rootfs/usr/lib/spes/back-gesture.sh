#!/bin/sh
# Touch gestures:
#   swipe in from the left or right edge: back (sends Alt+Left)
#   swipe down with three fingers: screenshot
command -v lisgd >/dev/null && command -v wtype >/dev/null || exit 0
back='wtype -M alt -k Left -m alt'
shot='/bin/sh /usr/lib/spes/screenshot.sh'
for device in /sys/class/input/event*; do
	[ "$(cat "$device/device/name")" = fts_ts ] || continue
	# lisgd has a fixed edge of 50 units. Half the real screen size makes
	# that 9% of the width, which a finger can hit.
	while :; do
		lisgd -d "/dev/input/${device##*/}" -w 540 -h 1200 -t 60 -r 40 -m 800 \
			-g "1,LR,L,*,R,$back" -g "1,RL,R,*,R,$back" -g "3,UD,*,*,R,$shot"
		sleep 5
	done
done
