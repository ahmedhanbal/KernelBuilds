#!/bin/sh
# Start the camera app with proper lens names. Without them if that fails.
original=/usr/bin/droidian-camera
renamed="${XDG_CACHE_HOME:-$HOME/.cache}/spes/droidian-camera"
script=/usr/lib/spes/camera-names.py
if [ ! -x "$renamed" ] || [ "$original" -nt "$renamed" ] || [ "$script" -nt "$renamed" ]; then
	rm -f "$renamed"
	python3 "$script" "$original" "$renamed"
fi
# Qt would show the old names from its cache of the original app.
[ -x "$renamed" ] && QML_DISABLE_DISK_CACHE=1 exec "$renamed" "$@"
exec "$original" "$@"
