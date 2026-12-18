import shutil
from pathlib import Path

import pytest

from codedict.config import load_languages
from codedict.indexer import index_project
from codedict.query import callers_text, routes_text, search_text, show_text
from codedict.store import connect

FIXTURE = Path(__file__).parent / "fixture"

FILES = {
    "c/point.c": """#include "point.h"
// Adds two numbers.
static int add(int a, int b) {
    return helper(a) + b;
}
typedef struct Point { int x; } Point;
int main(void) { return add(1, 2); }
""",
    "cpp/shape.cpp": """#include "shape.hpp"
// Base shape.
class Shape : public Base {
public:
    int area() const { return helper(); }
    int helper() const { return 1; }
};
int Shape::area2() const { return 1; }
namespace ns { void foo() { Shape s; s.area(); ns::bar(); } void bar() {} }
void f(Shape *p) { p->area(); auto x = new Shape(); }
""",
    "ruby/order.rb": """# Order domain.
class Order < Base
  # Saves an order.
  def initialize(repo)
    @repo = OrderRepo.new
  end
  # Saves an order.
  def save(order)
    @repo.save(order)
    helper(order)
  end
end
class OrderRepo
  def save(order); order; end
end
class Base; end
module Util
  def self.load(path); path; end
end
def helper(order); order; end
""",
    "php/OrderService.php": """<?php
namespace App\\Services {
use App\\Models\\Order;
// Saves orders.
class OrderService extends Base implements OrderRepoInterface {
    private OrderRepo $repo;
    public function __construct(OrderRepo $repo) { $this->repo = $repo; }
    public function save(Order $order): void {
        $this->repo->save($order);
        $this->go();
        helper();
        new OrderService($this->repo);
    }
    public function go(): void {}
}
class OrderRepo implements OrderRepoInterface {
    public function save(Order $order): void {}
}
class Order {}
class Base {}
interface OrderRepoInterface { public function save(Order $order): void; }
function helper(): void {}
$s = new OrderService(new OrderRepo());
$s->save(new Order());
App\\Services\\helper();
}
""",
    "kotlin/Api.kt": """package com.example
@RestController
@RequestMapping("/api")
class ApiController(private val repo: OrderRepo) : Base(), IOrderService {
    @GetMapping("/orders/{id}")
    fun get(id: Long): String {
        repo.save(Order())
        return helper()
    }
    private fun secret(): String = "x"
}
class OrderRepo { fun save(o: Order) {} }
class Order {}
class Base
interface IOrderService { fun save(order: Order) }
fun helper(): String = "ok"
object Util { fun load(): String = "x" }
""",
    "swift/OrderService.swift": """import Foundation
/// Saves orders.
class OrderService: Base, IOrderService {
    let repo: OrderRepo
    init(repo: OrderRepo) { self.repo = repo }
    func save(order: Order) {
        repo.save(order: order)
        helper()
    }
}
class OrderRepo { func save(order: Order) {} }
class Order {}
class Base {}
protocol IOrderService { func save(order: Order) }
func helper() {}
""",
    "scala/OrderService.scala": """package com.example
class OrderService(repo: OrderRepo) extends Base with IOrderService {
  def save(order: Order): Unit = {
    repo.save(order)
    helper()
    new Order()
  }
}
class OrderRepo { def save(order: Order): Unit = {} }
class Order {}
class Base
trait IOrderService { def save(order: Order): Unit }
object Util { def helper(): Unit = {} }
object Main {
  val s = new OrderService(new OrderRepo())
  s.save(new Order())
}
""",
    "bash/deploy.sh": """#!/bin/bash
# Deploys the service.
function deploy() {
  build_image "$1"
  echo "deploy"
  docker build -t "app:$1" .
}
build_image() {
  local version="$1"
  echo "building $version"
}
deploy "v1"
""",
    "lua/order.lua": """-- Saves an order.
function M.save(order)
  helper(order)
end
local function helper(x)
  return x + 1
end
local Util = {}
function Util.load(path)
  return helper(path)
end
local x = Util.load("a")
""",
    "dart/order_service.dart": """import 'dart:async';
/// Saves orders.
class OrderService extends Base implements IOrderService {
  final OrderRepo repo;
  OrderService(this.repo);
  /// Saves one order.
  void save(Order order) {
    repo.save(order);
    helper();
    final x = OrderService(this.repo);
  }
}
class OrderRepo { void save(Order o) {} }
class Order {}
class Base {}
class IOrderService {}
void helper() { final s = OrderService(null); s.save(null); }
""",
    "go/routes.go": """package app
func listOrders(c *gin.Context) {}
func createOrder(c *gin.Context) {}
func health(w http.ResponseWriter, r *http.Request) {}
func ready(w http.ResponseWriter, r *http.Request) {}
func routes(r *gin.Engine) {
    r.GET("/api/orders", listOrders)
    r.POST("/api/orders", createOrder)
    http.HandleFunc("/health", health)
    http.HandleFunc("GET /ready", ready)
}
""",
}


