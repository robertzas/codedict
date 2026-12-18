# Languages and language configurations

codedict extracts symbols, calls, routes and SQL references deterministically with tree-sitter grammars from
[`tree-sitter-language-pack`](https://pypi.org/project/tree-sitter-language-pack/) (or small regex extractors where
grammars are a poor fit). Every built-in language lives in one TOML file under `codedict/languages/`.

## Built-in languages

| Language | Extensions | Extractor | Notes |
|---|---|---|---|
| Python | `.py`, `.pyi` | tree-sitter (`python`) | docstrings, decorators, typed receivers |
| JavaScript | `.js`, `.jsx`, `.mjs`, `.cjs` | tree-sitter (`javascript`) | arrow functions, classes, `new`, Express routes |
| TypeScript / TSX | `.ts`, `.mts`, `.cts`, `.tsx` | tree-sitter (`typescript`, `tsx`) | interfaces, type aliases, enums, Nest/Express routes |
| C# | `.cs` | tree-sitter (`csharp`) | .NET attributes, Minimal API routes, Razor pages |
| Java | `.java` | tree-sitter (`java`) | annotations, Spring routes, records |
| Kotlin | `.kt`, `.kts` | tree-sitter (`kotlin`) | classes, objects, Spring `@GetMapping`/`@RequestMapping` routes |
| Scala | `.scala`, `.sc` | tree-sitter (`scala`) | classes, objects, traits, `extends ... with ...` |
| Go | `.go` | tree-sitter (`go`) | receiver methods, Gin/Echo/chi/net/http routes |
| Rust | `.rs` | tree-sitter (`rust`) | impl blocks, traits, macros, axum/Rocket/Actix routes |
| C | `.c`, `.h` | tree-sitter (`c`) | declarator names, typedefs, structs/enums |
| C++ | `.cpp`, `.cc`, `.cxx`, `.c++`, `.hpp`, `.hh`, `.hxx`, `.ipp`, `.tpp`, `.inl` | tree-sitter (`cpp`) | classes, namespaces, out-of-line methods, `new` |
| PHP | `.php`, `.phtml` | tree-sitter (`php`) | namespaces, classes/interfaces/traits/enums, typed properties, magic methods |
| Ruby | `.rb`, `.rake`, `.gemspec` | tree-sitter (`ruby`) | classes, modules, singleton methods, receiver calls |
| Swift | `.swift` | tree-sitter (`swift`) | classes/structs/enums, protocols, extensions, `init` |
| Dart | `.dart` | tree-sitter (`dart`) | classes, mixins, enums, sibling signature/body pairs, selector calls |
| Lua | `.lua` | tree-sitter (`lua`) | local/global/table-qualified functions and calls |
| Bash | `.sh`, `.bash`, `.zsh` | tree-sitter (`bash`) | function definitions and command invocations (shell builtins filtered) |
| SQL / T-SQL | `.sql` | regex (`sql_regex`) | procedures, functions, views, tables, triggers, `EXEC` |
| Razor / Blazor | `.cshtml`, `.razor` | regex (`razor_regex`) | `@page`, `@model`, `@inject` |

Other common files (`.json`, `.yaml`, `.xml`, `.md`, `.html`, `.css`, `.ps1`, project files, etc.) are indexed as file
entries so they appear in module maps and documentation.

## Universal symbol kinds

Grammar nodes map to a small set of kinds used by the renderers and resolvers:
`namespace`, `class`, `interface`, `struct`, `record`, `enum`, `type`, `function`, `method`, `constructor`,
`property`, `procedure`, `view`, `table`, `trigger`, `macro`.

A `function` node nested inside a class-like parent automatically becomes a `method`. Classes, interfaces, structs,
records, enums and types are used for receiver type inference and inheritance resolution.

## Language config reference

A language file is a TOML document. Only `name` and `extensions` are required. Minimal example:

