import json
import shutil
from pathlib import Path

import pytest

from codedict import __version__
from codedict.cli import main
from codedict.evaluate import audit, run_eval
from codedict.indexer import index_project
from codedict.query import (
    _bridges, find_symbols, group_modules, module_for, routes_text, search, tables_text,
)
from codedict.render_ai import module_map, write_ai
from codedict.render_human import write_docs
from codedict.store import connect
from codedict.walker import list_files

FIXTURE = Path(__file__).parent / "fixture"


@pytest.fixture(scope="module")
def indexed(tmp_path_factory):
    root = tmp_path_factory.mktemp("core") / "fx"
    shutil.copytree(FIXTURE, root)
    summary = index_project(root, verbose=False)
    assert summary["errors"] == 0
    con = connect(root)
    yield root, con
    con.close()


def test_search_stems_and_literal_filters(indexed):
    _, con = indexed
    assert search(con, "salvar pedido", 1)[0]["qualified"] == "dbo.usp_SaveOrder"
    # `_` in a symbol name is literal, not a SQL LIKE wildcard.
    assert find_symbols(con, "uspXSaveOrder") == []
    assert find_symbols(con, "usp_SaveOrder")
    assert routes_text(con, "%") == "No routes found."
    assert tables_text(con, "%") == "No SQL table references found."
    from codedict.query import is_test_path
    assert is_test_path("src/OrderTest.java") and is_test_path("tests/test_x.py")
    assert not is_test_path("src/Contest.java")


def test_group_modules_adaptive(indexed):
    _, con = indexed
    all_files = {r["path"] for r in con.execute("SELECT path FROM files")}
    default = group_modules(con)
    assert default and sum(len(v) for v in default.values()) == len(all_files)
    small = group_modules(con, max_symbols=2)
    assert len(small) > len(default)
    flat = [f for fs in small.values() for f in fs]
    assert sorted(flat) == sorted(all_files) and len(flat) == len(set(flat))
    some_file = next(iter(all_files))
    assert module_for(con, some_file, small) in small
    assert module_for(con, "missing/nope.py", small) is None


def test_walker_ignores(tmp_path):
    root = tmp_path / "walk"
    files = [
        "app.py", "src/ok.py", "src/wwwroot/lib/nested.py", "wwwroot/lib/vendor.py",
        "node_modules/pkg/index.py", "ignored/skip.py", "README.md", ".env",
    ]
    for rel in files:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x = 1\n", encoding="utf-8")
    (root / ".codedictignore").write_text("# comment\nignored/*.py\n", encoding="utf-8")
    assert list_files(root, {".py"}) == ["app.py", "src/ok.py"]
    assert list_files(root, {".md"}) == ["README.md"]


def test_render_docs_external_out_dir(tmp_path):
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "util.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    assert index_project(root, verbose=False)["errors"] == 0
    con = connect(root)
    out = tmp_path / "external_docs"
    write_docs(con, root, out_dir=out)
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert "modules/" in readme and "greet" in readme
    mod = next((out / "modules").glob("*.md"))
    doc = mod.read_text(encoding="utf-8")
    import re
    m = re.search(r"\]\(([^)#]+util\.py)[^)]*\)", doc)
    assert m
    link = m.group(1)
    assert (mod.parent / link).resolve() == (root / "src" / "util.py").resolve()
    con.close()


def test_render_ai_module_map(indexed):
    _, con = indexed
    mods = group_modules(con)
    label = next(iter(mods))
    out = module_map(con, label)
    assert any(p in out for p in mods[label])
    unknown = module_map(con, "does-not-exist-xyz")
    assert "Unknown module" in unknown


def test_bridges_cache_refreshes(tmp_path):
    pkg = tmp_path / "package.json"
    pkg.write_text('{"scripts": {"report": "tsx scripts/report.ts"}}', encoding="utf-8")
    assert _bridges(tmp_path, 'run("npm run report")') == "npm run report = scripts/report.ts"
    pkg.write_text('{"scripts": {"report": "node scripts/report.js"}}', encoding="utf-8")
    # Same-second edits can share mtime on coarse filesystems; bump mtime explicitly.
    import os
    current = pkg.stat().st_mtime
    os.utime(pkg, (current + 1, current + 1))
    assert _bridges(tmp_path, 'run("npm run report")') == "npm run report = scripts/report.js"


