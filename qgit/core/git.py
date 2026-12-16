'''Running the git program: finding it, the environment, errors with readable text.

Git is always started with a list of arguments (no shell), without a console window
on Windows and without terminal prompts: a prompt nobody sees would hang QGIS.
Git Credential Manager still shows its own window when a remote asks for a login.
'''

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence

CREATE_NO_WINDOW: int = 0x08000000 if (sys.platform == 'win32') else 0
TIMEOUT_LOCAL: float = 60           # s, for commands that do not touch the network


class GitError(Exception):
    '''A git command failed. ``str()`` is a message for the user, ``stderr`` the raw output.'''

    def __init__(self, message: str, stderr: str = '', code: int | None = None,
                 command: Sequence[str] | None = None) -> None:
        super().__init__(message)
        self.stderr: str = stderr
        self.code: int | None = code
        self.command: Sequence[str] | None = command


class GitNotFoundError(GitError): pass


def scrub(text: str | None) -> str:
    '''Hide logins and tokens in URLs: ``https://user:token@host`` becomes ``https://***@host``.'''
    return re.sub(r'(?i)\b([a-z][a-z0-9+.\-]*://)[^/@\s]+@', r'\1***@', text or '')


def findGit(configured: str | None = None) -> str | None:
    '''Path to git: the configured one, then PATH, then the usual install folders on Windows.

    Inside QGIS on Windows the OSGeo4W environment replaces PATH, so git is often only
    found in its install folder.
    '''
    candidates: list[str | None] = [configured, os.environ.get('QGIT_GIT'), shutil.which('git')]
    if (sys.platform == 'win32'):
        bases: tuple[str | None, ...] = (
            os.environ.get('ProgramW6432'), os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)'),
            os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs'))
        for base in bases:
            if (base): candidates.append(os.path.join(base, 'Git', 'cmd', 'git.exe'))
    for path in candidates:
        if (path and os.path.isfile(path)): return path
    return None


def gitEnvironment(readOnly: bool = False) -> dict[str, str]:
    env: dict[str, str] = dict(os.environ)
    env['GIT_TERMINAL_PROMPT'] = '0'
    env['LC_ALL'] = 'C'                 # messages in English: predictable to parse
    env.pop('GIT_DIR', None)            # a variable left by a hook must not redirect us to another repository
    env.pop('GIT_WORK_TREE', None)
    if (readOnly): env['GIT_OPTIONAL_LOCKS'] = '0'     # a refresh must not lock the index for other clients
    return env


class Git:
    '''git for one repository (``git -C <root> ...``).'''

    def __init__(self, root: str, executable: str | None = None) -> None:
        self.root: str = os.path.abspath(root)
        self.executable: str | None = executable or findGit()

    def run(self, args: Sequence[str], check: bool = True, timeout: float | None = TIMEOUT_LOCAL,
            input: bytes | None = None, readOnly: bool = False,  # noqa: A002 - the name of subprocess.run's argument
            binary: bool = False) -> tuple[int, str | bytes, str]:
        '''Run ``git <args>`` in the repository; returns ``(code, stdout, stderr)``.

        ``timeout=None`` for commands that may wait for the network or a window (pull, push).
        stdout is ``str`` (UTF-8) unless ``binary``.
        '''
        if (not self.executable):
            raise GitNotFoundError('Git is not found. Install Git for Windows (https://git-scm.com/download/win) '
                                   'or set the path to git.exe in the QGit settings.')
        command: list[str] = [self.executable, '-C', self.root, '-c', 'core.quotepath=false', '-c', 'color.ui=false']
        command += list(args)
        process: subprocess.CompletedProcess[bytes]
        try:
            process = subprocess.run(command, input = input, capture_output = True, timeout = timeout,
                                     env = gitEnvironment(readOnly), creationflags = CREATE_NO_WINDOW, check = False)
        except FileNotFoundError: raise GitNotFoundError('Git is not found: {}'.format(self.executable)) from None
        except subprocess.TimeoutExpired:
            raise GitError('git {} did not answer in {} s.'.format(args[0], timeout), command = args) from None
        except OSError as error: raise GitError('Could not start git: {}'.format(error), command = args) from None
        stderr: str = scrub(process.stderr.decode('utf-8', 'replace').strip())
        if (check and process.returncode != 0):
            raise GitError(stderr or 'git {} failed with code {}.'.format(args[0], process.returncode),
                           stderr = stderr, code = process.returncode, command = args)
        stdout: str | bytes = process.stdout if (binary) else process.stdout.decode('utf-8', 'replace')
        return process.returncode, stdout, stderr

    def output(self, args: Sequence[str], readOnly: bool = False, timeout: float | None = TIMEOUT_LOCAL) -> str:
        '''stdout of a command that must succeed, as text.'''
        return str(self.run(args, timeout = timeout, readOnly = readOnly)[1])
