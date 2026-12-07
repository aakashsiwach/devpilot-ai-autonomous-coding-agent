"""Python source parser using Tree-sitter. No code from indexed files is executed."""
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class CodeSymbol:
    name: str
    kind: str
    start_line: int
    end_line: int
    source: str


def parse_python_file(path: str | Path) -> list[CodeSymbol]:
    file_path = Path(path)
    source = file_path.read_text(encoding="utf-8")
    try:
        import tree_sitter_python as tspython
        from tree_sitter import Language, Parser

        language = Language(tspython.language())
        parser = Parser(language)
        tree = parser.parse(source.encode("utf-8"))
        symbols: list[CodeSymbol] = []

        def visit(node) -> None:
            if node.type in {"function_definition", "class_definition"}:
                name_node = node.child_by_field_name("name")
                if name_node:
                    name = source.encode("utf-8")[name_node.start_byte:name_node.end_byte].decode("utf-8")
                    block = source.encode("utf-8")[node.start_byte:node.end_byte].decode("utf-8")
                    symbols.append(CodeSymbol(
                        name=name,
                        kind="class" if node.type == "class_definition" else "function",
                        start_line=node.start_point.row + 1,
                        end_line=node.end_point.row + 1,
                        source=block,
                    ))
            for child in node.children:
                visit(child)

        visit(tree.root_node)
        return symbols
    except (ImportError, AttributeError, TypeError):
        # A conservative fallback keeps local tooling usable; use Tree-sitter in normal installs.
        import ast
        module = ast.parse(source)
        symbols = []
        for node in ast.walk(module):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                end_line = getattr(node, "end_lineno", node.lineno)
                symbols.append(CodeSymbol(
                    name=node.name,
                    kind="class" if isinstance(node, ast.ClassDef) else "function",
                    start_line=node.lineno,
                    end_line=end_line,
                    source="\n".join(source.splitlines()[node.lineno - 1:end_line]),
                ))
        return sorted(symbols, key=lambda item: item.start_line)


def symbols_as_dicts(path: str | Path) -> list[dict]:
    return [asdict(symbol) for symbol in parse_python_file(path)]
