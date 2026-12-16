"""QGit: git for QGIS projects (version control panel, pull, push, commit, branches).

``qgit.core`` imports neither Qt nor QGIS, so it is tested with plain Python.
"""

__version__ = "0.1.0-alpha"


def classFactory(iface):  # pylint: disable=invalid-name
    from .plugin import QGitPlugin
    return QGitPlugin(iface)
