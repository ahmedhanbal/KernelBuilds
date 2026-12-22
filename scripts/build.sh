#!/usr/bin/env bash
# Build and package the variants of one kernel branch.
#
# Environment:
#   REPO, BRANCH   entry in config/targets.json
#   VARIANTS       space-separated variant names
#   SRC            kernel checkout (disposable: local changes are discarded)
#   CLANG_DIR      extracted Clang
#   DIST           output directory, one subdirectory per variant
#   WORK           scratch directory (private: holds the full compiler logs)
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
config="$here/../config/targets.json"
mkdir -p "$DIST" "$WORK"
SRC=$(realpath "$SRC"); DIST=$(realpath "$DIST"); WORK=$(realpath "$WORK")
CLANG_DIR=$(realpath "$CLANG_DIR")

target=$(jq -e --arg r "$REPO" --arg b "$BRANCH" '.repos[$r].branches[$b]' "$config")
get() { jq -r "$1 // empty" <<<"$target"; }

export PATH="$CLANG_DIR/bin:$PATH"
export ARCH=arm64 SUBARCH=arm64 CC=clang LD=ld.lld LLVM=1 LLVM_IAS=1
export CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_ARM32=arm-linux-gnueabi-
export KBUILD_BUILD_USER=ahmed KBUILD_BUILD_HOST=AAZ-PC

# Compiler output can quote private source, so it goes to a file. Only the
# error messages themselves are printed when a step fails.
run_logged() {
  local log=$1; shift
  if ! "$@" >>"$log" 2>&1; then
    echo "::error::Build step failed: ${*:1:3}"
    grep -E '(error:|ERROR:|Error [0-9]+$|undefined (symbol|reference)|No such file|No space left|Killed|Bus error)' "$log" | cut -c1-240 | head -n 40 || true
    return 1
  fi
}

# Last value a KernelSU Kbuild printed for "-- <name>: <value>".
logged() { sed -n "s/^-- $1: *//p" "$log" | tail -n 1 | tr -d ' "'; }

# --- KernelSU source -------------------------------------------------------
ksu_json=null
ksu=$(get .ksu)
if [ -n "$ksu" ]; then
  source_json=$(jq -e --arg k "$ksu" '.ksu_sources[$k]' "$config")
  url=$(jq -r .url <<<"$source_json"); ref=$(jq -r .ref <<<"$source_json")
  dir="$SRC/$(jq -r .dir <<<"$source_json")"
  echo "KernelSU: $url ($ref)"
  rm -rf "$dir"
  # Full history: KernelSU derives its version number from the commit count.
  git init -q "$dir"
  git -C "$dir" remote add origin "$url"
  git -C "$dir" fetch -q --tags origin "$ref"
  git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
  if [ "$(jq -r '.legacy_tag // false' <<<"$source_json")" = true ]; then
    latest=$(git -C "$dir" tag -l 'v[0-9]*' --sort=-version:refname | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sed -n 1p || true)
    [ -n "$latest" ] || { echo "::error::No vX.Y.Z tag found in $url"; exit 1; }
    git -C "$dir" tag "$latest-legacy" HEAD
    echo "KernelSU version tag: $latest-legacy"
  fi
  ksu_json=$(jq -n --arg u "$url" --arg r "$ref" --arg c "$(git -C "$dir" rev-parse HEAD)" '{url: $u, ref: $r, commit: $c}')
  [ -e "$SRC/drivers/kernelsu/Kconfig" ] || { echo "::error::drivers/kernelsu does not point to $dir"; exit 1; }
fi

# --- AnyKernel template ----------------------------------------------------
template="$WORK/anykernel"
rm -rf "$template"
git clone -q --depth=1 "$(jq -r .anykernel "$config")" "$template"
anykernel_commit=$(git -C "$template" rev-parse HEAD)
rm -rf "$template/.git"

commit=$(git -C "$SRC" rev-parse HEAD)
commit_date=$(git -C "$SRC" log -1 --format=%cI)
kernel_version=$(make -s -C "$SRC" kernelversion)
clang_version=$(clang --version | sed -n 1p)
name=$(get .name)
mapfile -t defconfig < <(jq -r '.defconfig[]' <<<"$target")

