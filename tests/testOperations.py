'''Commands that change a repository, against real repositories in a temporary folder.'''
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qgit.core import commitMessage, operations  # noqa: E402
from qgit.core.git import Git, findGit  # noqa: E402
from qgit.core.operations import Result  # noqa: E402
from qgit.core.repo import Repo, Status  # noqa: E402

GIT: str | None = findGit()


def git(cwd: str, *args: str) -> str:
    env: dict[str, str] = dict(os.environ, GIT_AUTHOR_NAME = 'Тест', GIT_AUTHOR_EMAIL = 'test@example.com',
                               GIT_COMMITTER_NAME = 'Тест', GIT_COMMITTER_EMAIL = 'test@example.com')
    assert GIT is not None
    out: subprocess.CompletedProcess[bytes] = subprocess.run(
        [GIT, '-c', 'init.defaultBranch=master', '-c', 'core.autocrlf=false'] + list(args),
        cwd = cwd, env = env, capture_output = True, check = True)
    return out.stdout.decode('utf-8').strip()


def write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok = True)
    with open(path, 'w', encoding = 'utf-8', newline = '') as handle: handle.write(text)


def identity(path: str) -> None:
    git(path, 'config', 'user.name', 'Тест')
    git(path, 'config', 'user.email', 'test@example.com')
    git(path, 'config', 'pull.rebase', 'false')


