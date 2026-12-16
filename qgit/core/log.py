"""The history: commits of all branches, remote branches and tags, children before parents."""

from dataclasses import dataclass, field

FIELD = "\x1f"
_FORMAT = FIELD.join(("%H", "%P", "%an", "%ae", "%at", "%cn", "%ce", "%ct", "%D", "%s"))

REF_HEAD = "head"           # a detached HEAD
REF_LOCAL = "local"
REF_REMOTE = "remote"
REF_TAG = "tag"


@dataclass(frozen=True)
class Ref:
    kind: str                   # REF_HEAD / REF_LOCAL / REF_REMOTE / REF_TAG
    name: str                   # short: "master", "origin/master", "v1.0"
    current: bool = False       # the local branch HEAD is on (or the detached HEAD itself)


@dataclass
class Commit:
    sha: str
    parents: tuple
    author_name: str
    author_email: str
    author_time: int
    committer_name: str
    committer_email: str
    commit_time: int
    subject: str
    refs: list = field(default_factory=list)

    @property
    def short(self):
        return self.sha[:7]

    @property
    def is_merge(self):
        return len(self.parents) > 1


@dataclass
class FileChange:
    status: str                 # A, M, D, R, C, T (first letter of git's status)
    path: str
    old_path: str = None        # renamed or copied from


@dataclass
class CommitDetails:
    message: str
    files: list


def parse_refs(text):
    """Refs from ``%D`` with ``--decorate=full``: ``HEAD -> refs/heads/master, tag: refs/tags/v1, ...``."""
    refs = []
    for item in (part.strip() for part in text.split(",")):
        if not item:
            continue
        current = False
        if item == "HEAD":
            refs.append(Ref(REF_HEAD, "HEAD", True))
            continue
        if item.startswith("HEAD -> "):
            item, current = item[len("HEAD -> "):], True
        if item.startswith("tag: "):
            item = item[len("tag: "):]
        if item.startswith("refs/heads/"):
            refs.append(Ref(REF_LOCAL, item[len("refs/heads/"):], current))
        elif item.startswith("refs/remotes/"):
            name = item[len("refs/remotes/"):]
            if not name.endswith("/HEAD"):              # origin/HEAD only points to the default branch
                refs.append(Ref(REF_REMOTE, name))
        elif item.startswith("refs/tags/"):
            refs.append(Ref(REF_TAG, item[len("refs/tags/"):]))
    return refs


def parse_log(text):
    commits = []
    for record in text.split("\0"):
        record = record.lstrip("\n")
        if not record:
            continue
        values = record.split(FIELD)
        if len(values) < 10:
            continue
        sha, parents, an, ae, at, cn, ce, ct, decorations = values[:9]
        subject = FIELD.join(values[9:])
        commits.append(Commit(sha, tuple(parents.split()), an, ae, int(at or 0), cn, ce, int(ct or 0), subject,
                              parse_refs(decorations)))
    return commits


def has_head(git):
    return git.run(["rev-parse", "--verify", "-q", "HEAD"], check=False, read_only=True)[0] == 0


def load_log(git, max_count=1000, skip=0, all_refs=True):
    """Up to ``max_count`` commits after the first ``skip``, in topological order (children first).

    With ``all_refs`` the history of every branch, remote branch and tag, else only of HEAD.
    """
    revisions = ["HEAD"] if has_head(git) else []
    if all_refs:
        revisions += ["--branches", "--remotes", "--tags"]
    if not revisions:
        return []
    args = ["log", "--topo-order", "-z", "--decorate=full", "--decorate-refs-exclude=refs/stash",
            "--format=" + _FORMAT, "--max-count={}".format(max_count)]
    if skip:
        args.append("--skip={}".format(skip))
    code, out, _err = git.run(args + revisions + ["--"], check=False, read_only=True)
    if code != 0:               # e.g. a repository without any commit yet
        return []
    return parse_log(out)


def parse_name_status(text):
    tokens = text.split("\0")
    files = []
    index = 0
    while index < len(tokens):
        status = tokens[index].strip()
        index += 1
        if not status:
            continue
        letter = status[0]
        if letter in "RC" and index + 1 < len(tokens):
            files.append(FileChange(letter, tokens[index + 1], tokens[index]))
            index += 2
        elif index < len(tokens):
            files.append(FileChange(letter, tokens[index]))
            index += 1
    return files


def commit_details(git, sha):
    """Full message and the files changed (against the first parent for a merge)."""
    message = git.output(["show", "-s", "--format=%B", sha], read_only=True).rstrip("\n")
    changes = git.output(["show", "-m", "--first-parent", "-M", "--format=", "--name-status", "-z", sha],
                         read_only=True)
    return CommitDetails(message, parse_name_status(changes))
