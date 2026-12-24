"""不接触公开远端，在临时裸仓库完成累计发版和失败恢复。"""

import subprocess
from datetime import date
from pathlib import Path

import pytest

from scripts import release as rel


def test_calver():
    v, text = rel.plan("# Log\n", "- one", date(2026, 12, 24))
    assert v.label == "2026-12-24-R1" and v.python == "2026.12.24.1"
    two, later = rel.plan(text, "- two", v.day)
    assert two.number == 2 and later.startswith(text)
    three, final = rel.plan(later, "- three", date(2027, 1, 2))
    assert three.label == "2027-01-02-R3" and three.python == "2027.1.2.3"
    assert final.startswith(later)
    assert rel.history(final) == [v, two, three]
    with pytest.raises(rel.ReleaseError):
        rel.plan(final, "- no", v.day)


@pytest.mark.parametrize(
    "notes",
    ["", "  ", rel.TEMPLATE, "<!-- blank -->", "## 2026-12-24-R1", "- note\n# title"],
)
def test_invalid_draft(notes: str):
    with pytest.raises(rel.ReleaseError):
        rel.plan("# Log\n", notes, date.today())


@pytest.mark.parametrize(
    "bad", ["2026-12-24-R2", "2026-12-24-R01", "2026-02-30-R1", "2026-12-24-r1"]
)
def test_invalid_ledger(bad: str):
    with pytest.raises((rel.ReleaseError, ValueError)):
        rel.history("## " + bad)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    local = tmp_path / "work"
    local.mkdir()
    monkeypatch.setattr(rel, "ROOT", local)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-config"))
    for key in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
    ):
        monkeypatch.delenv(key, raising=False)
    rel.git("init", "--quiet", "-b", "main")
    rel.git("config", "user.name", "Test")
    rel.git("config", "user.email", "test@example.org")
    rel.git("init", "--quiet", "--bare", "-b", "main", str(tmp_path / "remote"))
    rel.git("remote", "add", "origin", str(tmp_path / "remote"))
    (local / "shared").mkdir()
    rel.write(rel.HISTORY, "# Log\n")
    rel.write(rel.VERSION_FILE, "")
    rel.write(rel.NOTES, rel.TEMPLATE)
    rel.git("add", ".")
    rel.git("commit", "-qm", "initial")
    rel.write(rel.NOTES, rel.TEMPLATE + "- initial feature\n")
    return local


def test_publish_twice(repo: Path, monkeypatch: pytest.MonkeyPatch):
    calls = []
    monkeypatch.setattr(rel, "gates", lambda v: calls.append(v.label))
    before = rel.git("status", "--porcelain")
    rel.release("preview")
    assert before == rel.git("status", "--porcelain")
    rel.release("prepare")
    first = rel.read(rel.HISTORY)
    rel.release("prepare")
    assert first == rel.read(rel.HISTORY)
    rel.release("publish")
    assert rel.read(rel.NOTES) == rel.TEMPLATE and not rel.git("status", "--porcelain")
    rel.write(rel.NOTES, "- second feature\n")
    rel.release("publish")
    assert len(calls) == 2
    assert rel.read(rel.HISTORY).startswith(first)
    assert rel.read(rel.HISTORY).count("initial feature") == 1
    assert rel.read(rel.VERSION_FILE) == rel.Version(date.today(), 2).module
    assert rel.git("rev-list", "--count", "HEAD").strip() == "3"
    assert rel.git("tag", "--list").splitlines() == calls
    assert (
        rel.git("ls-remote", "origin", "refs/heads/main").split()[0]
        == rel.git("rev-parse", "HEAD").strip()
    )
    rel.write(rel.HISTORY, "# Log\n")
    with pytest.raises(rel.ReleaseError):
        rel.release("retry")


def test_failed_gate_retains_notes(repo: Path, monkeypatch: pytest.MonkeyPatch):
    def fail(_version):
        raise rel.ReleaseError("failed")

    monkeypatch.setattr(rel, "gates", fail)
    with pytest.raises(rel.ReleaseError, match="failed"):
        rel.release("publish")
    assert "initial feature" in rel.read(rel.NOTES)
    assert not rel.git("tag") and not rel.git("ls-remote", "origin")
    assert rel.git("rev-list", "--count", "HEAD").strip() == "1"


def test_dirty_or_mismatched_tags(repo: Path):
    (repo / "extra").touch()
    with pytest.raises(rel.ReleaseError, match="其他改动"):
        rel.release("prepare")
    rel.git("tag", "2026-01-01-R1")
    with pytest.raises(rel.ReleaseError, match="标签"):
        rel.release("preview")


def test_retry_without_duplicate_commit(repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(rel, "gates", lambda _: None)
    real_push = rel.push

    def fail(_version):
        raise subprocess.CalledProcessError(1, "git push")

    monkeypatch.setattr(rel, "push", fail)
    with pytest.raises(subprocess.CalledProcessError):
        rel.release("publish")
    monkeypatch.setattr(rel, "push", real_push)
    commit = rel.git("rev-parse", "HEAD")
    rel.release("retry")
    assert rel.git("rev-parse", "HEAD") == commit
    assert len(rel.git("tag").splitlines()) == 1


def test_public_metadata():
    source = rel.read(rel.VERSION_FILE)
    entries = rel.history(rel.read(rel.HISTORY))
    if entries:
        assert entries[-1].module == source
    else:
        assert '"unreleased"' in source
