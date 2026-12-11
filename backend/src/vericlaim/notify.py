"""Emails to the customer, in their language: the confirmation sent when a claim arrives, and the letter that tells
the decision (letter.py).

Every email is written to the `email_outbox` table first. When VERICLAIM_SMTP_HOST is set it is then sent through
that server (STARTTLS, with VERICLAIM_SMTP_USER / VERICLAIM_SMTP_PASSWORD when given) and marked sent; without a
mail server it stays in the outbox with sent = false, so a local demo never mails anyone by accident.
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from urllib.parse import quote

from sqlalchemy.orm import Session

from vericlaim.config import Settings, get_settings
from vericlaim.db import EmailRow, new_session

log = logging.getLogger(__name__)

CONFIRMATION = {
    "en": {
        "subject": "Your claim {ref} is received",
        "body": (
            "Hello,\n\n"
            "We have received your car claim. Your reference is {ref}.\n\n"
            "We are checking your photos, documents and statement against your contract. Most claims are decided "
            "within minutes; a claim checked by an advisor can take 2 working days.\n\n"
            "Follow your claim at any time: {link}\n"
            "(you will be asked for this email address)\n\n"
            "VeriClaim\n"
        ),
    },
    "fr": {
        "subject": "Votre déclaration {ref} est bien reçue",
        "body": (
            "Bonjour,\n\n"
            "Nous avons bien reçu votre déclaration de sinistre auto. Votre référence : {ref}.\n\n"
            "Nous comparons vos photos, vos documents et votre récit à votre contrat. La plupart des dossiers sont "
            "traités en quelques minutes ; un dossier vérifié par un conseiller peut prendre 2 jours ouvrés.\n\n"
            "Suivez votre dossier à tout moment : {link}\n"
            "(cette adresse e-mail vous sera demandée)\n\n"
            "VeriClaim\n"
        ),
    },
}


def track_link(claim_id: str, settings: Settings | None = None) -> str:
    """The link to the claim's tracking page in the portal."""
    settings = settings or get_settings()
    return f"{settings.portal_url.rstrip('/')}/track?ref={quote(claim_id)}"


def queue_email(session: Session, claim_id: str, to: str, subject: str, body: str) -> int:
    """Write one email to the outbox (the caller commits, then calls deliver). Returns its id."""
    row = EmailRow(claim_id=claim_id, to_address=to, subject=subject, body=body)
    session.add(row)
    session.flush()
    return row.email_id


def queue_confirmation(session: Session, claim_id: str, to: str, locale: str = "en") -> int:
    """Write the confirmation email of a new claim to the outbox (the caller commits). Returns its id."""
    text = CONFIRMATION.get(locale, CONFIRMATION["en"])
    return queue_email(session, claim_id, to, text["subject"].format(ref=claim_id),
                       text["body"].format(ref=claim_id, link=track_link(claim_id)))


def deliver(email_id: int, settings: Settings | None = None) -> bool:
    """Send one outbox email through the SMTP server, if one is set up. Never raises: a failure is stored on the
    row. Runs after the answer is sent, so a slow mail server never delays the customer.
    """
    settings = settings or get_settings()
    if not settings.smtp_host:
        return False
    with new_session() as session:
        row = session.get(EmailRow, email_id)
        if row is None or row.sent:
            return False
        message = EmailMessage()
        message["From"] = settings.mail_from
        message["To"] = row.to_address
        message["Subject"] = row.subject
        message.set_content(row.body)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
                smtp.starttls()
                if settings.smtp_user and settings.smtp_password:
                    smtp.login(settings.smtp_user, settings.smtp_password)
                smtp.send_message(message)
            row.sent, row.error = True, None
        except (OSError, smtplib.SMTPException) as e:
            log.warning("email %s not sent: %s", email_id, e)
            row.error = str(e)[:500]
        session.commit()
        return row.sent
