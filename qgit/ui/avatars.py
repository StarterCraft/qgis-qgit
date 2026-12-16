'''Avatars of commit authors.

The picture of an address, in this order: its override (a file, a web address or the
avatar of another address), its GitHub account for a GitHub "noreply" address, its
Gravatar. Until a picture is there (or without one, or with online avatars turned
off), the initials of the author on a colour of their own, taken from the address,
so the same person always has the same colour.

Downloads go through QGIS's network manager (its proxy settings, its SSL settings),
four at a time, and are kept in the profile's cache folder. The provider emits
``changed`` when pictures arrive; the views then repaint.
'''

import hashlib
import os

from qgis.core import QgsApplication, QgsNetworkAccessManager, QgsSettings
from qgis.PyQt.QtCore import QObject, QTimer, QUrl, pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

from ..core import avatarSource
from ..core.avatarSource import Override, emailKey
from .qt import Qt, QtCore, QtGui

SETTINGS_ONLINE: str = 'QGit/avatars/online'           # bool: ask GitHub and Gravatar
SETTINGS_FALLBACK: str = 'QGit/avatars/fallback'       # 'retro' or 'initials' for an address without Gravatar
SETTINGS_OVERRIDES: str = 'QGit/avatars/overrides'     # JSON: address -> file, web address or another address
MAX_DOWNLOADS: int = 4
TIMEOUT_MS: int = 15000
CUSTOM_SIZE: int = 256              # px: a chosen picture is kept at most this large
CHANGED_DELAY_MS: int = 150         # many pictures arrive together: one repaint


def initials(name: str | None, email: str = '') -> str:
    words: list[str] = [word for word in (name or '').replace('.', ' ').replace('_', ' ').split()
                        if (word[:1].isalnum())]
    if (len(words) >= 2): return (words[0][0] + words[1][0]).upper()
    if (not words): return (emailKey(email)[:1] or '?').upper()
    return words[0][:2].upper() if (len(words[0]) > 1 and not words[0][1].islower()) else words[0][0].upper()


def personColor(email: str | None, name: str = '') -> QtGui.QColor:
    digest: bytes = hashlib.md5((emailKey(email) or name or '').encode('utf-8')).digest()
    return QtGui.QColor.fromHsv(int.from_bytes(digest[:2], 'big') % 360, 150, 185)


def defaultCacheDir() -> str: return os.path.join(QgsApplication.qgisSettingsDirPath(), 'cache', 'qgit', 'avatars')


def defaultCustomDir() -> str: return os.path.join(QgsApplication.qgisSettingsDirPath(), 'qgit', 'avatars')


