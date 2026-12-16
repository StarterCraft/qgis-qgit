'''Git commands that may take long (network) run in a QgsTask, with QGIS's progress bar.

``runTask(title, work, done)``: ``work()`` runs in a worker thread and must not touch Qt
widgets; ``done(value, error)`` is called back in the main thread with what ``work``
returned, or with the exception it raised.
'''

from collections.abc import Callable

from qgis.core import QgsApplication, QgsTask

_RUNNING: set['GitTask'] = set()     # a task without a Python reference would be collected while it runs


class GitTask(QgsTask):

    def __init__(self, title: str, work: Callable[[], object],
                 done: Callable[[object | None, BaseException | None], None]) -> None:
        super().__init__(title)
        self.work: Callable[[], object] = work
        self.done: Callable[[object | None, BaseException | None], None] = done
        self.value: object | None = None
        self.error: BaseException | None = None

    def run(self) -> bool:
        try: self.value = self.work()
        except BaseException as error: self.error = error   # noqa: BLE001 - handed to the main thread
        return True

    def finished(self, _result: bool) -> None:
        _RUNNING.discard(self)
        self.done(self.value, self.error)


def runTask(title: str, work: Callable[[], object],
            done: Callable[[object | None, BaseException | None], None]) -> GitTask:
    task: GitTask = GitTask(title, work, done)
    _RUNNING.add(task)
    QgsApplication.taskManager().addTask(task)
    return task


def running() -> bool: return bool(_RUNNING)
