"""Developer tool: list the tr("...") strings of the package missing from the Russian dictionary.

    python scripts/check_translations.py
"""
import ast
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from qgit.core.i18n import _RU  # noqa: E402


def literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


missing = []
for path in sorted(glob.glob(os.path.join(ROOT, "qgit", "**", "*.py"), recursive=True)):
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), path)
    texts = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "tr" and node.args:
            texts.append(literal(node.args[0]))
        # tables whose texts go through tr() later
        if not isinstance(node, ast.Assign):
            continue
        names = {getattr(target, "id", None) for target in node.targets}
        if "ACTIONS" in names:          # plugin.py: the 3rd and 4th items of each entry
            for entry in node.value.elts:
                if len(entry.elts) > 3:
                    texts += [literal(entry.elts[2]), literal(entry.elts[3])]
        if "HEADERS" in names:          # column titles
            texts += [literal(item) for item in node.value.elts]
        if "STATUS_NAMES" in names:     # a dict: its values
            texts += [literal(item) for item in node.value.values]
    for text in texts:
        if text is not None and text not in _RU and text not in missing:
            missing.append(text)
for text in missing:
    print(repr(text))
print("{} missing".format(len(missing)), file=sys.stderr)
sys.exit(1 if missing else 0)
