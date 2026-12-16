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
    # messages
    '{0}: not implemented yet in this alpha.': '{0}: в этой альфа-версии ещё не готово.',
}
