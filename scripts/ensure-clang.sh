#!/usr/bin/env bash
# Make sure the Clang mirror release exists. Run inside a concurrency group.
# Usage: ensure-clang.sh <version>   (needs GH_TOKEN and GH_REPO)
set -euo pipefail

version=$1
tag="toolchain-clang-$version"
name="clang-$version.tar.zst"
here=$(cd "$(dirname "$0")" && pwd)

# The checksum is uploaded last, so its presence means the mirror is complete.
if gh release view "$tag" --json assets --jq '.assets[].name' 2>/dev/null | grep -qx "$name.sha256"; then
  echo "Clang $version is already mirrored."
  exit 0
fi

# Google deletes old versions from its branches, so download from a fixed commit.
commit=$(jq -r --arg v "$version" '.clang_commits[$v] // empty' "$here/../config/targets.json")
[ -n "$commit" ] || { echo "::error::Add a commit for Clang $version to clang_commits in config/targets.json"; exit 1; }

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
echo "Clang $version is not mirrored yet. Downloading it from Google."
curl -fL --no-progress-meter --retry 3 --retry-all-errors -o "$work/clang.tar.gz" \
  "https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86/+archive/$commit/clang-$version.tar.gz"
bash "$here/pack-clang.sh" "$version" "$work/clang.tar.gz" "$work/out"

gh release view "$tag" >/dev/null 2>&1 || gh release create "$tag" --prerelease --latest=false \
  --title "Clang $version (build toolchain)" \
  --notes "AOSP Clang $version, trimmed for kernel builds. Used by the build workflow; not a kernel release."
gh release upload "$tag" "$work/out/$name" --clobber
gh release upload "$tag" "$work/out/$name.sha256" --clobber
