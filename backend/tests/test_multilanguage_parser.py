from app.rag.chunker import chunk_source_text
from app.rag.parser import detect_language, parse_source


def test_supported_language_detection():
    assert detect_language("src/main.py") == "python"
    assert detect_language("src/main/java/App.java") == "java"
    assert detect_language("src/app.jsx") == "javascript"
    assert detect_language("src/app.tsx") == "typescript"
    assert detect_language("lib/app.rb") == "ruby"
    assert detect_language("README.md") is None


def test_java_parser_extracts_class_methods_and_constructor_calls():
    source = """
public class Greeter {
    public String greet(String name) {
        return name.trim();
    }
}
"""
    symbols, references = parse_source("src/Greeter.java", source)

    assert any(item.name == "Greeter" and item.kind == "class" for item in symbols)
    assert any(item.name == "greet" and item.kind == "method" for item in symbols)
    assert any(item.name.endswith("trim") and item.kind == "call" for item in references)


def test_javascript_parser_extracts_functions_and_imports():
    source = """
import { helper } from "./helper.js";
export function greet(name) {
    return helper(name);
}
"""
    symbols, references = parse_source("src/app.js", source)

    assert any(item.name == "greet" and item.kind == "function" for item in symbols)
    assert any(item.kind == "import" and "helper.js" in item.name for item in references)
    assert any(item.kind == "call" and "helper" in item.name for item in references)


def test_typescript_parser_extracts_interfaces_and_methods():
    source = """
export interface Greeting {
    text: string;
}
export class Greeter {
    greet(name: string): string {
        return name;
    }
}
"""
    symbols, _ = parse_source("src/app.ts", source)

    assert any(item.name == "Greeting" and item.kind == "interface" for item in symbols)
    assert any(item.name == "Greeter" and item.kind == "class" for item in symbols)
    assert any(item.name == "greet" and item.kind == "method" for item in symbols)


def test_ruby_parser_extracts_modules_methods_and_require_references():
    source = """
require_relative "helper"
class Greeter
  def greet(name)
    name
  end
end
"""
    symbols, references = parse_source("lib/greeter.rb", source)

    assert any(item.name == "Greeter" and item.kind == "class" for item in symbols)
    assert any(item.name == "greet" and item.kind == "method" for item in symbols)
    assert any(item.kind == "import" and "helper" in item.name for item in references)


def test_source_chunking_preserves_language_symbol_and_line_metadata():
    source = "export function greet(name) {\\n  return name;\\n}\\n"
    chunks = chunk_source_text("src/app.js", source, max_chars=600)

    assert chunks
    assert chunks[0].path == "src/app.js"
    assert chunks[0].symbol == "greet"
    assert chunks[0].chunk_type == "function"
    assert chunks[0].start_line == 1
