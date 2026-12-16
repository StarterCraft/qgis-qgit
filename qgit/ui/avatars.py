'''Avatars of commit authors.

For now the initials of the author on a colour of their own (taken from the email, so
the same person always has the same colour). Gravatar and per-email overrides come on
top of this: the provider then emits ``changed`` when a picture arrives.
'''

import hashlib

from qgis.PyQt.QtCore import QObject, pyqtSignal

from .qt import Qt, QtCore, QtGui


def emailKey(email: str | None) -> str: return (email or '').strip().lower()


def initials(name: str | None, email: str = '') -> str:
    words: list[str] = [word for word in (name or '').replace('.', ' ').replace('_', ' ').split()
                        if (word[:1].isalnum())]
    if (len(words) >= 2): return (words[0][0] + words[1][0]).upper()
    if (not words): return (emailKey(email)[:1] or '?').upper()
    return words[0][:2].upper() if (len(words[0]) > 1 and not words[0][1].islower()) else words[0][0].upper()


def personColor(email: str | None, name: str = '') -> QtGui.QColor:
    digest: bytes = hashlib.md5((emailKey(email) or name or '').encode('utf-8')).digest()
    return QtGui.QColor.fromHsv(int.from_bytes(digest[:2], 'big') % 360, 150, 185)


class AvatarProvider(QObject):
    '''Round avatar pictures by email; ``changed`` when one of them gets a better picture.'''

    changed: pyqtSignal = pyqtSignal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cache: dict[tuple[str, str, int, float], QtGui.QPixmap] = {}

    def pixmap(self, email: str, name: str, size: int, ratio: float = 1.0) -> QtGui.QPixmap:
        '''A square picture ``size`` px wide (logical); the view clips it to a circle.'''
        key: tuple[str, str, int, float] = (emailKey(email), name, size, ratio)
        picture: QtGui.QPixmap | None = self._cache.get(key)
        if (picture is None):
            picture = self._initialsPixmap(email, name, size, ratio)
            self._cache[key] = picture
        return picture

    @staticmethod
    def _initialsPixmap(email: str, name: str, size: int, ratio: float) -> QtGui.QPixmap:
        pixels: int = max(1, int(round(size * ratio)))
        picture: QtGui.QPixmap = QtGui.QPixmap(pixels, pixels)
        picture.fill(personColor(email, name))
        painter: QtGui.QPainter = QtGui.QPainter(picture)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
        small: bool = size < 20                 # two letters do not fit a node of the compact graph
        font: QtGui.QFont = QtGui.QFont()
        font.setPixelSize(max(6, int(pixels * (0.62 if (small) else 0.42))))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QtGui.QColor('#ffffff'))
        text: str = initials(name, email)
        painter.drawText(QtCore.QRectF(0, 0, pixels, pixels), int(Qt.AlignmentFlag.AlignCenter),
                         text[:1] if (small) else text)
        painter.end()
        picture.setDevicePixelRatio(ratio)
        return picture