@pytest.fixture(scope="module")
def polyglot(tmp_path_factory):
    root = tmp_path_factory.mktemp("poly") / "fx"
    for rel, text in FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    summary = index_project(root, verbose=False)
    assert summary["errors"] == 0
    con = connect(root)
    yield root, con
    con.close()


def _symbols(con, lang):
    return {r["qualified"]: r for r in con.execute(
        "SELECT s.kind, s.qualified, s.name, s.doc, s.signature, s.private, s.start_line, s.end_line, f.path "
        "FROM symbols s JOIN files f ON f.id = s.file_id WHERE f.lang = ?", (lang,))}


def _sid(con, lang, qualified):
    row = con.execute(
        "SELECT s.id FROM symbols s JOIN files f ON f.id = s.file_id WHERE f.lang = ? AND s.qualified = ?",
        (lang, qualified)).fetchone()
    assert row, (lang, qualified)
    return row[0]


def test_language_configs_load():
    langs = load_languages()
    for ext in (".c", ".h", ".cpp", ".rb", ".php", ".kt", ".swift", ".scala", ".sh", ".lua", ".dart"):
        assert ext in langs, ext
    names = {cfg.name for cfg in langs.values()}
    assert {"c", "cpp", "ruby", "php", "kotlin", "swift", "scala", "bash", "lua", "dart"} <= names


def test_c_and_cpp(polyglot):
    _, con = polyglot
    c = _symbols(con, "c")
    assert c["add"]["doc"] == "Adds two numbers."
    assert c["Point"]["kind"] == "type" and sum(1 for r in c.values() if r["name"] == "Point") == 1
    add = _sid(con, "c", "add")
    assert "main" in callers_text(con, f"#{add}") and "[high]" in callers_text(con, f"#{add}")

    cpp = _symbols(con, "cpp")
    assert cpp["Shape"]["kind"] == "class" and cpp["Shape"]["doc"] == "Base shape."
    for q in ("Shape.area", "Shape.helper", "Shape.area2", "ns.foo", "ns.bar", "f"):
        assert q in cpp, q
    assert "Shape.area" in callers_text(con, f"#{_sid(con, 'cpp', 'Shape.helper')}")
    area = _sid(con, "cpp", "Shape.area")
    assert "ns.foo" in callers_text(con, f"#{area}") and "f" in callers_text(con, f"#{area}")
    assert "ns.foo" in callers_text(con, f"#{_sid(con, 'cpp', 'ns.bar')}")
    assert "f" in callers_text(con, f"#{_sid(con, 'cpp', 'Shape')}")  # new Shape()


def test_ruby(polyglot):
    _, con = polyglot
    rows = _symbols(con, "ruby")
    assert rows["Order"]["doc"] == "Order domain." and rows["Order"]["signature"] == "class Order < Base"
    assert rows["Order.save"]["doc"] == "Saves an order." and rows["Order.save"]["signature"] == "def save(order)"
    assert rows["Util.load"]["kind"] == "method"
    out = callers_text(con, f"#{_sid(con, 'ruby', 'OrderRepo.save')}")
    assert "Order.save" in out and "[high]" in out
    assert "Order.save" in callers_text(con, f"#{_sid(con, 'ruby', 'helper')}")


