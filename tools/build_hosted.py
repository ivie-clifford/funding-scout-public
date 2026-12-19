"""Write the file to paste into Agentverse: the same code without comments, docstrings or spare blank lines.

    python tools/build_hosted.py OUTPUT.py

The result is checked to be the same program before it is written.
"""
import ast
import io
import sys
import tokenize
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "agent" / "agent_direct_chat.py"


def program(text):
    """The parsed program, ignoring docstrings."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and ast.get_docstring(node, clean=False) is not None:
            node.body = node.body[1:] or [ast.Pass()]
    return ast.dump(tree)


def slim(text):
    lines = text.splitlines(keepends=True)
    inside = set()  # Lines within a multi-line string must stay exactly as they are.
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type == tokenize.STRING and token.end[0] > token.start[0]:
            inside.update(range(token.start[0], token.end[0]))
    for token in reversed(list(tokenize.generate_tokens(io.StringIO(text).readline))):
        if token.type == tokenize.COMMENT and token.start[0] > 1:
            row, column = token.start[0] - 1, token.start[1]
            kept = lines[row][:column].rstrip()
            lines[row] = kept + "\n" if kept else ""
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and ast.get_docstring(node, clean=False) is not None and len(node.body) > 1:
            for row in range(node.body[0].lineno - 1, node.body[0].end_lineno):
                lines[row] = ""
    return "".join(line for row, line in enumerate(lines, 1) if line.strip() or row in inside or row - 1 in inside)


if __name__ == "__main__":
    original = SOURCE.read_text(encoding="utf-8")
    hosted = slim(original)
    assert hosted.startswith("# FUNDING SCOUT BUILD: ") and program(hosted) == program(original), "not the same program"
    Path(sys.argv[1]).write_text(hosted, encoding="utf-8")
    print(f"{len(original.encode()):,} -> {len(hosted.encode()):,} bytes, same program")