class AvatarProvider(QObject):
    '''Square avatar pictures by address (the views clip them to a circle); ``changed`` when pictures arrive.'''

    changed: pyqtSignal = pyqtSignal()

    def __init__(self, parent: QObject | None = None, cacheDir: str | None = None,
                 customDir: str | None = None) -> None:
        super().__init__(parent)
        self.cacheDir: str = cacheDir or defaultCacheDir()
        self.customDir: str = customDir or defaultCustomDir()
        self.gravatarBase: str = avatarSource.GRAVATAR_BASE
        self.githubBase: str = avatarSource.GITHUB_BASE
        self.online: bool = True
        self.fallback: str = avatarSource.FALLBACK_RETRO
        self.overrides: dict[str, str] = {}
        self._scaled: dict[tuple[str, str, int, float], QtGui.QPixmap] = {}
        self._images: dict[str, QtGui.QImage | None] = {}      # source (URL or file) -> picture, None: there is none
        self._queue: list[str] = []
        self._pending: set[str] = set()                         # queued or downloading
        self._failed: set[str] = set()                          # not asked again in this session
        self._replies: dict[QNetworkReply, str] = {}
        self._changedTimer: QTimer = QTimer(self)
        self._changedTimer.setSingleShot(True)
        self._changedTimer.setInterval(CHANGED_DELAY_MS)
        self._changedTimer.timeout.connect(self.changed)
        self.reloadSettings()

    # ------------------------------------------------------------------ #
    #  Settings and overrides
    # ------------------------------------------------------------------ #
    def reloadSettings(self) -> None:
        settings: QgsSettings = QgsSettings()
        self.online = bool(settings.value(SETTINGS_ONLINE, True, bool))
        fallback: str = str(settings.value(SETTINGS_FALLBACK, avatarSource.FALLBACK_RETRO) or '')
        known: tuple[str, str] = (avatarSource.FALLBACK_RETRO, avatarSource.FALLBACK_INITIALS)
        self.fallback = fallback if (fallback in known) else avatarSource.FALLBACK_RETRO
        self.overrides = avatarSource.loadOverrides(str(settings.value(SETTINGS_OVERRIDES, '') or ''))
        self._forget()

    def overrideOf(self, email: str | None) -> str | None: return self.overrides.get(emailKey(email))

    def setOverride(self, email: str | None, source: str | None) -> None:
        '''Show ``source`` (a file, a web address, another address) for ``email``; None or '' for its own avatar.'''
        key: str = emailKey(email)
        if (not key): return
        if (source and source.strip()): self.overrides[key] = source.strip()
        else: self.overrides.pop(key, None)
        QgsSettings().setValue(SETTINGS_OVERRIDES, avatarSource.dumpOverrides(self.overrides))
        self._forget()

    def setPicture(self, email: str | None, path: str) -> bool:
        '''Keep a copy of the picture ``path`` (its shorter side at most CUSTOM_SIZE px) and show it for ``email``.'''
        image: QtGui.QImage = QtGui.QImage(path)
        key: str = emailKey(email)
        if (image.isNull() or not key): return False
        if (max(image.width(), image.height()) > CUSTOM_SIZE):
            image = image.scaled(CUSTOM_SIZE, CUSTOM_SIZE, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                 Qt.TransformationMode.SmoothTransformation)
        os.makedirs(self.customDir, exist_ok = True)
        target: str = os.path.join(self.customDir, avatarSource.emailHash(key) + '.png')
        if (not image.save(target, 'PNG')): return False
        self.setOverride(key, target)
        return True

    def _forget(self) -> None:
        '''Drop the pictures in memory (not the downloads on disk) and repaint.'''
        self._scaled.clear()
        self._images.clear()
        self._failed.clear()
        self._changedTimer.start()

    # ------------------------------------------------------------------ #
    #  Pictures
    # ------------------------------------------------------------------ #
    def pixmap(self, email: str, name: str, size: int, ratio: float = 1.0) -> QtGui.QPixmap:
        '''A square picture ``size`` px wide (logical); the view clips it to a circle.'''
        key: tuple[str, str, int, float] = (emailKey(email), name, size, ratio)
        picture: QtGui.QPixmap | None = self._scaled.get(key)
        if (picture is not None): return picture
        image: QtGui.QImage | None = self.image(email)
        if (image is not None): picture = self._scaledPixmap(image, size, ratio)
        else: picture = self._initialsPixmap(email, name, size, ratio)
        self._scaled[key] = picture
        return picture

    def image(self, email: str | None) -> QtGui.QImage | None:
        '''The picture of ``email`` if it is there; else None (and the download starts).'''
        address: str
        override: Override | None
        address, override = avatarSource.resolve(email, self.overrides)
        if (override is not None and override.kind == avatarSource.SOURCE_FILE): return self._file(override.value)
        if (override is not None and override.kind == avatarSource.SOURCE_URL): return self._download(override.value)
        if (not self.online): return None
        url: str | None = avatarSource.avatarUrl(address, fallback = self.fallback, gravatarBase = self.gravatarBase,
                                                 githubBase = self.githubBase)
        return self._download(url) if (url) else None

    def isWaiting(self) -> bool: return bool(self._pending)

    def _file(self, path: str) -> QtGui.QImage | None:
        if (path not in self._images):
            image: QtGui.QImage = QtGui.QImage(path)
            self._images[path] = None if (image.isNull()) else image
        return self._images[path]

    def _cachePath(self, url: str) -> str: return os.path.join(self.cacheDir, avatarSource.cacheName(url))

    def _download(self, url: str) -> QtGui.QImage | None:
        if (url in self._images): return self._images[url]
        path: str = self._cachePath(url)
        missing: str = path + '.none'               # the server said there is no picture
        if (os.path.exists(missing) and avatarSource.isFresh(missing)):
            self._images[url] = None
            return None
        image: QtGui.QImage | None = None
        if (os.path.exists(path)):
            loaded: QtGui.QImage = QtGui.QImage(path)
            image = None if (loaded.isNull()) else loaded
            self._images[url] = image
            if (image is not None and avatarSource.isFresh(path)): return image
        self._fetch(url)                            # none yet, or an old one: ask again, show what there is
        return image

    def _fetch(self, url: str) -> None:
        if (url in self._pending or url in self._failed): return
        self._pending.add(url)
        self._queue.append(url)
        self._next()

    def _next(self) -> None:
        while (self._queue and len(self._replies) < MAX_DOWNLOADS):
            url: str = self._queue.pop(0)
            request: QNetworkRequest = QNetworkRequest(QUrl(url))
            request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                                 QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
            if (hasattr(request, 'setTransferTimeout')): request.setTransferTimeout(TIMEOUT_MS)
            reply: QNetworkReply = QgsNetworkAccessManager.instance().get(request)
            self._replies[reply] = url
            reply.finished.connect(lambda done = reply: self._finished(done))

    def _finished(self, reply: QNetworkReply) -> None:
        url: str = self._replies.pop(reply, '')
        self._pending.discard(url)
        status: int = int(reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0)
        data: bytes = bytes(reply.readAll())
        failed: bool = reply.error() != QNetworkReply.NetworkError.NoError
        reply.deleteLater()
        path: str = self._cachePath(url)
        if (status == 404):                         # no Gravatar (with the initials fallback): do not ask for a week
            self._write(path + '.none', b'')
            self._images[url] = None
        elif (failed or not data): self._failed.add(url)       # offline, a timeout: keep what there is
        else:
            image: QtGui.QImage = QtGui.QImage.fromData(data)
            if (image.isNull()): self._failed.add(url)
            else:
                self._write(path, data)
                self._images[url] = image
                self._scaled.clear()
                self._changedTimer.start()
        self._next()

    def _write(self, path: str, data: bytes) -> None:
        try:
            os.makedirs(os.path.dirname(path), exist_ok = True)
            temporary: str = path + '.part'
            with open(temporary, 'wb') as handle: handle.write(data)
            os.replace(temporary, path)
        except OSError: pass                        # a read-only profile: the picture stays in memory only

    # ------------------------------------------------------------------ #
    @staticmethod
    def _scaledPixmap(image: QtGui.QImage, size: int, ratio: float) -> QtGui.QPixmap:
        pixels: int = max(1, int(round(size * ratio)))
        scaled: QtGui.QImage = image.scaled(pixels, pixels, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                            Qt.TransformationMode.SmoothTransformation)
        left: int = (scaled.width() - pixels) // 2
        top: int = (scaled.height() - pixels) // 2
        picture: QtGui.QPixmap = QtGui.QPixmap.fromImage(scaled.copy(left, top, pixels, pixels))
        picture.setDevicePixelRatio(ratio)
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