def test_php(polyglot):
    _, con = polyglot
    rows = _symbols(con, "php")
    assert rows["App\\Services.OrderService"]["kind"] == "class"
    assert rows["App\\Services.OrderService"]["doc"] == "Saves orders."
    assert rows["App\\Services.OrderService.__construct"]["private"] == 0
    assert rows["App\\Services.OrderRepoInterface.save"]["kind"] == "method"
    assert "App\\Services.OrderService.save" in callers_text(con, f"#{_sid(con, 'php', 'App\\Services.OrderRepo.save')}")
    assert "OrderService" in callers_text(con, f"#{_sid(con, 'php', 'App\\Services.OrderService.go')}")
    assert "OrderService" in callers_text(con, f"#{_sid(con, 'php', 'App\\Services.helper')}")
    assert "OrderService" in callers_text(con, f"#{_sid(con, 'php', 'App\\Services.OrderService')}")


def test_kotlin(polyglot):
    _, con = polyglot
    rows = _symbols(con, "kotlin")
    assert rows["ApiController"]["private"] == 0
    assert rows["ApiController"]["signature"] == "class ApiController(private val repo: OrderRepo) : Base(), IOrderService"
    assert rows["ApiController.secret"]["private"] == 1
    assert rows["IOrderService.save"]["kind"] == "method"
    assert rows["Util.load"]["kind"] == "method"
    assert "ApiController.get" in callers_text(con, f"#{_sid(con, 'kotlin', 'OrderRepo.save')}")
    assert "ApiController.get" in callers_text(con, f"#{_sid(con, 'kotlin', 'helper')}")
    assert "GET    /api/orders/{id}" in routes_text(con)


def test_swift(polyglot):
    _, con = polyglot
    rows = _symbols(con, "swift")
    assert rows["OrderService"]["kind"] == "class" and rows["OrderService"]["doc"] == "Saves orders."
    assert rows["OrderService.init"]["kind"] == "constructor"
    assert rows["OrderService.save"]["kind"] == "method"
    assert rows["IOrderService"]["kind"] == "interface"
    assert "OrderService.save" in callers_text(con, f"#{_sid(con, 'swift', 'OrderRepo.save')}")
    assert "OrderService.save" in callers_text(con, f"#{_sid(con, 'swift', 'helper')}")


def test_scala(polyglot):
    _, con = polyglot
    rows = _symbols(con, "scala")
    assert rows["OrderService"]["kind"] == "class"
    assert rows["IOrderService"]["kind"] == "interface"
    assert rows["Util.helper"]["kind"] == "method"
    assert "OrderService.save" in callers_text(con, f"#{_sid(con, 'scala', 'OrderRepo.save')}")
    assert "OrderService.save" in callers_text(con, f"#{_sid(con, 'scala', 'Util.helper')}")
    save = callers_text(con, f"#{_sid(con, 'scala', 'OrderService.save')}")
    assert "Main" in save
    assert "OrderService.save" in callers_text(con, f"#{_sid(con, 'scala', 'Order')}")


def test_bash(polyglot):
    _, con = polyglot
    rows = _symbols(con, "bash")
    assert rows["deploy"]["doc"] == "Deploys the service."
    assert rows["deploy"]["signature"] == "function deploy()"
    assert "deploy" in callers_text(con, f"#{_sid(con, 'bash', 'build_image')}")
    names = {r["name"] for r in con.execute(
        "SELECT c.name FROM calls c JOIN files f ON f.id = c.file_id WHERE f.lang = 'bash'")}
    assert names == {"build_image", "deploy"}


def test_lua(polyglot):
    _, con = polyglot
    rows = _symbols(con, "lua")
    assert rows["M.save"]["doc"] == "Saves an order."
    assert rows["Util.load"]["kind"] == "function"
    helper = callers_text(con, f"#{_sid(con, 'lua', 'helper')}")
    assert "M.save" in helper and "Util.load" in helper
    assert "Util.load" in callers_text(con, f"#{_sid(con, 'lua', 'Util.load')}")
    assert search_text(con, "saves order", root=None).startswith("#")


