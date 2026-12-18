import shutil
from pathlib import Path

import pytest

from codedict.indexer import index_project
from codedict.query import callers_text, routes_text, search_text, show_text, tables_text
from codedict.render_ai import overview, write_ai
from codedict.render_human import write_docs
from codedict.store import connect

FIXTURE = Path(__file__).parent / "fixture"


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("proj") / "fx"
    shutil.copytree(FIXTURE, root)
    summary = index_project(root, verbose=False)
    assert summary["errors"] == 0
    con = connect(root)
    write_ai(con, root)
    write_docs(con, root)
    yield root, con
    con.close()


def test_symbols_per_language(project):
    _, con = project
    kinds = dict(con.execute("SELECT f.lang, COUNT(*) FROM symbols s JOIN files f ON f.id = s.file_id GROUP BY f.lang"))
    for lang in ("python", "csharp", "typescript", "sql", "rust"):
        assert kinds.get(lang, 0) > 0, lang


def test_cross_file_calls(project):
    _, con = project
    out = callers_text(con, "TaxCalculator.calcular_imposto")
    assert "get_tax" in out and "[high]" in out
    assert "usp_SaveOrder" in callers_text(con, "dbo.usp_RecalcTotal")
    assert "OrderService.Save" in callers_text(con, "usp_SaveOrder")
    assert "run_server" in callers_text(con, "Server.start") and "Server.work" in callers_text(con, "Server.start")


def test_routes_and_tables(project):
    _, con = project
    routes = routes_text(con)
    assert "/api/Orders/{id}" in routes and "/orders/{order_id}/tax" in routes and "PAGE" in routes
    assert "dbo.Orders" in tables_text(con)


def test_search_and_show(project):
    root, con = project
    assert "calcular_imposto" in search_text(con, "imposto")
    card = show_text(con, root, "OrdersController.Get")
    assert "GET /api/Orders/{id}" in card and "Busca um pedido" in card


def test_outputs(project):
    root, con = project
    assert (root / ".codedict/ai/INDEX.md").exists()
    assert (root / ".codedict/docs/README.md").exists()
    assert "Key symbols" in overview(con, 2000)


def test_incremental(project):
    root, _ = project
    f = root / "src/billing/repo.py"
    f.write_text(f.read_text() + "\n\ndef purge():\n    pass\n")
    s = index_project(root, verbose=False)
    assert s["changed"] == 1


def test_class_graph_helpers_every_language():
    import re
    from codedict.config import load_languages
    from codedict.resolve import _bases, _var_types
    assert _bases("internal sealed class OrdersPanel : TabPanel") == ["TabPanel"]
    assert _bases("public class A : Base<int>, IFoo where T : new()") == ["Base", "IFoo"]
    assert _bases("public class A extends B implements C, D") == ["B", "C", "D"]
    assert _bases("internal sealed partial class MainWindow") == []
    assert _bases("class Repo(base.Base, Mixin, metaclass=Meta):") == ["Base", "Mixin"]
    rx = {c.name: [re.compile(p) for p in c.types] for c in load_languages().values()}
    t = _var_types("private TagList customerTags;\nvar delete = new StyledButton();\nvoid F(Customer c, int n) {}", rx["csharp"])
    assert t["customerTags"] == "TagList" and t["delete"] == "StyledButton" and t["c"] == "Customer"
    assert _var_types("def f(repo: OrderRepo):\n    self.calc = TaxCalc()", rx["python"]) == {"repo": "OrderRepo", "calc": "TaxCalc"}
    assert _var_types("constructor(private repo: OrderRepo) { this.calc = new TaxCalc(); }", rx["typescript"]) == {
        "repo": "OrderRepo", "calc": "TaxCalc"}
    assert _var_types("func (c *Command) Run() {\n\tsrv := &Server{}\n}", rx["go"]) == {"c": "Command", "srv": "Server"}
    assert _bases("pub trait Worker: Send + Clone") == ["Send", "Clone"]
    assert _bases("pub trait W: Send + std::fmt::Debug") == ["Send", "Debug"]
    assert _var_types("let srv = Server::new(a);\nfn f(repo: &OrderRepo) {}\nlet c: crate::Cache<String> = d;", rx["rust"]) == {
        "srv": "Server", "repo": "OrderRepo", "c": "Cache"}
    assert _var_types("fn g(w: &dyn Worker, x: impl Send, b: Box<dyn Worker>, r: &'a mut Server) {}\n"
                      "let s = &Server::new(a);\nlet bx = Box::new(Server::new(a));", rx["rust"]) == {
        "w": "Worker", "x": "Send", "b": "Worker", "r": "Server", "s": "Server", "bx": "Server"}
    assert _var_types("let a: Arc<Mutex<Server>> = x;\nfn f(p: &&Server, q: *mut Worker) {}\n"
                      "let b = Arc::new(Mutex::new(Server::new()));", rx["rust"]) == {
        "a": "Server", "p": "Server", "q": "Worker", "b": "Server"}
    assert _var_types("let a: std::sync::Arc<tokio::sync::Mutex<Server>> = x;\n"
                      "let b = std::sync::Arc::new(Server::new());\n"
                      "let c: std::collections::HashMap<String, Server> = y;", rx["rust"]) == {
        "a": "Server", "b": "Server", "c": "HashMap"}


