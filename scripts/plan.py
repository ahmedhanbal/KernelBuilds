#!/usr/bin/env python3
"""Validate the workflow inputs and print the build matrix.

Reads REPO, BRANCH, VARIANT and REF from the environment. Writes `matrix` and
`clang` to $GITHUB_OUTPUT when it is set, otherwise to stdout.
"""
import json
import os
import re
import sys
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config" / "targets.json"


class PlanError(Exception):
    pass


def plan(config, repo, branch, variant, ref=""):
    if repo not in config["repos"]:
        raise PlanError(f"Unknown repository '{repo}'. Choose from: {', '.join(config['repos'])}")
    target = config["repos"][repo]
    branches = target["branches"]

    if branch == "all":
        if ref:
            raise PlanError("'ref' needs one specific branch, not 'all'.")
        names = [n for n, b in branches.items()
                 if not b.get("experimental") and (variant == "all" or variant in b["variants"])]
        if not names:
            raise PlanError(f"No branch of {repo} has the variant '{variant}'.")
    elif branch in branches:
        names = [branch]
    else:
        raise PlanError(f"'{branch}' is not a branch of {repo}. Choose from: {', '.join(branches)}")

    if ref and (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", ref) or ".." in ref):
        raise PlanError(f"'{ref}' is not a valid branch name or full commit SHA.")
    if re.fullmatch(r"[0-9a-f]{7,39}", ref):
        raise PlanError("Use the full 40-character commit SHA in 'ref'.")

    include = []
    for name in names:
        available = list(branches[name]["variants"])
        if variant != "all" and variant not in available:
            raise PlanError(f"{name} has no '{variant}' variant. Choose from: all, {', '.join(available)}")
        include.append({
            "repo": repo,
            "branch": name,
            "ref": ref or name,
            "variants": " ".join(available if variant == "all" else [variant]),
            "key_secret": target["key_secret"],
        })
    return {"include": include}


def main():
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    env = {k: os.environ.get(k, "").strip() for k in ("REPO", "BRANCH", "VARIANT", "REF")}
    try:
        matrix = plan(config, env["REPO"], env["BRANCH"], env["VARIANT"] or "all", env["REF"])
    except PlanError as error:
        print(f"::error::{error}")
        return 1
    lines = f"matrix={json.dumps(matrix)}\nclang={config['clang']}\n"
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(lines)
    for item in matrix["include"]:
        print(f"{item['repo']} {item['ref']}: {item['variants']}")
    if not output:
        print(lines, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
