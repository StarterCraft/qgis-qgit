'''QGS Resolver, the sibling plugin that merges QGIS projects, when it is installed.

QGit uses it for three things: to show what a pull would change in the open project,
to resolve a project left in conflict, and to set up its merge driver in a repository.
Everything here works (or says it cannot) without it.
'''

import importlib
import sys
from types import ModuleType

from qgis.PyQt.QtWidgets import QWidget

from ..core import operations
from ..core.git import Git

DRIVER: str = 'qgs'                 # merge.qgs.driver in git config


PACKAGES: tuple[str, ...] = ('qgs_resolver', 'qgis-qgs-resolver')   # QGIS imports a plugin by its folder name


def _package() -> str | None:
    '''The name QGS Resolver is imported by: its folder name in QGIS, ``qgs_resolver`` outside.'''
    for name in PACKAGES:
        if (name in sys.modules): return name
    for name, module in list(sys.modules.items()):      # a folder with another name: find its app module
        if (name.endswith('.app') and hasattr(module, 'resolve_in_repo') and hasattr(module, 'compare_with_head')):
            return name[:-len('.app')]
    for name in PACKAGES:
        try:
            importlib.import_module(name)
            return name
        except ImportError: continue
    return None


def _module(name: str) -> ModuleType | None:
    package: str | None = _package()
    if (package is None): return None
    try: return importlib.import_module(package + '.' + name)
    except ImportError: return None


def available() -> bool: return _module('app') is not None


def driverSet(git: Git) -> bool:
    '''The merge driver of QGS Resolver is configured for this repository (or for all of them).'''
    result: tuple[int, str | bytes, str] = git.run(['config', '--get', 'merge.{}.driver'.format(DRIVER)],
                                                   check = False, readOnly = True)
    return result[0] == 0 and bool(str(result[1]).strip())


def install(root: str) -> list[str]:
    '''Set up the merge driver for the repository at ``root``. Returns the report of QGS Resolver.'''
    gitutil: ModuleType | None = _module('core.gitutil')
    if (gitutil is None): raise RuntimeError('QGS Resolver is not installed')
    return list(gitutil.install(root))


def _content(git: Git, revision: str, path: str) -> bytes:
    data: bytes = operations.fileAt(git, revision, path) or b''
    gitutil: ModuleType | None = _module('core.gitutil')
    if (gitutil is not None and gitutil.is_lfs_pointer(data)): data = gitutil.lfs_content(data, path, git.root)
    return data


def showIncoming(git: Git, path: str, parent: QWidget | None, oursLabel: str, theirsLabel: str) -> bool:
    '''The window of QGS Resolver: the project ``path`` (relative) in HEAD against the upstream.

    False when QGS Resolver is not installed.
    '''
    app: ModuleType | None = _module('app')
    session: ModuleType | None = _module('core.session')
    if (app is None or session is None): return False
    cache: dict[str, bytes] = {}

    def version(revision: str) -> bytes:
        if (revision not in cache): cache[revision] = _content(git, revision, path)
        return cache[revision]

    names: dict[str, str] = {'ours': 'HEAD', 'theirs': '@{u}', 'ours_label': oursLabel, 'theirs_label': theirsLabel}
    sources: dict[str, object] = {'base': lambda: version('HEAD'), 'ours': lambda: version('HEAD'),
                                  'theirs': lambda: version('@{u}')}
    work: object = session.Session.deferred(sources, app.load_settings(), mode = session.MODE_DIFF, names = names)
    app.show_window(work, parent, 'QGS Resolver — {}'.format(path.split('/')[-1]))
    return True


def resolve(path: str, parent: QWidget | None) -> bool | None:
    '''Resolve the conflicted project at ``path`` (absolute) in the window of QGS Resolver.

    True: resolved and marked so in git; False: left in conflict; None: QGS Resolver is not installed.
    '''
    app: ModuleType | None = _module('app')
    if (app is None): return None
    code: object = app.resolve_in_repo(path, app.load_settings(), parent)
    return code == app.EXIT_OK
