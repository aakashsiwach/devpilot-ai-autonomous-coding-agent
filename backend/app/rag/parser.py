"""Multi-language Tree-sitter parsing for repository code intelligence."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from pathlib import Path


@dataclass(slots=True)
class CodeSymbol:
    name: str
    kind: str
    start_line: int
    end_line: int
    source: str


@dataclass(slots=True)
class CodeReference:
    name: str
    kind: str
    line: int


LANGUAGE_SUFFIXES = {
    ".py": "python",
    ".java": "java",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".rb": "ruby",
}


def detect_language(path: str | Path) -> str | None:
    return LANGUAGE_SUFFIXES.get(Path(path).suffix.lower())


def _tree_sitter_language(language: str, suffix: str):
    if language == "python":
        import tree_sitter_python as grammar
        return grammar.language()
    if language == "java":
        import tree_sitter_java as grammar
        return grammar.language()
    if language == "javascript":
        import tree_sitter_javascript as grammar
        return grammar.language()
    if language == "typescript":
        import tree_sitter_typescript as grammar
        return grammar.language_tsx() if suffix.lower() == ".tsx" else grammar.language_typescript()
    if language == "ruby":
        import tree_sitter_ruby as grammar
        return grammar.language()
    raise ValueError(f"Unsupported source language: {language}")


_SYMBOL_TYPES = {
    "python": {"function_definition": "function", "class_definition": "class"},
    "java": {
        "class_declaration": "class", "interface_declaration": "interface",
        "enum_declaration": "enum", "record_declaration": "record",
        "method_declaration": "method", "constructor_declaration": "constructor",
    },
    "javascript": {
        "class_declaration": "class", "function_declaration": "function",
        "generator_function_declaration": "function", "method_definition": "method",
        "variable_declarator": "variable",
    },
    "typescript": {
        "class_declaration": "class", "abstract_class_declaration": "class",
        "interface_declaration": "interface", "type_alias_declaration": "type",
        "enum_declaration": "enum", "function_declaration": "function",
        "generator_function_declaration": "function", "method_definition": "method",
        "method_signature": "method", "variable_declarator": "variable",
    },
    "ruby": {"class": "class", "module": "module", "method": "method", "singleton_method": "method"},
}
_IMPORT_TYPES = {
    "python": {"import_statement", "import_from_statement"},
    "java": {"import_declaration"},
    "javascript": {"import_statement", "export_statement"},
    "typescript": {"import_statement", "export_statement"},
    "ruby": set(),
}
_CALL_TYPES = {
    "python": {"call"},
    "java": {"method_invocation", "object_creation_expression"},
    "javascript": {"call_expression", "new_expression"},
    "typescript": {"call_expression", "new_expression"},
    "ruby": {"call", "command"},
}


def _node_text(source_bytes: bytes, node) -> str:
    return source_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _first_named_descendant(node, allowed: set[str]):
    stack = list(reversed(node.children))
    while stack:
        current = stack.pop()
        if current.type in allowed:
            return current
        stack.extend(reversed(current.children))
    return None


def _symbol_name(node, source_bytes: bytes) -> str | None:
    for field in ("name", "declarator", "constant"):
        named = node.child_by_field_name(field)
        if named is not None:
            value = _node_text(source_bytes, named).strip()
            if value:
                return value
    candidate = _first_named_descendant(
        node, {"identifier", "type_identifier", "field_identifier", "constant", "simple_identifier", "operator"}
    )
    return _node_text(source_bytes, candidate).strip() if candidate is not None else None


def _import_name(node, language: str, source_bytes: bytes) -> str | None:
    raw = _node_text(source_bytes, node).strip()
    if language == "python":
        match = re.search(r"^from[ ]+([.A-Za-z0-9_]+)[ ]+import", raw)
        if match:
            return match.group(1)
        match = re.search(r"^import[ ]+([.A-Za-z0-9_]+)", raw)
        if match:
            return match.group(1)
    if language == "java":
        match = re.search(r"^import[ ]+(?:static[ ]+)?([A-Za-z0-9_.]+)", raw)
        if match:
            return match.group(1)
    return _reference_name(node, source_bytes)


def _reference_name(node, source_bytes: bytes) -> str | None:
    for field in ("source", "function", "name", "method", "type"):
        named = node.child_by_field_name(field)
        if named is not None:
            value = _node_text(source_bytes, named).strip().strip("'\\\"")
            if value:
                return value
    candidate = _first_named_descendant(
        node, {"identifier", "type_identifier", "field_identifier", "constant", "simple_identifier"}
    )
    if candidate is None:
        return None
    return _node_text(source_bytes, candidate).strip().strip("'\\\"")


def parse_source(path: str | Path, source: str) -> tuple[list[CodeSymbol], list[CodeReference]]:
    """Return syntax-level definitions and import/call references without executing source."""
    file_path = Path(path)
    language = detect_language(file_path)
    if language is None:
        return [], []

    from tree_sitter import Language, Parser

    grammar = Language(_tree_sitter_language(language, file_path.suffix))
    parser = Parser(grammar)
    source_bytes = source.encode("utf-8")
    tree = parser.parse(source_bytes)
    symbols: list[CodeSymbol] = []
    references: list[CodeReference] = []

    def visit(node) -> None:
        if node.type in _SYMBOL_TYPES[language]:
            name = _symbol_name(node, source_bytes)
            if name:
                symbols.append(CodeSymbol(
                    name=name,
                    kind=_SYMBOL_TYPES[language][node.type],
                    start_line=node.start_point.row + 1,
                    end_line=node.end_point.row + 1,
                    source=_node_text(source_bytes, node),
                ))

        if node.type in _IMPORT_TYPES[language]:
            name = _import_name(node, language, source_bytes)
            if name:
                references.append(CodeReference(name, "import", node.start_point.row + 1))
        elif node.type in _CALL_TYPES[language]:
            name = _reference_name(node, source_bytes)
            relation_type = "call"
            if language == "ruby" and name in {"require", "require_relative"}:
                argument = _first_named_descendant(node, {"string", "string_content"})
                name = _node_text(source_bytes, argument).strip("'\\\"") if argument else ""
                relation_type = "import"
            if name:
                references.append(CodeReference(name, relation_type, node.start_point.row + 1))

        for child in node.children:
            visit(child)

    visit(tree.root_node)
    return symbols, references


def parse_python_file(path: str | Path) -> list[CodeSymbol]:
    file_path = Path(path)
    symbols, _ = parse_source(file_path, file_path.read_text(encoding="utf-8"))
    return symbols


def symbols_as_dicts(path: str | Path) -> list[dict]:
    return [asdict(symbol) for symbol in parse_python_file(path)]



def source_syntax_error(path: str | Path, source: str) -> str | None:
    """Return the first Tree-sitter syntax error without executing repository code."""
    file_path = Path(path)
    language = detect_language(file_path)
    if language is None:
        return f"Unsupported source language for {path}"

    from tree_sitter import Language, Parser

    grammar = Language(_tree_sitter_language(language, file_path.suffix))
    parser = Parser(grammar)
    tree = parser.parse(source.encode("utf-8"))
    if not tree.root_node.has_error:
        return None

    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type == "ERROR":
            row, column = node.start_point
            snippet = _node_text(source.encode("utf-8"), node).strip().splitlines()
            detail = snippet[0][:100] if snippet else "invalid syntax"
            return f"{language} syntax error at {row + 1}:{column + 1}: {detail}"
        if node.is_missing:
            row, column = node.start_point
            return f"{language} syntax error at {row + 1}:{column + 1}: missing {node.type}"
        stack.extend(reversed(node.children))
    return f"{language} syntax error: parser reported an invalid syntax tree"
