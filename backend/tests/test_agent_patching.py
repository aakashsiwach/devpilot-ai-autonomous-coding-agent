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