```toml
name = "kotlin"
grammar = "kotlin"          # tree-sitter-language-pack grammar name
extensions = [".kt"]
module_from_path = false    # prefix qualified names with the file path (Python/JS/Go style)

[kinds]
class_declaration = "class"
function_declaration = "function"

[calls]
call_expression = ""       # "" = use the first named child as the callee (see [call_receivers] for receivers)

[imports]
nodes = ["import_header"]

[decorators]
nodes = ["annotation"]
containers = ["modifiers"]  # wrapper node that contains decorator children

[docs]
style = "comments"         # "python" reads the first docstring instead

[strings]
nodes = ["string_literal"]  # SQL inside string literals is linked to tables

[types]
patterns = ['\b(?P<var>[a-z_]\w*)\s*:\s*(?P<type>[A-Z]\w*)']

[signature]
body_nodes = ["class_body", "function_body"]  # used as body when the grammar has no `body` field
comment = "#"                                 # strip inline comments from signatures
```

### Optional sections and keys

| Key | Purpose |
|---|---|
| `grammar` | Grammar name passed to `tree-sitter-language-pack` (not needed for regex extractors). |
| `extractor` | `treesitter` (default) or a regex extractor name (`sql_regex`, `razor_regex`). |
| `module_from_path` | Use the relative path as a module prefix in qualified names. |
| `[var_functions]` `node` / `values` | Treat a variable declarator as a function when its value is one of these node types (JS/TS arrows, Rust closures). |
| `[methods]` `receiver_field` | Methods declared outside their type (Go receiver, Rust `impl` type field). |
| `[calls]` | Call node type → field containing the callee. Use `""` for grammars with no field on the call node. |
| `[call_receivers]` | Call node type → field containing the receiver. `""` explicitly means "no receiver". |
| `call_exclude` | Top-level list of case-insensitive call names to ignore (e.g. shell builtins). |
| `[skip]` | Map a node type to parent node types where it should **not** create a symbol (avoids C `typedef struct` duplicates). |
| `[names]` | `wrappers` = wrapper node types to unwrap for the declaration name; `defaults` = fallback names by node type (Swift `init`). |
| `[siblings]` | `body` = body node type that is a sibling of the declaration (Dart `function_body`); `wrappers` = transparent wrapper node types between them. |
| `[private]` | `magic_prefixes` = name prefixes that are never treated as private (`__construct` in PHP). |
| `receiver_sigils` | Top-level list of leading characters stripped from variable receivers (`$repo` → `repo` in PHP). |
| `[signature]` | `comment` strips inline line comments; `body_nodes` lists direct child types to treat as the body. |

### Types patterns

`[types] patterns` are regular expressions with named groups `(?P<var>...)` and `(?P<type>...)`. They run once per
file during call resolution to infer the declared type of a receiver, so `repo.save()` links to `OrderRepo.save`
instead of guessing by name. Add patterns for how your language declares variables, fields and constructor
parameters.

### Built-in extractor similarities

- **Rust** uses `receiver_field = "type"` and records trait impls (`impl Trait for Type`) as base classes.
- **Go** uses `receiver_field = "receiver"` so `func (c *Command) Run()` becomes `Command.Run`.
- **SQL** and **Razor** use regex extractors (`sql_regex`, `razor_regex`) defined in `codedict/extract.py`.
- **Dart** has split declaration/body syntax; `[siblings]` and the selector-call helper handle it.

## Adding a new language

1. Copy the closest built-in config from `codedict/languages/` to `codedict/languages/<name>.toml` (or, without
   modifying the package, to `<your-project>/.codedict/languages/<name>.toml`). Project-local configs override
   built-ins by extension.
2. Set `grammar` to a grammar available in `tree-sitter-language-pack`, then confirm the grammar node names by
   parsing a small sample with tree-sitter. Start with `[kinds]`, `[calls]` and `[types]`.
3. Add a fixture or test covering symbols, calls and docs. Built-in configs are tested in
   `tests/test_languages.py`; run:

```bash
pytest -q
```

Grammar node names occasionally change between tree-sitter-language-pack versions, so prefer the smallest config that
matches the constructs your project actually uses, and keep the same `name` when overriding a built-in.
