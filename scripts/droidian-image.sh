#!/usr/bin/env bash
# Make the Droidian boot image and adaptation ZIP for an SD card install.
#
# Usage: droidian-image.sh KERNEL_ZIP INITRAMFS_DEB OUT_DIR
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
kernel_zip=$(realpath "$1"); deb=$(realpath "$2"); mkdir -p "$3"; out=$(realpath "$3")
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
name=$(basename "$kernel_zip" .zip)

unzip -qo "$kernel_zip" Image.gz-dtb dtbo.img -d "$work"

dpkg-deb -x "$deb" "$work/deb"
initrd=$(find "$work/deb" -type f -name 'initrd.img-halium-generic')
[ -n "$initrd" ] || { echo "::error::No gzip initrd in $deb"; find "$work/deb" -type f; exit 1; }
gzip -dc "$initrd" >"$work/initrd.cpio"

# Later files in the archive replace earlier ones.
mkdir "$work/stock"; (cd "$work/stock" && cpio -id --quiet --no-absolute-filenames 'scripts/*' <"$work/initrd.cpio")
[ -f "$work/stock/scripts/halium" ] || { echo "::error::scripts/halium is missing"; exit 1; }
[ ! -e "$work/stock/scripts/halium-hooks" ] || { echo "::error::The initrd already has halium-hooks"; exit 1; }
cp -r "$here/droidian/initramfs" "$work/overlay"
chmod -R u=rwX,go=rX "$work/overlay"; chmod 755 "$work/overlay/scripts/local-bottom/spes-sdcard"
{
  cat "$work/stock/scripts/local-bottom/ORDER" 2>/dev/null || true
  printf '%s\n' '/scripts/local-bottom/spes-sdcard "$@"' '[ -e /conf/param.conf ] && . /conf/param.conf'
} >"$work/overlay/scripts/local-bottom/ORDER"
(cd "$work/overlay" && find . -mindepth 1 | LC_ALL=C sort | cpio -o -H newc -R 0:0 --quiet) >"$work/overlay.cpio"
cat "$work/initrd.cpio" "$work/overlay.cpio" | gzip -9n >"$work/ramdisk.gz"

# The mkbootimg of Ubuntu imports a GKI signing module it does not ship. This
# image is not signed, so an empty one is enough.
mkdir -p "$work/py/gki"; touch "$work/py/gki/__init__.py"
echo 'generate_gki_certificate = None' >"$work/py/gki/generate_gki_certificate.py"
export PYTHONPATH="$work/py"

# datapart selects the card. Without it the initramfs would use userdata.
# lsm leaves out bpf: next to AppArmor it makes every mount of a block device
# fail with ENOENT.
mkbootimg --header_version 3 --os_version 13.0.0 --os_patch_level 2023-01 \
  --kernel "$work/Image.gz-dtb" --ramdisk "$work/ramdisk.gz" \
  --cmdline "console=tty0 loop.max_part=7 datapart=/dev/mmcblk0p1 droidian.lvm.disable lsm=lockdown,yama,loadpin,safesetid,integrity,apparmor" \
  --output "$out/$name-sdcard-boot.img"
cp "$work/dtbo.img" "$out/$name-dtbo.img"

cp -r "$here/droidian/adaptation" "$work/adaptation"
plugins="$work/adaptation/rootfs/usr/lib/aarch64-linux-gnu/ofono/plugins"
mkdir -p "$plugins"
aarch64-linux-gnu-gcc -shared -fPIC -O2 -Wall -Wextra -Werror -fvisibility=hidden -nostdlib \
  -Wl,--build-id=none,-z,relro,-z,now,-z,max-page-size=4096 -s \
  -o "$plugins/spes-sim-names.so" "$here/droidian/ofono-sim-names/spes-sim-names.c"
(cd "$work/adaptation" && zip -qr -X "$out/adaptation-droidian-spes.zip" .)
(cd "$out" && sha256sum -- * >SHA256SUMS && ls -l && cat SHA256SUMS)
