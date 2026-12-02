"""Remove only the legacy Tk UI from the pinned upstream source at packaging time."""
import ast
import sys
from pathlib import Path

path = Path(sys.argv[1])
source = path.read_text(encoding="utf-8")
tree = ast.parse(source)
ranges = []
removed = set()
for node in tree.body:
    key = None
    if isinstance(node, ast.Import) and any(x.name == "tkinter" for x in node.names):
        key = "tk_import"
    elif isinstance(node, ast.ImportFrom) and node.module == "tkinter":
        key = "tk_from"
    elif isinstance(node, ast.ClassDef) and node.name in {"ReviewTable", "EZFAIBuilderApp"}:
        key = node.name
    elif isinstance(node, ast.FunctionDef) and node.name == "launch_gui":
        key = node.name
    elif isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'":
        key = "main"
    if key:
        ranges.append((node.lineno - 1, node.end_lineno))
        removed.add(key)
expected = {"tk_import", "tk_from", "ReviewTable", "EZFAIBuilderApp", "launch_gui", "main"}
if removed != expected:
    raise RuntimeError(f"Pinned FAIR source changed: {removed}")
lines = source.splitlines(keepends=True)
for start, end in sorted(ranges, reverse=True):
    del lines[start:end]
result = "".join(lines)
compile(result, str(path), "exec")
path.write_text(result, encoding="utf-8")
print("FAIR legacy GUI removed; extraction and report functions retained")
