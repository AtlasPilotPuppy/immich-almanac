"""One plain mail to one person, through the mail account in ALMANAC_SMTP (the setup script takes over the one Immich uses)."""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr


class NotSent(RuntimeError):
    """The mail server did not take it. Says what kind of failure, never an address, a text or a password."""


def send(account: dict, to: str, subject: str, body: str) -> None:
    m = EmailMessage()
    m["Subject"], m["From"], m["To"], m["Date"] = subject, account["from"], to, formatdate()
    m["Message-ID"] = make_msgid(domain=parseaddr(account["from"])[1].rpartition("@")[2] or None)
    m.set_content(body)
    tls = ssl.create_default_context()
    if account.get("any_certificate"):  # a relay on this machine signs its own
        tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE
    try:
        with _open(account, tls) as s:
            if account.get("username"):
                s.login(account["username"], account.get("password", ""))
            s.send_message(m)
    except (smtplib.SMTPException, OSError) as e:
        raise NotSent(f"the mail server did not take it ({type(e).__name__})") from None


def _open(account: dict, tls: ssl.SSLContext) -> smtplib.SMTP:
    """Encrypted from the first byte, or from STARTTLS on. A password never goes out in the clear."""
    host, port = account["host"], int(account["port"])
    if account.get("secure"):
        try:
            return smtplib.SMTP_SSL(host, port, timeout=30, context=tls)
        except ssl.SSLError as e:
            if e.reason != "WRONG_VERSION_NUMBER":
                raise
    s = smtplib.SMTP(host, port, timeout=30)
    try:
        s.ehlo()
        if s.has_extn("starttls"):
            s.starttls(context=tls)
            s.ehlo()
        elif account.get("username"):
            raise smtplib.SMTPNotSupportedError("no encryption offered")
        return s
    except BaseException:
        s.close()
        raise
