'''Tiny dictionary-based i18n (English base, Russian translation), no Qt needed.

The same approach as QGS Resolver: no .ts/.qm toolchain for the alpha. The language
is QGIS's (``locale/userLocale``) inside QGIS, otherwise the system UI language;
``QGIT_LANG`` overrides both (tests).
'''

import locale
import os
import sys

_LANG: str | None = None


def setLanguage(code: str | None) -> None:
    global _LANG
    _LANG = (code or 'en')[:2].lower()


def language() -> str:
    global _LANG
    if (_LANG is None): _LANG = _detect()
    return _LANG


def _detect() -> str:
    env: str | None = os.environ.get('QGIT_LANG')
    if (env): return env[:2].lower()
    if ('qgis.core' in sys.modules):
        try:
            from qgis.core import QgsSettings
            value: str = str(QgsSettings().value('locale/userLocale', '') or '')
            if (value): return value[:2].lower()
        except Exception: pass      # noqa: BLE001 - any failure falls back to the system
    if (sys.platform == 'win32'):
        try:
            import ctypes
            langId: int = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return {0x19: 'ru'}.get(langId & 0x3FF, 'en')
        except Exception: pass      # noqa: BLE001
    code: str
    try: code = locale.getlocale()[0] or ''
    except ValueError: code = ''
    return (code or os.environ.get('LANG', 'en'))[:2].lower()


def tr(text: str) -> str:
    if (language() == 'ru'): return _RU.get(text, text)
    return text


