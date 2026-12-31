"""Tests for scripts/apply_deny.py: it copies a role's approvals.deny from team/profiles/<role>/config.yaml
into a live config and touches nothing else.

Hermetic: every config here is a file in a temp dir, addressed by path. No HERMES_HOME is set, so
nothing can resolve to the live ~/.hermes.

Run from the repo root: python3 -m unittest discover -s scripts/hermes/tests -v
"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts"))
import apply_deny as ad  # noqa: E402

# A live config as it drifts from the repo's: another _config_version, an extra block, comments, and
# a deny list that differs (one entry the repo doesn't have, most of the repo's missing).
LIVE = """\
_config_version: 61
model:
  default: claude-sonnet-5-5
# approvals guard the terminal
approvals:
  mode: "off"
  deny:
    - az *
    - git push*
    - my local rule*
  timeout: 300
voice:
  enabled: true  # kept as is
plugins:
  - one
  - two
"""


def deny_entries(text):
    return ad.deny_items(text.split("\n"))


class ApplyDenyCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def live(self, role="engineer", text=LIVE):
        path = self.root / "profiles" / role / "config.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ad.main([str(a) for a in argv])
        return code, out.getvalue(), err.getvalue()

    def repo_deny(self, role):
        return deny_entries((REPO / "team" / "profiles" / role / "config.yaml").read_text())

    def test_replaces_only_the_deny_list_with_the_repos(self):
        path = self.live()
        code, out, _ = self.run_main(path)
        self.assertEqual(code, 0, out)
        before, after = LIVE.split("\n"), path.read_text().split("\n")
        self.assertEqual(deny_entries(path.read_text()), self.repo_deny("engineer"))
        first = next(i for i, l in enumerate(before) if l == "  deny:")
        last = max(i for i, l in enumerate(before) if l.startswith("    - "))
        tail = len(before) - last - 1
        self.assertEqual(after[:first + 1], before[:first + 1])           # everything above, byte for byte
        self.assertEqual(after[len(after) - tail:], before[last + 1:])    # everything below, byte for byte
        self.assertIn("    - git push*", after)                           # items keep the file's indent

    def test_reports_what_it_added_and_dropped(self):
        _, out, _ = self.run_main(self.live())
        self.assertRegex(out, r"engineer: .*\+\d+ added.*-1 removed")
        self.assertIn("my local rule*", out)

    def test_second_run_changes_nothing(self):
        path = self.live()
        self.run_main(path)
        done = path.read_bytes()
        code, out, _ = self.run_main(path)
        self.assertEqual(code, 0)
        self.assertIn("unchanged", out)
        self.assertEqual(path.read_bytes(), done)
        self.assertEqual(len(list(path.parent.glob("config.yaml.bak-*"))), 1)  # only the first run's backup

    def test_keeps_a_backup_of_the_original(self):
        path = self.live()
        self.run_main(path)
        (backup,) = path.parent.glob("config.yaml.bak-*")
        self.assertEqual(backup.read_text(), LIVE)

    def test_dry_run_prints_a_diff_and_writes_nothing(self):
        path = self.live()
        code, out, _ = self.run_main("--dry-run", path)
        self.assertEqual(code, 0)
        self.assertEqual(path.read_text(), LIVE)
        self.assertEqual(list(path.parent.glob("config.yaml.bak-*")), [])
        self.assertIn("+    - gh api *graphql*", out)
        self.assertIn("-    - my local rule*", out)

    def test_empty_inline_list(self):
        path = self.live(text=LIVE.replace("  deny:\n    - az *\n    - git push*\n    - my local rule*\n", "  deny: []\n"))
        self.assertEqual(self.run_main(path)[0], 0)
        self.assertEqual(deny_entries(path.read_text()), self.repo_deny("engineer"))
        self.assertIn("  timeout: 300\nvoice:", path.read_text())

    def test_role_comes_from_the_directory_or_the_flag(self):
        path = self.live(role="lead")
        self.run_main(path)
        self.assertEqual(deny_entries(path.read_text()), self.repo_deny("lead"))
        other = self.root / "copy.yaml"
        other.write_text(LIVE)
        self.assertEqual(self.run_main("--role", "pm", other)[0], 0)
        self.assertEqual(deny_entries(other.read_text()), self.repo_deny("pm"))

    def test_unknown_role_is_refused_and_the_file_left_alone(self):
        path = self.live(role="nobody")
        code, _, err = self.run_main(path)
        self.assertNotEqual(code, 0)
        self.assertIn("nobody", err)
        self.assertEqual(path.read_text(), LIVE)

    def test_config_without_approvals_deny_is_refused(self):
        text = LIVE.replace("approvals:", "other:")
        path = self.live(text=text)
        code, _, err = self.run_main(path)
        self.assertNotEqual(code, 0)
        self.assertIn("approvals", err)
        self.assertEqual(path.read_text(), text)

    def test_one_bad_path_does_not_stop_the_others(self):
        good = self.live()
        code, _, _ = self.run_main(self.root / "missing" / "engineer" / "config.yaml", good)
        self.assertNotEqual(code, 0)
        self.assertEqual(deny_entries(good.read_text()), self.repo_deny("engineer"))

    def test_every_repo_config_is_already_in_sync_with_itself(self):
        for role in ("lead", "engineer", "ops", "reviewer", "pm", "researcher", "analyst"):
            with self.subTest(role=role):
                path = self.live(role=role, text=(REPO / "team" / "profiles" / role / "config.yaml").read_text())
                code, out, _ = self.run_main("--dry-run", path)
                self.assertEqual(code, 0)
                self.assertIn("unchanged", out)

    def test_result_is_valid_yaml_with_the_other_keys_intact(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML not installed")
        path = self.live()
        self.run_main(path)
        before, after = yaml.safe_load(LIVE), yaml.safe_load(path.read_text())
        self.assertEqual(after["approvals"]["deny"], self.repo_deny("engineer"))
        before["approvals"]["deny"] = after["approvals"]["deny"]
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
