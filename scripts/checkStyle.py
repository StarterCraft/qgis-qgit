'''Developer tool: check the Python files of the repository against the mvvds code style (CSG).

    python scripts/checkStyle.py          # list the problems
    python scripts/checkStyle.py --fix    # also put spaces around = and single quotes (items 6 and 7)

It checks what ruff does not: camelCase names (2), annotations (3), parentheses around
conditions (4), one-line and multi-line bodies (5), spaces around = (6), single quotes (7).
'''
import ast
import io
import os
import re
import sys
import tokenize
from collections.abc import Iterator

ROOT: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDERS: tuple[str, ...] = ('qgit', 'scripts', 'tests')
LINE_LIMIT: int = 120
ASSIGN_OPS: frozenset[str] = frozenset(('=', '+=', '-=', '*=', '/=', '//=', '%=', '**=', '|=', '&=', '^=', '>>=',
                                        '<<=', '@='))
SNAKE: re.Pattern[str] = re.compile(r'^_*[a-z0-9]+(_[a-z0-9]+)+$')
MODULE: re.Pattern[str] = re.compile(r'^_*[a-z][A-Za-z0-9]*$')
DUNDER: re.Pattern[str] = re.compile(r'^__\w+__$')


def pythonFiles() -> Iterator[str]:
    for folder in FOLDERS:
        for root, _dirs, files in os.walk(os.path.join(ROOT, folder)):
            for name in sorted(files):
                if (name.endswith('.py')): yield os.path.join(root, name)


# --------------------------------------------------------------------------- #
#  Items 6 and 7: tokens
# --------------------------------------------------------------------------- #
def _requote(token: str) -> str | None:
    '''The string literal in single quotes, or None when it keeps its quotes.'''
    match: re.Match[str] | None = re.match(r'^([A-Za-z]*)("""|")(.*)\2$', token, re.DOTALL)
    if (match is None): return None
    prefix: str = match.group(1)
    quote: str = match.group(2)
    body: str = match.group(3)
    raw: bool = 'r' in prefix.lower()
    if (len(quote) == 3):
        if ("'''" in body or body.endswith("'")): return None
        return prefix + "'''" + body + "'''"
    if ("'" in body): return None
    if (raw and '\\"' in body): return None
    if (not raw): body = re.sub(r'(?<!\\)((?:\\\\)*)\\"', r'\1"', body)
    return prefix + "'" + body + "'"


def tokenEdits(source: str) -> list[tuple[int, int, str, str]]:
    '''(line, column, what is wrong, replacement text for the span) for items 6 and 7.'''
    lines: list[str] = source.splitlines(keepends = True)
    edits: list[tuple[int, int, str, str]] = []
    tokens: list[tokenize.TokenInfo] = list(tokenize.generate_tokens(io.StringIO(source).readline))
    for token in tokens:
        if (token.type == tokenize.OP and token.string in ASSIGN_OPS):
            row: int = token.start[0]
            start: int = token.start[1]
            end: int = token.end[1]
            line: str = lines[row - 1]
            before: bool = start == 0 or line[start - 1] in ' \t'
            after: bool = end >= len(line.rstrip('\r\n')) or line[end] in ' \t'
            if (not before or not after):
                edits.append((row, start, "spaces around '{}'".format(token.string),
                              ('' if (before) else ' ') + token.string + ('' if (after) else ' ')))
        elif (token.type == tokenize.STRING):
            replacement: str | None = _requote(token.string)
            if (replacement is not None and replacement != token.string):
                edits.append((token.start[0], token.start[1], 'double quotes', replacement))
    return edits


