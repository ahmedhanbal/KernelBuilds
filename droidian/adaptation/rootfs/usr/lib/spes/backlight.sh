#!/bin/sh
# The lights service of the vendor accepts backlight levels but ignores them.
# libdroid stores every level that Phosh sets, so write it to the panel here.
panel=/sys/class/backlight/panel0-backlight/brightness
schema=eu.medesimo.Libdroid

apply() {
	level=${1##* }
	# Phosh turns the display off itself. Never leave it on but black.
	[ "$level" -ge 2 ] 2>/dev/null && echo "$level" >"$panel"
}

while :; do
	apply "$(gsettings get $schema backlight-level)"
	gsettings monitor $schema backlight-level | while read -r line; do apply "$line"; done
	sleep 2
done
