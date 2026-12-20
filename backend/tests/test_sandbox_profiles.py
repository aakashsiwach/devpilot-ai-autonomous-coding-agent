from app.sandbox.profiles import select_test_profiles


def test_selects_fixed_profiles_for_all_supported_languages():
    files = {
        "src/main.py": "print('hi')\n",
        "src/main.js": "export const value = 1;\n",
        "src/main.tsx": "export const App = () => <div />;\n",
        "src/Main.java": "class Main {}\n",
        "src/greeter.rb": "class Greeter; end\n",
        "pyproject.toml": "[tool.pytest.ini_options]\n",
        "package.json": '{"scripts":{"test":"node --test"}}\n',
        "pom.xml": "<project/>\n",
        "Gemfile": "source 'https://rubygems.org'\n",
        "Rakefile": "task :test\n",
    }
    profiles = select_test_profiles(files)
    assert [item["id"] for item in profiles] == [
        "python-pytest",
        "node-package-test",
        "java-maven-test",
        "ruby-bundle-test",
    ]


def test_profile_selection_uses_safe_fallbacks_without_dependency_manifests():
    files = {
        "src/main.ts": "export const answer: number = 42;\n",
        "src/Main.java": "class Main {}\n",
        "lib/greeter.rb": "class Greeter; end\n",
    }
    profiles = select_test_profiles(files)
    assert {item["id"] for item in profiles} == {
        "typescript-test",
        "java-compile",
        "ruby-minitest",
    }
    java_profile = next(item for item in profiles if item["id"] == "java-compile")
    assert java_profile["source_paths"] == ["src/Main.java"]


def test_profile_selection_refuses_unsupported_only_workspaces():
    import pytest
    with pytest.raises(ValueError, match="supported-language"):
        select_test_profiles({"README.md": "docs only"})
