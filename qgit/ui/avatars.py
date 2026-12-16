"""Avatars of commit authors.

For now the initials of the author on a colour of their own (taken from the email, so
the same person always has the same colour). Gravatar and per-email overrides come on
top of this: the provider then emits ``changed`` when a picture arrives.
"""

import hashlib

from qgis.PyQt.QtCore import QObject, pyqtSignal

from .qt import QtCore, QtGui, Qt


def email_key(email):
    return (email or "").strip().lower()


def initials(name, email=""):
    words = [word for word in (name or "").replace(".", " ").replace("_", " ").split() if word[:1].isalnum()]
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    if words:
        return words[0][:2].upper() if len(words[0]) > 1 and not words[0][1].islower() else words[0][0].upper()
    return (email_key(email)[:1] or "?").upper()


def person_color(email, name=""):
    digest = hashlib.md5((email_key(email) or name or "").encode("utf-8")).digest()
    return QtGui.QColor.fromHsv(int.from_bytes(digest[:2], "big") % 360, 150, 185)


class AvatarProvider(QObject):
    """Round avatar pictures by email; ``changed`` when one of them gets a better picture."""

    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cache = {}

    def pixmap(self, email, name, size, ratio=1.0):
        """A square picture ``size`` px wide (logical); the view clips it to a circle."""
        key = (email_key(email), name, size, ratio)
        picture = self._cache.get(key)
        if picture is None:
            picture = self._initials_pixmap(email, name, size, ratio)
            self._cache[key] = picture
        return picture

    @staticmethod
    def _initials_pixmap(email, name, size, ratio):
        pixels = max(1, int(round(size * ratio)))
        picture = QtGui.QPixmap(pixels, pixels)
        picture.fill(person_color(email, name))
        painter = QtGui.QPainter(picture)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
        small = size < 20                       # two letters do not fit a node of the compact graph
        font = QtGui.QFont()
        font.setPixelSize(max(6, int(pixels * (0.62 if small else 0.42))))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QtGui.QColor("#ffffff"))
        text = initials(name, email)
        painter.drawText(QtCore.QRectF(0, 0, pixels, pixels), int(Qt.AlignmentFlag.AlignCenter),
                         text[:1] if small else text)
        painter.end()
        picture.setDevicePixelRatio(ratio)
        return picture