_RU: dict[str, str] = {
    # actions
    'Version Control Panel': 'Панель системы управления версиями',
    'Show or hide the version control panel': 'Показать или скрыть панель системы управления версиями',
    'Pull': 'Получить (pull)',
    'Get the new commits of the remote branch and merge them': 'Получить новые коммиты удалённой ветки и слить их',
    'Push': 'Отправить (push)',
    'Send your commits to the remote branch': 'Отправить ваши коммиты в удалённую ветку',
    'Commit…': 'Зафиксировать (commit)…',
    'Commit the staged changes': 'Зафиксировать подготовленные изменения',
    'Switch Branch…': 'Переключить ветку…',
    'Switch to another branch': 'Переключиться на другую ветку',
    'Check Out Commit…': 'Перейти к коммиту…',
    'Put the working tree at a commit (detached HEAD)': 'Перевести рабочую копию на коммит (detached HEAD)',
    'Set Repository Root…': 'Указать корень репозитория…',
    'Choose the folder of the git repository of this project': 'Выбрать папку git-репозитория этого проекта',
    'Repository Settings…': 'Настройки репозитория…',
    'Author, remotes and pull strategy of this repository':
        'Автор, удалённые репозитории и стратегия pull этого репозитория',
    'QGit Settings…': 'Настройки QGit…',
    'Git program, avatars, history graph': 'Программа git, аватарки, граф истории',
    'Git': 'Git',
    # panel
    'Version Control': 'Система управления версиями',
    'No repository yet. QGit looks for it next to the project when you use one of its commands.':
        'Репозиторий пока не выбран. QGit найдёт его рядом с проектом, когда вы воспользуетесь любой его командой.',
    'Find the Repository': 'Найти репозиторий',
    'Refresh': 'Обновить',
    '{0}: {1} commit(s) to pull, {2} to push': '{0}: коммитов получить — {1}, отправить — {2}',
    'Copy SHA': 'Копировать SHA',
    'Copy Message': 'Копировать сообщение',
    'Check Out This Commit…': 'Перейти к этому коммиту…',
    'Switch to {0}': 'Переключиться на {0}',
    # history
    'Branch / Tag': 'Ветка / тег',
    'Graph': 'Граф',
    'Commit Message': 'Сообщение коммита',
    'Author': 'Автор',
    'Date': 'Дата',
    'SHA': 'SHA',
    # commit details
    'committed by {0}': 'зафиксировал(а) {0}',
    'Parents: {0}': 'Родители: {0}',
    'Added': 'Добавлен',
    'Modified': 'Изменён',
    'Deleted': 'Удалён',
    'Renamed': 'Переименован',
    'Copied': 'Скопирован',
    'Type changed': 'Изменён тип',
    # avatars
    'Right-click to change the avatar of {0}': 'Щёлкните правой кнопкой, чтобы сменить аватарку {0}',
    'Choose a Picture for {0}…': 'Выбрать картинку для {0}…',
    'Use a Picture from the Web…': 'Взять картинку из интернета…',
    'Use the Avatar of Another Address…': 'Показывать аватарку другого адреса…',
    'Reset the Avatar': 'Сбросить аватарку',
    'Avatar of {0}': 'Аватарка {0}',
    'Pictures (*.png *.jpg *.jpeg *.gif *.bmp *.webp)': 'Картинки (*.png *.jpg *.jpeg *.gif *.bmp *.webp)',
    'Could not read the picture {0}.': 'Не удалось прочитать картинку {0}.',
    'Web address of the picture:': 'Адрес картинки в интернете:',
    '{0} is not a web address.': '{0} — не адрес в интернете.',
    'Show the avatar of this address:': 'Показывать аватарку этого адреса:',
    '{0} is not an email address.': '{0} — не адрес электронной почты.',
    # the repository of the project
    'Where is the git repository of this project?': 'Где git-репозиторий этого проекта?',
    'There is no git repository in {0} or in the folders above it.':
        'В папке {0} и в папках выше нет git-репозитория.',
    'Repository: {0}. Save the project to keep it there.':
        'Репозиторий: {0}. Сохраните проект, чтобы он запомнился.',
    # changes and the commit message
    'Commit': 'Зафиксировать',
    'Commit the staged changes (Ctrl+Enter)': 'Зафиксировать подготовленные изменения (Ctrl+Enter)',
    'Stage all changes': 'Подготовить все изменения',
    'Unstage all changes': 'Убрать все изменения из подготовленных',
    'Leave the second line empty: it separates the subject from the description.':
        'Оставьте вторую строку пустой: она отделяет тему от описания.',
    'Staged Changes': 'Подготовленные изменения',
    'Changes': 'Изменения',
    'Conflict': 'Конфликт',
    'New, not tracked yet': 'Новый, ещё не отслеживается',
    'Write the subject of the commit first': 'Сначала напишите тему коммита',
    'Stage': 'Подготовить',
    'Unstage': 'Убрать из подготовленных',
    'Copy Path': 'Копировать путь',
    'Open Containing Folder': 'Открыть папку с файлом',
    'Subject: what changed, up to {0} characters\n\nDescription: why, and anything worth knowing':
        'Тема: что изменилось, до {0} символов\n\nОписание: зачем, и всё, что стоит знать',
    'No changes': 'Изменений нет',
    'Stage All': 'Подготовить все',
    'Unstage All': 'Убрать все из подготовленных',
    'The subject is longer than {0} characters.': 'Тема длиннее {0} символов.',
    # commands
    'The project was opened again from disk.': 'Проект заново открыт с диска.',
    'A merge': 'Слияние',
    'A rebase': 'Перебазирование',
    'A cherry-pick': 'Перенос коммита (cherry-pick)',
    'A revert': 'Отмена коммита (revert)',
    'Abort': 'Прервать',
    'QGit: fetching': 'QGit: получение изменений',
    'Pull changes the open project': 'Pull изменит открытый проект',
    'QGS Resolver is set up': 'QGS Resolver настроен',
    'QGit: pulling': 'QGit: pull',
    'The pull stopped on conflicts': 'Pull остановился на конфликтах',
    'Abort the Pull': 'Прервать pull',
    'Your changes conflict with the pull': 'Ваши изменения конфликтуют с pull',
    'The pull went through, but your uncommitted changes conflict with it in: {0}.\n\nResolve the conflicts. '
    'Your changes are also kept in the stash.':
        'Pull выполнен, но ваши незафиксированные изменения конфликтуют с ним в: {0}.\n\nРазрешите конфликты. '
        'Ваши изменения также сохранены в stash.',
    'QGit: pushing': 'QGit: push',
    'Cannot push.': 'Не удалось выполнить push.',
    'Check Out Commit': 'Перейти к коммиту',
    'Wait until the running git command finishes.': 'Дождитесь окончания текущей команды git.',
    'Cannot save the project.': 'Не удалось сохранить проект.',
    'The project file is gone from this branch: the project in QGIS is not saved anywhere now.':
        'В этой ветке нет файла проекта: проект в QGIS сейчас нигде не сохранён.',
    'Cannot abort.': 'Не удалось прервать.',
    'Cannot fetch.': 'Не удалось получить изменения.',
    'Already up to date.': 'Новых коммитов нет.',
    'Your changes of the project are not committed: QGit saves them, puts them aside (git stash), pulls, then '
    'puts them back and merges them.':
        'Ваши изменения проекта не зафиксированы: QGit сохранит их, отложит (git stash), выполнит pull, затем '
        'вернёт их и сольёт.',
    'Save and Pull': 'Сохранить и выполнить pull',
    'Show Changes…': 'Показать изменения…',
    'Set Up QGS Resolver': 'Настроить QGS Resolver',
    'Cannot pull.': 'Не удалось выполнить pull.',
    'Pulled.': 'Pull выполнен.',
    'Your uncommitted changes are in the way of the pull. Put them aside (git stash), pull, and put them back?':
        'Незафиксированные изменения мешают pull. Отложить их (git stash), выполнить pull и вернуть их?',
    'Resolve the Project…': 'Разрешить конфликт проекта…',
    'The branch {0} is not on a remote yet. Publish it?':
        'Ветки {0} ещё нет на удалённом репозитории. Опубликовать её?',
    'Pushed.': 'Push выполнен.',
    'The remote branch has commits that are not here yet. Pull them first, then push again?':
        'В удалённой ветке есть коммиты, которых здесь ещё нет. Сначала выполнить pull, а потом снова push?',
    'SHA, tag or branch of the commit:': 'SHA, тег или ветка коммита:',
    'Your uncommitted changes are in the way. Put them aside (git stash) and go on?\n\nThey stay in the stash: '
    '"git stash pop" brings them back.':
        'Незафиксированные изменения мешают. Отложить их (git stash) и продолжить?\n\nОни останутся в stash: '
        '«git stash pop» вернёт их.',
    'Cannot switch.': 'Не удалось переключиться.',
    'The project has unsaved changes. Save them and include them in the commit?':
        'В проекте есть несохранённые изменения. Сохранить их и включить в коммит?',
    'Nothing is staged. Stage all the changes and commit them?':
        'Ничего не подготовлено. Подготовить все изменения и зафиксировать их?',
    'Cannot commit.': 'Не удалось зафиксировать.',
    '{0} is in progress in this repository. Resolve the conflicts and commit, or abort it.':
        'В этом репозитории не завершено: {0}. Разрешите конфликты и зафиксируйте или прервите.',
    'This branch has no remote branch to pull from. Push it first.':
        'У этой ветки нет удалённой ветки для pull. Сначала выполните push.',
    'The pull brings {0} commit(s) that change the open project ({1}). QGIS opens the project again after the pull.':
        'Pull принесёт коммиты ({0}), которые меняют открытый проект ({1}). После pull QGIS заново откроет проект.',
    'QGS Resolver is not set up for this repository: a conflict in the project would have to be resolved by hand.':
        'QGS Resolver не настроен для этого репозитория: конфликт в проекте придётся разрешать вручную.',
    'Yours (HEAD)': 'Ваша версия (HEAD)',
    'Incoming': 'Входящая версия',
    'Cannot set up QGS Resolver.': 'Не удалось настроить QGS Resolver.',
    'Conflicts in: {0}.\n\nResolve them, stage the files and commit; or abort the pull.':
        'Конфликты в: {0}.\n\nРазрешите их, подготовьте файлы и зафиксируйте или прервите pull.',
    'Conflicts resolved: commit the merge in the Changes of the panel.':
        'Конфликты разрешены: зафиксируйте слияние в разделе «Изменения» панели.',
    'Now on {0}.': 'Текущая ветка: {0}.',
    'Put the working tree at {0}?\n\nHEAD becomes detached: commits made there belong to no branch. To come back, '
    'switch to a branch.':
        'Перевести рабочую копию на {0}?\n\nHEAD станет отсоединённым: коммиты, сделанные там, не попадут ни в одну '
        'ветку. Чтобы вернуться, переключитесь на ветку.',
    'HEAD is at {0} (detached).': 'HEAD на {0} (отсоединён).',
    'Cannot put the changes aside.': 'Не удалось отложить изменения.',
    'Nothing to commit.': 'Нечего фиксировать.',
    'Committed: {0}': 'Зафиксировано: {0}',
    'HEAD is detached: switch to a branch to push.': 'HEAD отсоединён: для push переключитесь на ветку.',
    'This repository has no remote to push to.': 'У этого репозитория нет удалённого репозитория для push.',
    'Now on the new branch {0}.': 'Текущая ветка: новая ветка {0}.',
    'There is no commit {0} in this repository.': 'В этом репозитории нет коммита {0}.',
    'The project has unsaved changes, and {0} has another version of it. Save your changes first?':
        'В проекте есть несохранённые изменения, а в {0} другая версия проекта. Сначала сохранить изменения?',
    'Resolve the conflicts first: {0}.': 'Сначала разрешите конфликты: {0}.',
    'Merging: {0} file(s) in conflict. Resolve them, stage them and commit.':
        'Слияние: файлов с конфликтами: {0}. Разрешите конфликты, подготовьте файлы и зафиксируйте.',
    'Merging: commit to finish the merge.': 'Слияние: зафиксируйте, чтобы завершить его.',
    '{0} is in progress: finish it or abort it.': 'Не завершено: {0}. Завершите или прервите.',
    # switching branches
    'Switch Branch': 'Переключить ветку',
    'Filter, or the name of a new branch': 'Фильтр или имя новой ветки',
    'Switch': 'Переключиться',
    'Create Branch': 'Создать ветку',
    'A new branch at the current commit, with the name typed above':
        'Новая ветка на текущем коммите с именем, введённым выше',
    'Branch': 'Ветка',
    'Last commit': 'Последний коммит',
    '(current)': '(текущая)',
    '(gone on the remote)': '(удалена на сервере)',
    'A branch of the remote: switching creates a local branch that tracks it':
        'Удалённая ветка: при переключении создаётся локальная ветка, которая её отслеживает',
    # messages
    '{0}: not implemented yet in this alpha.': '{0}: в этой альфа-версии ещё не готово.',
}
