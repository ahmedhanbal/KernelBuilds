#!/bin/sh
# ofono2mm only handles the modems that exist when it starts. Wait for both.
tries=0
while [ "$tries" -lt 20 ]; do
	modems=$(dbus-send --system --print-reply --reply-timeout=2000 --dest=org.ofono / \
		org.ofono.Manager.GetModems 2>/dev/null | grep -c 'object path "/ril_[01]"')
	[ "$modems" -ge 2 ] && break
	sleep 1
	tries=$((tries + 1))
done
exit 0
