#!/usr/bin/env python3
"""Turn downloaded build artifacts into GitHub Releases, one per kernel branch.

Usage: release.py <artifact-dir> [--variant NAME] [--notes TEXT] [--draft]
                  [--prerelease] [--dry-run]
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path


def fail(message):
    print(f"::error::{message}")
    sys.exit(1)


def load(root, variant):
    groups = defaultdict(list)
    for path in sorted(Path(root).rglob("build-info.json")):
        info = json.loads(path.read_text(encoding="utf-8"))
        if variant not in ("all", info["variant"]):
            continue
        package = path.parent / info["file"]
        if not package.is_file():
            fail(f"{info['file']} is missing from the artifact.")
        if hashlib.sha256(package.read_bytes()).hexdigest() != info["sha256"]:
            fail(f"{info['file']} does not match its recorded checksum.")
        groups[(info["repo"], info["branch"], info["commit"])].append((info, package))
    if not groups:
        fail(f"This run has no artifacts for variant '{variant}'.")
    return groups


def tag_for(info):
    return f"spes-{info['branch']}-{info['build_date'][:10].replace('-', '')}-{info['commit'][:7]}"


def notes_for(items, repository, extra):
    first = items[0][0]
    lines = [extra.strip(), ""] if extra.strip() else []
    if first["experimental"]:
        lines += ["> **Experimental branch.** Not part of the regularly tested set.", ""]
    lines += ["| | |", "|---|---|",
              f"| Kernel | `{first['kernel_version']}` |",
              f"| Source branch | `{first['repo']}` / `{first['branch']}` |",
              f"| Source commit | `{first['commit']}` |",
              f"| Commit date | {first['commit_date']} |",
              f"| Build date | {first['build_date']} |",
              f"| Android | {first['android_versions']} |",
              f"| Compiler | {first['clang'].split(' (https')[0]} |",
              f"| Build run | https://github.com/{repository}/actions/runs/{first['run_id']} |",
              "", "| Variant | File | KernelSU |", "|---|---|---|"]
    for info, _ in items:
        ksu = info["kernelsu"]
        source = f"[`{ksu['commit'][:10]}`]({ksu['url']}/commit/{ksu['commit']})" if ksu else "none"
        lines.append(f"| {info['variant']} | `{info['file']}` | {source} |")
    lines += ["", "**SHA-256**", "```"]
    lines += [f"{info['sha256']}  {info['file']}" for info, _ in items]
    return "\n".join(lines + ["```", ""])


def gh(*args):
    return subprocess.run(["gh", *args], check=True, text=True, capture_output=True).stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--variant", default="all")
    parser.add_argument("--notes", default="")
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--prerelease", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    groups = load(args.root, args.variant)
    plans = [(tag_for(items[0][0]), items) for items in groups.values()]
    if not args.dry_run:
        # Includes drafts, which have no git tag yet.
        existing = set(gh("api", "--paginate", f"repos/{args.repository}/releases",
                          "--jq", ".[].tag_name").split())
        clash = [tag for tag, _ in plans if tag in existing]
        if clash:
            fail(f"Release already exists: {', '.join(clash)}. Delete it first to replace it.")

    for tag, items in plans:
        info = items[0][0]
        notes = notes_for(items, args.repository, args.notes)
        title = f"{info['branch']} ({info['build_date'][:10]}, {info['commit'][:7]})"
        if args.dry_run:
            print(f"{tag}\n{title}\n\n{notes}")
            continue
        with tempfile.TemporaryDirectory() as temp:
            notes_file = Path(temp) / "notes.md"
            notes_file.write_text(notes, encoding="utf-8")
            assets = []
            for item, package in items:
                metadata = Path(temp) / f"{package.stem}.json"
                metadata.write_text(json.dumps(item, indent=2) + "\n", encoding="utf-8")
                assets += [str(package), str(metadata)]
            command = ["release", "create", tag, *assets, "--repo", args.repository,
                       "--title", title, "--notes-file", str(notes_file)]
            if args.draft:
                command.append("--draft")
            if args.prerelease or info["experimental"]:
                command.append("--prerelease")
            print(gh(*command).strip())


if __name__ == "__main__":
    main()
