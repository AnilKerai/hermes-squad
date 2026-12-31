"""Tests for scripts/snapshot_team.py: skills that match a pattern in .snapshot-exclude.local stay out
of team/ (and out of its index), the snapshot refuses to run without that file, and the helper-script
copy leaves out the owner's personal scripts.

Hermetic: the repo, the Hermes home and the skills are temp trees, and the module's REPO, TEAM,
HERMES and PROFILES are pointed at them. No HERMES_HOME is set and `hermes` is never run, so
nothing can resolve to the live ~/.hermes or rewrite the real team/.

The patterns here are neutral stand-ins (`secretproj`); the real ones live in the git-ignored file.

Run from the repo root: python3 -m unittest discover -s scripts/hermes/tests -v
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts"))
import snapshot_team as st  # noqa: E402

EXCLUDE = ".snapshot-exclude.local"
SECRET_NAME = "build-notes"  # a name that does not itself match the pattern: the content does


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})


class SnapshotCase(unittest.TestCase):
    """A throwaway repo and Hermes home; subclasses add skills with skill() and call snapshot()."""

    roles = ["engineer", "ops"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.hermes = self.root / ".hermes"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        (self.repo / "VERSION").write_text("1.2.3\n")
        (self.hermes / "scripts").mkdir(parents=True)
        for role in self.roles:
            home = self.hermes / "profiles" / role
            home.mkdir(parents=True)
            (home / "SOUL.md").write_text(f"You are the {role}.\n")
            (home / "config.yaml").write_text("model: m\n")
        for name, value in [("REPO", self.repo), ("TEAM", self.repo / "team"), ("HERMES", self.hermes),
                            ("PROFILES", self.roles)]:
            patcher = mock.patch.object(st, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, value in [("local_skills", self.local_skills), ("kanban_settings", lambda: "x: 1\n")]:
            patcher = mock.patch.object(st, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def local_skills(home, profile):
        """Every skill under the profile's skills/ (the real function asks `hermes skills list`)."""
        return {p.parent.name: p.parent for p in sorted((home / "skills").glob("*/*/SKILL.md"))}

    def skill(self, role, name, files=None, category="general"):
        """Put a skill in a role's live profile. `files` maps a path inside it to its text."""
        d = self.hermes / "profiles" / role / "skills" / category / name
        for rel, text in {"SKILL.md": f"# {name}\nSome text.\n", **(files or {})}.items():
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_text(text)
        return d

    def exclude_file(self, *lines):
        (self.repo / EXCLUDE).write_text("\n".join(lines) + "\n")

    def snapshot(self, *args):
        """Run main() as `snapshot_team.py *args`; returns (exit code, stdout). SystemExit passes through."""
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["snapshot_team.py", *args]), contextlib.redirect_stdout(out):
            return st.main(), out.getvalue()

    def generated(self):
        """Path -> text of every file under the repo's team/ and scripts/hermes/ (what a snapshot writes)."""
        files = {}
        for sub in ("team", "scripts/hermes"):
            for f in (self.repo / sub).rglob("*"):
                if f.is_file():
                    files[f.relative_to(self.repo)] = f.read_text()
        return files

    def assert_nowhere(self, needle):
        """`needle` is in no generated file's path or text."""
        for path, text in self.generated().items():
            self.assertNotIn(needle, str(path), path)
            self.assertNotIn(needle, text, path)


