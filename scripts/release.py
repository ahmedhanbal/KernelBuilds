#!/usr/bin/env python3
"""Publish one GitHub Release holding every kernel listed in targets.json.

Usage: release.py <zip-dir> --repository OWNER/NAME [--notes TEXT] [--draft] [--dry-run]

Files are published as <label>.zip, so releases/latest/download/<label>.zip
always points to the newest one. That only works if no release misses a label.
The official KernelSU-Next manager for the kernels' version is added as well.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config" / "targets.json"
ANDROID = {"15.0": "Android 15 and below", "16.0.0": "Android 16 and above"}
DISPLAY = {"N": "Original", "O": "Replaced LCD (also works with original)"}

MANAGER = "KernelSU-Next-manager.apk"
MANAGER_REPO = "KernelSU-Next/KernelSU-Next"


def fail(message):
    print(f"::error::{message}")
    sys.exit(1)


def load(root, wanted):
    """Return {label: (info, path)}, using the newest build of each label."""
    found = {}
    for package in sorted(Path(root).rglob("*.zip")):
        try:
            with zipfile.ZipFile(package) as archive:
                info = json.loads(archive.read("build-info.json"))
        except (KeyError, zipfile.BadZipFile):
            fail(f"{package.name} is not a kernel ZIP from this pipeline.")
        if info["file"] != package.name:
            fail(f"{package.name} was built as {info['file']}.")
        label = info["label"]
        if wanted.get(label) != info["branch"]:
            print(f"Skipping {package.name}: not part of the release list.")
            continue
        info["sha256"] = hashlib.sha256(package.read_bytes()).hexdigest()
        if label not in found or info["build_date"] > found[label][0]["build_date"]:
            found[label] = (info, package)
    missing = [label for label in wanted if label not in found]
    if missing:
        fail(f"These runs have no build of: {', '.join(missing)}")
    return {label: found[label] for label in wanted}


def newest(items):
    return max(info["build_date"] for info, _ in items.values())


def tag_for(items):
    return "spes-" + newest(items)[:16].replace("-", "").replace("T", "-").replace(":", "")


def root_for(info):
    ksu = info["kernelsu"]
    if not ksu:
        return "None"
    name = "KernelSU" if info["variant"] == "ksu" else "KernelSU-Next"
    text = f"{name} {ksu.get('version') or ''}".strip()
    if info.get("susfs_version"):
        text += f" + SUSFS {info['susfs_version']}"
    return text


def manager_tag(items):
    """Official KernelSU-Next release that the newest rooted kernel is based on."""
    rooted = [info for info, _ in items.values() if info["kernelsu"]]
    version = max(rooted, key=lambda info: info["build_date"])["kernelsu"].get("version", "")
    match = re.match(r"v\d+\.\d+\.\d+", version)
    if not match:
        fail(f"Cannot tell the KernelSU-Next release from version '{version}'.")
    return match.group(0)


def download_manager(tag, folder):
    subprocess.run(["gh", "release", "download", tag, "--repo", MANAGER_REPO, "--pattern",
                    "KernelSU_Next_*spoofed*-release.apk", "--dir", str(folder)], check=True)
    files = list(Path(folder).glob("*.apk"))
    if len(files) != 1:
        fail(f"Expected one spoofed manager in {MANAGER_REPO} {tag}, found {len(files)}.")
    return files[0]


def notes_for(items, repository, extra, manager):
    base = f"https://github.com/{repository}/releases/download/{tag_for(items)}"
    lines = [extra.strip(), ""] if extra.strip() else []
    lines += ["Click a file to download it, then flash it in recovery. Do not unpack it.", "",
              f"For KernelSU-Next, also install the manager app: [{MANAGER}]({base}/{MANAGER}) ({manager})"]
    for prefix, android in ANDROID.items():
        rows = [(label, info) for label, (info, _) in items.items()
                if info["branch"].startswith(prefix + "-")]
        if not rows:
            continue
        lines += ["", f"## {android}", "", "| Display | Root | Download |", "|---|---|---|"]
        for label, info in rows:
            display = DISPLAY["N" if info["branch"].endswith("-nf") else "O"]
            lines.append(f"| {display} | {root_for(info)} | [{label}.zip]({base}/{label}.zip) |")
    lines += ["", "<details><summary>Build details</summary>", "",
              "| File | Kernel | Branch | Commit | Built | SHA-256 |", "|---|---|---|---|---|---|"]
    for label, (info, _) in items.items():
        lines.append(f"| {label}.zip | {info['kernel_version']} | {info['branch']} | `{info['commit'][:7]}` "
                     f"| {info['build_date'][:10]} | `{info['sha256']}` |")
    return "\n".join(lines + ["", "</details>", ""])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--notes", default="")
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    items = load(args.root, json.loads(CONFIG.read_text(encoding="utf-8"))["release"])
    tag = tag_for(items)
    title = f"spes kernels {newest(items)[:10]}"
    with tempfile.TemporaryDirectory() as temp:
        apk = download_manager(manager_tag(items), temp)
        notes = notes_for(items, args.repository, args.notes, apk.name)
        if args.dry_run:
            print(f"{tag}\n{title}\n\n{notes}")
            return
        notes_file = Path(temp) / "notes.md"
        notes_file.write_text(notes, encoding="utf-8")
        assets = [apk.rename(Path(temp) / MANAGER)]
        for label, (_, package) in items.items():
            assets.append(shutil.copy(package, Path(temp) / f"{label}.zip"))
        # Fails if the tag already has a release.
        command = ["gh", "release", "create", tag, *map(str, assets), "--repo", args.repository,
                   "--title", title, "--notes-file", str(notes_file)]
        command.append("--draft" if args.draft else "--latest")
        subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