# Variants share out/, so only the files that change are rebuilt.
for variant in $VARIANTS; do
  spec=$(jq -e --arg v "$variant" '.variants[$v]' <<<"$target")
  label=$(jq -r .label <<<"$spec")
  log="$WORK/$label.log"
  : >"$log"
  echo "::group::$BRANCH: $variant ($label)"
  start=$SECONDS

  cd "$SRC"
  # KernelSU's Kbuild patches tracked kernel files while it compiles.
  git reset -q --hard HEAD
  run_logged "$log" make O=out "${defconfig[@]}"
  while read -r flag option; do
    [ -z "$option" ] || scripts/config --file out/.config "$flag" "$option"
  done < <(jq -r '(.enable // [] | .[] | "-e " + .), (.disable // [] | .[] | "-d " + .)' <<<"$spec")
  run_logged "$log" make O=out olddefconfig

  # Kconfig silently drops options it cannot satisfy. Never ship a kernel whose
  # KernelSU or SUSFS state does not match its label.
  for option in KSU KSU_SUSFS; do
    want=n
    if jq -e --arg o "$option" '(.enable // []) | index($o) != null' <<<"$spec" >/dev/null; then want=y; fi
    if [ "$option" = KSU ] && [ "$variant" != stock ]; then want=y; fi
    have=n
    if grep -qx "CONFIG_$option=y" out/.config; then have=y; fi
    [ "$want" = "$have" ] || { echo "::error::CONFIG_$option is $have but '$variant' needs $want"; exit 1; }
  done

  run_logged "$log" make -j"$(nproc)" O=out LOCALVERSION="-$label" Image.gz-dtb dtbo.img

  # Versions as compiled in. KernelSU without a printed tag falls back to the
  # nearest tag of its source and the version code set in its Kbuild.
  ksu_info=null ksu_version='' susfs_version=''
  if [ "$variant" != stock ]; then
    ksu_version=$(logged 'KernelSU-Next tag')
    [ -n "$ksu_version" ] || ksu_version=$(git -C "$dir" describe --tags --abbrev=0 2>/dev/null || true)
    ksu_code=$(logged 'KernelSU-Next version')
    [ -n "$ksu_code" ] || ksu_code=$(sed -n 's/.*-DKSU_VERSION=\([0-9][0-9]*\).*/\1/p' "$dir/kernel/Kbuild" | sed -n 1p)
    [ -z "$ksu_code" ] || ksu_version="${ksu_version:+$ksu_version }($ksu_code)"
    [ -n "$ksu_version" ] || echo "::warning::No KernelSU version found for $label"
    ksu_info=$(jq --arg v "$ksu_version" '. + {version: $v}' <<<"$ksu_json")
  fi
  if [ "$variant" = ksun-susfs ]; then
    susfs_version=$(logged SUSFS_VERSION)
    [ -n "$susfs_version" ] || echo "::warning::No SUSFS version found for $label"
  fi

  # --- Package ---
  build_date=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  package="$WORK/package-$label"
  rm -rf "$package"
  cp -r "$template" "$package"
  cp out/arch/arm64/boot/Image.gz-dtb out/arch/arm64/boot/dtbo.img "$package/"
  sed -i "s/^kernel.string=.*/kernel.string=$name-$label/" "$package/anykernel.sh"
  android_versions=$(sed -n 's/^supported.versions=//p' "$package/anykernel.sh")
  warn_above=$(get .warn_above)
  if [ -n "$warn_above" ]; then
    sed -i "/^\. tools\/ak3-core.sh/r $here/version-warning.sh" "$package/anykernel.sh"
    grep -q '^warn_above=' "$package/anykernel.sh" || { echo "::error::Could not add the Android version warning"; exit 1; }
    android_versions+=" (installer warns above Android $warn_above)"
  fi

  # Everything the short file name leaves out. AnyKernel ignores these keys.
  {
    echo "build.repo=$REPO"
    echo "build.branch=$BRANCH"
    echo "build.commit=$commit"
    echo "build.commit_date=$commit_date"
    echo "build.date=$build_date"
    echo "build.variant=$variant"
    [ -z "$warn_above" ] || echo "build.warn_above=$warn_above"
    echo "build.kernel=$(cat out/include/config/kernel.release)"
    echo "build.clang=${clang_version%% (http*}"
    if [ "$variant" != stock ]; then
      echo "build.kernelsu=$(jq -r '"\(.url) \(.ref) \(.commit)"' <<<"$ksu_json")"
      echo "build.kernelsu_version=$ksu_version"
    fi
    [ -z "$susfs_version" ] || echo "build.susfs_version=$susfs_version"
  } | tr -d "'" >"$WORK/build-properties"
  sed -i "/^message.word=/r $WORK/build-properties" "$package/anykernel.sh"
  grep -qx "build.commit=$commit" "$package/anykernel.sh" || { echo "::error::Could not add build details to anykernel.sh"; exit 1; }

  dist="$DIST/$label"
  rm -rf "$dist"; mkdir -p "$dist"
  file="$name-$label-$(TZ=Asia/Karachi date +%Y%m%d-%H%M)-${commit:0:7}.zip"
  (cd "$package" && zip -qr9 "$dist/$file" .)
  (cd "$dist" && sha256sum "$file" >"$file.sha256")

  jq -n \
    --arg repo "$REPO" --arg branch "$BRANCH" --arg variant "$variant" --arg label "$label" \
    --arg commit "$commit" --arg commit_date "$commit_date" --arg version "$kernel_version" \
    --arg release "$(cat out/include/config/kernel.release)" --arg clang "$clang_version" \
    --arg anykernel "$anykernel_commit" --arg date "$build_date" \
    --arg android "$android_versions" \
    --arg run "${GITHUB_RUN_ID:-local}" --arg file "$file" \
    --arg sha256 "$(cut -d' ' -f1 "$dist/$file.sha256")" \
    --arg susfs "$susfs_version" --argjson ksu "$ksu_info" --argjson experimental "$(jq '.experimental // false' <<<"$target")" \
    '{repo: $repo, branch: $branch, variant: $variant, label: $label, commit: $commit,
      commit_date: $commit_date, kernel_version: $version, kernel_release: $release,
      kernelsu: $ksu, susfs_version: $susfs, clang: $clang,
      anykernel_commit: $anykernel, android_versions: $android, build_date: $date,
      run_id: $run, experimental: $experimental, file: $file, sha256: $sha256}' \
    >"$dist/build-info.json"
  echo "Built $file in $((SECONDS - start))s"
  echo "::endgroup::"
done
