"""HF-0023: Der Review einer Session-Task bekommt einen Diff.

Im session-Zweig von `_apply_implementer` war `vorher = {}`; die Baseline blieb leer, `mem.diff`
war leer und der Reviewer scheiterte mit "Diff nicht verfügbar". Jetzt bildet
`_session_baseline` den Vorher-Stand aus git HEAD – für die Dateien dieser Session und alle
gegenüber HEAD geänderten Dateien in den erlaubten Pfaden (auch aus abgelehnten Versuchen).
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from sdd_cli.pipeline.context import ProjectContext
from sdd_cli.pipeline.mediator import PipelineSupervisor


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=B", "-c", "user.email=b@e.de", *args],
                   cwd=root, capture_output=True, text=True, check=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / ".gitignore").write_text("dist/\n", encoding="utf-8")
    (tmp_path / "a.txt").write_text("alt\n", encoding="utf-8")
    (tmp_path / "frei.txt").write_text("frei\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "init")
    (tmp_path / "a.txt").write_text("neu\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("neu\n", encoding="utf-8")
    (tmp_path / "frei.txt").write_text("geändert\n", encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "x.js").write_text("build\n", encoding="utf-8")
    return tmp_path


def test_read_head_liefert_inhalt_aus_head_oder_none(repo: Path) -> None:
    ctx = ProjectContext(repo, "SPEC-0001")
    assert ctx.read_head("a.txt") == "alt\n"
    assert ctx.read_head("b.txt") is None


def test_git_changed_ohne_gitignorierte_dateien(repo: Path) -> None:
    ctx = ProjectContext(repo, "SPEC-0001")
    assert sorted(ctx.git_changed()) == ["a.txt", "b.txt", "frei.txt"]


def test_session_baseline_nimmt_erlaubte_aenderungen_auch_aus_frueheren_versuchen(
        repo: Path) -> None:
    erlaubt = {"a.txt", "b.txt"}
    policy = SimpleNamespace(check=lambda rolle, pfad, task: SimpleNamespace(
        allowed=pfad in erlaubt))
    fake = SimpleNamespace(ctx=ProjectContext(repo, "SPEC-0001"), policy=policy)
    # Die aktuelle Session hat nichts geändert; die Änderungen stammen aus früheren Versuchen.
    vorher = PipelineSupervisor._session_baseline(fake, {"id": "T01"}, [])
    assert vorher == {"a.txt": "alt\n", "b.txt": None}


PNG = b"\x89PNG\r\n\x1a\n\x00\xff\xfe binary"


@pytest.fixture
def bin_repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "shot.png").write_bytes(PNG)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def test_read_head_liefert_binaerdatei_als_bytes(bin_repo: Path) -> None:
    """Ein geändertes PNG oder eine Binär-Fixture darf den Vorher-Stand nicht mit
    UnicodeDecodeError abbrechen (fm1-studio SPEC-0034 T01/T10)."""
    ctx = ProjectContext(bin_repo, "SPEC-0001")
    assert ctx.read_head("shot.png") == PNG


def test_diff_und_restore_mit_binaerdatei(bin_repo: Path) -> None:
    (bin_repo / "shot.png").write_bytes(PNG + b"\x00neu")
    fake = SimpleNamespace(ctx=ProjectContext(bin_repo, "SPEC-0001"),
                           config=SimpleNamespace(root=bin_repo))
    vorher = {"shot.png": fake.ctx.read_head("shot.png")}
    diff = PipelineSupervisor._diff(fake, vorher)
    assert diff == f"Binary files a/shot.png and b/shot.png differ ({len(PNG)} -> {len(PNG) + 4} bytes)\n"
    PipelineSupervisor._restore(fake, vorher)
    assert (bin_repo / "shot.png").read_bytes() == PNG
    assert PipelineSupervisor._diff(fake, vorher) == ""
