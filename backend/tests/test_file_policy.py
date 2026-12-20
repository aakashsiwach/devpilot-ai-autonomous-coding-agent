from app.rag.file_policy import should_index_path


def test_allows_small_python_files():
    assert should_index_path("src/auth.py", 120)


def test_allows_supported_languages_and_skips_generated_files():
    assert should_index_path("src/auth.ts", 120)
    assert should_index_path("src/Main.java", 120)
    assert should_index_path("lib/greeter.rb", 120)
    assert not should_index_path("README.md", 120)
    assert not should_index_path("node_modules/pkg/file.py", 120)
    assert not should_index_path(".venv/lib/site.py", 120)


def test_skips_secrets_and_unsafe_paths():
    assert not should_index_path(".env", 50)
    assert not should_index_path("keys/id_rsa", 100)
    assert not should_index_path("../outside.py", 100)
    assert not should_index_path("/absolute.py", 100)
    assert not should_index_path("src\\outside.py", 100)


def test_enforces_file_size():
    assert not should_index_path("large.py", 250_001)
    assert not should_index_path("empty.py", 0)
