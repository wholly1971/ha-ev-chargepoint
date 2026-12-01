"""Admin-only invoice downloads and bounded daily ledger reads over HA auth."""

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError

from .billing import invoice_html
from .const import DOMAIN


def _runtime(hass, connection, msg):
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN or getattr(entry, "runtime_data", None) is None:
        connection.send_error(msg["id"], "not_found", "Loaded EV ChargePoint entry not found")
        return None
    return entry.runtime_data


@websocket_api.websocket_command({
    vol.Required("type"): "ev_chargepoint/invoice",
    vol.Required("entry_id"): str,
    vol.Required("period"): vol.All(str, vol.Length(min=1, max=100), vol.Match(r"^[A-Za-z0-9_-]+$")),
    vol.Optional('format', default='html'): vol.In(('html', 'pdf')),
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_invoice(hass, connection, msg):
    """Render an existing immutable snapshot, never a caller-selected file path."""
    runtime = _runtime(hass, connection, msg)
    if runtime is None:
        return
    invoice = runtime.ledger.data["invoices"].get(msg["period"])
    if invoice is None:
        connection.send_error(msg["id"], "not_found", "Issued invoice not found")
        return
    if msg.get('format', 'html') == 'pdf':
        try:
            result = await runtime.async_invoice_pdf(msg['period'])
        except (OSError, ValueError):
            connection.send_error(msg['id'], 'invoice_error', 'Could not read the private invoice PDF')
            return
    else:
        result = {"html": invoice_html(invoice)}
    connection.send_result(msg['id'], result)


@websocket_api.websocket_command({
    vol.Required("type"): "ev_chargepoint/daily",
    vol.Required("entry_id"): str,
    vol.Required("month"): vol.Match(r"^\d{4}-(0[1-9]|1[0-2])$"),
})
@websocket_api.require_admin
@callback
def ws_daily(hass, connection, msg):
    """One calendar month per request; daily energy costs exclude monthly fee/tax."""
    runtime = _runtime(hass, connection, msg)
    if runtime is None:
        return
    days = {
        day: dict(bucket)
        for day, bucket in runtime.ledger.data.get("days", {}).items()
        if day.startswith(msg["month"] + "-")
    }
    connection.send_result(msg["id"], {"days": days, "historical_backfill": False})


@callback
def async_register(hass):
    """Register once, independently of entry reloads."""
    key = DOMAIN + "_reporting_registered"
    if hass.data.get(key):
        return
    websocket_api.async_register_command(hass, ws_invoice)
    websocket_api.async_register_command(hass, ws_daily)
    websocket_api.async_register_command(hass, ws_approve_invoice)
    hass.data[key] = True


@websocket_api.websocket_command({
    vol.Required('type'): 'ev_chargepoint/approve_and_email_invoice',
    vol.Required('entry_id'): str,
    vol.Required('period'): vol.Match(r'^\d{4}-(0[1-9]|1[0-2])$'),
    vol.Required('expected_total'): vol.Match(r'^\d+\.\d{2}$'),
    vol.Required('expected_currency'): vol.Match(r'^[A-Z]{3}$'),
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_approve_invoice(hass, connection, msg):
    """Explicit administrator approval bound to one month and reviewed amount."""
    runtime = _runtime(hass, connection, msg)
    if runtime is None:
        return
    try:
        result = await runtime.async_approve_month(msg['period'], msg['expected_total'], msg['expected_currency'])
    except (OSError, ValueError, HomeAssistantError):
        connection.send_error(msg['id'], 'invoice_error',
                              'Invoice approval/save failed. Read invoice/delivery status before retrying; the reviewed total must match.')
    else:
        connection.send_result(msg['id'], result)
