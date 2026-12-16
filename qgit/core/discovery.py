"""Where the repository of a project is: looking for ``.git``, and the path kept in the project file.

The project file keeps the root relative to the project's home folder (``.``, ``..``),
so the project works on every computer whatever folder it is cloned to. A root on
another drive can only be kept as an absolute path.
"""

import os

PROJECT_SCOPE = "QGit"          # QgsProject.writeEntry(PROJECT_SCOPE, PROJECT_KEY, ...)
PROJECT_KEY = "/repoRoot"


def is_repo_root(folder):
    """``folder`` holds ``.git``: a folder, or a file in a worktree or a submodule."""
    return bool(folder) and os.path.exists(os.path.join(folder, ".git"))


def find_repo_root(start):
    """The nearest folder from ``start`` upwards that holds ``.git``, or None."""
    if not start:
        return None
    folder = os.path.abspath(start)
    if not os.path.isdir(folder):
        folder = os.path.dirname(folder)
    while True:
        if is_repo_root(folder):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


def to_stored(root, home):
    """The value to keep in the project: relative to ``home`` with ``/``, absolute when it cannot be."""
    root = os.path.abspath(root)
    if home:
        try:
            return os.path.relpath(root, os.path.abspath(home)).replace("\\", "/")
        except ValueError:          # another drive on Windows
            pass
    return root.replace("\\", "/")


def from_stored(value, home):
    """The absolute root from the value kept in the project (None for an empty value)."""
    if not value:
        return None
    path = os.path.expanduser(value)
    if not os.path.isabs(path):
        if not home:
            return None
        path = os.path.join(home, path)
    return os.path.normpath(os.path.abspath(path))
