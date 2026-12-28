"""Exercise the promotion policy without making GitHub requests."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

import sync


class SyncTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "test")
        self.git("config", "user.email", "test@example.org")
        self.git("config", "commit.gpgsign", "false")
        self.manifest = self.root / ".claude-plugin/plugin.json"
        self.manifest.parent.mkdir()
        skills = []
        for name in sync.REQUIRED:
            path = f"./skills/engineering/{name}"
            skills.append(path)
            folder = self.root / path
            (folder / "agents").mkdir(parents=True)
            manual = name in sync.MANUAL
            flag = "disable-model-invocation: true\n" if manual else ""
            (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Example\n{flag}---\n\nBody\n")
            (folder / "agents/openai.yaml").write_text(
                "policy:\n  allow_implicit_invocation: false\n" if manual else "interface:\n  display_name: Test\n")
        self.manifest.write_text(json.dumps(dict(name=sync.PLUGIN, version="1.0.0", skills=skills)))
        self.manifest.with_name("marketplace.json").write_text(json.dumps(dict(
            name="mattpocock", plugins=[dict(name=sync.PLUGIN, source="./")])))
        self.base = self.commit("base")
        self.api = Mock()
        self.api.pull_requests.return_value = []

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.root, *args], text=True, stderr=subprocess.PIPE).strip()

    def commit(self, title):
        self.git("add", ".")
        self.git("commit", "--allow-empty", "-m", title)
        return self.git("rev-parse", "HEAD")

    def test_bootstrap_and_noop_do_not_write(self):
        sync.promote(self.root, self.base, self.base, self.base, self.api)
        self.assertFalse(self.api.mock_calls)

    def test_open_once_per_branch_and_never_merge(self):
        (self.root / "README.md").write_text("new")
        head = self.commit("update")
        sync.promote(self.root, self.base, self.base, head, self.api)
        self.api.advance_main.assert_called_once_with(head)
        self.api.status.assert_called_once_with(head, "success")
        self.api.create_pr.assert_called_once_with()
        self.api.reset_mock()
        self.api.pull_requests.return_value = [42]
        sync.promote(self.root, head, self.base, head, self.api)
        self.api.advance_main.assert_not_called()
        self.api.create_pr.assert_not_called()
        self.api.status.assert_called_once_with(head, "success")

    def test_merged_snapshot_does_not_reopen(self):
        head = self.commit("main")
        self.git("checkout", "-b", "stable", self.base)
        self.git("merge", "--no-ff", "--no-edit", head)
        stable = self.git("rev-parse", "HEAD")
        sync.promote(self.root, head, stable, head, self.api)
        self.assertFalse(self.api.mock_calls)

    def test_invalid_update_blocks_review(self):
        self.manifest.write_text("{}")
        head = self.commit("invalid")
        with self.assertRaises(ValueError):
            sync.promote(self.root, head, self.base, head, self.api)
        self.api.status.assert_called_once_with(head, "failure")
        self.api.create_pr.assert_not_called()

    def test_never_overwrites_divergent_main(self):
        head = self.commit("main")
        self.git("checkout", "-b", "other", self.base)
        other = self.commit("other")
        with self.assertRaisesRegex(ValueError, "diverged"):
            sync.promote(self.root, head, self.base, other, self.api)
        self.assertFalse(self.api.mock_calls)

    def test_rejects_invocation_drift(self):
        (self.root / "skills/engineering/to-spec/agents/openai.yaml").write_text("policy: {}\n")
        with self.assertRaisesRegex(ValueError, "to-spec"):
            sync.validate(self.root, self.commit("drift"))

    def test_rejects_unexpected_capabilities(self):
        data = json.loads(self.manifest.read_text())
        self.manifest.write_text(json.dumps(dict(data, hooks="new-hooks.json")))
        with self.assertRaisesRegex(ValueError, "hooks"):
            sync.validate(self.root, self.commit("hooks"))
