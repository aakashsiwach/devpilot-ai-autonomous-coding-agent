from app.rag.parser import parse_source, source_syntax_error


def test_tree_sitter_symbol_extraction_supports_all_indexed_languages():
    samples = {
        "src/Main.java": "class Main { int value() { return 1; } }\n",
        "src/math.js": "export function add(a, b) { return a + b; }\n",
        "src/math.ts": "export function add(a: number, b: number): number { return a + b; }\n",
        "src/Button.tsx": "export const Button = () => <button>ok</button>;\n",
        "lib/greeter.rb": """class Greeter
  def hello(name)
    "hi #{name}"
  end
end
""",
    }
    for path, source in samples.items():
        symbols, _ = parse_source(path, source)
        assert symbols, path
        assert source_syntax_error(path, source) is None


def test_tree_sitter_reports_syntax_errors_for_non_python_languages():
    invalid = {
        "src/Main.java": "class Main { void run( { }",
        "src/math.js": "export function add(a, b) { return a + ; }",
        "src/math.ts": "export const add: number = ;",
        "src/Button.tsx": "export const Button = () => <button>unterminated;",
        "lib/greeter.rb": """class Greeter
 def hello(
end
""",
    }
    for path, source in invalid.items():
        error = source_syntax_error(path, source)
        assert error and "syntax error" in error.lower(), (path, error)
