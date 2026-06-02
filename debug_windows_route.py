"""
Debug script untuk diagnosa route discovery di Windows.
Jalankan dari project root: python debug_windows_routes.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

KOEL = os.path.join("datasets", "koel")

print("=== STEP 1: Path diagnostics ===")
print(f"CWD           : {os.getcwd()}")
print(f"KOEL path     : {KOEL}")
print(f"KOEL abs path : {os.path.abspath(KOEL)}")
print(f"KOEL exists   : {os.path.isdir(KOEL)}")
print()

routes_dir = os.path.join(KOEL, "routes")
print(f"routes_dir    : {routes_dir}")
print(f"routes exists : {os.path.isdir(routes_dir)}")
print()

print("=== STEP 2: os.listdir(routes/) ===")
try:
    files = os.listdir(routes_dir)
    for f in sorted(files):
        fpath = os.path.join(routes_dir, f)
        print(f"  {f!r:30} exists={os.path.isfile(fpath)}")
except Exception as e:
    print(f"  ERROR: {e}")
print()

print("=== STEP 3: Filter logic ===")
EXCLUDE = ('channels.php', 'console.php')
try:
    route_files = [
        os.path.join(routes_dir, f)
        for f in sorted(os.listdir(routes_dir))
        if f.endswith(".php") and f not in EXCLUDE
    ]
    print(f"Selected route files ({len(route_files)}):")
    for fp in route_files:
        print(f"  {fp!r}  exists={os.path.isfile(fp)}")
except Exception as e:
    print(f"  ERROR: {e}")
print()

print("=== STEP 4: Try parsing first route file ===")
if route_files:
    fpath = route_files[0]
    try:
        with open(fpath, "rb") as f:
            code = f.read()
        print(f"  Read OK: {len(code)} bytes from {fpath!r}")
        print(f"  First 100 bytes: {code[:100]}")
        print()

        import tree_sitter_php
        from tree_sitter import Language, Parser
        lang = Language(tree_sitter_php.language_php())
        parser = Parser(lang)
        tree = parser.parse(code)
        print(f"  Parse OK: root={tree.root_node.type}")
        stmts = [c for c in tree.root_node.children if c.type == 'expression_statement']
        print(f"  expression_statements: {len(stmts)}")

        if stmts:
            src = lambda n: code[n.start_byte:n.end_byte].decode(errors='replace')
            print(f"  First stmt: {src(stmts[0])[:80]!r}")
    except Exception as e:
        import traceback
        print(f"  ERROR: {e}")
        traceback.print_exc()
else:
    print("  No route files found — cannot test parsing")

print()
print("=== STEP 5: Run extract_routes directly ===")
if route_files:
    try:
        from m1_parser.extractors.route_extractor import extract_routes
        result = extract_routes(route_files[0])
        print(f"  Nodes: {len(result.nodes)}")
        print(f"  Edges: {len(result.edges)}")
        print(f"  Unresolved: {len(result.unresolved_log)}")
        if result.nodes:
            print(f"  First node: {result.nodes[0].node_id}")
        if result.unresolved_log:
            print(f"  First unresolved: {result.unresolved_log[0]}")
    except Exception as e:
        import traceback
        print(f"  ERROR: {e}")
        traceback.print_exc()

print()
print("=== STEP 6: Check full parser ===")
try:
    from m1_parser.laravel import LaravelParser
    parser = LaravelParser(KOEL)
    result = parser.parse()
    routes = [n for n in result.nodes if n.node_type.value == 'Route']
    print(f"  Total nodes    : {len(result.nodes)}")
    print(f"  Route nodes    : {len(routes)}")
    print(f"  Total edges    : {len(result.edges)}")
    print(f"  Unresolved     : {len(result.unresolved_log)}")
    print(f"  First 5 unresolved:")
    for u in result.unresolved_log[:5]:
        print(f"    {u}")
except Exception as e:
    import traceback
    print(f"  ERROR: {e}")
    traceback.print_exc()