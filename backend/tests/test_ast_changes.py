"""Unit tests for Python AST-based change detection."""

from app.services.ast_change_service import detect_python_ast_changes


def test_added_function() -> None:
    old = "def existing():\n    return 1\n"
    new = "def existing():\n    return 1\n\ndef added_fn(x: int) -> int:\n    return x + 1\n"
    res = detect_python_ast_changes(old, new, language="python")
    assert res.supported is True
    assert not res.warnings
    assert len(res.symbol_changes) == 1
    sym = res.symbol_changes[0]
    assert sym.symbol_name == "added_fn"
    assert sym.change_type == "added"
    assert sym.symbol_type == "function"


def test_modified_function_body_vs_signature() -> None:
    old = "def calc(a: int, b: int) -> int:\n    return a + b\n"
    new_body = "def calc(a: int, b: int) -> int:\n    total = a + b\n    return total\n"
    res = detect_python_ast_changes(old, new_body, language="python")
    assert len(res.symbol_changes) == 1
    sym = res.symbol_changes[0]
    assert sym.change_type == "modified"
    assert sym.signature_changed is False


def test_deleted_function() -> None:
    old = "def obsolete():\n    pass\n\ndef keep():\n    pass\n"
    new = "def keep():\n    pass\n"
    res = detect_python_ast_changes(old, new, language="python")
    assert len(res.symbol_changes) == 1
    assert res.symbol_changes[0].symbol_name == "obsolete"
    assert res.symbol_changes[0].change_type == "deleted"


def test_changed_function_signature() -> None:
    old = "def greet(name: str) -> str:\n    return f'Hi {name}'\n"
    new = "def greet(name: str, formal: bool = False) -> str:\n    return f'Hi {name}'\n"
    res = detect_python_ast_changes(old, new, language="python")
    assert len(res.symbol_changes) == 1
    sym = res.symbol_changes[0]
    assert sym.change_type == "modified"
    assert sym.signature_changed is True


def test_added_modified_and_deleted_class() -> None:
    old = "class OldCls:\n    pass\n\nclass MutatedCls:\n    x = 1\n"
    new = "class MutatedCls:\n    x = 2\n\nclass NewCls(Base):\n    pass\n"
    res = detect_python_ast_changes(old, new, language="python")
    by_name = {s.symbol_name: s for s in res.symbol_changes}
    assert by_name["OldCls"].change_type == "deleted"
    assert by_name["MutatedCls"].change_type == "modified"
    assert by_name["NewCls"].change_type == "added"


def test_added_and_removed_imports() -> None:
    old = "import os\nfrom sys import argv\n"
    new = "import json\nfrom sys import argv\n"
    res = detect_python_ast_changes(old, new, language="python")
    by_name = {(s.symbol_name, s.change_type) for s in res.symbol_changes}
    assert ("os", "deleted") in by_name
    assert ("json", "added") in by_name


def test_changed_decorators() -> None:
    old = "@cache\ndef compute(x):\n    return x\n"
    new = "@lru_cache(maxsize=128)\ndef compute(x):\n    return x\n"
    res = detect_python_ast_changes(old, new, language="python")
    assert len(res.symbol_changes) == 1
    assert res.symbol_changes[0].change_type == "modified"
    assert res.symbol_changes[0].signature_changed is True


def test_nested_functions_and_class_methods() -> None:
    old = (
        "class Service:\n"
        "    def process(self):\n"
        "        def helper():\n"
        "            return 1\n"
        "        return helper()\n"
    )
    new = (
        "class Service:\n"
        "    def process(self):\n"
        "        def helper():\n"
        "            return 2\n"
        "        return helper()\n"
    )
    res = detect_python_ast_changes(old, new, language="python")
    qual_names = {s.qualified_name: s for s in res.symbol_changes}
    assert "Service.process.helper" in qual_names
    assert qual_names["Service.process.helper"].symbol_type == "function"
    assert "Service.process" in qual_names
    assert qual_names["Service.process"].symbol_type == "method"


def test_async_functions_and_methods() -> None:
    old = ""
    new = (
        "async def fetch_data() -> dict:\n    return {}\n\n"
        "class Client:\n"
        "    async def send(self) -> None:\n        pass\n"
    )
    res = detect_python_ast_changes(old, new, language="python")
    by_qual = {s.qualified_name: s for s in res.symbol_changes}
    assert by_qual["fetch_data"].symbol_type == "async_function"
    assert by_qual["fetch_data"].is_async is True
    assert by_qual["Client.send"].symbol_type == "async_method"
    assert by_qual["Client.send"].is_async is True


def test_invalid_python_syntax_records_warning() -> None:
    old = "def ok():\n    return 1\n"
    new = "def broken(:\n    return 1\n"
    res = detect_python_ast_changes(old, new, language="python")
    assert res.supported is True
    assert res.symbol_changes == []
    assert len(res.warnings) == 1
    assert "syntax error" in res.warnings[0].lower()


def test_non_python_file_skipped() -> None:
    res = detect_python_ast_changes("const a = 1;", "const a = 2;", language="typescript")
    assert res.supported is False
    assert res.symbol_changes == []
    assert len(res.warnings) == 1
