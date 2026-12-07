"""Mobile-friendly bill-summary email, using immutable invoice values only."""

from html import escape

from .billing import decimal, invoice_text, money
from .invoice_usage import daily_usage
from .payments import payment_html, payment_text, payment_methods

SUBJECT = 'Your EV Electricity Bill'


def summary(invoice):
    rows = daily_usage(invoice)
    days = len(rows)
    energy = decimal(invoice.get('kwh', sum((decimal(v) for v in invoice['lines'].values()), decimal(0))))
    return {
        'period': f"{rows[0]['date']:%d %b %Y} to {rows[-1]['date']:%d %b %Y}",
        'days': days, 'energy': energy,
        'daily_energy': energy / days,
        'daily_cost': decimal(invoice['total']) / days,
    }


def email_text(invoice):
    values = summary(invoice)
    currency = invoice['settings']['currency']
    return (f"{SUBJECT}\nYour PDF invoice is attached.\n"
            f"Average daily cost: {currency} {money(values['daily_cost'])}\n"
            f"Average daily recorded usage: {values['daily_energy']:.2f} kWh\n\n"
            + invoice_text(invoice) + payment_text(invoice))


def email_html(invoice, *, logo_src='cid:ev-chargepoint-logo'):
    """Table-based inline styling works without scripts, remote fonts or CSS files."""
    values = summary(invoice)
    config = invoice['settings']
    currency = escape(config['currency'])
    customer = escape((config.get('customer') or 'there').splitlines()[0])
    seller = escape(config.get('seller') or 'EV ChargePoint').replace('\n', '<br>')
    number = escape(invoice['number'])
    cadence = {'monthly': 'monthly', 'weekly': 'weekly', 'daily': 'daily', 'each_charge': 'charging session'}.get(invoice.get('billing_period', 'monthly'), 'EV charging')
    tariff_rows = ''.join(
        f'<tr><td style="padding:8px 0;border-bottom:1px solid #e1e8ed">{escape(item["name"])}</td>'
        f'<td align="right" style="padding:8px 0;border-bottom:1px solid #e1e8ed">{decimal(item["kwh"]):.3f} kWh</td></tr>'
        for item in invoice.get('tariffs', {}).values()
    )
    coverage = ('<p style="font-size:13px;color:#66768a">This bill uses recorded consumption only. '
                'Some meter readings are missing; the attached PDF details coverage. No missing usage has been estimated.</p>'
                if invoice.get('partial') or invoice.get('gap_seconds') else '')
    terms = escape(config.get('payment_instructions') or '').replace('\n', '<br>')
    if not terms and payment_methods(config):
        terms = 'Use a payment method in the How to pay section below.'
    return f'''<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width,initial-scale=1"><meta charset="utf-8"><title>{SUBJECT}</title></head>
<body style="margin:0;background:#f1f5f8;color:#152a4a;font-family:Arial,Helvetica,sans-serif">
<div style="display:none;max-height:0;overflow:hidden">Your EV bill for {values['period']}: {currency} {invoice['total']}. PDF attached.</div>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center" style="padding:20px 10px">
<table role="presentation" width="600" cellspacing="0" cellpadding="0" style="width:100%;max-width:600px;background:#fff">
<tr><td style="padding:26px 24px"><table role="presentation" width="100%"><tr><td><img src="{escape(logo_src, quote=True)}" width="150" alt="EV ChargePoint" style="display:block;max-width:100%;height:auto"></td><td align="right" style="font-size:12px;line-height:1.6;word-break:break-word;overflow-wrap:anywhere">EV electricity<br>Invoice {number}</td></tr></table></td></tr>
<tr><td align="center" style="padding:30px 22px;background:#112b64;color:#fff"><h1 style="margin:0;font-size:27px;line-height:1.35;font-weight:400">Hi {customer}, here's a summary of your {cadence} electricity bill</h1></td></tr>
<tr><td align="center" style="padding:14px;background:#d9fafa;color:#112b64;font-size:16px;font-weight:bold">Bill period {values['period']} ({values['days']} {'day' if values['days'] == 1 else 'days'})</td></tr>
<tr><td align="center" style="padding:30px 24px 20px"><p style="margin:0 0 8px;font-size:20px">Bill total</p><p style="margin:0;font-size:48px;font-weight:bold;line-height:1.2">{currency} {escape(invoice['total'])}</p><p style="color:#66768a;font-size:14px">Includes GST {currency} {escape(invoice['tax'])}</p><p style="font-size:15px">Your detailed invoice is attached as a PDF.</p></td></tr>
<tr><td style="padding:0 26px 26px"><table role="presentation" width="100%" style="border:1px solid #e1e8ed"><tr><td style="padding:20px"><b>Payment details</b><p style="font-size:14px;line-height:1.6">{terms or 'Please contact the sender for payment instructions.'}</p><p style="font-size:12px;color:#66768a">Payment reference: {number}<br>Issued: {escape(invoice['issued_at'][:10])}</p></td></tr></table></td></tr>
<tr><td align="center" style="padding:28px 24px;background:#f5f9fc;border-top:1px solid #e1e8ed"><h2 style="font-size:26px;font-weight:400;margin:0 0 16px;color:#112b64">Your usage and cost snapshot</h2><p style="font-size:16px">Average daily cost for this bill period</p><p style="font-size:38px;margin:18px 0 8px">{currency} {money(values['daily_cost'])}</p><p style="font-size:20px;margin:0 0 18px">{values['daily_energy']:.2f} kWh per day</p><table role="presentation" width="100%"><tr><td height="14" style="background:#05bfc5;border-radius:7px;font-size:1px">&nbsp;</td></tr></table><p style="font-size:14px;color:#66768a">Recorded usage: {values['energy']:.3f} kWh across {values['days']} calendar {'day' if values['days'] == 1 else 'days'}.<br>Daily cost includes the GST and any fixed fee on this bill.</p>{coverage}</td></tr>
<tr><td style="padding:24px 26px">{('<h2 style="font-size:20px">Charging by tariff</h2><table width="100%" cellspacing="0" cellpadding="0" style="font-size:14px">' + tariff_rows + '</table>') if tariff_rows else ''}<p style="font-size:14px;line-height:1.6">See your attached PDF for rates, charge breakdown, GST and daily usage graph.</p></td></tr>
{payment_html(invoice)}
<tr><td style="padding:24px 26px;background:#112b64;color:#fff;font-size:13px;line-height:1.6"><b>Thank you for charging with EV ChargePoint</b><br>{seller}<br><span style="color:#d9fafa">This email is a bill summary, not a payment receipt.</span></td></tr>
</table></td></tr></table></body></html>'''
