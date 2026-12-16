'''The commit message: a subject line of at most ``SUBJECT_LIMIT`` characters, an empty line, a description.'''

from dataclasses import dataclass

SUBJECT_LIMIT: int = 70


@dataclass(frozen = True)
class MessageCheck:
    subject: str
    subjectLength: int
    limit: int
    secondLineUsed: bool        # the line between the subject and the description holds text

    @property
    def empty(self) -> bool: return not self.subject.strip()

    @property
    def tooLong(self) -> bool: return self.subjectLength > self.limit


def checkMessage(text: str, limit: int = SUBJECT_LIMIT) -> MessageCheck:
    lines: list[str] = text.split('\n')
    subject: str = lines[0].rstrip()
    secondLineUsed: bool = len(lines) > 1 and bool(lines[1].strip())
    return MessageCheck(subject, len(subject), limit, secondLineUsed)


def cleanMessage(text: str) -> str:
    '''Trailing spaces and the empty lines at both ends removed; one final newline.'''
    lines: list[str] = [line.rstrip() for line in text.replace('\r\n', '\n').split('\n')]
    while (lines and not lines[0]): lines.pop(0)
    while (lines and not lines[-1]): lines.pop()
    return '\n'.join(lines) + '\n' if (lines) else ''