def test_cli_flow_note_eval_and_version(tmp_path, capsys):
    root = tmp_path / "proj"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "tax.py").write_text(
        '"""Tax helpers."""\n\ndef add_tax(amount):\n    """Adds tax to the amount."""\n    return helper(amount)\n',
        encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["--version"])
    assert __version__ in capsys.readouterr().out

    main(["--root", str(root), "index"])
    summary = json.loads(capsys.readouterr().out)
    assert summary["errors"] == 0 and summary["changed"] == 1
    assert (root / ".codedict" / "ai" / "INDEX.md").exists()
    assert (root / ".codedict" / "docs" / "README.md").exists()

    main(["--root", str(root), "note", "pkg.tax.add_tax", "Finance-approved rule"])
    assert "note saved" in capsys.readouterr().out

    custom_docs = tmp_path / "custom_docs"
    main(["--root", str(root), "index", "--docs-out", str(custom_docs)])
    assert json.loads(capsys.readouterr().out)["changed"] == 0
    assert (custom_docs / "README.md").exists()
    main(["--root", str(root), "index", "--docs-out", "relative_docs"])
    assert json.loads(capsys.readouterr().out)["changed"] == 0
    assert (root / "relative_docs" / "README.md").exists()

    main(["--root", str(root), "index", "--rebuild", "--no-ai", "--no-docs"])
    assert json.loads(capsys.readouterr().out)["parsed"] >= 1
    con = connect(root)
    from codedict.query import show_text
    card = show_text(con, root, "pkg.tax.add_tax")
    assert "Finance-approved rule" in card and "Adds tax to the amount." in card
    con.close()

    gold = tmp_path / "gold.toml"
    gold.write_text('[[search]]\nquery = "adds tax amount"\nexpect = "pkg.tax.add_tax"\n', encoding="utf-8")
    main(["--root", str(root), "eval", str(gold)])
    eval_out = capsys.readouterr().out
    assert "SEARCH (1 cases): recall@1 100%" in eval_out

    main(["--root", str(root), "modules"])
    assert "files)" in capsys.readouterr().out
    main(["--root", str(root), "agent-snippet"])
    assert "codedict search" in capsys.readouterr().out


def test_incremental_removal(tmp_path):
    root = tmp_path / "inc"
    root.mkdir()
    (root / "a.py").write_text("def a():\n    return b()\n", encoding="utf-8")
    (root / "b.py").write_text("def b():\n    return 1\n", encoding="utf-8")
    first = index_project(root, verbose=False)
    assert first["changed"] == 2
    (root / "b.py").unlink()
    second = index_project(root, verbose=False)
    assert second["removed"] == 1 and second["changed"] == 0
    con = connect(root)
    paths = [r["path"] for r in con.execute("SELECT path FROM files")]
    assert paths == ["a.py"]
    assert con.execute("SELECT COUNT(*) FROM symbols WHERE name = 'b'").fetchone()[0] == 0
    con.close()


def test_eval_and_audit(indexed):
    root, con = indexed
    out = run_eval(con, root, FIXTURE / "gold.toml")
    assert "CALLS (4 edges): found 100%" in out
    assert "SYMBOLS (1): found 100%" in out
    assert "FAILURES" not in out
    sample = audit(con, root, "calls", 3, "high", 1)
    assert "Audit 3 of" in sample and "[high]" in sample
    missed = audit(con, root, "missed", 3, None, 1)
    assert "external" in missed or "Sample 0" in missed


def test_mcp_tools(indexed, monkeypatch):
    import sys
    import types
    root, _ = indexed
    captured = {}

    class FakeServer:
        def __init__(self, name):
            self.name = name
            self.tools = {}

        def tool(self):
            def decorate(fn):
                self.tools[fn.__name__] = fn
                return fn
            return decorate

        def run(self):
            captured["tools"] = self.tools

    server_mod = types.ModuleType("mcp.server.mcpserver")
    server_mod.MCPServer = FakeServer
    server_pkg = types.ModuleType("mcp.server")
    server_pkg.mcpserver = server_mod
    mcp_pkg = types.ModuleType("mcp")
    mcp_pkg.server = server_pkg
    monkeypatch.setitem(sys.modules, "mcp", mcp_pkg)
    monkeypatch.setitem(sys.modules, "mcp.server", server_pkg)
    monkeypatch.setitem(sys.modules, "mcp.server.mcpserver", server_mod)
    from codedict.mcp_server import run
    run(root)
    tools = captured["tools"]
    assert {"code_overview", "code_module", "code_search", "code_show", "code_callers",
            "code_callees", "code_routes", "code_tables", "code_modules"} <= set(tools)
    assert "Key symbols" in tools["code_overview"](1000)
    assert "calcular_imposto" in tools["code_search"]("imposto")
    card = tools["code_show"]("OrdersController.Get, TaxCalculator.calcular_imposto")
    assert "GET /api/Orders/{id}" in card and "calcular_imposto" in card
    assert "GET    /api/Orders/{id}" in tools["code_routes"]("Orders")
    assert "dbo.Orders" in tools["code_tables"]("Orders")
    assert "files)" in tools["code_modules"]()
    assert "get_tax" in tools["code_callers"]("TaxCalculator.calcular_imposto")
