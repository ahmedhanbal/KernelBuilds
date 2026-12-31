"""Run with: python3 -m unittest discover tests"""
import json
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import plan  # noqa: E402
import release  # noqa: E402

CONFIG = json.loads((ROOT / "config/targets.json").read_text(encoding="utf-8"))
SM, SP = CONFIG["repos"]


class ConfigTest(unittest.TestCase):
    def test_dropdowns_match_config(self):
        for version, (repo, target) in zip(("15.0", "16.0"), CONFIG["repos"].items()):
            text = (ROOT / f".github/workflows/build-{version}.yml").read_text(encoding="utf-8")
            block = re.search(r"\n      branch:.*?options:\n((?:          - [^\n]*\n)+)", text, re.S).group(1)
            self.assertEqual(re.findall(r"- (\S+)", block), ["all", *target["branches"]])
            self.assertIn(f"      repo: {repo}\n", text)

    def test_released_branches_are_built(self):
        branches = [b for r in CONFIG["repos"].values() for b in r["branches"]]
        self.assertLessEqual(set(CONFIG["release"].values()), set(branches))

    def test_ksu_references_and_variants(self):
        for repo in CONFIG["repos"].values():
            for name, branch in repo["branches"].items():
                self.assertLessEqual(set(branch["variants"]), {"stock", "ksu", "ksun", "ksun-susfs"}, name)
                if set(branch["variants"]) != {"stock"}:
                    self.assertIn(branch["ksu"], CONFIG["ksu_sources"], name)

    def test_every_variant_has_an_upload_step(self):
        text = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
        most = max(len(b["variants"]) for r in CONFIG["repos"].values() for b in r["branches"].values())
        self.assertGreaterEqual(text.count("archive: false\n"), most)

    def test_labels(self):
        expected = {"stock": "base", "ksu": "su", "ksun": "suNext", "ksun-susfs": "susNext"}
        for repo in CONFIG["repos"].values():
            for name, branch in repo["branches"].items():
                if name.endswith("-droidian"):
                    self.assertEqual(branch["variants"], {"stock": {"label": "droidian"}}, name)
                    continue
                for variant, spec in branch["variants"].items():
                    touch = ""
                    if name + "-nf" in repo["branches"]:
                        touch = "OF" if name.startswith("15") else "O"
                    elif name.endswith("-nf"):
                        touch = "NF" if name.startswith("15") else "N"
                    elif "-perf" not in name:
                        # One build for every display, named after its branch.
                        touch = "-F" if name.startswith("15") else ""
                        self.assertEqual(name.split("-", 1)[1], spec["label"])
                    self.assertEqual(spec["label"], expected[variant] + touch, name)

    def test_clang_is_pinned(self):
        self.assertRegex(CONFIG["clang_commits"][CONFIG["clang"]], r"^[0-9a-f]{40}$")


class PlanTest(unittest.TestCase):
    def run_plan(self, *args):
        return plan.plan(CONFIG, *args)["include"]

    def test_single(self):
        item, = self.run_plan(SM, "15.0-perf-ksun")
        self.assertEqual(item["variants"], "ksun")
        self.assertEqual(item["ref"], "15.0-perf-ksun")

    def test_all(self):
        self.assertEqual([i["branch"] for i in self.run_plan(SP, "all")], list(CONFIG["repos"][SP]["branches"]))

    def test_ref_override(self):
        self.assertEqual(self.run_plan(SM, "15.0-perf", "a" * 40)[0]["ref"], "a" * 40)

    def test_rejections(self):
        for args in [("x", "main"), (SM, "16.0.0-perf"), (SP, "main"), (SM, "15.0-perf-ksun-susfs"),
                     (SM, "15.0-perf", "a;b"), (SM, "15.0-perf", "8dc4da8"),
                     (SM, "all", "main"), (SM, "15.0-perf", "--x")]:
            with self.subTest(args), self.assertRaises(plan.PlanError):
                plan.plan(CONFIG, *args)


class ReleaseTest(unittest.TestCase):
    wanted = CONFIG["release"]

    def make(self, root, label, date="2026-12-24T01:02:03Z", name=None, branch=None):
        ksu = {"url": "https://k", "commit": "e" * 40, "version": "v3.4.2 (33000)"} if "Next" in label else None
        file = f"hanbal-{label}-{date[11:13]}.zip"
        info = {"branch": branch or self.wanted[label], "variant": "ksun" if ksu else "stock", "label": label,
                "commit": "c" * 40, "kernel_version": "4.19.325", "kernelsu": ksu, "build_date": date, "file": file}
        with zipfile.ZipFile(Path(root) / (name or file), "w") as archive:
            archive.writestr("build-info.json", json.dumps(info))

    def test_release_list_matches_branches(self):
        for label, name in self.wanted.items():
            branch = next(r["branches"][name] for r in CONFIG["repos"].values() if name in r["branches"])
            self.assertIn(label, [v["label"] for v in branch["variants"].values()])

    def test_readme_links_match_release(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        links = re.findall(r"\[([\w-]+)\.zip\]\(https://github.com/ahmedhanbal/KernelBuilds/releases/latest/download/([\w-]+)\.zip\)", text)
        self.assertTrue(all(a == b for a, b in links))
        self.assertEqual(sorted(a for a, _ in links), sorted(self.wanted))
        self.assertIn(f"releases/latest/download/{release.MANAGER})", text)
        old, new = text.split("## Android 16 and above")
        for label, branch in self.wanted.items():
            part = old if branch.startswith("15.0-") else new
            self.assertIn(f"[{label}.zip]", part)

    def test_notes_and_newest_build(self):
        with tempfile.TemporaryDirectory() as root:
            for label in self.wanted:
                self.make(root, label)
            self.make(root, "base", date="2026-12-24T09:02:03Z")
            self.make(root, "baseO", branch="16.0.0-perf")
            items = release.load(root, self.wanted)
            self.assertEqual(list(items), list(self.wanted))
            self.assertEqual(items["base"][0]["build_date"][11:13], "09")
            self.assertEqual(release.tag_for(items), "spes-20261224-0902")
            notes = release.notes_for(items, "o/r", "Hello", "m.apk")
            self.assertEqual(release.manager_tag(items), "v3.4.2")
            for text in ("Hello", "| KernelSU-Next v3.4.2 (33000) | [suNext-F.zip](https://github.com/o/r/releases/download/spes-20261224-0902/suNext-F.zip) |"):
                self.assertIn(text, notes)

    def test_missing_and_renamed(self):
        with tempfile.TemporaryDirectory() as root:
            self.make(root, "base")
            with self.assertRaises(SystemExit):
                release.load(root, self.wanted)
            self.make(root, "suNext", name="other.zip")
            with self.assertRaises(SystemExit):
                release.load(root, self.wanted)


if __name__ == "__main__":
    unittest.main()
