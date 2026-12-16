'''Where the avatar of an email comes from: an override of its own, GitHub, Gravatar, or none.

* An override is kept per email (lower case) and is one of: a picture file, a web
  address of a picture, or another email whose avatar to show (a person with a work
  and a home address).
* A GitHub "noreply" address (``12345+login@users.noreply.github.com``) has no Gravatar:
  its avatar is the GitHub account's.
* Every other address asks Gravatar (the MD5 of the address, as Gravatar wants it).

Downloaded pictures are kept in a cache folder, one file per address; a file older
than ``CACHE_DAYS`` is still shown but asked for again.
'''

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from urllib.parse import quote

GRAVATAR_BASE: str = 'https://www.gravatar.com/avatar/'
GITHUB_BASE: str = 'https://avatars.githubusercontent.com/u/'
FETCH_SIZE: int = 128               # px asked for, scaled down to the node and the details
CACHE_DAYS: float = 7.0
FALLBACK_RETRO: str = 'retro'           # Gravatar draws a pixel face for an unknown address
FALLBACK_INITIALS: str = 'initials'     # no picture: QGit draws the initials

SOURCE_FILE: str = 'file'
SOURCE_URL: str = 'url'
SOURCE_EMAIL: str = 'email'

_GITHUB_NOREPLY: re.Pattern[str] = re.compile(r'^(\d+)\+[^@]+@users\.noreply\.github\.com$')


def emailKey(email: str | None) -> str: return (email or '').strip().lower()


def emailHash(email: str | None) -> str:
    '''The MD5 of the trimmed lower-case address: Gravatar's key and the name of the cache file.'''
    return hashlib.md5(emailKey(email).encode('utf-8')).hexdigest()


def githubUserId(email: str | None) -> str | None:
    match: re.Match[str] | None = _GITHUB_NOREPLY.match(emailKey(email))
    return match.group(1) if (match) else None


def avatarUrl(email: str | None, size: int = FETCH_SIZE, fallback: str = FALLBACK_RETRO,
              gravatarBase: str = GRAVATAR_BASE, githubBase: str = GITHUB_BASE) -> str | None:
    '''The address to download the avatar of ``email`` from, or None for an empty address.'''
    if (not emailKey(email)): return None
    userId: str | None = githubUserId(email)
    if (userId is not None): return '{}{}?s={}&v=4'.format(githubBase, userId, size)
    default: str = '404' if (fallback == FALLBACK_INITIALS) else quote(fallback, safe = '')
    return '{}{}?s={}&d={}'.format(gravatarBase, emailHash(email), size, default)


@dataclass(frozen = True)
class Override:
    kind: str               # SOURCE_FILE, SOURCE_URL or SOURCE_EMAIL
    value: str


def parseOverride(text: str | None) -> Override | None:
    '''``C:/pictures/me.png``, ``https://…/me.png`` or ``me@home.org`` as an override; None for an empty one.'''
    value: str = (text or '').strip()
    if (not value): return None
    if (re.match(r'^https?://', value, re.IGNORECASE)): return Override(SOURCE_URL, value)
    if (re.match(r'^[^@\s/\\]+@[^@\s/\\]+$', value)): return Override(SOURCE_EMAIL, emailKey(value))
    return Override(SOURCE_FILE, os.path.expanduser(value))


def loadOverrides(text: str | None) -> dict[str, str]:
    '''The overrides kept in the settings (JSON: address -> source); bad entries are left out.'''
    try: data: object = json.loads(text or '{}')
    except ValueError: return {}
    if (not isinstance(data, dict)): return {}
    return {emailKey(str(key)): str(value).strip() for key, value in data.items()
            if (emailKey(str(key)) and str(value).strip())}


def dumpOverrides(overrides: dict[str, str]) -> str:
    return json.dumps({emailKey(key): value for key, value in sorted(overrides.items()) if (value)},
                      ensure_ascii = False, sort_keys = True)


def resolve(email: str | None, overrides: dict[str, str], depth: int = 3) -> tuple[str, Override | None]:
    '''The address whose avatar to show for ``email`` and its override, following "another email" overrides.'''
    key: str = emailKey(email)
    seen: set[str] = {key}
    for _step in range(depth):
        override: Override | None = parseOverride(overrides.get(key))
        if (override is None or override.kind != SOURCE_EMAIL): return key, override
        if (override.value in seen): return key, None       # a loop: no override
        seen.add(override.value)
        key = override.value
    return key, parseOverride(overrides.get(key))


def cacheName(source: str) -> str:
    '''The cache file of a download: ``<md5 of the address or URL>.png``.'''
    return hashlib.md5(source.encode('utf-8')).hexdigest() + '.png'


def isFresh(path: str, days: float = CACHE_DAYS, now: float | None = None) -> bool:
    try: age: float = (now if (now is not None) else time.time()) - os.path.getmtime(path)
    except OSError: return False
    return age < days * 86400
