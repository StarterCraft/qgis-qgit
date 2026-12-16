'''Reading the state of a repository: current branch, upstream, ahead/behind, changed files, branches.'''

from dataclasses import dataclass, field

from . import log as history
from .git import Git


@dataclass
class FileStatus:
    path: str
    index: str = '.'            # status letter in the index (staged): M A D R C T U, "." unchanged
    worktree: str = '.'         # status letter in the working tree (not staged)
    oldPath: str | None = None  # renamed or copied from
    untracked: bool = False
    conflicted: bool = False

    @property
    def staged(self) -> bool: return self.index not in ('.', '?') and not self.conflicted

    @property
    def unstaged(self) -> bool: return self.untracked or self.conflicted or self.worktree != '.'


@dataclass
class Status:
    sha: str | None = None          # None in a repository without commits
    branch: str | None = None       # None when HEAD is detached
    upstream: str | None = None     # "origin/master"
    ahead: int = 0
    behind: int = 0
    files: list[FileStatus] = field(default_factory = list)

    @property
    def detached(self) -> bool: return self.branch is None and self.sha is not None

    @property
    def clean(self) -> bool: return not self.files

    @property
    def conflicted(self) -> list[FileStatus]: return [item for item in self.files if (item.conflicted)]


@dataclass
class Branch:
    name: str                       # "master", "origin/feature"
    remote: bool
    sha: str
    current: bool = False
    upstream: str | None = None     # of a local branch: "origin/master"
    ahead: int = 0
    behind: int = 0
    gone: bool = False              # the upstream was deleted on the remote
    date: int = 0                   # commit time of the tip
    subject: str = ''


def parseStatus(text: str) -> Status:
    '''``git status --porcelain=v2 --branch -z``.'''
    status: Status = Status()
    tokens: list[str] = text.split('\0')
    index: int = 0
    parts: list[str]
    key: str
    value: str
    while (index < len(tokens)):
        token: str = tokens[index]
        index += 1
        if (not token): continue
        if (token.startswith('# ')):
            key, _, value = token[2:].partition(' ')
            if (key == 'branch.oid'): status.sha = None if (value == '(initial)') else value
            elif (key == 'branch.head'): status.branch = None if (value == '(detached)') else value
            elif (key == 'branch.upstream'): status.upstream = value
            elif (key == 'branch.ab'):
                counts: list[str] = value.split()      # "+1 -2"
                status.ahead, status.behind = int(counts[0]), -int(counts[1])
            continue
        kind: str = token[0]
        if (kind == '1'):           # 1 XY sub mH mI mW hH hI path
            parts = token.split(' ', 8)
            status.files.append(FileStatus(parts[8], parts[1][0], parts[1][1]))
        elif (kind == '2'):         # 2 XY sub mH mI mW hH hI Xscore path, then the old path as its own token
            parts = token.split(' ', 9)
            old: str | None = tokens[index] if (index < len(tokens)) else None
            index += 1
            status.files.append(FileStatus(parts[9], parts[1][0], parts[1][1], oldPath = old))
        elif (kind == 'u'):         # u XY sub m1 m2 m3 mW h1 h2 h3 path
            parts = token.split(' ', 10)
            status.files.append(FileStatus(parts[10], parts[1][0], parts[1][1], conflicted = True))
        elif (kind == '?'): status.files.append(FileStatus(token[2:], '?', '?', untracked = True))
    return status


_REF_FORMAT: str = '%00'.join(('%(refname)', '%(objectname)', '%(HEAD)', '%(upstream:short)',
                               '%(upstream:track,nobracket)', '%(committerdate:unix)', '%(contents:subject)'))


def parseBranches(text: str) -> list[Branch]:
    branches: list[Branch] = []
    for line in text.splitlines():
        values: list[str] = line.split('\0')
        if (len(values) < 7): continue
        ref: str = values[0]
        track: str = values[4]
        name: str
        remote: bool
        if (ref.startswith('refs/heads/')): name, remote = ref[len('refs/heads/'):], False
        elif (ref.startswith('refs/remotes/')):
            name, remote = ref[len('refs/remotes/'):], True
            if (name.endswith('/HEAD')): continue
        else: continue
        branch: Branch = Branch(name, remote, values[1], values[2] == '*', values[3] or None,
                                date = int(values[5] or 0), subject = values[6])
        for part in (item.strip() for item in track.split(',')):
            if (part.startswith('ahead ')): branch.ahead = int(part[6:])
            elif (part.startswith('behind ')): branch.behind = int(part[7:])
            elif (part == 'gone'): branch.gone = True
        branches.append(branch)
    return branches


class Repo:
    '''A working tree and the git commands QGit reads it with.'''

    def __init__(self, root: str, executable: str | None = None) -> None: self.git: Git = Git(root, executable)

    @property
    def root(self) -> str: return self.git.root

    def status(self, untracked: bool = True) -> Status:
        args: list[str] = ['status', '--porcelain=v2', '--branch', '-z']
        args.append('--untracked-files=all' if (untracked) else '--untracked-files=no')
        return parseStatus(self.git.output(args, readOnly = True))

    def branches(self) -> list[Branch]:
        out: str = self.git.output(['for-each-ref', '--format=' + _REF_FORMAT, 'refs/heads', 'refs/remotes'],
                                   readOnly = True)
        return parseBranches(out)

    def headSha(self) -> str | None:
        result: tuple[int, str | bytes, str] = self.git.run(['rev-parse', '--verify', '-q', 'HEAD'], check = False,
                                                            readOnly = True)
        return str(result[1]).strip() if (result[0] == 0) else None

    def log(self, maxCount: int = 1000, skip: int = 0, allRefs: bool = True) -> list[history.Commit]:
        return history.loadLog(self.git, maxCount, skip, allRefs)

    def commitDetails(self, sha: str) -> history.CommitDetails: return history.commitDetails(self.git, sha)
