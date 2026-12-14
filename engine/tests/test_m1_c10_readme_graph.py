"""C10 (README part): the README's mermaid block equals `export_mermaid()` exactly, and
`factory graph` (a real subprocess) prints the same text."""

import re
from pathlib import Path

from app_factory.graph import export_mermaid
from proc import run_factory

README = Path(__file__).resolve().parents[2] / "README.md"
BLOCK = re.compile(r"^```mermaid\n(.*?)^```$", re.MULTILINE | re.DOTALL)


def _readme_block() -> str:
    blocks = BLOCK.findall(README.read_text(encoding="utf-8"))
    assert len(blocks) == 1, f"expected one mermaid block in README.md, found {len(blocks)}"
    return blocks[0]


def test_readme_block_equals_export_mermaid() -> None:
    assert _readme_block() == export_mermaid()


def test_readme_block_equals_factory_graph_output(tmp_path: Path) -> None:
    done = run_factory(["graph"], tmp_path / "data")
    assert done.returncode == 0, done.stderr
    assert done.stdout == export_mermaid()
    assert _readme_block() == done.stdout