def test_bridges(tmp_path):
    from codedict.query import _bridges
    (tmp_path / "package.json").write_text('{"scripts": {"report": "tsx scripts/report.ts"}}', encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "sync.py").write_text("", encoding="utf-8")
    (tmp_path / "src" / "bin").mkdir(parents=True)
    (tmp_path / "src" / "main.rs").write_text("", encoding="utf-8")
    (tmp_path / "src" / "bin" / "report.rs").write_text("", encoding="utf-8")
    (tmp_path / "crates" / "tool" / "src").mkdir(parents=True)
    (tmp_path / "crates" / "tool" / "src" / "main.rs").write_text("", encoding="utf-8")
    code = ('Run("npm run report -- x"); sh("python -m tools.sync"); sh("go run ./missing"); '
            'sh("cargo run"); sh("cargo run --bin report -- -v"); sh("cargo run --package tool"); '
            'sh("cargo run --bin nope"); sh("cargo run --manifest-path crates/tool/Cargo.toml --bin tool")')
    assert _bridges(tmp_path, code) == ("npm run report = scripts/report.ts, python -m tools.sync = tools/sync.py, "
                                        "cargo run = src/main.rs, cargo run --bin report = src/bin/report.rs, "
                                        "cargo run --package tool = crates/tool/src/main.rs, "
                                        "cargo run --manifest-path crates/tool/Cargo.toml --bin tool = crates/tool/src/main.rs")


