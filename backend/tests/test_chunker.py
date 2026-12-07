from pathlib import Path

from app.rag.chunker import chunk_python_file


def test_chunker_preserves_symbol_name_and_line_ranges(tmp_path: Path):
    path = tmp_path / "module.py"
    path.write_text("def greeting(name):\n    message = f'hello {name}'\n    return message\n", encoding="utf-8")
    chunks = chunk_python_file(path)
    assert len(chunks) == 1
    assert chunks[0].symbol == "greeting"
    assert chunks[0].start_line == 1
    assert chunks[0].end_line == 3
