'''The git commands that change a repository: fetch, pull, push, switch, stash, stage, commit.

Every command returns a ``Result`` instead of raising for an ordinary failure (a rejected
push, a conflict, local changes in the way): the caller tells the user what happened.
Network commands run without a timeout: Git Credential Manager may wait for a login.
'''

import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .commitMessage import cleanMessage
from .git import Git, GitError, scrub
from .log import hasHead

STATE_MERGE: str = 'merge'
STATE_REBASE: str = 'rebase'
STATE_CHERRY_PICK: str = 'cherry-pick'
STATE_REVERT: str = 'revert'


@dataclass
class Result:
    code: int
    output: str                 # stdout and stderr together, logins hidden

    @property
    def ok(self) -> bool: return self.code == 0

    @property
    def rejected(self) -> bool:
        '''A push refused because the remote branch has commits that are not here.'''
        text: str = self.output.lower()
        return '[rejected]' in text or 'non-fast-forward' in text or 'fetch first' in text

    @property
    def localChangesInTheWay(self) -> bool:
        text: str = self.output.lower()
        return 'would be overwritten' in text or 'please commit your changes or stash them' in text

    @property
    def stashConflict(self) -> bool:
        '''A pull with --autostash went through, but putting the changes back conflicted (git still says 0).'''
        text: str = self.output.lower()
        return 'autostash resulted in conflicts' in text or 'changes are safe in the stash' in text

    @property
    def conflict(self) -> bool:
        text: str = self.output.lower()
        return 'conflict' in text or 'fix conflicts' in text


def _run(git: Git, args: Sequence[str], network: bool = False, input: bytes | None = None) -> Result:  # noqa: A002
    try:
        code: int
        out: str | bytes
        err: str
        code, out, err = git.run(args, check = False, timeout = None if (network) else 120, input = input)
    except GitError as error: return Result(error.code if (error.code is not None) else -1, str(error))
    text: str = '\n'.join(part for part in (str(out).strip(), err.strip()) if (part))
    return Result(code, scrub(text))


def _names(git: Git, args: Sequence[str]) -> list[str]:
    result: tuple[int, str | bytes, str] = git.run(args, check = False, readOnly = True)
    if (result[0] != 0): return []
    return [name for name in str(result[1]).split('\0') if (name)]


# --------------------------------------------------------------------------- #
#  State
# --------------------------------------------------------------------------- #
def gitDir(git: Git) -> str:
    path: str = git.output(['rev-parse', '--git-dir'], readOnly = True).strip()
    return path if (os.path.isabs(path)) else os.path.join(git.root, path)


def repoState(git: Git) -> str | None:
    '''An operation left half done: a merge or rebase with conflicts, a cherry-pick, a revert.'''
    folder: str = gitDir(git)
    if (os.path.isdir(os.path.join(folder, 'rebase-merge')) or os.path.isdir(os.path.join(folder, 'rebase-apply'))):
        return STATE_REBASE
    if (os.path.exists(os.path.join(folder, 'MERGE_HEAD'))): return STATE_MERGE
    if (os.path.exists(os.path.join(folder, 'CHERRY_PICK_HEAD'))): return STATE_CHERRY_PICK
    if (os.path.exists(os.path.join(folder, 'REVERT_HEAD'))): return STATE_REVERT
    return None


def upstream(git: Git) -> str | None:
    result: tuple[int, str | bytes, str] = git.run(['rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}'],
                                                   check = False, readOnly = True)
    return (str(result[1]).strip() or None) if (result[0] == 0) else None


def aheadBehind(git: Git) -> tuple[int, int]:
    '''Commits to push and to pull, against the upstream (0, 0 without one).'''
    result: tuple[int, str | bytes, str] = git.run(['rev-list', '--left-right', '--count', 'HEAD...@{u}'],
                                                   check = False, readOnly = True)
    if (result[0] != 0): return 0, 0
    counts: list[str] = str(result[1]).split()
    return int(counts[0]), int(counts[1])


def incomingFiles(git: Git) -> list[str]:
    '''Files the upstream changed since it parted from HEAD: what a pull brings.'''
    return _names(git, ['diff', '--name-only', '-z', 'HEAD...@{u}', '--'])


def changedFiles(git: Git, first: str, second: str) -> list[str]:
    return _names(git, ['diff', '--name-only', '-z', first, second, '--'])


def conflictedFiles(git: Git) -> list[str]: return _names(git, ['diff', '--name-only', '--diff-filter=U', '-z'])


def remotes(git: Git) -> list[str]: return [name for name in git.output(['remote'], readOnly = True).split() if (name)]


