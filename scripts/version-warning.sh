
# warn, but still install, above the last guaranteed Android version
android_ver=$(file_getprop /system/build.prop ro.build.version.release);
warn_above=$(file_getprop anykernel.sh build.warn_above);
if [ "${android_ver%%.*}" -gt "$warn_above" ] 2>/dev/null; then
  ui_print " " "! WARNING: this kernel is only guaranteed on Android $warn_above and below." "! You are on Android $android_ver. Installing anyway..." " ";
fi;
