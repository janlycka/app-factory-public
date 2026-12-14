"""Tests for tools/export_public.py, on tiny fake git repositories in tmp_path.

Run: `engine/.venv/bin/python -m pytest tools/test_export_public.py`
"""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import export_public as ep

CLEAN_README = "# Demo\n\nSee [the guide](docs/guide.md) and [the web](https://example.org).\n"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def make_repo(tmp_path: Path, files: dict[str, str | bytes]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for name, content in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content)
    _git(repo, "add", "-f", ".")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    return repo


def clean_files() -> dict[str, str | bytes]:
    return {
        "README.md": CLEAN_README,
        "docs/guide.md": "Back to [the README](../README.md). Binds 127.0.0.1 only.\n",
        "tools/export_allow.txt": "# empty\n",
        "logo.png": b"\x89PNG\x00\x00binary",
    }


def run(repo: Path, target: Path, capsys) -> tuple[int, str]:
    code = ep.main([str(target), "--repo", str(repo)])
    return code, capsys.readouterr().out


def test_clean_repo_passes_and_has_no_history(tmp_path, capsys):
    repo = make_repo(tmp_path, clean_files())
    target = tmp_path / "out"
    code, out = run(repo, target, capsys)
    assert code == 0, out
    assert (target / "README.md").is_file()
    assert (target / "docs/guide.md").is_file()
    assert not (target / ".git").exists()
    assert "logo.png" in out  # binaries are listed, not scanned


@pytest.mark.parametrize(
    ("path", "content", "kind"),
    [
        ("src/conf.py", 'API = "sk-or-v1-0123456789abcdef0123456789abcdef"\n', "key"),
        ("src/gh.txt", "token ghp_" + "a" * 36 + "\n", "key"),
        ("src/net.md", "The server is at 10.1.2.3 on the LAN.\n", "private-ip"),
        ("src/net2.md", "or http://192.168.7.9:8080/v1\n", "private-ip"),
        ("src/where.md", "Clone into /home/someone/projects/x first.\n", "home-path"),
        ("src/mac.md", "On a Mac: /Users/someone/code\n", "home-path"),
        ("src/repo.md", "Ported from janlycka/secret-thing.\n", "private-repo"),
        ("src/mail.md", "Write to someone@example.com.\n", "email"),
    ],
)
def test_planted_hit_is_caught(tmp_path, capsys, path, content, kind):
    files = clean_files()
    files[path] = content
    repo = make_repo(tmp_path, files)
    code, out = run(repo, tmp_path / "out", capsys)
    assert code == 1
    assert f"{path}:1: {kind}" in out


def test_key_is_masked_in_output(tmp_path, capsys):
    secret = "sk-or-v1-0123456789abcdef0123456789abcdef"
    files = clean_files()
    files["src/conf.py"] = f'API = "{secret}"\n'
    code, out = run(make_repo(tmp_path, files), tmp_path / "out", capsys)
    assert code == 1
    assert secret not in out


def test_allow_list_entry_with_reason_clears_hit(tmp_path, capsys):
    files = clean_files()
    files["src/net.md"] = "e.g. http://192.168.1.20:8080\n"
    files["tools/export_allow.txt"] = "private-ip 192.168.1.20  # placeholder in the docs\n"
    code, out = run(make_repo(tmp_path, files), tmp_path / "out", capsys)
    assert code == 0, out


def test_allow_list_entry_without_reason_is_refused(tmp_path, capsys):
    files = clean_files()
    files["tools/export_allow.txt"] = "private-ip 192.168.1.20\n"
    code, out = run(make_repo(tmp_path, files), tmp_path / "out", capsys)
    assert code == 2
    assert "reason" in out


def test_excluded_paths_are_left_out(tmp_path, capsys):
    files = clean_files()
    files["data/runs.json"] = "{}\n"
    files["docs/jan/notes.md"] = "private\n"
    files["docs/history/old.md"] = "old\n"
    files["docs/questions-for-jan.md"] = "q\n"
    files["docs/reports-archive.md"] = "a\n"
    files["FINAL-PASS.md"] = "plan\n"
    files[".gitignore"] = "secret.txt\n"
    files["secret.txt"] = "tracked but ignored\n"  # force-added, still left out
    code, out = run(make_repo(tmp_path, files), tmp_path / "out", capsys)
    assert code == 0, out
    target = tmp_path / "out"
    for gone in [
        "data",
        "docs/jan",
        "docs/history",
        "docs/questions-for-jan.md",
        "docs/reports-archive.md",
        "FINAL-PASS.md",
        "secret.txt",
    ]:
        assert not (target / gone).exists(), gone


def test_broken_readme_link_is_reported(tmp_path, capsys):
    files = clean_files()
    files["README.md"] = CLEAN_README + "Also [notes](docs/jan/notes.md).\n"
    files["docs/jan/notes.md"] = "private\n"
    files["docs/guide.md"] = "See [gone](missing.md#part).\n"
    code, out = run(make_repo(tmp_path, files), tmp_path / "out", capsys)
    assert code == 1
    assert "README.md:4: docs/jan/notes.md" in out
    assert "docs/guide.md:1: missing.md" in out


def test_refuses_target_inside_repo(tmp_path, capsys):
    repo = make_repo(tmp_path, clean_files())
    code, out = run(repo, repo / "export", capsys)
    assert code == 2
    assert "inside the repository" in out
    assert not (repo / "export").exists()


def test_refuses_existing_target(tmp_path, capsys):
    repo = make_repo(tmp_path, clean_files())
    target = tmp_path / "out"
    target.mkdir()
    code, out = run(repo, target, capsys)
    assert code == 2
    assert "already exists" in out


def test_link_in_code_span_is_not_checked(tmp_path, capsys):
    files = clean_files()
    files["docs/guide.md"] = "Images (`![alt](url)`) show as text.\n```\n[x](nowhere.md)\n```\n"
    code, out = run(make_repo(tmp_path, files), tmp_path / "out", capsys)
    assert code == 0, out


def test_key_word_hit_reports_the_value_once(tmp_path, capsys):
    value = "github_pat_" + "b" * 30
    files = clean_files()
    files["src/conf.py"] = f'GH_TOKEN = "{value}"\n'
    files["tools/export_allow.txt"] = f"key {value}  # a test canary\n"
    code, out = run(make_repo(tmp_path, files), tmp_path / "out", capsys)
    assert code == 0, out