def resolveCommit(git: Git, text: str) -> str | None:
    '''The full SHA of a commit named by a SHA, a branch or a tag; None if there is no such commit.'''
    if (not text.strip() or text.strip().startswith('-')): return None
    result: tuple[int, str | bytes, str] = git.run(['rev-parse', '--verify', '-q', text.strip() + '^{commit}'],
                                                   check = False, readOnly = True)
    return str(result[1]).strip() if (result[0] == 0) else None


def fileAt(git: Git, revision: str, path: str) -> bytes | None:
    '''The file ``path`` (relative, with ``/``) in ``revision``; None when it is not there.'''
    result: tuple[int, str | bytes, str] = git.run(['show', '{}:{}'.format(revision, path)], check = False,
                                                   readOnly = True, binary = True)
    return result[1] if (result[0] == 0 and isinstance(result[1], bytes)) else None


def mergeBase(git: Git, first: str, second: str) -> str | None:
    result: tuple[int, str | bytes, str] = git.run(['merge-base', first, second], check = False, readOnly = True)
    return (str(result[1]).strip() or None) if (result[0] == 0) else None


# --------------------------------------------------------------------------- #
#  The project file
# --------------------------------------------------------------------------- #
def projectFiles(root: str, projectPath: str | None) -> list[str]:
    '''The files of an open project inside the repository, relative with ``/``: the project, its attachments.'''
    if (not projectPath): return []
    try: relative: str = os.path.relpath(os.path.abspath(projectPath), os.path.abspath(root))
    except ValueError: return []                # another drive
    if (relative.startswith('..')): return []
    relative = relative.replace('\\', '/')
    files: list[str] = [relative]
    stem: str
    extension: str
    stem, extension = os.path.splitext(relative)
    if (extension.lower() == '.qgs'): files.append(stem + '_attachments.zip')
    return files


def touches(paths: Iterable[str], files: Iterable[str]) -> list[str]:
    '''The ``files`` among ``paths`` (names compared without case, as on Windows).'''
    wanted: dict[str, str] = {name.lower(): name for name in files}
    return [wanted[path.lower()] for path in paths if (path.lower() in wanted)]


# --------------------------------------------------------------------------- #
#  Commands
# --------------------------------------------------------------------------- #
def fetch(git: Git) -> Result: return _run(git, ['fetch', '--prune'], network = True)


def pull(git: Git, autostash: bool = False) -> Result:
    '''``git pull`` the way the repository is set up (merge or rebase); merges never open an editor.'''
    args: list[str] = ['pull', '--no-edit']
    if (autostash): args.append('--autostash')
    return _run(git, args, network = True)


def push(git: Git, remote: str | None = None, branch: str | None = None) -> Result:
    '''``git push``; with ``remote`` and ``branch``, publish the branch there and track it.'''
    if (remote and branch): return _run(git, ['push', '--set-upstream', remote, branch], network = True)
    return _run(git, ['push'], network = True)


def switch(git: Git, branch: str) -> Result: return _run(git, ['switch', branch])


def switchToRemote(git: Git, remoteBranch: str) -> Result:
    '''A local branch that tracks ``origin/name``, then switch to it.'''
    return _run(git, ['switch', '--track', remoteBranch])


def createBranch(git: Git, name: str, start: str | None = None) -> Result:
    return _run(git, ['switch', '-c', name] + ([start] if (start) else []))


def detach(git: Git, revision: str) -> Result: return _run(git, ['switch', '--detach', revision])


def stash(git: Git, message: str) -> Result: return _run(git, ['stash', 'push', '--include-untracked', '-m', message])


def unstash(git: Git) -> Result: return _run(git, ['stash', 'pop'])


def stage(git: Git, paths: Sequence[str]) -> Result:
    if (not paths): return Result(0, '')
    return _run(git, ['add', '-A', '--'] + list(paths))


def stageAll(git: Git) -> Result: return _run(git, ['add', '-A'])


def unstage(git: Git, paths: Sequence[str]) -> Result:
    if (not paths): return Result(0, '')
    if (hasHead(git)): return _run(git, ['restore', '--staged', '--'] + list(paths))
    return _run(git, ['rm', '--cached', '-r', '-q', '--'] + list(paths))       # no commit yet to restore from


def abort(git: Git, state: str) -> Result:
    '''Give up a merge, rebase, cherry-pick or revert left half done: back to where it started.'''
    return _run(git, [state, '--abort'])


def commit(git: Git, message: str) -> Result:
    '''Commit the staged changes with ``message`` (hooks run).'''
    text: str = cleanMessage(message)
    if (not text): return Result(1, 'Aborting commit due to empty commit message.')
    return _run(git, ['commit', '--cleanup=verbatim', '-F', '-'], input = text.encode('utf-8'))
