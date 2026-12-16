'''The commands of QGit that change the repository: pull, push, switch, check out, commit.

The open project is looked after in every one of them: unsaved changes are saved (or
dropped) first when the command would change the project file on disk, and the project
is opened again afterwards. Before a pull, QGit fetches and looks at what is coming; when
the project file is among it, it says so and can show the changes in QGS Resolver.
Network commands run in the background (QgsTask); the local ones are quick.
'''

import os
from collections.abc import Callable

from qgis.core import QgsProject
from qgis.gui import QgisInterface

from ..core import operations
from ..core.commitMessage import MessageCheck, checkMessage
from ..core.git import GitError
from ..core.i18n import tr
from ..core.operations import Result
from ..core.repo import Repo, Status
from . import resolver
from .changes import blockTooLong, subjectLimit
from .panel import VersionControlPanel, stateName
from .qt import Qt, QtCore, QtWidgets, messageLevel
from .switchDialog import SwitchChoice, SwitchDialog
from .tasks import runTask

Button: type = QtWidgets.QMessageBox.StandardButton
Role: type = QtWidgets.QMessageBox.ButtonRole


class Commands(QtCore.QObject):
    '''``busyChanged(bool)`` while a network command runs (the plugin disables Pull and Push).'''

    busyChanged: QtCore.pyqtSignal = QtCore.pyqtSignal(bool)

    def __init__(self, iface: QgisInterface, panel: VersionControlPanel, ensureRepo: Callable[[], Repo | None]) -> None:
        super().__init__(panel)
        self.iface: QgisInterface = iface
        self.panel: VersionControlPanel = panel
        self.ensureRepo: Callable[[], Repo | None] = ensureRepo
        self.busy: bool = False

    # ------------------------------------------------------------------ #
    #  Helpers
    # ------------------------------------------------------------------ #
    def _window(self) -> QtWidgets.QWidget: return self.iface.mainWindow()

    def _say(self, text: str, level: str = 'Info', seconds: int = 5) -> None:
        self.iface.messageBar().pushMessage('QGit', text, messageLevel(level), seconds)

    def _fail(self, title: str, result: Result | str) -> None:
        '''A command failed: what git said, in a message box.'''
        output: str = result.output if (isinstance(result, Result)) else result
        box: QtWidgets.QMessageBox = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning, 'QGit', title,
                                                           Button.Close, self._window())
        lines: list[str] = [line for line in output.splitlines() if (line.strip())]
        box.setInformativeText('\n'.join(lines[-6:]))
        if (len(lines) > 6): box.setDetailedText(output)
        box.exec()

    def _setBusy(self, busy: bool) -> None:
        self.busy = busy
        self.busyChanged.emit(busy)

    def _refresh(self) -> None: self.panel.refresh()

    def _ready(self) -> Repo | None:
        '''The repository for a command, or None (no repository, or a network command is running).'''
        if (self.busy):
            self._say(tr('Wait until the running git command finishes.'), 'Warning')
            return None
        return self.ensureRepo()

    @staticmethod
    def _projectPath() -> str | None: return QgsProject.instance().fileName() or None

    def _projectFiles(self, repo: Repo) -> list[str]: return operations.projectFiles(repo.root, self._projectPath())

    def _projectModified(self, repo: Repo, status: Status) -> bool:
        '''The project file differs from its last commit (on disk, staged or not).'''
        files: list[str] = self._projectFiles(repo)
        return bool(operations.touches([item.path for item in status.files], files))

    def _saveProject(self, question: str) -> bool | None:
        '''Unsaved changes in QGIS: ask to save them. True: saved; False: not saved; None: cancelled.'''
        project: QgsProject = QgsProject.instance()
        if (not project.isDirty()): return False
        answer: int = QtWidgets.QMessageBox.question(self._window(), 'QGit', question,
                                                     Button.Save | Button.Discard | Button.Cancel, Button.Save)
        if (answer == Button.Cancel): return None
        if (answer == Button.Discard):
            project.setDirty(False)          # dropped: the project is read again from disk anyway
            return False
        if (not project.write()):
            self._fail(tr('Cannot save the project.'), project.error())
            return None
        return True

    def _reopenProject(self) -> None:
        '''Read the project again: the command changed its file on disk.'''
        path: str | None = self._projectPath()
        if (path is None or not os.path.exists(path)):
            self._say(tr('The project file is gone from this branch: the project in QGIS is not saved anywhere '
                         'now.'), 'Warning', 10)
            return
        QgsProject.instance().setDirty(False)
        self.iface.addProject(path)
        self._say(tr('The project was opened again from disk.'))

    def _unfinished(self, repo: Repo) -> bool:
        '''A merge or rebase is left half done: say so and offer to abort it. True when one is.'''
        try: state: str | None = operations.repoState(repo.git)
        except GitError: return False
        if (state is None): return False
        box: QtWidgets.QMessageBox = QtWidgets.QMessageBox(
            QtWidgets.QMessageBox.Icon.Warning, 'QGit',
            tr('{0} is in progress in this repository. Resolve the conflicts and commit, or abort it.')
            .format(stateName(state)), Button.Close, self._window())
        abort: QtWidgets.QPushButton = box.addButton(tr('Abort'), Role.DestructiveRole)
        box.exec()
        if (box.clickedButton() is abort): self.abort(repo, state)
        return True

    def abort(self, repo: Repo, state: str) -> None:
        result: Result = operations.abort(repo.git, state)
        if (not result.ok): self._fail(tr('Cannot abort.'), result)
        elif (self._projectFiles(repo)): self._reopenProject()
        self._refresh()

    # ------------------------------------------------------------------ #
    #  Pull
    # ------------------------------------------------------------------ #
    def pull(self) -> None:
        repo: Repo | None = self._ready()
        if (repo is None or self._unfinished(repo)): return
        try:
            if (operations.upstream(repo.git) is None):
                self._say(tr('This branch has no remote branch to pull from. Push it first.'), 'Warning', 8)
                return
        except GitError as error:
            self._fail(tr('Cannot pull.'), str(error))
            return
        self._setBusy(True)
        runTask(tr('QGit: fetching'), lambda: operations.fetch(repo.git),
                lambda value, error: self._fetched(repo, value, error))

    def _fetched(self, repo: Repo, value: object | None, error: BaseException | None) -> None:
        self._setBusy(False)
        if (error is not None or not isinstance(value, Result)):
            self._fail(tr('Cannot fetch.'), str(error))
            return
        if (not value.ok):
            self._fail(tr('Cannot fetch.'), value)
            return
        try:
            behind: int = operations.aheadBehind(repo.git)[1]
            incoming: list[str] = operations.incomingFiles(repo.git) if (behind) else []
            status: Status = repo.status()
        except GitError as failure:
            self._fail(tr('Cannot pull.'), str(failure))
            return
        if (behind == 0):
            self._refresh()
            self._say(tr('Already up to date.'))
            return
        touched: list[str] = operations.touches(incoming, self._projectFiles(repo))
        autostash: bool = False
        if (touched):
            decision: bool | None = self._confirmProjectPull(repo, status, touched, behind)
            if (decision is None): return
            autostash = decision
        self._pull(repo, autostash, bool(touched))

    def _confirmProjectPull(self, repo: Repo, status: Status, touched: list[str], behind: int) -> bool | None:
        '''The pull changes the open project. Returns autostash (True / False), or None to cancel.'''
        unsaved: bool = QgsProject.instance().isDirty()
        modified: bool = self._projectModified(repo, status)
        lines: list[str] = [tr('The pull brings {0} commit(s) that change the open project ({1}). QGIS opens the '
                               'project again after the pull.').format(behind, ', '.join(touched))]
        if (unsaved or modified):
            lines.append(tr('Your changes of the project are not committed: QGit saves them, puts them aside '
                            '(git stash), pulls, then puts them back and merges them.'))
            if (not resolver.driverSet(repo.git)):
                lines.append(tr('QGS Resolver is not set up for this repository: a conflict in the project would '
                                'have to be resolved by hand.'))
        box: QtWidgets.QMessageBox = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Question, 'QGit',
                                                           tr('Pull changes the open project'), Button.Cancel,
                                                           self._window())
        box.setInformativeText('\n\n'.join(lines))
        pull: QtWidgets.QPushButton = box.addButton(tr('Save and Pull') if (unsaved) else tr('Pull'), Role.AcceptRole)
        show: QtWidgets.QPushButton | None = None
        if (resolver.available()): show = box.addButton(tr('Show Changes…'), Role.ActionRole)
        setup: QtWidgets.QPushButton | None = None
        if ((unsaved or modified) and resolver.available() and not resolver.driverSet(repo.git)):
            setup = box.addButton(tr('Set Up QGS Resolver'), Role.ActionRole)
        box.setDefaultButton(pull)
        while (True):                           # the box comes back after the changes or the setup
            box.exec()
            clicked: QtWidgets.QAbstractButton | None = box.clickedButton()
            if (show is not None and clicked is show):
                resolver.showIncoming(repo.git, touched[0], self._window(), tr('Yours (HEAD)'), tr('Incoming'))
            elif (setup is not None and clicked is setup): self._installResolver(repo, setup)
            else: break
        if (box.clickedButton() is not pull): return None
        if (unsaved and not QgsProject.instance().write()):
            self._fail(tr('Cannot save the project.'), QgsProject.instance().error())
            return None
        return unsaved or modified

    def _installResolver(self, repo: Repo, button: QtWidgets.QPushButton) -> None:
        try: resolver.install(repo.root)
        except Exception as error:  # noqa: BLE001 - shown to the user
            self._fail(tr('Cannot set up QGS Resolver.'), str(error))
            return
        button.setEnabled(False)
        button.setText(tr('QGS Resolver is set up'))

    def _pull(self, repo: Repo, autostash: bool, touched: bool) -> None:
        self._setBusy(True)
        runTask(tr('QGit: pulling'), lambda: operations.pull(repo.git, autostash),
                lambda value, error: self._pulled(repo, value, error, autostash, touched))

    def _pulled(self, repo: Repo, value: object | None, error: BaseException | None, autostash: bool,
                touched: bool) -> None:
        self._setBusy(False)
        if (error is not None or not isinstance(value, Result)):
            self._fail(tr('Cannot pull.'), str(error))
            return
        result: Result = value
        if (result.ok and result.stashConflict):         # pulled, but the changes put aside did not fit back
            self._refresh()
            try: stuck: list[str] = operations.conflictedFiles(repo.git)
            except GitError: stuck = []
            self._conflicts(repo, stuck, result, True)
            return
        if (result.ok):
            if (touched): self._reopenProject()
            self._refresh()
            self._say(tr('Pulled.'), 'Success')
            return
        if (result.localChangesInTheWay and not autostash):
            answer: int = QtWidgets.QMessageBox.question(
                self._window(), 'QGit', tr('Your uncommitted changes are in the way of the pull. Put them aside '
                                           '(git stash), pull, and put them back?'), Button.Yes | Button.Cancel)
            if (answer == Button.Yes): self._pull(repo, True, touched)
            return
        self._refresh()
        try: conflicted: list[str] = operations.conflictedFiles(repo.git)
        except GitError: conflicted = []
        if (conflicted): self._conflicts(repo, conflicted, result)
        else: self._fail(tr('Cannot pull.'), result)

    def _conflicts(self, repo: Repo, conflicted: list[str], result: Result, stash: bool = False) -> None:
        '''Conflicts after a pull: the project can be resolved in QGS Resolver, or the pull aborted.

        ``stash``: the pull itself went through; your changes put aside did not fit back (they stay in the stash).
        '''
        project: list[str] = operations.touches(conflicted, self._projectFiles(repo))
        title: str = tr('Your changes conflict with the pull') if (stash) else tr('The pull stopped on conflicts')
        box: QtWidgets.QMessageBox = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning, 'QGit', title,
                                                           Button.Close, self._window())
        if (stash): text: str = tr('The pull went through, but your uncommitted changes conflict with it in: {0}.'
                                   '\n\nResolve the conflicts. Your changes are also kept in the stash.')
        else: text = tr('Conflicts in: {0}.\n\nResolve them, stage the files and commit; or abort the pull.')
        box.setInformativeText(text.format(', '.join(conflicted) or '?'))
        box.setDetailedText(result.output)
        resolve: QtWidgets.QPushButton | None = None
        if (project and resolver.available()): resolve = box.addButton(tr('Resolve the Project…'), Role.AcceptRole)
        abort: QtWidgets.QPushButton | None = None
        if (not stash): abort = box.addButton(tr('Abort the Pull'), Role.DestructiveRole)
        box.exec()
        if (abort is not None and box.clickedButton() is abort):
            state: str | None = operations.repoState(repo.git)
            if (state is not None): self.abort(repo, state)
            return
        if (resolve is not None and box.clickedButton() is resolve):
            done: bool | None = resolver.resolve(os.path.join(repo.root, project[0]), self._window())
            if (done): self._reopenProject()
            self._refresh()
            if (done and not stash and not operations.conflictedFiles(repo.git)):
                self._say(tr('Conflicts resolved: commit the merge in the Changes of the panel.'), 'Success', 10)
                self.panel.show()
                self.panel.changes.focusMessage()

    # ------------------------------------------------------------------ #
    #  Push
    # ------------------------------------------------------------------ #
    def push(self) -> None:
        repo: Repo | None = self._ready()
        if (repo is None): return
        try:
            status: Status = repo.status(untracked = False)
            remote: str | None = None
            branch: str | None = None
            if (status.upstream is None):
                if (status.branch is None):
                    self._say(tr('HEAD is detached: switch to a branch to push.'), 'Warning', 8)
                    return
                remotes: list[str] = operations.remotes(repo.git)
                if (not remotes):
                    self._say(tr('This repository has no remote to push to.'), 'Warning', 8)
                    return
                remote = self._chooseRemote(remotes, status.branch)
                if (remote is None): return
                branch = status.branch
        except GitError as error:
            self._fail(tr('Cannot push.'), str(error))
            return
        self._setBusy(True)
        runTask(tr('QGit: pushing'), lambda: operations.push(repo.git, remote, branch),
                lambda value, error: self._pushed(value, error))

    def _chooseRemote(self, remotes: list[str], branch: str) -> str | None:
        question: str = tr('The branch {0} is not on a remote yet. Publish it?').format(branch)
        if (len(remotes) == 1):
            answer: int = QtWidgets.QMessageBox.question(self._window(), 'QGit', question + '\n\n' + remotes[0],
                                                         Button.Yes | Button.Cancel)
            return remotes[0] if (answer == Button.Yes) else None
        default: int = remotes.index('origin') if ('origin' in remotes) else 0
        chosen: str
        ok: bool
        chosen, ok = QtWidgets.QInputDialog.getItem(self._window(), 'QGit', question, remotes, default, False)
        return chosen if (ok) else None

    def _pushed(self, value: object | None, error: BaseException | None) -> None:
        self._setBusy(False)
        self._refresh()
        if (error is not None or not isinstance(value, Result)):
            self._fail(tr('Cannot push.'), str(error))
            return
        if (value.ok):
            self._say(tr('Pushed.'), 'Success')
            return
        if (value.rejected):
            answer: int = QtWidgets.QMessageBox.question(
                self._window(), 'QGit', tr('The remote branch has commits that are not here yet. Pull them first, '
                                           'then push again?'), Button.Yes | Button.Cancel)
            if (answer == Button.Yes): self.pull()
            return
        self._fail(tr('Cannot push.'), value)

    # ------------------------------------------------------------------ #
    #  Switch and check out
    # ------------------------------------------------------------------ #
    def switch(self, name: str = '') -> None:
        repo: Repo | None = self._ready()
        if (repo is None or self._unfinished(repo)): return
        try: choice: SwitchChoice | None = self._chooseBranch(repo, name)
        except GitError as error:
            self._fail(tr('Cannot switch.'), str(error))
            return
        if (choice is None): return
        if (choice.create):
            self._change(repo, 'HEAD', lambda: operations.createBranch(repo.git, choice.name),
                         tr('Now on the new branch {0}.').format(choice.name))
            return
        target: str = choice.name
        if (choice.remote): run: Callable[[], Result] = lambda: operations.switchToRemote(repo.git, target)
        else: run = lambda: operations.switch(repo.git, target)
        self._change(repo, target, run, tr('Now on {0}.').format(target.split('/', 1)[-1] if (choice.remote)
                                                                  else target))

    def _chooseBranch(self, repo: Repo, name: str) -> SwitchChoice | None:
        if (not name):
            dialog: SwitchDialog = SwitchDialog(repo.branches(), self._window())
            return dialog.choice if (dialog.exec()) else None
        local: str = name.split('/', 1)[-1]
        names: set[str] = {branch.name for branch in repo.branches() if (not branch.remote)}
        if (name in names): return SwitchChoice(name)
        if (local in names): return SwitchChoice(local)       # origin/x when x is here: switch to x
        return SwitchChoice(name, remote = True)

    def checkout(self, sha: str = '') -> None:
        repo: Repo | None = self._ready()
        if (repo is None or self._unfinished(repo)): return
        text: str = sha
        if (not text):
            ok: bool
            text, ok = QtWidgets.QInputDialog.getText(self._window(), tr('Check Out Commit'),
                                                      tr('SHA, tag or branch of the commit:'))
            if (not ok or not text.strip()): return
        full: str | None = operations.resolveCommit(repo.git, text)
        if (full is None):
            self._say(tr('There is no commit {0} in this repository.').format(text.strip()), 'Warning', 8)
            return
        answer: int = QtWidgets.QMessageBox.question(
            self._window(), tr('Check Out Commit'),
            tr('Put the working tree at {0}?\n\nHEAD becomes detached: commits made there belong to no branch. '
               'To come back, switch to a branch.').format(full[:7]), Button.Ok | Button.Cancel)
        if (answer != Button.Ok): return
        self._change(repo, full, lambda: operations.detach(repo.git, full),
                     tr('HEAD is at {0} (detached).').format(full[:7]))

    def _change(self, repo: Repo, target: str, run: Callable[[], Result], success: str) -> None:
        '''Switch the working tree to ``target`` by ``run``; the open project is saved and read again.'''
        try: touched: list[str] = operations.touches(operations.changedFiles(repo.git, 'HEAD', target),
                                                     self._projectFiles(repo))
        except GitError: touched = []
        if (touched):
            saved: bool | None = self._saveProject(tr('The project has unsaved changes, and {0} has another '
                                                      'version of it. Save your changes first?').format(target))
            if (saved is None): return
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try: result: Result = run()
        finally: QtWidgets.QApplication.restoreOverrideCursor()
        if (not result.ok and result.localChangesInTheWay):
            answer: int = QtWidgets.QMessageBox.question(
                self._window(), 'QGit', tr('Your uncommitted changes are in the way. Put them aside (git stash) '
                                           'and go on?\n\nThey stay in the stash: "git stash pop" brings them '
                                           'back.'), Button.Yes | Button.Cancel)
            if (answer != Button.Yes): return
            stashed: Result = operations.stash(repo.git, 'QGit: before switching to {}'.format(target))
            if (not stashed.ok):
                self._fail(tr('Cannot put the changes aside.'), stashed)
                return
            result = run()
        self._refresh()
        if (not result.ok):
            self._fail(tr('Cannot switch.'), result)
            return
        if (touched): self._reopenProject()
        self._say(success, 'Success')

    # ------------------------------------------------------------------ #
    #  Commit
    # ------------------------------------------------------------------ #
    def showCommit(self) -> None:
        '''The command Commit: the message editor of the panel.'''
        if (self.ensureRepo() is None): return
        self.panel.show()
        self.panel.raise_()
        self.panel.changes.focusMessage()

    def commit(self, message: str) -> None:
        repo: Repo | None = self._ready()
        if (repo is None): return
        check: MessageCheck = checkMessage(message, subjectLimit())
        if (check.empty): return
        if (check.tooLong and blockTooLong()):
            self._say(tr('The subject is longer than {0} characters.').format(check.limit), 'Warning')
            return
        try: state: str | None = operations.repoState(repo.git)
        except GitError: state = None
        if (state not in (None, operations.STATE_MERGE)):
            self._unfinished(repo)
            return
        project: QgsProject = QgsProject.instance()
        files: list[str] = self._projectFiles(repo)
        if (project.isDirty() and files):
            saved: bool | None = self._saveProject(tr('The project has unsaved changes. Save them and include them '
                                                      'in the commit?'))
            if (saved is None): return
            if (saved): operations.stage(repo.git, [path for path in files if (os.path.exists(
                os.path.join(repo.root, path)))])
        try: status: Status = repo.status()
        except GitError as error:
            self._fail(tr('Cannot commit.'), str(error))
            return
        if (status.conflicted):
            paths: str = ', '.join(item.path for item in status.conflicted)
            self._say(tr('Resolve the conflicts first: {0}.').format(paths), 'Warning', 8)
            return
        if (not any(item.staged for item in status.files) and state is None):
            if (status.clean):
                self._say(tr('Nothing to commit.'))
                return
            answer: int = QtWidgets.QMessageBox.question(self._window(), 'QGit',
                                                         tr('Nothing is staged. Stage all the changes and commit '
                                                            'them?'), Button.Yes | Button.Cancel)
            if (answer != Button.Yes): return
            staged: Result = operations.stageAll(repo.git)
            if (not staged.ok):
                self._fail(tr('Cannot commit.'), staged)
                return
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try: result: Result = operations.commit(repo.git, message)
        finally: QtWidgets.QApplication.restoreOverrideCursor()
        self._refresh()
        if (not result.ok):
            self._fail(tr('Cannot commit.'), result)
            return
        self.panel.changes.clearMessage()
        self._say(tr('Committed: {0}').format(check.subject), 'Success')
