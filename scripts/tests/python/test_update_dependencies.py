import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _paths

SPEC = importlib.util.spec_from_file_location(
    "update_dependencies",
    _paths.TOOLS_DIR / "update-dependencies.py",
)
updater = importlib.util.module_from_spec(SPEC) if SPEC else None
assert SPEC is not None and SPEC.loader is not None and updater is not None
SPEC.loader.exec_module(updater)


class UpdateDependenciesTests(unittest.TestCase):
    def test_update_dev_tools_bumps_pinned_versions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            req = root / "pyproject.toml"
            req.write_text('[dependency-groups]\ndev = [\n  "ruff==0.1.0",\n  "mypy==1.0.0",\n]\n', encoding="utf-8")
            with mock.patch.object(updater, "ROOT", root):
                changed = updater.update_dev_tools({"ruff": "0.2.0", "mypy": "1.0.0"})
            self.assertEqual(changed, ["dev-tool ruff 0.1.0 -> 0.2.0"])
            self.assertEqual(req.read_text(encoding="utf-8"), '[dependency-groups]\ndev = [\n  "ruff==0.2.0",\n  "mypy==1.0.0",\n]\n')

    def test_update_dev_tools_requires_pinned_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pyproject.toml").write_text('dev = ["ruff==0.1.0"]\n', encoding="utf-8")
            with mock.patch.object(updater, "ROOT", root), self.assertRaisesRegex(RuntimeError, "mypy"):
                updater.update_dev_tools({"ruff": "0.1.0", "mypy": "1.0.0"})
    def test_action_lookup_failure_keeps_files_unwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            common = root / "scripts/lib/common.sh"
            common.parent.mkdir(parents=True)
            original_common = 'SING_BOX_VERSION="1.0.0"\nMIHOMO_VERSION="2.0.0"\n'
            common.write_text(original_common, encoding="utf-8")
            workflow = root / "build.yml"
            original_workflow = (
                "uses: actions/checkout@aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa # v7.0.0\n"
            )
            workflow.write_text(original_workflow, encoding="utf-8")

            with mock.patch.object(updater, "ROOT", root), \
                mock.patch.object(updater, "ACTION_FILES", [workflow]), \
                mock.patch.object(updater, "latest_release", return_value="9.9.9"), \
                mock.patch.object(updater, "latest_pypi_version", return_value="9.9.9"), \
                mock.patch.object(
                    updater,
                    "latest_tag_in_major",
                    side_effect=RuntimeError("lookup failed"),
                ), self.assertRaisesRegex(RuntimeError, "lookup failed"):
                updater.main()

            self.assertEqual(original_common, common.read_text(encoding="utf-8"))
            self.assertEqual(original_workflow, workflow.read_text(encoding="utf-8"))

    def test_action_pins_update_only_after_every_lookup(self):
        with tempfile.TemporaryDirectory() as temp:
            workflow = Path(temp) / "build.yml"
            workflow.write_text(
                "uses: actions/checkout@aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa # v7.0.0\n"
                "uses: actions/cache@bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb # v6.0.0\n",
                encoding="utf-8",
            )
            resolved = {
                "actions/checkout": ("v7.0.1", "c" * 40),
                "actions/cache": ("v6.1.0", "d" * 40),
            }

            with mock.patch.object(updater, "ACTION_FILES", [workflow]), \
                mock.patch.object(updater, "TRACKED_ACTIONS", {"actions/checkout": 7, "actions/cache": 6}), \
                mock.patch.object(
                    updater,
                    "latest_tag_in_major",
                    side_effect=lambda repo, major: resolved[repo],
                ):
                changed = updater.update_actions()

            text = workflow.read_text(encoding="utf-8")
            self.assertIn(f"uses: actions/checkout@{'c' * 40} # v7.0.1", text)
            self.assertIn(f"uses: actions/cache@{'d' * 40} # v6.1.0", text)
            self.assertEqual(
                ["action actions/checkout -> v7.0.1", "action actions/cache -> v6.1.0"],
                changed,
            )

    def test_workflow_pin_is_refused_and_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workflow = root / ".github/workflows/build.yml"
            action = root / ".github/actions/setup/action.yml"
            workflow.parent.mkdir(parents=True)
            action.parent.mkdir(parents=True)
            original_workflow = (
                "uses: actions/checkout@aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa # v7.0.0\n"
            )
            original_action = (
                "uses: actions/cache@bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb # v6.0.0\n"
            )
            workflow.write_text(original_workflow, encoding="utf-8")
            action.write_text(original_action, encoding="utf-8")

            with mock.patch.object(updater, "ACTION_FILES", [workflow, action]), \
                mock.patch.object(
                    updater,
                    "TRACKED_ACTIONS",
                    {"actions/checkout": 7, "actions/cache": 6},
                ), \
                mock.patch.object(
                    updater,
                    "latest_tag_in_major",
                    side_effect=lambda repo, major: {
                        "actions/checkout": ("v7.0.1", "c" * 40),
                        "actions/cache": ("v6.1.0", "d" * 40),
                    }[repo],
                ), self.assertRaisesRegex(RuntimeError, "workflow file"):
                updater.update_actions()

            # One blocked file must not leave the other action half-updated.
            self.assertEqual(original_workflow, workflow.read_text(encoding="utf-8"))
            self.assertEqual(original_action, action.read_text(encoding="utf-8"))

    def test_workflow_pin_allowed_with_workflow_token(self):
        with tempfile.TemporaryDirectory() as temp:
            workflow = Path(temp) / ".github/workflows/build.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text("uses: actions/checkout@" + "a" * 40 + " # v7.0.0\n", encoding="utf-8")
            with mock.patch.object(updater, "ACTION_FILES", [workflow]), \
                mock.patch.dict(updater.os.environ, {updater.ALLOW_WORKFLOW_UPDATES_ENV: "1"}):
                changed = updater.update_actions(resolved={"actions/checkout": ("v8.0.0", "c" * 40)})
            self.assertEqual(changed, ["action actions/checkout -> v8.0.0"])
            self.assertIn(f"actions/checkout@{'c' * 40} # v8.0.0", workflow.read_text(encoding="utf-8"))

    def test_latest_tag_follows_new_major_when_unpinned(self):
        ls_remote = "\n".join([
            f"{'1' * 40}\trefs/tags/v7.2.0",
            f"{'2' * 40}\trefs/tags/v8.0.1",
            f"{'3' * 40}\trefs/tags/v8.0.1^{{}}",
            f"{'4' * 40}\trefs/tags/v10.0.0-beta",
        ])
        fake = mock.Mock(stdout=ls_remote)
        with mock.patch.object(updater.subprocess, "run", return_value=fake):
            self.assertEqual(updater.latest_tag_in_major("actions/x", None), ("v8.0.1", "3" * 40))
            self.assertEqual(updater.latest_tag_in_major("actions/x", 7), ("v7.2.0", "1" * 40))

    def _sample_common_with_digests(self) -> str:
        return (
            'SING_BOX_VERSION="1.14.9"\n'
            f'SING_BOX_SHA256_LINUX_AMD64="{"0" * 64}"\n'
            f'SING_BOX_SHA256_LINUX_ARM64="{"1" * 64}"\n'
            f'SING_BOX_SHA256_DARWIN_AMD64="{"2" * 64}"\n'
            f'SING_BOX_SHA256_DARWIN_ARM64="{"3" * 64}"\n'
            'MIHOMO_VERSION="1.19.35"\n'
            f'MIHOMO_SHA256_LINUX_AMD64="{"4" * 64}"\n'
            f'MIHOMO_SHA256_LINUX_ARM64="{"5" * 64}"\n'
            f'MIHOMO_SHA256_DARWIN_AMD64="{"6" * 64}"\n'
            f'MIHOMO_SHA256_DARWIN_ARM64="{"7" * 64}"\n'
        )

    def test_update_compilers_updates_versions_and_sha256_digests(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            common = root / "scripts/lib/common.sh"
            common.parent.mkdir(parents=True)
            common.write_text(self._sample_common_with_digests(), encoding="utf-8")

            resolved = {
                "SagerNet/sing-box": "1.15.0",
                "MetaCubeX/mihomo": "1.20.0",
            }
            digests = {
                "SagerNet/sing-box": {
                    "sing-box-1.15.0-linux-amd64.tar.gz": "a" * 64,
                    "sing-box-1.15.0-linux-arm64.tar.gz": "b" * 64,
                    "sing-box-1.15.0-darwin-amd64.tar.gz": "c" * 64,
                    "sing-box-1.15.0-darwin-arm64.tar.gz": "d" * 64,
                },
                "MetaCubeX/mihomo": {
                    "mihomo-linux-amd64-compatible-v1.20.0.gz": "e" * 64,
                    "mihomo-linux-arm64-v1.20.0.gz": "f" * 64,
                    "mihomo-darwin-amd64-compatible-v1.20.0.gz": "8" * 64,
                    "mihomo-darwin-arm64-v1.20.0.gz": "9" * 64,
                },
            }

            with mock.patch.object(updater, "ROOT", root):
                changed = updater.update_compilers(resolved=resolved, digests=digests)

            updated = common.read_text(encoding="utf-8")
            self.assertIn('SING_BOX_VERSION="1.15.0"', updated)
            self.assertIn(f'SING_BOX_SHA256_LINUX_AMD64="{"a" * 64}"', updated)
            self.assertIn(f'SING_BOX_SHA256_LINUX_ARM64="{"b" * 64}"', updated)
            self.assertIn(f'SING_BOX_SHA256_DARWIN_AMD64="{"c" * 64}"', updated)
            self.assertIn(f'SING_BOX_SHA256_DARWIN_ARM64="{"d" * 64}"', updated)
            self.assertIn('MIHOMO_VERSION="1.20.0"', updated)
            self.assertIn(f'MIHOMO_SHA256_LINUX_AMD64="{"e" * 64}"', updated)
            self.assertIn(f'MIHOMO_SHA256_LINUX_ARM64="{"f" * 64}"', updated)
            self.assertIn(f'MIHOMO_SHA256_DARWIN_AMD64="{"8" * 64}"', updated)
            self.assertIn(f'MIHOMO_SHA256_DARWIN_ARM64="{"9" * 64}"', updated)
            self.assertIn("compiler sing-box 1.14.9 -> 1.15.0", changed)
            self.assertIn("compiler mihomo 1.19.35 -> 1.20.0", changed)
            self.assertEqual(10, len(changed))

    def test_update_compilers_missing_digest_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            common = root / "scripts/lib/common.sh"
            common.parent.mkdir(parents=True)
            original = self._sample_common_with_digests()
            common.write_text(original, encoding="utf-8")

            resolved = {
                "SagerNet/sing-box": "1.15.0",
                "MetaCubeX/mihomo": "1.20.0",
            }
            digests = {
                "SagerNet/sing-box": {
                    "sing-box-1.15.0-linux-amd64.tar.gz": "a" * 64,
                    "sing-box-1.15.0-linux-arm64.tar.gz": "b" * 64,
                    "sing-box-1.15.0-darwin-amd64.tar.gz": "c" * 64,
                    "sing-box-1.15.0-darwin-arm64.tar.gz": "d" * 64,
                },
                "MetaCubeX/mihomo": {
                    "mihomo-linux-amd64-compatible-v1.20.0.gz": "e" * 64,
                    "mihomo-linux-arm64-v1.20.0.gz": "f" * 64,
                    "mihomo-darwin-amd64-compatible-v1.20.0.gz": "8" * 64,
                    # darwin-arm64 intentionally missing
                },
            }

            with mock.patch.object(updater, "ROOT", root), self.assertRaisesRegex(RuntimeError, "mihomo-darwin-arm64-v1.20.0.gz"):
                updater.update_compilers(resolved=resolved, digests=digests)

            self.assertEqual(original, common.read_text(encoding="utf-8"))

    def test_update_compilers_malformed_digest_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            common = root / "scripts/lib/common.sh"
            common.parent.mkdir(parents=True)
            original = self._sample_common_with_digests()
            common.write_text(original, encoding="utf-8")

            resolved = {
                "SagerNet/sing-box": "1.15.0",
                "MetaCubeX/mihomo": "1.20.0",
            }
            digests = {
                "SagerNet/sing-box": {
                    "sing-box-1.15.0-linux-amd64.tar.gz": "not-a-valid-sha256",
                    "sing-box-1.15.0-linux-arm64.tar.gz": "b" * 64,
                    "sing-box-1.15.0-darwin-amd64.tar.gz": "c" * 64,
                    "sing-box-1.15.0-darwin-arm64.tar.gz": "d" * 64,
                },
                "MetaCubeX/mihomo": {
                    "mihomo-linux-amd64-compatible-v1.20.0.gz": "e" * 64,
                    "mihomo-linux-arm64-v1.20.0.gz": "f" * 64,
                    "mihomo-darwin-amd64-compatible-v1.20.0.gz": "8" * 64,
                    "mihomo-darwin-arm64-v1.20.0.gz": "9" * 64,
                },
            }

            with mock.patch.object(updater, "ROOT", root), self.assertRaisesRegex(RuntimeError, "SHA-256"):
                updater.update_compilers(resolved=resolved, digests=digests)

            self.assertEqual(original, common.read_text(encoding="utf-8"))

    def test_latest_release_populates_release_assets_cache(self):
        payload = {
            "tag_name": "v1.15.0",
            "assets": [
                {
                    "name": "sing-box-1.15.0-linux-amd64.tar.gz",
                    "digest": f"sha256:{'a' * 64}",
                },
                {
                    "name": "checksums.txt",
                    "digest": None,
                },
                {
                    "name": "other.bin",
                    "digest": "sha512:deadbeef",
                },
            ],
        }
        fake_resp = io.BytesIO(json.dumps(payload).encode("utf-8"))

        with mock.patch.dict(updater._RELEASE_ASSETS, {}, clear=True), \
            mock.patch.object(updater.urllib.request, "urlopen", return_value=fake_resp):
            version = updater.latest_release("SagerNet/sing-box")
            self.assertEqual("1.15.0", version)
            self.assertEqual(
                {"sing-box-1.15.0-linux-amd64.tar.gz": "a" * 64},
                updater._RELEASE_ASSETS["SagerNet/sing-box"],
            )

    def test_latest_tag_in_major_prefers_peeled_commit_sha(self):
        ls_remote_output = (
            f"{'1' * 40}\trefs/tags/v7.0.0\n"
            f"{'2' * 40}\trefs/tags/v7.0.1\n"
            f"{'3' * 40}\trefs/tags/v7.0.1^{{}}\n"
            f"{'4' * 40}\trefs/tags/v6.9.9\n"
        )
        fake_proc = mock.Mock(stdout=ls_remote_output)
        with mock.patch.object(updater.subprocess, "run", return_value=fake_proc):
            tag, sha = updater.latest_tag_in_major("actions/checkout", 7)
        self.assertEqual("v7.0.1", tag)
        self.assertEqual("3" * 40, sha)

    def test_update_actions_warns_on_unpinned_uses(self):
        with tempfile.TemporaryDirectory() as temp:
            workflow = Path(temp) / "build.yml"
            workflow.write_text(
                "uses: actions/checkout@v7\n"
                "uses: ./.github/actions/setup-tools\n",
                encoding="utf-8",
            )
            stderr = io.StringIO()
            with mock.patch.object(updater, "ACTION_FILES", [workflow]), \
                mock.patch.object(updater, "TRACKED_ACTIONS", {}), \
                mock.patch("sys.stderr", stderr):
                changed = updater.update_actions(resolved={})
            self.assertEqual([], changed)
            self.assertIn("unpinned action reference", stderr.getvalue())
            self.assertIn("actions/checkout@v7", stderr.getvalue())
            self.assertNotIn("setup-tools", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
