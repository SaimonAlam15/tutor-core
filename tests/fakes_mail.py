"""A mailer that keeps emails in a list instead of sending them."""

from app.core.mail import Mailer, MailError


class FakeMailer(Mailer):
    def __init__(self, settings, fail: bool = False) -> None:
        super().__init__(settings)
        self.sent: list[tuple[list[str], str, str]] = []
        self.fail = fail

    def send(self, to, subject, body) -> None:
        if self.fail:
            raise MailError("the mail server is down")
        self.sent.append((to, subject, body))
