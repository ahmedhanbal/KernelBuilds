# KernelBuilds

Builds and releases for the Redmi Note 11 (`spes` / `spesn`) kernels. The kernel source lives in private repositories; this repository holds the build pipeline and the downloads.

## Build a kernel

**Actions → Build kernel → Run workflow**, then choose:

| Input | Meaning |
|---|---|
| `repo` | Kernel repository |
| `branch` | A branch of that repository, or `all` for every non-experimental one |
| `variant` | `all`, `stock`, `ksu`, `ksun` or `ksun-susfs` |
| `ref` | Optional. Builds another branch or a full commit SHA using the chosen branch's settings |

A `-nf` branch is its base branch without the FT3418 touch changes. Combinations that do not exist are rejected in the first job, with the valid choices listed.

Each variant is uploaded as its own artifact: the recovery ZIP itself, ready for recovery or `adb sideload` without unpacking. Artifacts expire after 90 days.

ZIPs are named `<kernel>-<variant>-<date>-<commit>.zip`, where the variant is `base`, `su`, `suNext` or `susNext`. Branches that have an `-nf` counterpart add a suffix:

- `O`: supports spes devices with the original or a replaced LCD
- `N`: supports spes devices with the original (stock) LCD only
- `OF`: same as `O`, and guaranteed to work on Android 15 and below as well
- `NF`: same as `N`, and guaranteed to work on Android 15 and below as well

The branch, full commit, compiler, KernelSU source and version, and SUSFS version are in `build-info.json` and the `build.*` lines of `anykernel.sh` inside the ZIP, and in the release description.

## Release a build

1. Download the artifact from the build run and test it.
2. Copy the run ID from the run's URL.
3. **Actions → Promote build to release → Run workflow**, and paste the ID.

The tested files are published as they are, without a rebuild. Releases start as drafts, and an existing release is never overwritten.

## One-time setup

1. **Environment.** In Settings → Environments, create `kernel-source` and limit its deployment branches to `main`.
2. **Deploy keys.** Create one key pair per kernel repository. Add the public half to that repository (Settings → Deploy keys, without write access) and the private half to the `kernel-source` environment as a secret:

   | Kernel repository | Secret |
   |---|---|
   | `kernel_xiaomi_sm6225_spes` | `DEPLOY_KEY_SM6225_SPES` |
   | `kernel_xiaomi_spes` | `DEPLOY_KEY_XIAOMI_SPES` |

3. **Clang.** Nothing to do: the first build mirrors it as a `toolchain-clang-*` prerelease, and later builds reuse that. Do not delete that release.

## Change what gets built

`config/targets.json` defines every branch, its variants, defconfig, KernelSU source and Clang version. A new branch also needs a line in the `branch` list in `.github/workflows/build.yml`; the tests check that the two match:

```sh
python3 -m unittest discover tests
```

To change Clang, set `clang` and add the version to `clang_commits` with a commit of [Google's prebuilts](https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86) that contains it. Google removes old versions from its branches, so a branch name is not enough.

To pin KernelSU, set its `ref` to a full commit SHA. Every build records the commit it used.

## Keep the source private

This repository's logs and artifacts are public.

- Compiler output goes to a file on the runner. If a build fails, only the error messages are shown.
- Never cache or upload the kernel checkout, `out/` or ccache.
- Do not add `pull_request` or `pull_request_target` triggers to these workflows.
- When `ref` is a commit SHA, the checkout log shows that commit's subject line.