class ExcludeTest(SnapshotCase):
    def test_matching_skill_is_withheld_and_its_name_appears_nowhere(self):
        self.skill("engineer", SECRET_NAME, {"references/x.md": "learned on secretproj\n"})
        self.skill("engineer", "general-skill")
        self.exclude_file("secretproj")

        code, _ = self.snapshot()

        self.assertEqual(code, 0)
        skills = self.repo / "team" / "profiles" / "engineer" / "skills" / "general"
        self.assertTrue((skills / "general-skill" / "SKILL.md").is_file(), "a skill without a match is copied")
        self.assertFalse((skills / SECRET_NAME).exists())
        self.assert_nowhere(SECRET_NAME)
        self.assertIn("`general-skill`", (self.repo / "team" / "skill-drift.md").read_text())

    def test_a_match_in_any_file_of_the_skill_withholds_it(self):
        for rel in ("SKILL.md", "references/x.md", "templates/t.txt", "scripts/run.sh", "assets/a.json"):
            with self.subTest(rel):
                name = "skill-" + rel.replace("/", "-").replace(".", "-")
                self.skill("engineer", name, {rel: "see SecretProj\n"})  # case-insensitive
                self.exclude_file("secretproj")

                self.snapshot()

                self.assert_nowhere(name)

    def test_a_match_in_a_name_or_path_withholds_it(self):
        self.skill("engineer", "secretproj-guide")
        self.skill("engineer", "other-skill", {"references/secretproj-notes.md": "nothing to see\n"})
        empty_dir = self.skill("engineer", "fourth-skill") / "references" / "secretproj-leftovers"
        empty_dir.mkdir(parents=True)
        self.skill("engineer", "kept-skill", category="general")
        self.skill("ops", "third-skill", category="secretproj-things")
        self.exclude_file("secretproj")

        self.snapshot()

        self.assert_nowhere("secretproj-guide")
        self.assert_nowhere("other-skill")
        self.assert_nowhere("third-skill")
        self.assert_nowhere("fourth-skill")
        self.assertIn("`kept-skill`", (self.repo / "team" / "skill-drift.md").read_text())

    def test_a_match_behind_a_symlinked_directory_withholds_it(self):
        # The copy follows symlinks, so what they point at would be published.
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "x.md").write_text("learned on secretproj\n")
        skill = self.skill("engineer", "linked-skill", {"references/notes.md": "nothing to see\n"})
        (skill / "references" / "link").symlink_to(outside, target_is_directory=True)
        self.exclude_file("secretproj")

        self.snapshot()

        self.assert_nowhere("linked-skill")
        self.assert_nowhere("learned on")

    def test_a_skill_withheld_in_one_role_is_withheld_in_every_role(self):
        # The roles' copies of a skill drift; the name identifies the project whichever copy matched.
        self.skill("engineer", SECRET_NAME, {"references/x.md": "learned on secretproj\n"})
        self.skill("ops", SECRET_NAME, {"references/x.md": "an older copy with nothing in it\n"})
        self.exclude_file("secretproj")

        self.snapshot()

        self.assert_nowhere(SECRET_NAME)

    def test_every_pattern_in_the_file_counts_not_just_the_first_or_the_last(self):
        # The real file has several lines; a skill can match on any one of them.
        self.skill("engineer", SECRET_NAME, {"references/x.md": "learned on secretproj\n"})
        self.skill("engineer", "general-skill")
        self.exclude_file("unrelated", "secretproj", "another")

        self.snapshot()

        self.assert_nowhere(SECRET_NAME)
        self.assertIn("`general-skill`", (self.repo / "team" / "skill-drift.md").read_text())

    def test_a_binary_file_with_a_match_withholds_the_skill(self):
        # The copy only redacts text suffixes, but it publishes every file, a .png included.
        skill = self.skill("engineer", SECRET_NAME)
        (skill / "assets").mkdir()
        (skill / "assets" / "logo.png").write_bytes(b"\x89PNG\x00\xffsecretproj")
        self.skill("engineer", "general-skill")
        self.exclude_file("secretproj")

        self.snapshot()

        # Not assert_nowhere: generated() reads every file as text, so a copied binary would raise there.
        self.assertFalse((self.repo / "team" / "profiles" / "engineer" / "skills" / "general" / SECRET_NAME).exists())
        self.assertTrue((self.repo / "team" / "profiles" / "engineer" / "skills" / "general" / "general-skill").is_dir())

    def test_comments_and_blank_lines_are_not_patterns(self):
        # "# general" would match the skill's own text if it were compiled as a pattern.
        self.skill("engineer", "general-skill")
        self.exclude_file("# general", "", "unrelated")

        self.snapshot()

        self.assertIn("general-skill", (self.repo / "team" / "skill-drift.md").read_text())

    def test_stdout_lists_what_was_withheld_by_role_and_name(self):
        self.skill("engineer", SECRET_NAME, {"references/x.md": "learned on secretproj\n"})
        self.exclude_file("secretproj")

        _, out = self.snapshot()

        self.assertRegex(out, rf"(?m)^withheld\s+engineer\b.*\b{SECRET_NAME}\b")

    def test_a_copy_left_in_team_by_an_earlier_snapshot_is_removed(self):
        self.skill("engineer", SECRET_NAME, {"references/x.md": "learned on secretproj\n"})
        stale = self.repo / "team" / "profiles" / "engineer" / "skills" / "general" / SECRET_NAME
        stale.mkdir(parents=True)
        (stale / "SKILL.md").write_text("an earlier snapshot copied this\n")
        (self.repo / "team" / "skill-drift.md").write_text(f"| `{SECRET_NAME}` | `abc`: engineer | no |\n")
        self.exclude_file("secretproj")

        self.snapshot()

        self.assertFalse(stale.exists())
        self.assert_nowhere(SECRET_NAME)

    def refused(self):
        """Withhold SECRET_NAME, snapshot, and return stdout; the snapshot must have refused (exit 1)."""
        self.skill("engineer", SECRET_NAME, {"references/x.md": "learned on secretproj\n"})
        self.exclude_file("secretproj")
        code, out = self.snapshot()
        self.assertEqual(code, 1)
        self.assertIn("REFUSING", out)
        return out

    def test_a_withheld_name_found_in_another_generated_file_refuses(self):
        (self.hermes / "profiles" / "ops" / "SOUL.md").write_text(f"Load {SECRET_NAME} first.\n")

        self.assertIn("team/profiles/ops/SOUL.md:1: names a withheld skill", self.refused())

    def test_a_withheld_name_in_a_kept_skill_refuses(self):
        # The one real case: another skill points at the withheld one.
        self.skill("ops", "kept-skill", {"SKILL.md": f"# kept-skill\nSee {SECRET_NAME} too.\n"})

        self.assertIn("team/profiles/ops/skills/general/kept-skill/SKILL.md:2: names a withheld skill",
                      self.refused())

    def test_a_withheld_name_in_a_config_refuses(self):
        (self.hermes / "profiles" / "ops" / "config.yaml").write_text(f"model: m\nnote: {SECRET_NAME}\n")

        self.assertIn("team/profiles/ops/config.yaml:2: names a withheld skill", self.refused())

    def test_a_withheld_name_in_a_file_path_refuses(self):
        self.skill("ops", "kept-skill", {f"references/{SECRET_NAME}.md": "nothing to see\n"})

        self.assertIn(f"team/profiles/ops/skills/general/kept-skill/references/{SECRET_NAME}.md: "
                      "path names a withheld skill", self.refused())

    def test_a_withheld_name_in_a_different_case_refuses(self):
        (self.hermes / "profiles" / "ops" / "SOUL.md").write_text("Load Build-Notes first.\n")

        self.assertIn("team/profiles/ops/SOUL.md:1: names a withheld skill", self.refused())

    def test_a_name_that_only_contains_a_withheld_name_is_not_a_hit(self):
        self.skill("engineer", "notes", {"references/x.md": "learned on secretproj\n"})
        self.skill("ops", "release-notes")
        self.exclude_file("secretproj")

        code, _ = self.snapshot()

        self.assertEqual(code, 0)
        self.assertIn("`release-notes`", (self.repo / "team" / "skill-drift.md").read_text())

    def test_a_bad_pattern_names_its_line(self):
        self.exclude_file("fine", "(unclosed")

        with self.assertRaises(SystemExit) as cm:
            self.snapshot()

        self.assertIn(f"{EXCLUDE} line 2", str(cm.exception))


