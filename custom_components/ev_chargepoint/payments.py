"""Optional invoice payment instructions; no payment processing or bank lookup."""

import re
from html import escape

from .const import PAYMENT_DEFAULTS


class PaymentValidationError(ValueError):
    def __init__(self, field):
        super().__init__('Check the selected payment method details')
        self.field = field


def validate_payments(values):
    """Keep account numbers as text, including leading zeros."""
    for key, default in PAYMENT_DEFAULTS.items():
        if not isinstance(default, bool):
            value = str(values.get(key, default)).strip()
            if len(value) > 200 or any(ord(c) < 32 for c in value):
                raise PaymentValidationError(key)
            values[key] = value
    if values.get('payid_enabled'):
        kind, value = values['payid_type'], values['payid_value']
        if kind not in ('email', 'mobile'):
            raise PaymentValidationError('payid_type')
        if kind == 'email' and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
            raise PaymentValidationError('payid_value')
        if kind == 'mobile' and not re.fullmatch(r'(?:04\d{8}|\+614\d{8})', re.sub(r'[ ()-]', '', value)):
            raise PaymentValidationError('payid_value')
    for flag, field, pattern in (
        ('bpay_enabled', 'bpay_biller_code', r'[0-9]{3,10}'),
        ('bpay_enabled', 'bpay_reference', r'[0-9]{2,20}'),
        ('bank_enabled', 'bank_bsb', r'[0-9]{6}'),
        ('bank_enabled', 'bank_account', r'[0-9]{5,10}'),
    ):
        if values.get(flag) and not re.fullmatch(pattern, re.sub(r'[ -]', '', values[field])):
            raise PaymentValidationError(field)
    if values.get('bank_enabled') and not values['bank_name']:
        raise PaymentValidationError('bank_name')


def payment_methods(settings):
    """Only show enabled, complete methods from the invoice snapshot."""
    methods = []
    for flag, kind, name, keys in (
        ('payid_enabled', 'payid', 'PayID', ('payid_value',)),
        ('bpay_enabled', 'bpay', 'BPAY', ('bpay_biller_code', 'bpay_reference')),
        ('bank_enabled', 'bank', 'Bank transfer', ('bank_bsb', 'bank_account', 'bank_name')),
    ):
        if settings.get(flag) and all(settings.get(key) for key in keys):
            methods.append((kind, name))
    return methods


def payment_details(settings, kind, invoice_number):
    if kind == 'payid':
        return [('Mobile' if settings.get('payid_type') == 'mobile' else 'Email', settings['payid_value']), ('Reference', invoice_number)]
    if kind == 'bpay':
        return [('Biller code', settings['bpay_biller_code']), ('Reference', settings['bpay_reference'])]
    return [('BSB', settings['bank_bsb']), ('Account', settings['bank_account']), ('Name', settings['bank_name']), ('Reference', invoice_number)]


def payment_text(invoice):
    settings = invoice['settings']
    methods = payment_methods(settings)
    if not methods:
        return ''
    return '\nHOW TO PAY\n' + '\n\n'.join(name + '\n' + '\n'.join(f'{label}: {value}' for label, value in payment_details(settings, kind, invoice['number'])) for kind, name in methods)


def payment_html(invoice):
    settings = invoice['settings']
    methods = payment_methods(settings)
    if not methods:
        return ''
    rows = []
    for kind, name in methods:
        details = '<br>'.join(f'<b>{escape(label)}:</b> {escape(str(value))}' for label, value in payment_details(settings, kind, invoice['number']))
        rows.append(f'<tr><td style="padding:14px 0;border-bottom:1px solid #d7e5eb;vertical-align:top;width:94px"><img src="cid:ev-payment-{kind}" width="76" alt="{name}" style="display:block;max-width:76px;height:auto"></td><td style="padding:14px 0;border-bottom:1px solid #d7e5eb;font-size:14px;line-height:1.7;overflow-wrap:anywhere"><b>{name}</b><br>{details}</td></tr>')
    return '<tr><td style="padding:24px 26px;background:#eff8fa"><h2 style="margin:0 0 8px;font-size:22px;color:#112b64">How to pay</h2><table role="presentation" width="100%" cellpadding="0" cellspacing="0">' + ''.join(rows) + '</table></td></tr>'
