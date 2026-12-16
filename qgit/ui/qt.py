'''Qt for the plugin: qgis.PyQt (Qt5 or Qt6), the few classes that moved, and icons.'''

import os

from qgis.core import Qgis
from qgis.PyQt import QtCore, QtGui, QtWidgets

Qt: type = QtCore.Qt
QAction: type = getattr(QtGui, 'QAction', None) or QtWidgets.QAction      # QtGui in Qt6, QtWidgets in Qt5
PLUGIN_DIR: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR: str = os.path.join(PLUGIN_DIR, 'icons')


def icon(name: str) -> QtGui.QIcon:
    '''An icon of the plugin: ``icons/<name>.svg``.'''
    return QtGui.QIcon(os.path.join(ICON_DIR, name + '.svg'))


def pluginIcon() -> QtGui.QIcon: return QtGui.QIcon(os.path.join(PLUGIN_DIR, 'icon.svg'))


def themeIcon(name: str) -> QtGui.QIcon:
    '''An icon of the active QGIS icon theme, e.g. ``mActionOptions.svg``.'''
    from qgis.core import QgsApplication
    return QgsApplication.getThemeIcon('/' + name)


def messageLevel(name: str) -> 'Qgis.MessageLevel':
    '''``Qgis.MessageLevel.<name>`` in QGIS 3.40+ and 4, ``Qgis.<name>`` before.'''
    enum: type | None = getattr(Qgis, 'MessageLevel', None)
    return getattr(enum, name) if (enum is not None and hasattr(enum, name)) else getattr(Qgis, name)