class ScriptsCopyTest(SnapshotCase):
    """The helper-script copy leaves out the owner's personal scripts in ~/.hermes/scripts."""

    PERSONAL = ("handbook_linkcheck.py", "last30days_leads.sh", "aie_code_watch.py", "qcon_sf_watch.py")
    SQUAD = ("squad_publish.py", "kanban_repo_boards.py", "kanban-goal-card.sh")
    HOME_PATH = "/Users" + "/example-user/notes"   # split, so the repo scan doesn't flag this file

    def test_the_owners_personal_scripts_stay_out_and_the_squads_come_along(self):
        scripts = self.hermes / "scripts"
        for name in self.PERSONAL:
            (scripts / name).write_text(f"cd {self.HOME_PATH}\n")
        for name in self.SQUAD:
            (scripts / name).write_text("cd ~/notes\n")
        self.exclude_file("secretproj")

        code, _ = self.snapshot()

        self.assertEqual(code, 0, "a personal script holding an absolute home path would make the scan refuse")
        copied = sorted(p.name for p in (self.repo / "scripts" / "hermes").iterdir())
        self.assertEqual(copied, sorted(self.SQUAD))


class FailClosedTest(SnapshotCase):
    def test_a_missing_exclude_file_stops_the_snapshot_before_it_touches_team(self):
        self.skill("engineer", "general-skill")
        (self.repo / "team").mkdir()
        (self.repo / "team" / "keep.txt").write_text("from an earlier snapshot\n")

        with self.assertRaises(SystemExit) as cm:
            self.snapshot()

        self.assertIn(EXCLUDE, str(cm.exception))
        self.assertIn("--no-exclude-file", str(cm.exception))
        self.assertTrue((self.repo / "team" / "keep.txt").is_file(), "team/ is left alone")

    def test_the_flag_runs_the_snapshot_without_the_file_and_withholds_nothing(self):
        self.skill("engineer", SECRET_NAME, {"references/x.md": "learned on secretproj\n"})

        code, _ = self.snapshot("--no-exclude-file")

        self.assertEqual(code, 0)
        self.assertTrue((self.repo / "team" / "profiles" / "engineer" / "skills" / "general" / SECRET_NAME
                         / "SKILL.md").is_file())

    def test_the_flag_only_waives_a_missing_file_it_never_switches_an_existing_one_off(self):
        self.skill("engineer", SECRET_NAME, {"references/x.md": "learned on secretproj\n"})
        self.exclude_file("secretproj")

        self.snapshot("--no-exclude-file")

        self.assert_nowhere(SECRET_NAME)


class FindFileTest(SnapshotCase):
    def test_a_worktree_finds_the_main_checkouts_file(self):
        git(self.repo, "add", "VERSION")
        git(self.repo, "commit", "-q", "-m", "init")
        worktree = self.root / "wt"
        git(self.repo, "worktree", "add", "-q", str(worktree), "-b", "side")
        self.exclude_file("secretproj")

        self.assertEqual(st.local_file(worktree, EXCLUDE).resolve(), (self.repo / EXCLUDE).resolve())
        (worktree / EXCLUDE).write_text("own\n")
        self.assertEqual(st.local_file(worktree, EXCLUDE).resolve(), (worktree / EXCLUDE).resolve())

    def test_no_file_anywhere_is_none(self):
        self.assertIsNone(st.local_file(self.repo, EXCLUDE))


if __name__ == "__main__":
    unittest.main()
