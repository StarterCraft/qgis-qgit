'''Where avatars come from: addresses, overrides, the cache (no network, no Qt).'''
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qgit.core import avatarSource  # noqa: E402
from qgit.core.avatarSource import SOURCE_EMAIL, SOURCE_FILE, SOURCE_URL, Override  # noqa: E402


class AvatarSourceTest(unittest.TestCase):

    def testGravatarHashIsOfTheTrimmedLowerCaseAddress(self) -> None:
        # the example of Gravatar's documentation
        self.assertEqual(avatarSource.emailHash('  MyEmailAddress@example.com '), '0bc83cb571cd1c50ba6f3e8a78ef1346')

    def testGravatarUrl(self) -> None:
        url: str | None = avatarSource.avatarUrl('MyEmailAddress@example.com', 64)
        self.assertEqual(url, 'https://www.gravatar.com/avatar/0bc83cb571cd1c50ba6f3e8a78ef1346?s=64&d=retro')
        initials: str | None = avatarSource.avatarUrl('a@b.c', 64, avatarSource.FALLBACK_INITIALS, 'http://x/')
        self.assertEqual(initials, 'http://x/{}?s=64&d=404'.format(avatarSource.emailHash('a@b.c')))
        self.assertIsNone(avatarSource.avatarUrl('  '))

    def testGithubNoreplyAddress(self) -> None:
        self.assertEqual(avatarSource.githubUserId('1234567+octo-cat@users.noreply.github.com'), '1234567')
        self.assertIsNone(avatarSource.githubUserId('octo-cat@users.noreply.github.com'))     # the old form
        self.assertIsNone(avatarSource.githubUserId('1234567+x@example.com'))
        self.assertEqual(avatarSource.avatarUrl('1234567+octo@users.noreply.github.com', 128),
                         'https://avatars.githubusercontent.com/u/1234567?s=128&v=4')

    def testParseOverride(self) -> None:
        self.assertEqual(avatarSource.parseOverride('https://example.com/me.png'),
                         Override(SOURCE_URL, 'https://example.com/me.png'))
        self.assertEqual(avatarSource.parseOverride(' Me@Home.org '), Override(SOURCE_EMAIL, 'me@home.org'))
        self.assertEqual(avatarSource.parseOverride('C:/Аватарки/я.png'), Override(SOURCE_FILE, 'C:/Аватарки/я.png'))
        self.assertEqual(avatarSource.parseOverride('C:\\pictures\\me@2x.png').kind, SOURCE_FILE)
        self.assertIsNone(avatarSource.parseOverride('  '))

    def testOverridesRoundTrip(self) -> None:
        kept: str = avatarSource.dumpOverrides({'Ivan@Work.ru': 'ivan@home.ru', 'empty@x.y': ''})
        self.assertEqual(avatarSource.loadOverrides(kept), {'ivan@work.ru': 'ivan@home.ru'})
        self.assertEqual(avatarSource.loadOverrides('not json'), {})
        self.assertEqual(avatarSource.loadOverrides('[1, 2]'), {})
        self.assertEqual(avatarSource.loadOverrides(''), {})

    def testResolveFollowsOtherAddresses(self) -> None:
        overrides: dict[str, str] = {'work@x.ru': 'home@x.ru', 'home@x.ru': 'C:/me.png', 'a@x.ru': 'b@x.ru',
                                     'b@x.ru': 'a@x.ru'}
        self.assertEqual(avatarSource.resolve('Work@X.ru', overrides),
                         ('home@x.ru', Override(SOURCE_FILE, 'C:/me.png')))
        self.assertEqual(avatarSource.resolve('other@x.ru', overrides), ('other@x.ru', None))
        self.assertIsNone(avatarSource.resolve('a@x.ru', overrides)[1])      # a loop: no override, no hang

    def testCacheFreshness(self) -> None:
        folder: str = tempfile.mkdtemp(prefix = 'qgit-avatars-')
        try:
            path: str = os.path.join(folder, avatarSource.cacheName('https://example.com/a'))
            self.assertFalse(avatarSource.isFresh(path))
            with open(path, 'wb') as handle: handle.write(b'x')
            self.assertTrue(avatarSource.isFresh(path))
            self.assertFalse(avatarSource.isFresh(path, now = time.time() + 8 * 86400))
            self.assertTrue(path.endswith('.png'))
        finally: shutil.rmtree(folder)


if (__name__ == '__main__'): unittest.main()
