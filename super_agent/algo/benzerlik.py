from __future__ import annotations

import ast
import re


def normalize_ast(source: str) -> str:
    try:
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                node.id = "VAR"
            elif isinstance(node, ast.Constant):
                node.value = "CONST"
            elif isinstance(node, ast.arg):
                node.arg = "ARG"
        return ast.dump(tree, include_attributes=False)
    except (SyntaxError, ValueError):
        compact = re.sub(r"\s+", " ", source)
        return re.sub(r"\b\d+\b|[A-Za-z_]\w*", "T", compact)


def trigram_jaccard(source: str, previous: str) -> float:
    left = normalize_ast(source)
    right = normalize_ast(previous)
    a = {left[i:i + 3] for i in range(max(0, len(left) - 2))}
    b = {right[i:i + 3] for i in range(max(0, len(right) - 2))}
    return len(a & b) / len(a | b) if a or b else 1.0
