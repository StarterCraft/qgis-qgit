'''QGit: git for QGIS projects (version control panel, pull, push, commit, branches).

``qgit.core`` imports neither Qt nor QGIS, so it is tested with plain Python.
'''

from typing import TYPE_CHECKING

if (TYPE_CHECKING):
    from qgis.gui import QgisInterface

    from .plugin import QGitPlugin

__version__: str = '0.1.0-alpha'


def classFactory(iface: 'QgisInterface') -> 'QGitPlugin':
    from .plugin import QGitPlugin
    return QGitPlugin(iface)
