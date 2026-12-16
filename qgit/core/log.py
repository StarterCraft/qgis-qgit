'''The history: commits of all branches, remote branches and tags, children before parents.'''

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if (TYPE_CHECKING): from .git import Git

FIELD: str = '\x1f'
_FORMAT: str = FIELD.join(('%H', '%P', '%an', '%ae', '%at', '%cn', '%ce', '%ct', '%D', '%s'))

REF_HEAD: str = 'head'          # a detached HEAD
REF_LOCAL: str = 'local'
REF_REMOTE: str = 'remote'
REF_TAG: str = 'tag'


@dataclass(frozen = True)
class Ref:
    kind: str                   # REF_HEAD / REF_LOCAL / REF_REMOTE / REF_TAG
    name: str                   # short: "master", "origin/master", "v1.0"
    current: bool = False       # the local branch HEAD is on (or the detached HEAD itself)


@dataclass
class Commit:
    sha: str
    parents: tuple[str, ...]
    authorName: str
    authorEmail: str
    authorTime: int
    committerName: str
    committerEmail: str
    commitTime: int
    subject: str
    refs: list[Ref] = field(default_factory = list)

    @property
    def short(self) -> str: return self.sha[:7]

    @property
    def isMerge(self) -> bool: return len(self.parents) > 1


@dataclass
class FileChange:
    status: str                 # A, M, D, R, C, T (first letter of git's status)
    path: str
    oldPath: str | None = None  # renamed or copied from


@dataclass
class CommitDetails:
    message: str
    files: list[FileChange]


def parseRefs(text: str) -> list[Ref]:
    '''Refs from ``%D`` with ``--decorate=full``: ``HEAD -> refs/heads/master, tag: refs/tags/v1, ...``.'''
    refs: list[Ref] = []
    for item in (part.strip() for part in text.split(',')):
        if (not item): continue
        current: bool = False
        if (item == 'HEAD'):
            refs.append(Ref(REF_HEAD, 'HEAD', True))
            continue
        if (item.startswith('HEAD -> ')): item, current = item[len('HEAD -> '):], True
        if (item.startswith('tag: ')): item = item[len('tag: '):]
        if (item.startswith('refs/heads/')): refs.append(Ref(REF_LOCAL, item[len('refs/heads/'):], current))
        elif (item.startswith('refs/remotes/')):
            name: str = item[len('refs/remotes/'):]
            if (not name.endswith('/HEAD')): refs.append(Ref(REF_REMOTE, name))    # origin/HEAD: the default branch
        elif (item.startswith('refs/tags/')): refs.append(Ref(REF_TAG, item[len('refs/tags/'):]))
    return refs


def parseLog(text: str) -> list[Commit]:
    commits: list[Commit] = []
    record: str
    for record in text.split('\0'):
        record = record.lstrip('\n')
        if (not record): continue
        values: list[str] = record.split(FIELD)
        if (len(values) < 10): continue
        # %H %P %an %ae %at %cn %ce %ct %D %s (the subject may hold the separator itself)
        commits.append(Commit(values[0], tuple(values[1].split()), values[2], values[3], int(values[4] or 0),
                              values[5], values[6], int(values[7] or 0), FIELD.join(values[9:]),
                              parseRefs(values[8])))
    return commits


def hasHead(git: 'Git') -> bool:
    return git.run(['rev-parse', '--verify', '-q', 'HEAD'], check = False, readOnly = True)[0] == 0


def loadLog(git: 'Git', maxCount: int = 1000, skip: int = 0, allRefs: bool = True) -> list[Commit]:
    '''Up to ``maxCount`` commits after the first ``skip``, in topological order (children first).

    With ``allRefs`` the history of every branch, remote branch and tag, else only of HEAD.
    '''
    revisions: list[str] = ['HEAD'] if (hasHead(git)) else []
    if (allRefs): revisions += ['--branches', '--remotes', '--tags']
    if (not revisions): return []
    args: list[str] = ['log', '--topo-order', '-z', '--decorate=full', '--decorate-refs-exclude=refs/stash',
                       '--format=' + _FORMAT, '--max-count={}'.format(maxCount)]
    if (skip): args.append('--skip={}'.format(skip))
    result: tuple[int, str | bytes, str] = git.run(args + revisions + ['--'], check = False, readOnly = True)
    if (result[0] != 0): return []  # e.g. a repository without any commit yet
    return parseLog(str(result[1]))


def parseNameStatus(text: str) -> list[FileChange]:
    tokens: list[str] = text.split('\0')
    files: list[FileChange] = []
    index: int = 0
    while (index < len(tokens)):
        status: str = tokens[index].strip()
        index += 1
        if (not status): continue
        letter: str = status[0]
        if (letter in 'RC' and index + 1 < len(tokens)):
            files.append(FileChange(letter, tokens[index + 1], tokens[index]))
            index += 2
        elif (index < len(tokens)):
            files.append(FileChange(letter, tokens[index]))
            index += 1
    return files


def commitDetails(git: 'Git', sha: str) -> CommitDetails:
    '''Full message and the files changed (against the first parent for a merge).'''
    message: str = git.output(['show', '-s', '--format=%B', sha], readOnly = True).rstrip('\n')
    changes: str = git.output(['show', '-m', '--first-parent', '-M', '--format=', '--name-status', '-z', sha],
                              readOnly = True)
    return CommitDetails(message, parseNameStatus(changes))
