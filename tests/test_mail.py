"""Test SMTP encryption, recipient snapshots, Gmail presets and secret handling."""

from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "ev_chargepoint"
package = ModuleType("mail_test")
package.__path__ = [str(ROOT)]
spec = importlib.util.spec_from_file_location("mail_test.mail", ROOT / "mail.py")
mail = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {"mail_test": package}):
    spec.loader.exec_module(mail)
    billing = sys.modules["mail_test.billing"]
    email_module = sys.modules["mail_test.email_invoice"]
    payment_module = sys.modules["mail_test.payments"]


class MailTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "smtp_host": "smtp.example.com",
            "smtp_port": 587,
            "smtp_security": "starttls",
            "smtp_username": "sender@example.com",
            "smtp_password": "secret-app-password",
            "smtp_sender": "sender@example.com",
            "customer_email": "customer@example.com",
            "currency": "AUD",
            "rate": "0.30",
            "fixed_fee": "0",
            "tax_percent": "0",
            "schedule_mode": "all_day",
            "customer": "Customer",
            "seller": "Seller",
            "payment_instructions": "Bank transfer",
        }
        self.ledger = billing.Ledger()
        now = datetime(2026, 1, 15, tzinfo=timezone.utc)
        self.ledger.advance(now, billing.decimal(1000), self.config, timezone.utc)
        self.ledger.advance(
            now + timedelta(hours=1), billing.decimal(1000), self.config, timezone.utc
        )
        self.invoice = self.ledger.issue("2026-01", "2026-02", "id", now, True)

    def test_starttls_precedes_authentication(self):
        with patch.object(mail.smtplib, "SMTP") as factory:
            smtp = factory.return_value.__enter__.return_value
            smtp.send_message.return_value = {}
            mail.send_invoice(self.config, self.invoice)
            names = [call[0] for call in smtp.method_calls]
            self.assertLess(names.index("starttls"), names.index("login"))
            smtp.login.assert_called_once_with("sender@example.com", "secret-app-password")
            message = smtp.send_message.call_args.args[0]
            self.assertEqual(message["To"], "customer@example.com")
            self.assertEqual(message["From"], "sender@example.com")
            self.assertEqual(message['Subject'], 'Your EV Electricity Bill')
            self.assertIn("text/html", message.as_string())
            attachments = list(message.iter_attachments())
            self.assertEqual(len(attachments), 1)
            self.assertEqual(attachments[0].get_content_type(), "application/pdf")
            self.assertEqual(attachments[0].get_filename(), self.invoice['number'] + '.pdf')
            self.assertTrue(attachments[0].get_payload(decode=True).startswith(b"%PDF-"))
            self.assertIn("<ev-chargepoint-logo>", message.as_string())
            self.assertIn(
                "cid:ev-chargepoint-logo", message.get_body(preferencelist=("html",)).get_content()
            )
            self.assertNotIn("secret-app-password", message.as_string())

    def test_summary_uses_snapshot_dates_totals_and_escapes_customer_text(self):
        self.invoice['settings']['customer'] = '<script>Customer</script>'
        self.invoice['total'] = '31.00'
        self.invoice['kwh'] = '62'
        values = email_module.summary(self.invoice)
        self.assertEqual(values['days'], 31)
        self.assertEqual(values['daily_cost'], 1)
        self.assertEqual(values['daily_energy'], 2)
        body = email_module.email_html(self.invoice)
        self.assertIn('01 Jan 2026 to 31 Jan 2026', body)
        self.assertIn('AUD 31.00', body)
        self.assertIn('&lt;script&gt;Customer&lt;/script&gt;', body)
        self.assertNotIn('<script>', body)
        self.assertNotIn('Last year', body)
        self.assertNotIn('Overdue charges', body)

    def test_weekly_summary_uses_inclusive_sunday_and_seven_days(self):
        self.invoice.update(period_start='2026-11-30T00:00:00+10:00',
                            period_end='2026-12-07T00:00:00+10:00', billing_period='weekly')
        self.invoice['total'] = '7.00'
        values = email_module.summary(self.invoice)
        self.assertEqual(values['days'], 7)
        self.assertEqual(values['period'], '30 Nov 2026 to 06 Dec 2026')
        self.assertEqual(values['daily_cost'], 1)

    def test_implicit_tls_uses_verified_context(self):
        self.config.update(smtp_security="tls", smtp_port=465)
        with patch.object(mail.smtplib, "SMTP_SSL") as factory:
            smtp = factory.return_value.__enter__.return_value
            smtp.send_message.return_value = {}
            mail.send_invoice(self.config, self.invoice)
            context = factory.call_args.kwargs["context"]
            self.assertTrue(context.check_hostname)
            smtp.starttls.assert_not_called()

    def test_selected_payment_footer_has_inline_logos_and_pdf(self):
        self.invoice['settings'].update(payid_enabled=True, payid_type='email',
            payid_value='pay@example.com', bank_enabled=True, bank_bsb='012-345',
            bank_account='00123456', bank_name='Example Co', bpay_enabled=False,
            bpay_biller_code='999999', bpay_reference='998877')
        with patch.object(mail, '_submit_message') as submit:
            mail.send_invoice(self.config, self.invoice)
        message = submit.call_args.args[1]
        html = message.get_body(preferencelist=('html',)).get_content()
        self.assertIn('How to pay', html)
        self.assertIn('pay@example.com', html)
        self.assertIn('00123456', html)
        self.assertNotIn('998877', html)
        cids = {part['Content-ID'] for part in message.walk() if part['Content-ID']}
        self.assertIn('<ev-payment-payid>', cids)
        self.assertIn('<ev-payment-bank>', cids)
        self.assertNotIn('<ev-payment-bpay>', cids)
        self.assertEqual([part.get_content_type() for part in message.iter_attachments()], ['application/pdf'])
        self.assertIn('HOW TO PAY', message.get_body(preferencelist=('plain',)).get_content())

    def test_recipient_cannot_be_redirected_by_later_config(self):
        self.config["customer_email"] = "other@example.com"
        with patch.object(mail.smtplib, "SMTP") as factory:
            smtp = factory.return_value.__enter__.return_value
            smtp.send_message.return_value = {}
            mail.send_invoice(self.config, self.invoice)
            self.assertEqual(smtp.send_message.call_args.args[0]["To"], "customer@example.com")

    def test_credentials_never_enter_ledger(self):
        self.assertNotIn("secret-app-password", str(self.ledger.data))
        self.assertFalse(any(key.startswith("smtp_") for key in self.invoice["settings"]))

    def test_header_injection_is_rejected(self):
        self.invoice["settings"]["customer_email"] = "a@example.com\nBcc: b@example.com"
        with patch.object(mail.smtplib, "SMTP") as factory:
            with self.assertRaises(ValueError):
                mail.send_invoice(self.config, self.invoice)
            factory.assert_not_called()

    def test_unencrypted_transport_is_rejected(self):
        self.config["smtp_security"] = "none"
        with self.assertRaises(ValueError):
            mail.validate_mail(self.config)

    def test_refused_recipient_is_failure(self):
        with patch.object(mail.smtplib, "SMTP") as factory:
            smtp = factory.return_value.__enter__.return_value
            smtp.send_message.return_value = {"customer@example.com": (550, b"Rejected")}
            with self.assertRaises(mail.smtplib.SMTPRecipientsRefused):
                mail.send_invoice(self.config, self.invoice)

    def test_gmail_preset_and_app_password(self):
        self.config.update(
            smtp_provider="gmail", smtp_sender="", smtp_password="abcd efgh ijkl mnop"
        )
        with patch.object(mail.smtplib, "SMTP") as factory:
            smtp = factory.return_value.__enter__.return_value
            smtp.send_message.return_value = {}
            mail.send_invoice(self.config, self.invoice)
            self.assertEqual(factory.call_args.kwargs["host"], "smtp.gmail.com")
            self.assertEqual(factory.call_args.kwargs["port"], 587)
            smtp.starttls.assert_called_once()
            smtp.login.assert_called_once_with("sender@example.com", "abcdefghijklmnop")
            self.assertEqual(smtp.send_message.call_args.args[0]["From"], "sender@example.com")

    def test_gmail_requires_login_and_app_password(self):
        self.config.update(smtp_provider="gmail", smtp_password="")
        with self.assertRaises(ValueError):
            mail.validate_mail(self.config)

    def test_no_email_never_connects_to_smtp(self):
        self.config.update(smtp_provider="none", smtp_host="")
        with patch.object(mail.smtplib, "SMTP") as factory:
            with self.assertRaises(ValueError):
                mail.send_invoice(self.config, self.invoice)
            factory.assert_not_called()

    def test_test_email_is_marked_and_uses_gmail_preset(self):
        self.config.update(smtp_provider="gmail", smtp_sender="", smtp_password="abcd efgh ijkl mnop")
        with patch.object(mail.smtplib, "SMTP") as factory:
            smtp = factory.return_value.__enter__.return_value
            smtp.send_message.return_value = {}
            mail.send_test_email(self.config)
            message = smtp.send_message.call_args.args[0]
            self.assertEqual(message["Subject"], "EV ChargePoint test email")
            self.assertEqual(message["To"], self.config["customer_email"])
            self.assertIn("not an invoice", message.get_content())
            self.assertEqual(list(message.iter_attachments()), [])
            self.assertEqual(factory.call_args.kwargs["host"], "smtp.gmail.com")
            smtp.login.assert_called_once_with("sender@example.com", "abcdefghijklmnop")