def test_dart(polyglot):
    _, con = polyglot
    rows = _symbols(con, "dart")
    assert rows["OrderService"]["doc"] == "Saves orders."
    assert rows["OrderService.save"]["doc"] == "Saves one order."
    assert rows["OrderService.save"]["start_line"] < rows["OrderService.save"]["end_line"]
    assert rows["OrderRepo.save"]["kind"] == "method"
    assert "OrderService.save" in callers_text(con, f"#{_sid(con, 'dart', 'OrderRepo.save')}")
    assert "OrderService.save" in callers_text(con, f"#{_sid(con, 'dart', 'helper')}")
    assert "helper" in callers_text(con, f"#{_sid(con, 'dart', 'helper')}")
    save = callers_text(con, f"#{_sid(con, 'dart', 'OrderService.save')}")
    assert "helper" in save
    assert "helper" in callers_text(con, f"#{_sid(con, 'dart', 'OrderService')}")


def test_go_routes(polyglot):
    _, con = polyglot
    routes = routes_text(con, "/api")
    assert "GET    /api/orders" in routes and "POST   /api/orders" in routes
    out = routes_text(con)
    assert "ANY    /health" in out and "GET    /ready" in out


def test_bases_and_types_new_languages():
    import re
    from codedict.resolve import _bases, _var_types
    assert _bases("class Order < Base") == ["Base"]
    assert _bases("class Shape : public Base, protected Mixin") == ["Base", "Mixin"]
    assert _bases("class OrderService(private val repo: OrderRepo) : Base(), IOrderService") == ["Base", "IOrderService"]
    assert _bases("class OrderService(repo: OrderRepo) extends Base with IOrderService") == ["Base", "IOrderService"]
    assert _bases("class OrderService extends Base implements IOrderService") == ["Base", "IOrderService"]
    assert _bases("class ApiController(private val repo: OrderRepo)") == []
    assert _bases("class ApiController") == []
    assert _bases("struct Point") == []
    rx = {c.name: [re.compile(p) for p in c.types] for c in load_languages().values()}
    assert _var_types("Point p; Shape *s; auto x = Shape(1); auto y = new Shape();", rx["cpp"]) == {
        "p": "Point", "s": "Shape", "x": "Shape", "y": "Shape"}
    assert _var_types("private OrderRepo $repo; $s = new OrderService();", rx["php"]) == {
        "repo": "OrderRepo", "s": "OrderService"}
    assert _var_types("class A(private val repo: OrderRepo) { val x = OrderService() }", rx["kotlin"]) == {
        "repo": "OrderRepo", "x": "OrderService"}
    assert _var_types("let repo: OrderRepo\nlet s = OrderService()", rx["swift"]) == {
        "repo": "OrderRepo", "s": "OrderService"}
    assert _var_types("class A(repo: OrderRepo) { val s = new OrderService() }", rx["scala"]) == {
        "repo": "OrderRepo", "s": "OrderService"}
    assert _var_types("@repo = OrderRepo.new\nrepo = OrderRepo.new", rx["ruby"]) == {"repo": "OrderRepo"}
    assert _var_types("final OrderRepo repo;\nfinal s = OrderService(null);", rx["dart"]) == {
        "repo": "OrderRepo", "s": "OrderService"}


def test_project_language_override(tmp_path):
    root = tmp_path / "custom"
    (root / "src").mkdir(parents=True)
    (root / "src" / "demo.hello").write_text(
        "class Greeter:\n    def greet(self, name):\n        return helper(name)\n", encoding="utf-8")
    (root / ".codedict" / "languages").mkdir(parents=True)
    (root / ".codedict" / "languages" / "hello.toml").write_text(
        'name = "hello"\n'
        'grammar = "python"\n'
        'extensions = [".hello"]\n'
        'module_from_path = true\n'
        '[kinds]\n'
        'class_definition = "class"\n'
        'function_definition = "function"\n'
        '[calls]\n'
        'call = "function"\n',
        encoding="utf-8")
    summary = index_project(root, verbose=False)
    assert summary["errors"] == 0
    con = connect(root)
    rows = _symbols(con, "hello")
    assert rows["src.demo.Greeter.greet"]["kind"] == "method"
    assert show_text(con, root, "Greeter.greet").count("greet") >= 1
    con.close()