@unittest.skipIf(GIT is None, 'git is not installed')
class OperationsTest(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp: str = tempfile.mkdtemp(prefix = 'qgit-ops-')
        self.remote: str = os.path.join(self.tmp, 'origin.git')
        self.mine: str = os.path.join(self.tmp, 'mine')
        self.theirs: str = os.path.join(self.tmp, 'theirs')
        git(self.tmp, 'init', '-q', '--bare', self.remote)
        git(self.tmp, 'clone', '-q', self.remote, self.mine)
        identity(self.mine)
        self.commit(self.mine, 'проект.qgs', '<qgis>1</qgis>\n', 'Начало')
        git(self.mine, 'push', '-q', '-u', 'origin', 'master')
        git(self.tmp, 'clone', '-q', self.remote, self.theirs)
        identity(self.theirs)

    def tearDown(self) -> None:
        def unlock(func: Callable[[str], object], path: str, _info: object) -> None:
            os.chmod(path, 0o700)
            func(path)
        if (sys.version_info >= (3, 12)): shutil.rmtree(self.tmp, onexc = unlock)
        else: shutil.rmtree(self.tmp, onerror = unlock)

    def commit(self, cwd: str, name: str, text: str, message: str) -> None:
        write(os.path.join(cwd, name), text)
        git(cwd, 'add', '-A')
        git(cwd, 'commit', '-q', '-m', message)

    # ------------------------------------------------------------------ #
    def testFetchShowsIncomingFiles(self) -> None:
        self.commit(self.theirs, 'проект.qgs', '<qgis>2</qgis>\n', 'Их правка')
        self.commit(self.theirs, 'слои/дома.geojson', '{}', 'Слой')
        git(self.theirs, 'push', '-q')
        mine: Git = Git(self.mine)
        self.assertEqual(operations.aheadBehind(mine), (0, 0))
        self.assertTrue(operations.fetch(mine).ok)
        self.assertEqual(operations.aheadBehind(mine), (0, 2))
        self.assertEqual(operations.upstream(mine), 'origin/master')
        incoming: list[str] = operations.incomingFiles(mine)
        self.assertEqual(sorted(incoming), ['проект.qgs', 'слои/дома.geojson'])
        files: list[str] = operations.projectFiles(self.mine, os.path.join(self.mine, 'проект.qgs'))
        self.assertEqual(files, ['проект.qgs', 'проект_attachments.zip'])
        self.assertEqual(operations.touches(incoming, files), ['проект.qgs'])
        self.assertEqual(operations.fileAt(mine, '@{u}', 'проект.qgs'), b'<qgis>2</qgis>\n')
        self.assertIsNone(operations.fileAt(mine, 'HEAD', 'нет.qgs'))
        base: str | None = operations.mergeBase(mine, 'HEAD', '@{u}')
        self.assertEqual(base, git(self.mine, 'rev-parse', 'HEAD'))

        result: Result = operations.pull(mine)
        self.assertTrue(result.ok, result.output)
        self.assertEqual(operations.aheadBehind(mine), (0, 0))

    def testPullConflictAndState(self) -> None:
        self.commit(self.theirs, 'a.txt', 'их\n', 'Их')
        git(self.theirs, 'push', '-q')
        self.commit(self.mine, 'a.txt', 'моё\n', 'Моё')
        mine: Git = Git(self.mine)
        result: Result = operations.pull(mine)
        self.assertFalse(result.ok)
        self.assertTrue(result.conflict, result.output)
        self.assertEqual(operations.repoState(mine), operations.STATE_MERGE)
        self.assertEqual(operations.conflictedFiles(mine), ['a.txt'])

    def testPullWithLocalChangesInTheWay(self) -> None:
        self.commit(self.theirs, 'проект.qgs', '<qgis>их</qgis>\n', 'Их')
        git(self.theirs, 'push', '-q')
        write(os.path.join(self.mine, 'проект.qgs'), '<qgis>не сохранено в git</qgis>\n')
        mine: Git = Git(self.mine)
        result: Result = operations.pull(mine)
        self.assertFalse(result.ok)
        self.assertTrue(result.localChangesInTheWay, result.output)
        self.assertIsNone(operations.repoState(mine))

    def testAutostashConflictIsNotASuccess(self) -> None:
        self.commit(self.theirs, 'проект.qgs', '<qgis>их</qgis>\n', 'Их')
        git(self.theirs, 'push', '-q')
        write(os.path.join(self.mine, 'проект.qgs'), '<qgis>моё</qgis>\n')
        mine: Git = Git(self.mine)
        result: Result = operations.pull(mine, autostash = True)
        self.assertTrue(result.stashConflict, result.output)
        self.assertEqual(operations.conflictedFiles(mine), ['проект.qgs'])
        self.assertIn('autostash', git(self.mine, 'stash', 'list'))

    def testPushRejectedThenPublishBranch(self) -> None:
        self.commit(self.theirs, 'b.txt', '1', 'Их')
        git(self.theirs, 'push', '-q')
        self.commit(self.mine, 'c.txt', '1', 'Моё')
        mine: Git = Git(self.mine)
        result: Result = operations.push(mine)
        self.assertFalse(result.ok)
        self.assertTrue(result.rejected, result.output)

        self.assertTrue(operations.createBranch(mine, 'ветка').ok)
        self.assertIsNone(operations.upstream(mine))
        self.assertEqual(operations.remotes(mine), ['origin'])
        published: Result = operations.push(mine, 'origin', 'ветка')
        self.assertTrue(published.ok, published.output)
        self.assertEqual(operations.upstream(mine), 'origin/ветка')

    def testSwitchToRemoteBranchAndDetach(self) -> None:
        git(self.theirs, 'switch', '-q', '-c', 'feature')
        self.commit(self.theirs, 'f.txt', '1', 'Фича')
        git(self.theirs, 'push', '-q', '-u', 'origin', 'feature')
        mine: Git = Git(self.mine)
        operations.fetch(mine)
        result: Result = operations.switchToRemote(mine, 'origin/feature')
        self.assertTrue(result.ok, result.output)
        status: Status = Repo(self.mine).status()
        self.assertEqual((status.branch, status.upstream), ('feature', 'origin/feature'))
        self.assertEqual(operations.changedFiles(mine, 'master', 'feature'), ['f.txt'])
        self.assertTrue(operations.switch(mine, 'master').ok)

        first: str | None = operations.resolveCommit(mine, 'master')
        self.assertIsNotNone(first)
        self.assertIsNone(operations.resolveCommit(mine, 'нет-такого'))
        self.assertIsNone(operations.resolveCommit(mine, '--all'))
        self.assertTrue(operations.detach(mine, 'origin/feature').ok)
        self.assertTrue(Repo(self.mine).status().detached)

    def testSwitchWithLocalChangesAndStash(self) -> None:
        git(self.mine, 'switch', '-q', '-c', 'other')
        self.commit(self.mine, 'проект.qgs', '<qgis>other</qgis>\n', 'Другая')
        git(self.mine, 'switch', '-q', 'master')
        write(os.path.join(self.mine, 'проект.qgs'), '<qgis>правлю</qgis>\n')
        mine: Git = Git(self.mine)
        blocked: Result = operations.switch(mine, 'other')
        self.assertFalse(blocked.ok)
        self.assertTrue(blocked.localChangesInTheWay, blocked.output)
        self.assertTrue(operations.stash(mine, 'QGit').ok)
        self.assertTrue(operations.switch(mine, 'other').ok)
        self.assertTrue(Repo(self.mine).status().clean)
        self.assertTrue(operations.switch(mine, 'master').ok)
        self.assertTrue(operations.unstash(mine).ok)
        with open(os.path.join(self.mine, 'проект.qgs'), encoding = 'utf-8') as handle:
            self.assertEqual(handle.read(), '<qgis>правлю</qgis>\n')

    def testStageUnstageCommit(self) -> None:
        write(os.path.join(self.mine, 'новый.txt'), '1')
        write(os.path.join(self.mine, 'проект.qgs'), '<qgis>3</qgis>\n')
        mine: Git = Git(self.mine)
        repo: Repo = Repo(self.mine)
        self.assertTrue(operations.stage(mine, ['новый.txt']).ok)
        staged: list[str] = [item.path for item in repo.status().files if (item.staged)]
        self.assertEqual(staged, ['новый.txt'])
        self.assertTrue(operations.unstage(mine, ['новый.txt']).ok)
        self.assertFalse(any(item.staged for item in repo.status().files))
        self.assertTrue(operations.stageAll(mine).ok)
        message: str = 'Обновлён проект\n\nОписание: «зачем» и «почему».\n'
        result: Result = operations.commit(mine, message + '\n\n')
        self.assertTrue(result.ok, result.output)
        self.assertTrue(repo.status().clean)
        self.assertEqual(git(self.mine, 'log', '-1', '--format=%B'), message.strip())
        self.assertFalse(operations.commit(mine, '  \n ').ok)

    def testUnstageInARepositoryWithoutCommits(self) -> None:
        empty: str = os.path.join(self.tmp, 'empty')
        git(self.tmp, 'init', '-q', empty)
        write(os.path.join(empty, 'a.txt'), '1')
        repo: Git = Git(empty)
        self.assertTrue(operations.stage(repo, ['a.txt']).ok)
        self.assertTrue(operations.unstage(repo, ['a.txt']).ok)
        self.assertTrue(all(item.untracked for item in Repo(empty).status().files))


class CommitMessageTest(unittest.TestCase):

    def testCheck(self) -> None:
        short: commitMessage.MessageCheck = commitMessage.checkMessage('Слой зданий\n\nОписание')
        self.assertEqual((short.subjectLength, short.tooLong, short.secondLineUsed, short.empty),
                         (11, False, False, False))
        long: commitMessage.MessageCheck = commitMessage.checkMessage('ж' * 71 + '\nсразу текст')
        self.assertTrue(long.tooLong and long.secondLineUsed)
        self.assertFalse(commitMessage.checkMessage('ж' * 70).tooLong)
        self.assertTrue(commitMessage.checkMessage('ж' * 51, limit = 50).tooLong)
        self.assertTrue(commitMessage.checkMessage('   \nтекст').empty)

    def testClean(self) -> None:
        self.assertEqual(commitMessage.cleanMessage('\n\n  Тема  \r\n\r\nтекст   \n\n'), '  Тема\n\nтекст\n')
        self.assertEqual(commitMessage.cleanMessage(' \n '), '')


if (__name__ == '__main__'): unittest.main()