def test_cargo_bridges_with_manifests(tmp_path):
    from codedict.query import _bridges
    (tmp_path / "Cargo.toml").write_text('[package]\nname = "app"\nversion = "0.1.0"\n', encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.rs").write_text("", encoding="utf-8")
    (tmp_path / "services" / "worker" / "src").mkdir(parents=True)
    (tmp_path / "services" / "worker" / "Cargo.toml").write_text(
        '[package]\nname = "worker"\nversion = "0.1.0"\n', encoding="utf-8")
    (tmp_path / "services" / "worker" / "src" / "main.rs").write_text("", encoding="utf-8")
    (tmp_path / "examples").mkdir()
    (tmp_path / "examples" / "demo.rs").write_text("", encoding="utf-8")
    code = ('sh("cargo run --bin app"); sh("cargo run --bin nope"); sh("cargo run -p worker"); '
            'sh("cargo run --example demo")')
    assert _bridges(tmp_path, code) == ("cargo run --bin app = src/main.rs, "
                                        "cargo run -p worker = services/worker/src/main.rs, "
                                        "cargo run --example demo = examples/demo.rs")


def test_rust(project):
    import json
    from codedict.query import ENTRY_FILES, _used_constants, callees_text, is_test_path
    root, con = project
    rows = {r["qualified"]: r for r in con.execute(
        "SELECT s.kind, s.qualified, s.doc, s.signature, s.decorators, s.private, s.start_line, f.path "
        "FROM symbols s JOIN files f ON f.id = s.file_id WHERE f.lang = 'rust'")}
    assert rows["Server"]["kind"] == "struct" and "TCP server" in rows["Server"]["doc"]
    # doc comments and attributes are not part of the signature; start_line is the attribute line (as in C#)
    assert rows["Server"]["signature"] == "pub struct Server" and rows["Server"]["start_line"] == 4
    assert json.loads(rows["Server"]["decorators"]) == ["#[derive(Debug)]"]
    assert rows["retries"]["doc"] == "How many retries the server attempts."  # #[doc = "..."]
    assert rows["Worker"]["kind"] == "interface" and rows["Worker.work"]["kind"] == "method"
    assert not rows["Worker.work"]["private"] and not rows["Server.work"]["private"]  # trait members are public
    assert rows["Server.handle"]["private"] and rows["make_addr"]["private"] and not rows["Server.start"]["private"]
    # impl blocks: inherent and trait impls both hang off the type, not the trait
    for q in ("Server.new", "Server.start", "Server.handle", "Server.work"):
        assert rows[q]["kind"] == "method", q
    assert rows["Routes"]["kind"] == "type" and rows["State"]["kind"] == "enum"
    assert rows["inner.deep"]["kind"] == "function" and "Logs that the server is up" in rows["announce"]["doc"]
    assert "missing" not in rows  # `mod missing;` only points at another file
    assert rows["announce_it"]["kind"] == "macro"
    out = callees_text(con, "Server.start")  # self.handle() and crate::announce() both resolve
    assert "Server.handle" in out and "announce" in out and "[high]" in out
    assert "`Server`" in callees_text(con, "Server.new") and "announce_it" in callees_text(con, "use_announce_macro")
    assert "run_worker" in callers_text(con, "Worker.work")  # `&dyn Worker` dispatch links to the trait method
    assert "run_server" in callers_text(con, "Server.work")  # impl method wins over the trait declaration
    assert "run_greeter" in callers_text(con, "Greeter.greet")  # `impl Greeter for Echo` inherits the default method
    assert "/servers " in routes_text(con) and "/servers/{id}" in routes_text(con)
    assert rows["get_server"]["doc"] == "Gets one server by id."  # block doc comment
    assert "GET /servers/{id}" in show_text(con, root, "get_server")
    assert _used_constants(root, rows["retries"], "MAX_RETRIES") and \
        "pub const MAX_RETRIES" in _used_constants(root, rows["retries"], "MAX_RETRIES")[0]
    assert is_test_path("src/rust/tests.rs")
    assert {"main.rs", "lib.rs", "build.rs"} <= ENTRY_FILES


def test_rust_edge_cases(tmp_path, capsys):
    from codedict.cli import main
    from codedict.query import callees_text, callers_text, routes_text
    root = tmp_path / "edge"
    (root / "src" / "server").mkdir(parents=True)
    (root / "src" / "server" / "mod.rs").write_text(
        "pub struct Server { addr: String }\n"
        "pub trait Worker { fn work(&self); }\n"
        "impl Server {\n"
        "    pub fn new(addr: String) -> Self { Self { addr } }\n"
        "    pub fn start(&self) { self.handle(); }\n"
        "    pub fn copy(&self) -> Self {\n"
        "        let other: Self = Self::new(String::new());\n"
        "        other.start();\n"
        "        other\n"
        "    }\n"
        "    pub fn chain(&self) { self.copy().start(); }\n"
        "    pub(crate) fn crate_vis(&self) {}\n"
        "    fn handle(&self) { fn local() {} local(); }\n"
        "}\n"
        "impl Worker for Server { fn work(&self) { self.start(); } }\n"
        "impl std::error::Error for Server {}\n"
        "pub fn announce() {}\n"
        "pub fn run_chain() {\n"
        "    Server::new(String::new()).start();\n"
        "    crate::server::announce();\n"
        "}\n", encoding="utf-8")
    (root / "src" / "client.rs").write_text(
        "use crate::server::{Server, Worker};\n"
        "pub fn go() {\n"
        "    Box::new(Server::new(String::new())).start();\n"
        "    <Server as Worker>::work(&Server::new(String::new()));\n"
        "}\n", encoding="utf-8")
    (root / "src" / "web.rs").write_text(
        "async fn get_item() {}\n"
        "async fn list_items() {}\n"
        "fn routes() {\n"
        "    Router::new()\n"
        "        .nest(\"/api\", Router::new().route(\"/items/{id}\", get(get_item)))\n"
        "        .route(\"/items\", on(MethodFilter::GET | MethodFilter::POST, list_items))\n"
        "        .route(\"/health\", get(move || async { \"ok\".into_response() }))\n"
        "        .route(\"/service\", get_service(list_items));\n"
        "}\n"
        "#[get(r\"/raw\")]\n"
        "fn raw() {}\n"
        "#[route(\"/both\", method = \"GET\", method = \"POST\")]\n"
        "fn both() {}\n"
        "#[trace(\"/trace\")]\n"
        "fn traced() {}\n", encoding="utf-8")
    (root / "src" / "traits.rs").write_text(
        "pub enum Color { Red }\n"
        "pub trait Paint { fn paint(&self); }\n"
        "impl Paint for Color {}\n"
        "pub fn use_color(c: &Color) { c.paint(); }\n", encoding="utf-8")
    (root / "src" / "docs.rs").write_text(
        "/// Macro doc.\n"
        "#[macro_export]\n"
        "macro_rules! make { () => {}; }\n"
        "macro_rules! hidden { () => {}; }\n"
        "#[doc = \"Function doc.\"]\n"
        "pub fn documented() {}\n"
        "/// Uses `https://<host>` and Vec<String>.\n"
        "#[allow(dead_code)] // trailing comment\n"
        "pub fn placeholder() {}\n"
        "pub struct Tuple(pub i32, String);\n"
        "pub fn closures() {\n"
        "    let cb = |x: i32| x + 1;\n"
        "    cb(1);\n"
        "}\n", encoding="utf-8")
    summary = index_project(root, verbose=False)
    assert summary["errors"] == 0
    con = connect(root)
    assert "run_chain" in callers_text(con, "Server.start")
    assert "Server.copy" in callers_text(con, "Server.start")
    assert "Server.chain" in callers_text(con, "Server.start")
    assert "go" in callers_text(con, "Server.start")
    assert "go" in callers_text(con, "Server.work")
    assert "run_chain" in callers_text(con, "announce") and "[high]" in callers_text(con, "announce")
    assert "use_color" in callers_text(con, "Paint.paint")  # enum + empty trait impl default method
    routes = routes_text(con)
    for route in ("/api/items/{id}", "/items", "/health", "/service", "/raw", "/both", "/trace"):
        assert route in routes
    assert "GET    /items" in routes and "POST   /items" in routes
    assert "GET    /both" in routes and "POST   /both" in routes and "TRACE  /trace" in routes
    assert "into_response" not in routes
    rows = {r["name"]: r for r in con.execute(
        "SELECT s.name, s.private, s.kind, s.signature, s.doc, s.decorators, f.path FROM symbols s "
        "JOIN files f ON f.id = s.file_id WHERE f.lang = 'rust'")}
    assert rows["make"]["signature"] == "macro_rules! make" and "Macro doc" in rows["make"]["doc"]
    assert rows["make"]["private"] == 0 and rows["hidden"]["private"] == 1
    assert rows["documented"]["doc"] == "Function doc." and rows["documented"]["decorators"] is None
    assert rows["placeholder"]["doc"] == "Uses `https://<host>` and Vec<String>."
    assert rows["placeholder"]["signature"] == "pub fn placeholder()"
    assert rows["Tuple"]["signature"] == "pub struct Tuple(pub i32, String)"
    assert rows["cb"]["kind"] == "function" and rows["cb"]["signature"] == "let cb = |x: i32|"
    assert rows["handle"]["private"] == 1
    assert rows["crate_vis"]["private"] == 0
    assert rows["local"]["private"] == 1  # nested item inside a method is not a trait member
    assert "Server.work" in callees_text(con, "Server.copy") or "Server.start" in callees_text(con, "Server.copy")
    main(["--root", str(root), "stats"])
    assert "parse errors" not in capsys.readouterr().out


def test_claude_code_hook_and_setup(project, tmp_path):
    import json
    from codedict.claude_code import MARK, hook, setup
    root, _ = project
    ask = lambda p: hook({"hook_event_name": "UserPromptSubmit", "cwd": str(root / "src"), "prompt": p})
    assert "calcular_imposto" in ask("where is the tax amount calculated?")
    assert ask("thanks, looks great") == "" and ask("/help") == ""
    s, mem = tmp_path / "settings.json", tmp_path / "CLAUDE.md"
    s.write_text('{"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "x"}]}]}}')
    mem.write_text("# my notes\n", encoding="utf-8")
    setup(s), setup(s)  # idempotent
    d = json.loads(s.read_text())
    assert d["model"] == "opus" and d["hooks"]["Stop"] and sum(MARK in json.dumps(v) for v in d["hooks"].values()) == 3
    assert mem.read_text(encoding="utf-8").count("codedict:start") == 1 and mem.read_text(encoding="utf-8").startswith("# my notes")
    setup(s, remove=True)
    d = json.loads(s.read_text())
    assert MARK not in json.dumps(d) and d["hooks"] == {"Stop": [{"hooks": [{"type": "command", "command": "x"}]}]}
    assert mem.read_text(encoding="utf-8") == "# my notes\n"
    assert (root / ".codedict" / ".gitignore").read_text() == "*\n"
    from codedict.claude_code import permissions, with_command
    exe = "C:/py/Scripts/codedict.exe"  # pip scripts dir not on PATH: the agent must get the full path
    assert with_command("run `codedict show A`", exe) == f"run `{exe} show A`"
    assert permissions(exe) == ["Bash(codedict:*)", f"Bash({exe}:*)", "PowerShell(codedict *)", f"PowerShell({exe} *)"]


def test_stem():
    from codedict.query import _stem
    assert [_stem(w) for w in ("parsed", "running", "sends", "exclusao", "geracao", "pagamento", "acao")] == [
        "pars", "run", "send", "exclu", "gera", "paga", None]  # 'acao': stem too short to search


def test_used_constants(tmp_path):
    from codedict.query import _used_constants
    (tmp_path / "a.cs").write_text("class A {\n  private static readonly string Folder =\n    \"x\";\n"
                                   "  void F() {\n    Use(Folder);\n  }\n}\n", encoding="utf-8")
    r = {"path": "a.cs", "start_line": 4, "end_line": 6}
    assert _used_constants(tmp_path, r, "Use(Folder);") == [
        '    uses Folder: private static readonly string Folder = "x"; (a.cs:2)']
