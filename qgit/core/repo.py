"""Reading the state of a repository: current branch, upstream, ahead/behind, changed files, branches."""

from dataclasses import dataclass, field

from . import log as history
from .git import Git


@dataclass
class FileStatus:
    path: str
    index: str = "."            # status letter in the index (staged): M A D R C T U, "." unchanged
    worktree: str = "."         # status letter in the working tree (not staged)
    old_path: str = None        # renamed or copied from
    untracked: bool = False
    conflicted: bool = False

    @property
    def staged(self):
        return self.index not in (".", "?") and not self.conflicted

    @property
    def unstaged(self):
        return self.untracked or self.conflicted or self.worktree != "."


@dataclass
class Status:
    sha: str = None             # None in a repository without commits
    branch: str = None          # None when HEAD is detached
    upstream: str = None        # "origin/master"
    ahead: int = 0
    behind: int = 0
    files: list = field(default_factory=list)

    @property
    def detached(self):
        return self.branch is None and self.sha is not None

    @property
    def clean(self):
        return not self.files

    @property
    def conflicted(self):
        return [item for item in self.files if item.conflicted]


@dataclass
class Branch:
    name: str                   # "master", "origin/feature"
    remote: bool
    sha: str
    current: bool = False
    upstream: str = None        # of a local branch: "origin/master"
    ahead: int = 0
    behind: int = 0
    gone: bool = False          # the upstream was deleted on the remote
    date: int = 0               # commit time of the tip
    subject: str = ""


def parse_status(text):
    """``git status --porcelain=v2 --branch -z``."""
    status = Status()
    tokens = text.split("\0")
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        if token.startswith("# "):
            key, _, value = token[2:].partition(" ")
            if key == "branch.oid":
                status.sha = None if value == "(initial)" else value
            elif key == "branch.head":
                status.branch = None if value == "(detached)" else value
            elif key == "branch.upstream":
                status.upstream = value
            elif key == "branch.ab":
                ahead, behind = value.split()
                status.ahead, status.behind = int(ahead), -int(behind)
            continue
        kind = token[0]
        if kind == "1":             # 1 XY sub mH mI mW hH hI path
            parts = token.split(" ", 8)
            status.files.append(FileStatus(parts[8], parts[1][0], parts[1][1]))
        elif kind == "2":           # 2 XY sub mH mI mW hH hI Xscore path, then the old path as its own token
            parts = token.split(" ", 9)
            old = tokens[index] if index < len(tokens) else None
            index += 1
            status.files.append(FileStatus(parts[9], parts[1][0], parts[1][1], old_path=old))
        elif kind == "u":           # u XY sub m1 m2 m3 mW h1 h2 h3 path
            parts = token.split(" ", 10)
            status.files.append(FileStatus(parts[10], parts[1][0], parts[1][1], conflicted=True))
        elif kind == "?":
            status.files.append(FileStatus(token[2:], "?", "?", untracked=True))
    return status


_REF_FORMAT = "%00".join(("%(refname)", "%(objectname)", "%(HEAD)", "%(upstream:short)",
                          "%(upstream:track,nobracket)", "%(committerdate:unix)", "%(contents:subject)"))


def parse_branches(text):
    branches = []
    for line in text.splitlines():
        values = line.split("\0")
        if len(values) < 7:
            continue
        ref, sha, head, upstream, track, date, subject = values[:7]
        if ref.startswith("refs/heads/"):
            name, remote = ref[len("refs/heads/"):], False
        elif ref.startswith("refs/remotes/"):
            name, remote = ref[len("refs/remotes/"):], True
            if name.endswith("/HEAD"):
                continue
        else:
            continue
        branch = Branch(name, remote, sha, head == "*", upstream or None, date=int(date or 0), subject=subject)
        for part in (item.strip() for item in track.split(",")):
            if part.startswith("ahead "):
                branch.ahead = int(part[6:])
            elif part.startswith("behind "):
                branch.behind = int(part[7:])
            elif part == "gone":
                branch.gone = True
        branches.append(branch)
    return branches


class Repo:
    """A working tree and the git commands QGit reads it with."""

    def __init__(self, root, executable=None):
        self.git = Git(root, executable)

    @property
    def root(self):
        return self.git.root

    def status(self, untracked=True):
        args = ["status", "--porcelain=v2", "--branch", "-z"]
        args.append("--untracked-files=all" if untracked else "--untracked-files=no")
        return parse_status(self.git.output(args, read_only=True))

    def branches(self):
        out = self.git.output(["for-each-ref", "--format=" + _REF_FORMAT, "refs/heads", "refs/remotes"],
                              read_only=True)
        return parse_branches(out)

    def head_sha(self):
        code, out, _err = self.git.run(["rev-parse", "--verify", "-q", "HEAD"], check=False, read_only=True)
        return out.strip() if code == 0 else None

    def log(self, max_count=1000, skip=0, all_refs=True):
        return history.load_log(self.git, max_count, skip, all_refs)

    def commit_details(self, sha):
        return history.commit_details(self.git, sha)
