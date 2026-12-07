from pathlib import Path
from app.rag.parser import parse_python_file

def test_parser_extracts_functions_and_classes(tmp_path: Path):
    path = tmp_path / "sample.py"
    path.write_text("class Greeter:\n    def hello(self):\n        return 'hi'\n\ndef add(a, b):\n    return a + b\n", encoding="utf-8")
    symbols = parse_python_file(path)
    assert {symbol.name for symbol in symbols} == {"Greeter", "hello", "add"}
    assert any(symbol.kind == "class" for symbol in symbols)

def test_parser_handles_empty_file(tmp_path: Path):
    path = tmp_path / "empty.py"
    path.write_text("", encoding="utf-8")
    assert parse_python_file(path) == []
