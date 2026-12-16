"""Qt for the plugin: qgis.PyQt (Qt5 or Qt6), the few classes that moved, and icons."""

import os

from qgis.PyQt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QAction = getattr(QtGui, "QAction", None) or QtWidgets.QAction        # QtGui in Qt6, QtWidgets in Qt5
PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(PLUGIN_DIR, "icons")


def icon(name):
    """An icon of the plugin: ``icons/<name>.svg``."""
    return QtGui.QIcon(os.path.join(ICON_DIR, name + ".svg"))


def plugin_icon():
    return QtGui.QIcon(os.path.join(PLUGIN_DIR, "icon.svg"))


def theme_icon(name):
    """An icon of the active QGIS icon theme, e.g. ``mActionOptions.svg``."""
    from qgis.core import QgsApplication
    return QgsApplication.getThemeIcon("/" + name)


def message_level(name):
    """``Qgis.MessageLevel.<name>`` in QGIS 3.40+ and 4, ``Qgis.<name>`` before."""
    from qgis.core import Qgis
    enum = getattr(Qgis, "MessageLevel", None)
    return getattr(enum, name) if enum is not None and hasattr(enum, name) else getattr(Qgis, name)
