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
    def test_dropdown_matches_config(self):
        text = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
        block = re.search(r"\n      branch:.*?options:\n((?:          - [^\n]*\n)+)", text, re.S).group(1)
        options = re.findall(r"- (\S+)", block)
        self.assertEqual(options, ["all"] + [b for r in CONFIG["repos"].values() for b in r["branches"]])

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
                for variant, spec in branch["variants"].items():
                    touch = ""
                    if name + "-nf" in repo["branches"]:
                        touch = "OF" if name.startswith("15") else "O"
                    elif name.endswith("-nf"):
                        touch = "NF" if name.startswith("15") else "N"
                    self.assertEqual(spec["label"], expected[variant] + touch, name)

    def test_clang_is_pinned(self):
        self.assertRegex(CONFIG["clang_commits"][CONFIG["clang"]], r"^[0-9a-f]{40}$")


class PlanTest(unittest.TestCase):
    def run_plan(self, *args):
        return plan.plan(CONFIG, *args)["include"]

    def test_single(self):
        item, = self.run_plan(SM, "15.0-perf-ksun-susfs", "all")
        self.assertEqual(item["variants"], "ksun-susfs ksun stock")
        self.assertEqual(item["ref"], "15.0-perf-ksun-susfs")

    def test_all_skips_experimental(self):
        names = [i["branch"] for i in self.run_plan(SP, "all", "all")]
        self.assertEqual(len(names), 12)
        self.assertNotIn("main", names)
        self.assertTrue(all("ksusfs" in i["branch"] for i in self.run_plan(SP, "all", "ksun-susfs")))

    def test_ref_override(self):
        self.assertEqual(self.run_plan(SM, "15.0-perf", "stock", "a" * 40)[0]["ref"], "a" * 40)

    def test_rejections(self):
        for args in [("x", "main", "all"), (SM, "13.0.0-perf", "all"), (SM, "15.0-perf", "ksu"),
                     (SM, "15.0-perf", "all", "a;b"), (SM, "15.0-perf", "all", "8dc4da8"),
                     (SM, "all", "all", "main"), (SP, "all", "ksu"), (SM, "15.0-perf", "all", "--x")]:
            with self.subTest(args), self.assertRaises(plan.PlanError):
                plan.plan(CONFIG, *args)


class ReleaseTest(unittest.TestCase):
    def make(self, root, variant, ksu=None, name=None):
        info = {"repo": SM, "branch": "15.0-perf", "variant": variant, "label": variant, "commit": "c" * 40,
                "commit_date": "2026-11-13T00:00:00Z", "kernel_version": "4.19.325", "kernel_release": "r",
                "kernelsu": ksu, "clang": "clang 22 (https://x)", "anykernel_commit": "d", "run_id": "7",
                "android_versions": "13.0-15.0", "build_date": "2026-12-22T01:02:03Z", "experimental": False,
                "file": f"{variant}.zip"}
        with zipfile.ZipFile(Path(root) / (name or f"{variant}.zip"), "w") as archive:
            archive.writestr("build-info.json", json.dumps(info))

    def test_grouping_tag_and_notes(self):
        with tempfile.TemporaryDirectory() as root:
            self.make(root, "stock")
            self.make(root, "ksun", ksu={"url": "https://k", "ref": "legacy", "commit": "e" * 40})
            items, = release.load(root, "all").values()
            self.assertEqual(release.tag_for(items[0][0]), "spes-15.0-perf-20261222-ccccccc")
            notes = release.notes_for(items, "o/r", "Hello")
            for text in ("Hello", "c" * 40, "actions/runs/7", "https://k/commit/", "4.19.325"):
                self.assertIn(text, notes)
            self.assertEqual(len(next(iter(release.load(root, "stock").values()))), 1)

    def test_downloads_versions_and_touch(self):
        ksu = {"url": "https://k", "commit": "e" * 40, "version": "v3.4.2-legacy (33000)"}
        base = {"branch": "16.0.0-perf-ksusfs", "commit": "c" * 40, "build_date": "2026-12-22T01:02:03Z"}
        items = [({**base, "variant": "ksun-susfs", "label": "susNextOF", "file": "a.zip",
                   "kernelsu": ksu, "susfs_version": "v2.3.0"}, None),
                 ({**base, "variant": "stock", "label": "base", "file": "b.zip", "kernelsu": None}, None)]
        text = "\n".join(release.download_lines(items, "o/r"))
        for part in ("KernelSU-Next v3.4.2-legacy (33000)", "| v2.3.0 |", "- **OF**: ",
                     "[b.zip](https://github.com/o/r/releases/download/spes-16.0.0-perf-ksusfs-20261222-ccccccc/b.zip) | None | None |"):
            self.assertIn(part, text)
        labels = {"baseO": "O", "suNextN": "N", "suNextNF": "NF", "suNext": None, "su": None, "susNext": None}
        for label, touch in labels.items():
            self.assertEqual(release.touch_for({"label": label}), touch)

    def test_renamed_and_empty(self):
        with tempfile.TemporaryDirectory() as root:
            self.make(root, "stock", name="other.zip")
            for variant in ("all", "ksu"):
                with self.assertRaises(SystemExit):
                    release.load(root, variant)


if __name__ == "__main__":
    unittest.main()