def fixTokens(source: str) -> str:
    '''``source`` with items 6 and 7 applied.'''
    tokens: list[tokenize.TokenInfo] = list(tokenize.generate_tokens(io.StringIO(source).readline))
    lines: list[str] = source.splitlines(keepends = True)
    offsets: list[int] = [0]
    for line in lines: offsets.append(offsets[-1] + len(line))
    pieces: list[tuple[int, int, str]] = []
    for token in tokens:
        start: int = offsets[token.start[0] - 1] + token.start[1]
        end: int = offsets[token.end[0] - 1] + token.end[1]
        if (token.type == tokenize.OP and token.string in ASSIGN_OPS):
            spaceBefore: str = '' if (start == 0 or source[start - 1] in ' \t\n') else ' '
            spaceAfter: str = '' if (end >= len(source) or source[end] in ' \t\r\n') else ' '
            if (spaceBefore or spaceAfter): pieces.append((start, end, spaceBefore + token.string + spaceAfter))
        elif (token.type == tokenize.STRING):
            replacement: str | None = _requote(token.string)
            if (replacement is not None and replacement != token.string): pieces.append((start, end, replacement))
    for start, end, text in reversed(pieces): source = source[:start] + text + source[end:]
    return source


# --------------------------------------------------------------------------- #
#  Items 2-5: the syntax tree
# --------------------------------------------------------------------------- #
class StyleChecker(ast.NodeVisitor):

    def __init__(self, source: str) -> None:
        self.source: str = source
        self.lines: list[str] = source.splitlines()
        self.problems: list[tuple[int, str]] = []
        self.scopes: list[set[str]] = [set()]
        self.classAttributes: list[set[str]] = []

    def report(self, node: ast.AST, text: str) -> None: self.problems.append((getattr(node, 'lineno', 0), text))

    # ---- helpers ---------------------------------------------------------- #
    def _offset(self, line: int, column: int) -> int:
        '''Character offset in the source of ``column`` (in UTF-8 bytes, as ast gives it) of ``line``.'''
        chars: int = len(self.lines[line - 1].encode('utf-8')[:column].decode('utf-8', 'replace'))
        return sum(len(text) + 1 for text in self.lines[:line - 1]) + chars

    def _wrapped(self, node: ast.expr) -> bool:
        '''``node`` stands in parentheses of its own: ``(`` right before it and ``)`` right after.'''
        start: int = self._offset(node.lineno, node.col_offset)
        end: int = self._offset(node.end_lineno or node.lineno, node.end_col_offset or 0)
        before: str = self.source[:start].rstrip()
        after: str = self.source[end:].lstrip()
        if (not before.endswith('(') or not after.startswith(')')): return False
        return bool(re.search(r'\b(if|elif|while|match)$', before[:-1].rstrip()))

    def _conditionInParens(self, node: ast.expr, statement: ast.AST) -> None:
        if (not self._wrapped(node)): self.report(statement, 'condition without parentheses (item 4)')

    def _checkBody(self, owner: ast.AST, body: list[ast.stmt], what: str) -> None:
        if (not body): return
        first: ast.stmt = body[0]
        start: int = self._offset(first.lineno, first.col_offset)
        between: str = self.source[:start]
        colon: int = between.rstrip().rfind(':')
        header: str = re.sub(r'#[^\n]*', '', between[colon + 1:])
        onHeaderLine: bool = '\n' not in header
        simple: bool = not isinstance(first, (ast.If, ast.For, ast.While, ast.With, ast.Try, ast.FunctionDef,
                                              ast.ClassDef, ast.AsyncFunctionDef, ast.Match))
        if (len(body) == 1 and simple and not onHeaderLine and (first.end_lineno or 0) == first.lineno):
            headerText: str = self.lines[self.source[:colon].count('\n')].rstrip()
            headerText = re.sub(r'\s+#.*$', '', headerText)
            joined: int = len(headerText) + 1 + len(self.lines[first.lineno - 1].strip())
            if (joined <= LINE_LIMIT): self.report(first, 'one-line body of {} goes on its line (item 5)'.format(what))
        if (len(body) > 1 and onHeaderLine): self.report(first, 'several lines of body start on a new line (item 5)')
        for previous, current in zip(body, body[1:]):
            if (current.lineno == (previous.end_lineno or previous.lineno)):
                self.report(current, 'two statements on one line (item 5)')

    def _name(self, node: ast.AST, name: str, what: str) -> None:
        if (SNAKE.match(name) and not name.isupper()):
            self.report(node, '{} {!r} is not camelCase (item 2)'.format(what, name))

    def _declare(self, name: str) -> None: self.scopes[-1].add(name)

    def _assigned(self, target: ast.expr, node: ast.AST) -> None:
        if (isinstance(target, ast.Name)):
            self._name(node, target.id, 'variable')
            if (target.id not in self.scopes[-1] and target.id != '_' and not DUNDER.match(target.id)):
                self.report(node, 'variable {!r} without a type at its first assignment (item 3)'.format(target.id))
            self._declare(target.id)
        elif (isinstance(target, (ast.Tuple, ast.List))):
            for item in target.elts: self._assigned(item, node)
        elif (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == 'self'):
            self._name(node, target.attr, 'attribute')
            if (self.classAttributes and target.attr not in self.classAttributes[-1]):
                self.report(node, 'attribute {!r} without a type at its first assignment (item 3)'.format(target.attr))

    # ---- visitors --------------------------------------------------------- #
    def visit_ClassDef(self, node: ast.ClassDef) -> None:  # noqa: N802 - ast.NodeVisitor's names
        declared: set[str] = set()
        for item in ast.walk(node):
            if (isinstance(item, ast.AnnAssign)):
                target: ast.expr = item.target
                if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                        and target.value.id == 'self'): declared.add(target.attr)
                elif (isinstance(target, ast.Name)): declared.add(target.id)
        self.classAttributes.append(declared)
        self._checkBody(node, node.body, 'a class')
        self.scopes.append(set())
        self.generic_visit(node)
        self.scopes.pop()
        self.classAttributes.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
        external: bool = 'noqa: N802' in self.lines[node.lineno - 1]     # a name another API gives
        if (not DUNDER.match(node.name) and not external): self._name(node, node.name, 'function')
        arguments: list[ast.arg] = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
        if (node.args.vararg): arguments.append(node.args.vararg)
        if (node.args.kwarg): arguments.append(node.args.kwarg)
        scope: set[str] = set()
        for index, argument in enumerate(arguments):
            scope.add(argument.arg)
            if (index == 0 and argument.arg in ('self', 'cls')): continue
            self._name(node, argument.arg, 'argument')
            if (argument.annotation is None):
                self.report(node, 'argument {!r} of {} without a type (item 3)'.format(argument.arg, node.name))
        if (node.returns is None): self.report(node, '{} without a return type (item 3)'.format(node.name))
        self._checkBody(node, node.body, 'a def')
        self.scopes.append(scope)
        for statement in node.body: self.visit(statement)
        self.scopes.pop()

    def visit_Lambda(self, node: ast.Lambda) -> None:  # noqa: N802
        self.scopes.append({argument.arg for argument in node.args.args + node.args.kwonlyargs})
        self.generic_visit(node)
        self.scopes.pop()

    def visit_Global(self, node: ast.Global) -> None:  # noqa: N802
        for name in node.names: self._declare(name)

    def visit_Import(self, node: ast.Import) -> None:  # noqa: N802
        for alias in node.names: self._declare((alias.asname or alias.name).split('.')[0])

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:  # noqa: N802
        for alias in node.names: self._declare(alias.asname or alias.name)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:  # noqa: N802
        if (isinstance(node.target, ast.Name)):
            self._name(node, node.target.id, 'variable')
            self._declare(node.target.id)
        elif (isinstance(node.target, ast.Attribute)): self._name(node, node.target.attr, 'attribute')
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:  # noqa: N802
        for target in node.targets: self._assigned(target, node)
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:  # noqa: N802
        for name in ast.walk(node.target):
            if (isinstance(name, ast.Name)): self._declare(name.id)
        self._checkBody(node, node.body, 'a for')
        self._checkBody(node, node.orelse, 'an else')
        self.generic_visit(node)

    def visit_With(self, node: ast.With) -> None:  # noqa: N802
        for item in node.items:
            if (item.optional_vars is not None):
                for name in ast.walk(item.optional_vars):
                    if (isinstance(name, ast.Name)): self._declare(name.id)
        self._checkBody(node, node.body, 'a with')
        self.generic_visit(node)

    def visit_If(self, node: ast.If) -> None:  # noqa: N802
        self._conditionInParens(node.test, node)
        self._checkBody(node, node.body, 'an if')
        isElif: bool = (len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If)
                        and self.lines[node.orelse[0].lineno - 1].lstrip().startswith('elif'))
        if (not isElif): self._checkBody(node, node.orelse, 'an else')
        self.generic_visit(node)

    def visit_While(self, node: ast.While) -> None:  # noqa: N802
        self._conditionInParens(node.test, node)
        self._checkBody(node, node.body, 'a while')
        self.generic_visit(node)

    def visit_IfExp(self, node: ast.IfExp) -> None:  # noqa: N802
        self._conditionInParens(node.test, node)
        self.generic_visit(node)

    def visit_comprehension(self, node: ast.comprehension) -> None:  # noqa: N802
        for name in ast.walk(node.target):
            if (isinstance(name, ast.Name)): self._declare(name.id)
        for condition in node.ifs:
            if (not self._wrapped(condition)): self.report(condition, 'condition without parentheses (item 4)')
        self.generic_visit(node)

    def visit_Try(self, node: ast.Try) -> None:  # noqa: N802
        self._checkBody(node, node.body, 'a try')
        for handler in node.handlers:
            if (handler.name): self._declare(handler.name)
            self._checkBody(handler, handler.body, 'an except')
        self._checkBody(node, node.orelse, 'an else')
        self._checkBody(node, node.finalbody, 'a finally')
        self.generic_visit(node)

    def visit_Match(self, node: ast.Match) -> None:  # noqa: N802
        self._conditionInParens(node.subject, node)
        for case in node.cases: self._checkBody(case, case.body, 'a case')
        self.generic_visit(node)


