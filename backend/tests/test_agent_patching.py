from app.agents.patching import build_unified_diff, is_safe_source_path, validate_patch


def test_build_and_validate_safe_python_patch():
    path = "app/auth.py"
    original = "def is_valid(token):\n    return True\n"
    updated = "def is_valid(token):\n    return token != ''\n"
    diff = build_unified_diff({path: original}, {path: updated})

    assert "--- a/app/auth.py" in diff
    assert "+++ b/app/auth.py" in diff
    assert validate_patch(diff, {path: updated}, {path}) == []


def test_rejects_path_traversal_and_non_python_files():
    assert not is_safe_source_path("../outside.py")
    assert not is_safe_source_path("/tmp/outside.py")
    assert not is_safe_source_path("app\\outside.py")
    assert not is_safe_source_path("app/config.json")


def test_rejects_patch_for_file_not_in_retrieved_context():
    path = "app/auth.py"
    original = "def is_valid(token):\n    return True\n"
    updated = "def is_valid(token):\n    return False\n"
    diff = build_unified_diff({path: original}, {path: updated})

    errors = validate_patch(diff, {path: updated}, {"app/models.py"})
    assert any("not retrieved" in error for error in errors)


def test_rejects_invalid_python_syntax():
    path = "app/auth.py"
    original = "def is_valid(token):\n    return True\n"
    updated = "def is_valid(token)\n    return False\n"
    diff = build_unified_diff({path: original}, {path: updated})

    errors = validate_patch(diff, {path: updated}, {path})
    assert any("syntax error" in error for error in errors)


def test_rejects_empty_and_oversized_patches():
    assert validate_patch("", {}, set())
    path = "app/auth.py"
    content = "def fn():\n    return 1\n"
    diff = build_unified_diff({path: content}, {path: content + "\n# changed\n"})
    errors = validate_patch(diff, {path: content + "\n# changed\n"}, {path}, max_diff_chars=10)
    assert any("size limit" in error for error in errors)


def test_rejects_control_characters_in_patch_paths():
    assert not is_safe_source_path("app/bad\\x00name.py")
    assert not is_safe_source_path("app/bad\\x1fname.py")



def test_language_aware_patch_validation_accepts_all_indexed_languages():
    originals = {
        "src/Main.java": "class Main { int value() { return 1; } }\n",
        "src/math.js": "export function add(a, b) { return a + b; }\n",
        "src/math.ts": "export const add = (a: number, b: number): number => a + b;\n",
        "src/Button.tsx": "export const Button = () => <button>ok</button>;\n",
        "lib/greeter.rb": """class Greeter
  def hello(name)
    "hi #{name}"
  end
end
""",
    }
    updates = {
        "src/Main.java": "class Main { int value() { return 2; } }\n",
        "src/math.js": "export function add(a, b) { return a - b; }\n",
        "src/math.ts": "export const add = (a: number, b: number): number => a - b;\n",
        "src/Button.tsx": "export const Button = () => <button>hello</button>;\n",
        "lib/greeter.rb": """class Greeter
  def hello(name)
    "hello #{name}"
  end
end
""",
    }
    diff = build_unified_diff(originals, updates)
    assert validate_patch(diff, updates, set(originals)) == []


def test_language_aware_patch_validation_rejects_syntax_errors():
    cases = {
        "src/Main.java": "class Main { void run( { }",
        "src/math.js": "export function add(a, b) { return a + ; }",
        "src/math.ts": "export const add: number = ;",
        "src/Button.tsx": "export const Button = () => <button>unterminated;",
        "lib/greeter.rb": """class Greeter
 def hello(
end
""",
    }
    for path, invalid in cases.items():
        original = "valid source placeholder\n"
        diff = build_unified_diff({path: original}, {path: invalid})
        errors = validate_patch(diff, {path: invalid}, {path})
        assert any("syntax" in error.lower() for error in errors), (path, errors)


def test_supported_source_paths_are_allowed_but_untrusted_paths_are_not():
    assert is_safe_source_path("src/Main.java")
    assert is_safe_source_path("src/app.tsx")
    assert is_safe_source_path("lib/greeter.rb")
    assert not is_safe_source_path("../outside.java")
    assert not is_safe_source_path("src/secret.json")
