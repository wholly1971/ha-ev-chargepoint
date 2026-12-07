"""Payment settings validation and immutable, selected-only bill instructions."""

from copy import deepcopy
import unittest

from test_mail import billing, payment_module as payments


class PaymentTests(unittest.TestCase):
    def settings(self):
        return {**payments.PAYMENT_DEFAULTS, 'payid_value': 'billing@example.com',
                'bpay_biller_code': '001234', 'bpay_reference': '0012345678',
                'bank_bsb': '012-345', 'bank_account': '00123456', 'bank_name': 'Example & Co'}

    def test_disabled_methods_are_hidden_and_leading_zeros_survive(self):
        values = self.settings()
        payments.validate_payments(values)
        self.assertFalse(payments.payment_methods(values))
        invoice = {'settings': values, 'number': 'INV-1'}
        self.assertEqual(payments.payment_html(invoice), '')
        values.update(bank_enabled=True, bpay_enabled=True)
        payments.validate_payments(values)
        html = payments.payment_html(invoice)
        self.assertIn('00123456', html)
        self.assertIn('0012345678', html)
        self.assertIn('Example &amp; Co', html)
        self.assertNotIn('billing@example.com', html)
        self.assertEqual(values['bank_bsb'], '012-345')

    def test_selected_methods_require_complete_details(self):
        for flag, field, bad in [('payid_enabled', 'payid_value', 'bad'),
                                 ('bpay_enabled', 'bpay_reference', ''),
                                 ('bank_enabled', 'bank_bsb', '123'),
                                 ('bank_enabled', 'bank_name', '')]:
            with self.subTest(field=field):
                values = self.settings()
                values.update({flag: True, field: bad})
                with self.assertRaises(payments.PaymentValidationError):
                    payments.validate_payments(values)

    def test_mobile_and_email_payid(self):
        for kind, value in [('mobile', '0400 123 456'), ('mobile', '+61 400 123 456'), ('email', 'pay@example.com')]:
            values = self.settings()
            values.update(payid_enabled=True, payid_type=kind, payid_value=value)
            payments.validate_payments(values)

    def test_payment_details_are_snapshotted_without_later_redirection(self):
        settings = self.settings()
        settings['bank_enabled'] = True
        saved = billing.billing_settings(settings)
        invoice = {'settings': deepcopy(saved), 'number': 'INV-1'}
        settings['bank_account'] = '99999999'
        self.assertIn('00123456', payments.payment_text(invoice))
        self.assertNotIn('99999999', payments.payment_text(invoice))
        self.assertNotIn('smtp_password', saved)
