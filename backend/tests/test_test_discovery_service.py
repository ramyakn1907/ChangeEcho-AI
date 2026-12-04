"""Unit tests for static repository test discovery service."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.schemas.test_discovery import DiscoveryMethod
from app.services.test_discovery_service import discover_repository_tests


def test_python_pytest_unittest_fixtures_js_ts_and_other_languages(tmp_path: Path) -> None:
    # Python pytest with fixture
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_billing.py").write_text(
        "import pytest\nfrom app.billing import calc\n\n"
        "@pytest.fixture\ndef sample_amt():\n    return 10\n\n"
        "def test_calc_ok(sample_amt):\n    assert calc(sample_amt) == 10\n",
        encoding="utf-8",
    )
    # Python unittest
    (tmp_path / "tests" / "test_orders_ut.py").write_text(
        "import unittest\n\n"
        "class OrderTests(unittest.TestCase):\n"
        "    def test_order_create(self):\n"
        "        self.assertTrue(True)\n",
        encoding="utf-8",
    )
    # JS Jest
    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "cart.test.js").write_text(
        "import { add } from '../src/cart';\ntest('adds item', () => {});\n",
        encoding="utf-8",
    )
    # TS Vitest
    (tmp_path / "frontend" / "price.spec.ts").write_text(
        "import { describe, it } from 'vitest';\nit('computes tax', () => {});\n",
        encoding="utf-8",
    )
    # Playwright
    (tmp_path / "e2e").mkdir()
    (tmp_path / "e2e" / "checkout.spec.ts").write_text(
        "import { test } from '@playwright/test';\ntest('checkout flow', async () => {});\n",
        encoding="utf-8",
    )
    # Unsupported language conservative pattern
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "math_test.go").write_text("package math\nfunc TestAdd() {}\n", encoding="utf-8")

    # Ignored dirs & AST parse failure & oversized file
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "ignore.test.js").write_text("test('x', () => {});", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "test_cache.py").write_text("def test_x(): pass", encoding="utf-8")
    (tmp_path / "tests" / "test_broken.py").write_text("def test_bad(:\n    pass\n", encoding="utf-8")
    (tmp_path / "tests" / "test_huge.py").write_text("def test_big():\n    x = '" + "a" * 5000 + "'\n", encoding="utf-8")

    scan = discover_repository_tests(tmp_path, max_file_size_bytes=2048)

    ids = {t.test_identifier: t for t in scan.discovered_tests}
    assert "tests/test_billing.py::test_calc_ok" in ids
    py_t = ids["tests/test_billing.py::test_calc_ok"]
    assert py_t.framework == "pytest"
    assert py_t.discovery_method == DiscoveryMethod.AST_DISCOVERY
    assert py_t.framework_info is not None
    assert "sample_amt" in py_t.framework_info.fixtures_used

    ut_t = ids["tests/test_orders_ut.py::OrderTests::test_order_create"]
    assert ut_t.framework == "unittest"

    assert ids["frontend/cart.test.js::adds item"].framework == "jest"
    assert ids["frontend/price.spec.ts::computes tax"].framework == "vitest"
    assert ids["e2e/checkout.spec.ts::checkout flow"].framework == "playwright"
    assert ids["pkg/math_test.go::math_test"].framework == "pattern_only"

    # Ignored & oversized & broken not in discovered_tests
    assert not any("node_modules" in k for k in ids)
    assert not any("__pycache__" in k for k in ids)
    assert not any("test_huge" in k for k in ids)
    assert any("AST parse failed" in w for w in scan.warnings)
    assert any("oversized" in w.lower() for w in scan.warnings)


def test_symlink_rejection(tmp_path: Path) -> None:
    real_file = tmp_path / "real_test.py"
    real_file.write_text("def test_real():\n    assert True\n", encoding="utf-8")
    sym_file = tmp_path / "test_sym.py"
    try:
        sym_file.symlink_to(real_file)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows host.")

    scan = discover_repository_tests(tmp_path)
    assert not any("test_sym" in t.test_file_path for t in scan.discovered_tests)
    assert any("symbolic link" in w.lower() for w in scan.warnings)
