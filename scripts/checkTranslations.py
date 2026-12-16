'''Developer tool: list the tr("...") strings of the package missing from the Russian dictionary.

    python scripts/checkTranslations.py
'''
import ast
import glob
import os
import sys

ROOT: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from qgit.core.i18n import _RU  # noqa: E402


def literal(node: ast.AST) -> str | None:
    return node.value if (isinstance(node, ast.Constant) and isinstance(node.value, str)) else None


def tableTexts(name: str | None, value: ast.AST | None) -> list[str | None]:
    '''Texts of the tables whose items go through tr() later.'''
    if (name == 'ACTIONS' and isinstance(value, ast.Tuple)):        # plugin.py: the 3rd and 4th items of each entry
        return [literal(item) for entry in value.elts if (isinstance(entry, ast.Tuple) and len(entry.elts) > 3)
                for item in entry.elts[2:4]]
    if (name == 'HEADERS' and isinstance(value, ast.Tuple)): return [literal(item) for item in value.elts]
    if (name == 'STATUS_NAMES' and isinstance(value, ast.Dict)): return [literal(item) for item in value.values]
    return []


def main() -> int:
    missing: list[str] = []
    for path in sorted(glob.glob(os.path.join(ROOT, 'qgit', '**', '*.py'), recursive = True)):
        with open(path, encoding = 'utf-8') as handle: tree: ast.Module = ast.parse(handle.read(), path)
        texts: list[str | None] = []
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and getattr(node.func, 'id', None) == 'tr' and node.args):
                texts.append(literal(node.args[0]))
            if (isinstance(node, ast.Assign)):
                for target in node.targets: texts += tableTexts(getattr(target, 'id', None), node.value)
            elif (isinstance(node, ast.AnnAssign)): texts += tableTexts(getattr(node.target, 'id', None), node.value)
        for text in texts:
            if (text is not None and text not in _RU and text not in missing): missing.append(text)
    for text in missing: print(repr(text))
    print('{} missing'.format(len(missing)), file = sys.stderr)
    return 1 if (missing) else 0


if (__name__ == '__main__'): sys.exit(main())