def checkFile(path: str) -> list[tuple[int, str]]:
    with open(path, encoding = 'utf-8') as handle: source: str = handle.read()
    checker: StyleChecker = StyleChecker(source)
    checker.visit(ast.parse(source, path))
    problems: list[tuple[int, str]] = list(checker.problems)
    problems += [(row, '{} (item {})'.format(text, 6 if (text.startswith('spaces')) else 7))
                 for row, _column, text, _replacement in tokenEdits(source)]
    for number, line in enumerate(source.splitlines(), 1):
        if (len(line) > LINE_LIMIT): problems.append((number, 'line longer than {}'.format(LINE_LIMIT)))
    name: str = os.path.splitext(os.path.basename(path))[0]
    if (name != '__init__' and not MODULE.match(name)): problems.append((1, 'module name is not camelCase (item 2)'))
    return sorted(set(problems))


def main(arguments: list[str]) -> int:
    fix: bool = '--fix' in arguments
    count: int = 0
    for path in pythonFiles():
        if (fix):
            with open(path, encoding = 'utf-8') as handle: source: str = handle.read()
            fixed: str = fixTokens(source)
            if (fixed != source):
                with open(path, 'w', encoding = 'utf-8', newline = '') as handle: handle.write(fixed)
        for row, text in checkFile(path):
            print('{}:{}: {}'.format(os.path.relpath(path, ROOT), row, text))
            count += 1
    print('{} problem(s)'.format(count), file = sys.stderr)
    return 1 if (count) else 0


if (__name__ == '__main__'): sys.exit(main(sys.argv[1:]))
