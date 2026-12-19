import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import release_plan  # noqa: E402


class Repo:
    def __init__(self, path):
        self.path = path
        self.n = 0
        self.run("init", "-q")

    def run(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                        "commit.gpgsign=false", *args], cwd=self.path, check=True,
                       capture_output=True)

    def commit(self, message, path="app.py"):
        self.n += 1
        target = self.path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"x = {self.n}\n", encoding="utf-8")
        self.run("add", "-A")
        self.run("commit", "-q", "-m", message)

    def tag(self, name):
        self.run("tag", name)

    def plan(self):
        return release_plan.plan(cwd=self.path, repo="o/r")


@pytest.fixture
def repo(tmp_path):
    r = Repo(tmp_path)
    r.commit("first")
    r.tag("v0.4.1")
    return r


def test_nothing_new(repo):
    assert not repo.plan().release


def test_free_text_is_a_patch(repo):
    repo.commit("bilingual, updater, clickable credit")
    plan = repo.plan()
    assert plan.release and plan.version == "0.4.2"
    assert "bilingual, updater" in plan.notes and "Other changes" in plan.notes


def test_fix_then_feat_makes_minor_and_collects_both(repo):
    repo.commit("fix: crash on empty column")
    repo.commit("feat: name matching")
    plan = repo.plan()
    assert plan.version == "0.5.0"
    assert "Fixes" in plan.notes and "crash on empty column" in plan.notes
    assert "New features" in plan.notes and "name matching" in plan.notes


def test_breaking_makes_major(repo):
    repo.commit("refactor!: new storage format")
    assert repo.plan().version == "1.0.0"
    repo.commit("fix: small\n\nBREAKING CHANGE: file layout")
    assert repo.plan().version == "1.0.0"


def test_skip_release_and_accumulation(repo):
    repo.commit("fix: one")
    repo.commit("docs: typo [skip release]")
    assert not repo.plan().release
    repo.commit("fix: two")
    plan = repo.plan()
    assert plan.release and "one" in plan.notes and "two" in plan.notes


def test_persian_message_and_areas(repo):
    repo.commit("fix: رفع خطای ستون خالی", "gui/results.py")
    repo.commit("update: localization (1 files)", "localization/fa.json")
    notes = repo.plan().notes
    assert "رفع خطای ستون خالی" in notes
    assert "Interface" in notes and "Texts and translations" in notes
    assert "compare/v0.4.1...v0.4.2" in notes


def test_same_message_twice_is_merged(repo):
    repo.commit("same words")
    repo.commit("same words")
    assert "(×2)" in repo.plan().notes


def test_first_release_uses_config_version(tmp_path):
    r = Repo(tmp_path)
    r.commit("start")
    plan = release_plan.plan(cwd=tmp_path, repo="o/r", base_version="0.3.0")
    assert plan.release and plan.version == "0.3.0" and not plan.last_tag
