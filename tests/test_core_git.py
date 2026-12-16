"""Core modules against real git repositories in a temporary folder."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qgit.core import discovery  # noqa: E402
from qgit.core.git import Git, GitError, find_git, scrub  # noqa: E402
from qgit.core.graph import layout  # noqa: E402
from qgit.core.log import REF_HEAD, REF_LOCAL, REF_REMOTE, REF_TAG, Ref  # noqa: E402
from qgit.core.repo import Repo  # noqa: E402

GIT = find_git()


def git(cwd, *args, when=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="Иван Тестов", GIT_AUTHOR_EMAIL="Ivan@Example.com",
               GIT_COMMITTER_NAME="Иван Тестов", GIT_COMMITTER_EMAIL="ivan@example.com")
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = "{} +0300".format(1700000000 + when)
    out = subprocess.run([GIT, "-c", "init.defaultBranch=master", "-c", "core.autocrlf=false"] + list(args),
                         cwd=cwd, env=env, capture_output=True, check=True)
    return out.stdout.decode("utf-8").strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


@unittest.skipIf(GIT is None, "git is not installed")
class CoreGitTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qgit-test-")
        self.root = os.path.join(self.tmp, "repo")
        os.makedirs(self.root)
        git(self.root, "init", "-q")
        self.tick = 0

    def tearDown(self):
        def unlock(func, path, _info):          # git makes its object files read-only
            os.chmod(path, 0o700)
            func(path)
        if sys.version_info >= (3, 12):
            shutil.rmtree(self.tmp, onexc=unlock)
        else:
            shutil.rmtree(self.tmp, onerror=unlock)

    def commit(self, name, text, message):
        write(os.path.join(self.root, name), text)
        git(self.root, "add", name)
        self.tick += 60
        git(self.root, "commit", "-q", "-m", message, when=self.tick)
        return git(self.root, "rev-parse", "HEAD")

    # ------------------------------------------------------------------ #
    def test_empty_repository(self):
        repo = Repo(self.root)
        self.assertEqual(repo.log(), [])
        self.assertIsNone(repo.head_sha())
        status = repo.status()
        self.assertIsNone(status.sha)
        self.assertEqual(status.branch, "master")
        self.assertFalse(status.detached)

    def test_log_refs_and_graph(self):
        base = self.commit("a.txt", "1", "Начало")
        git(self.root, "switch", "-q", "-c", "feature")
        feature = self.commit("b.txt", "1", "Слой зданий")
        git(self.root, "switch", "-q", "master")
        self.commit("a.txt", "2", "Стили")
        git(self.root, "tag", "v0.1")
        self.tick += 60
        git(self.root, "merge", "-q", "--no-ff", "-m", "Merge feature", "feature", when=self.tick)
        git(self.root, "stash", "list")
        repo = Repo(self.root)
        commits = repo.log()
        self.assertEqual([c.subject for c in commits], ["Merge feature", "Слой зданий", "Стили", "Начало"])
        merge = commits[0]
        self.assertTrue(merge.is_merge)
        self.assertEqual(merge.refs, [Ref(REF_LOCAL, "master", True)])
        self.assertEqual(commits[1].refs, [Ref(REF_LOCAL, "feature")])
        self.assertEqual(commits[2].refs, [Ref(REF_TAG, "v0.1")])
        self.assertEqual(merge.author_name, "Иван Тестов")
        self.assertEqual(merge.author_email, "Ivan@Example.com")
        self.assertEqual(commits[-1].sha, base)
        self.assertEqual(commits[1].sha, feature)
        rows = layout(commits, repo.head_sha())
        self.assertEqual([row.lane for row in rows], [0, 1, 0, 0])
        self.assertEqual(len(repo.log(max_count=2)), 2)
        self.assertEqual([c.subject for c in repo.log(max_count=2, skip=2)], ["Стили", "Начало"])

        details = repo.commit_details(merge.sha)
        self.assertEqual(details.message, "Merge feature")
        self.assertEqual([(f.status, f.path) for f in details.files], [("A", "b.txt")])

    def test_detached_head_and_remote(self):
        first = self.commit("a.txt", "1", "Первый")
        self.commit("a.txt", "2", "Второй")
        remote = os.path.join(self.tmp, "remote.git")
        git(self.tmp, "init", "-q", "--bare", remote)
        git(self.root, "remote", "add", "origin", remote)
        git(self.root, "push", "-q", "-u", "origin", "master")
        self.commit("a.txt", "3", "Третий")
        repo = Repo(self.root)
        status = repo.status()
        self.assertEqual((status.branch, status.upstream, status.ahead, status.behind), ("master", "origin/master", 1, 0))
        branches = {b.name: b for b in repo.branches()}
        self.assertEqual(set(branches), {"master", "origin/master"})
        self.assertTrue(branches["master"].current and not branches["master"].remote)
        self.assertEqual((branches["master"].upstream, branches["master"].ahead), ("origin/master", 1))
        self.assertTrue(branches["origin/master"].remote)
        refs = repo.log()[1].refs
        self.assertIn(Ref(REF_REMOTE, "origin/master"), refs)

        git(self.root, "checkout", "-q", first)
        status = repo.status()
        self.assertTrue(status.detached)
        self.assertEqual(status.sha, first)
        head_row = next(c for c in repo.log() if c.sha == first)
        self.assertEqual(head_row.refs, [Ref(REF_HEAD, "HEAD", True)])

    def test_status_files(self):
        self.commit("old name.txt", "same text\n" * 20, "Файлы")
        self.commit("edit.txt", "1", "Ещё")
        git(self.root, "mv", "old name.txt", "Новое имя.txt")
        write(os.path.join(self.root, "edit.txt"), "2")
        write(os.path.join(self.root, "слои", "новый.geojson"), "{}")
        write(os.path.join(self.root, "staged.txt"), "x")
        git(self.root, "add", "staged.txt")
        files = {f.path: f for f in Repo(self.root).status().files}
        self.assertEqual(set(files), {"Новое имя.txt", "edit.txt", "слои/новый.geojson", "staged.txt"})
        self.assertEqual((files["Новое имя.txt"].index, files["Новое имя.txt"].old_path), ("R", "old name.txt"))
        self.assertTrue(files["edit.txt"].unstaged and not files["edit.txt"].staged)
        self.assertTrue(files["слои/новый.geojson"].untracked)
        self.assertTrue(files["staged.txt"].staged and not files["staged.txt"].unstaged)

    def test_conflict_status(self):
        self.commit("a.txt", "base", "База")
        git(self.root, "switch", "-q", "-c", "other")
        self.commit("a.txt", "theirs", "Их")
        git(self.root, "switch", "-q", "master")
        self.commit("a.txt", "mine", "Моё")
        with self.assertRaises(subprocess.CalledProcessError):
            git(self.root, "merge", "-q", "other")
        status = Repo(self.root).status()
        self.assertEqual([f.path for f in status.conflicted], ["a.txt"])

    def test_errors(self):
        with self.assertRaises(GitError) as caught:
            Git(self.root).output(["rev-parse", "--verify", "no-such-ref"])
        self.assertTrue(str(caught.exception))
        self.assertEqual(scrub("fatal: https://user:token@example.com/x.git"), "fatal: https://***@example.com/x.git")

    def test_discovery(self):
        sub = os.path.join(self.root, "проекты", "город")
        os.makedirs(sub)
        self.assertEqual(discovery.find_repo_root(sub), self.root)
        self.assertEqual(discovery.find_repo_root(os.path.join(sub, "проект.qgz")), self.root)
        self.assertIsNone(discovery.find_repo_root(self.tmp))
        self.assertEqual(discovery.to_stored(self.root, sub), "../..")
        self.assertEqual(discovery.to_stored(self.root, self.root), ".")
        self.assertEqual(discovery.from_stored("../..", sub), os.path.normpath(self.root))
        self.assertEqual(discovery.from_stored(".", self.root), os.path.normpath(self.root))
        self.assertIsNone(discovery.from_stored("", sub))
        self.assertIsNone(discovery.from_stored("..", ""))
        absolute = discovery.to_stored(self.root, None)
        self.assertEqual(discovery.from_stored(absolute, None), os.path.normpath(self.root))


if __name__ == "__main__":
    unittest.main()
