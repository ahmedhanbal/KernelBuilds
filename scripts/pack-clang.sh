#!/usr/bin/env bash
# Repack an AOSP Clang archive with only the parts a kernel build needs.
# Usage: pack-clang.sh <version> <archive.tar.gz> <output-dir>
set -euo pipefail

version=$1
archive=$(realpath "$2")
mkdir -p "$3"
output=$(realpath "$3")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

tar -xzf "$archive" -C "$work" \
  --exclude='./android_libc++' --exclude='android_libc++' \
  --exclude='runtimes_ndk_cxx' --exclude='musl' --exclude='python3' \
  --exclude='bin/clang-check' --exclude='bin/clang-tidy*' --exclude='bin/clangd' \
  --exclude='bin/clang-scan-deps' --exclude='bin/lldb*' --exclude='bin/llvm-bolt' \
  --exclude='lib/liblldb*' --exclude='lib/*-windows-gnu' --exclude='lib/*-linux-musl*'

grep -q "${version#clang-}" "$work/AndroidVersion.txt" "$work/BUILD_INFO" 2>/dev/null || {
  echo "The archive does not look like Clang $version" >&2
  exit 1
}
"$work/bin/clang" --version | head -n 1

name="clang-$version.tar.zst"
tar -C "$work" -cf - . | zstd -q -T0 -10 -o "$output/$name" -f
(cd "$output" && sha256sum "$name" > "$name.sha256")
ls -lh "$output/$name"
