"""Exercise invoice delivery and persistence with Home Assistant boundary doubles.

These tests do not claim to validate a real Home Assistant installation.
"""

import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch


ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "ev_chargepoint"
NOW = datetime(2026, 2, 1, tzinfo=timezone.utc)


class FakeCoordinator:
    def __init__(self, hass, *args, **kwargs):
        self.hass = hass

    def async_set_updated_data(self, data):
        self.data = data


class FakeStore:
    def __init__(self, *args, **kwargs):
        self.snapshots = []

    async def async_save(self, data):
        self.snapshots.append(deepcopy(data))


class HAError(Exception):
    pass


def load_runtime():
    package = ModuleType("ev_test")
    package.__path__ = [str(ROOT)]
    registry = SimpleNamespace(async_get=lambda target: SimpleNamespace(platform="smtp"))
    fake_modules = {
        "ev_test": package,
        "homeassistant": ModuleType("homeassistant"),
        "homeassistant.core": SimpleNamespace(callback=lambda fn: fn),
        "homeassistant.exceptions": SimpleNamespace(HomeAssistantError=HAError),
        "homeassistant.helpers": SimpleNamespace(
            entity_registry=SimpleNamespace(async_get=lambda hass: registry)
        ),
        "homeassistant.helpers.event": SimpleNamespace(
            async_track_state_change_event=lambda *args: lambda: None,
            async_track_time_interval=lambda *args: lambda: None,
        ),
        "homeassistant.helpers.storage": SimpleNamespace(Store=FakeStore),
        "homeassistant.helpers.update_coordinator": SimpleNamespace(
            DataUpdateCoordinator=FakeCoordinator
        ),
        "homeassistant.util": SimpleNamespace(
            slugify=lambda value: value.replace("@", "_").replace(".", "_").lower(),
            dt=SimpleNamespace(
                utcnow=lambda: NOW, as_local=lambda value: value, DEFAULT_TIME_ZONE=timezone.utc
            )
        ),
    }
    spec = importlib.util.spec_from_file_location("ev_test.runtime", ROOT / "runtime.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, fake_modules):
        spec.loader.exec_module(module)
    return module, registry


runtime_module, registry = load_runtime()


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.config = {
            "name": "Charger",
            "power_sensor": "sensor.ev",
            "customer_email": "customer@example.com",
            "currency": "AUD",
            "rate": "0.30",
            "fixed_fee": "0",
            "tax_percent": "0",
            "schedule_mode": "all_day",
            "control_switch": False,
            "auto_email": True,
            "smtp_provider": "custom",
            "max_age": 300,
            "seller": "Seller",
            "customer": "Customer",
            "payment_instructions": "",
        }
        self.hass = SimpleNamespace(services=SimpleNamespace(async_call=AsyncMock()))
        entry = SimpleNamespace(title="Charger", entry_id="entry", data=self.config, options={})
        self.runtime = runtime_module.BillingRuntime(self.hass, entry)
        self.mail = Mock()
        mail_patch = patch.object(runtime_module, "send_invoice", self.mail)
        mail_patch.start()
        self.addCleanup(mail_patch.stop)
        ledger = self.runtime.ledger
        ledger.data["months"]["2026-01"] = {
            "kwh": "10",
            "lines": {"0.30": "10"},
            "settings": dict(self.config),
            "gap_seconds": 0,
            "partial": False,
        }
        self.runtime._write_invoice = lambda invoice: None

        async def executor(function, *args):
            return function(*args)

        self.hass.async_add_executor_job = executor

    async def test_automatic_invoice_sent_once(self):
        await self.runtime._invoice_completed(NOW)
        await self.runtime._invoice_completed(NOW)
        self.mail.assert_called_once()
        self.assertEqual(self.runtime.ledger.data["delivery"]["2026-01"], "submitted")

    async def test_monthly_gaps_bill_recorded_usage_once_at_month_end(self):
        ledger = self.runtime.ledger
        bucket = ledger.data['months']['2026-01']
        bucket.update(partial=True, gap_seconds=3600)
        await self.runtime._invoice_completed(datetime(2026, 1, 31, 23, 59, 59, tzinfo=timezone.utc))
        self.mail.assert_not_called()
        await self.runtime._invoice_completed(NOW)
        invoice = ledger.data['invoices']['2026-01']
        self.assertEqual(invoice['total'], '3.00')
        self.assertEqual(invoice['gap_seconds'], 3600)
        self.assertTrue(invoice['recorded_usage_billing'])
        self.assertFalse(invoice['approved_incomplete'])
        self.assertTrue(invoice['partial'])
        self.assertIn('Recorded usage billing', runtime_module.invoice_html(invoice))
        await self.runtime._invoice_completed(NOW)
        self.mail.assert_called_once()

    async def test_empty_month_does_not_send_automatic_invoice(self):
        self.runtime.ledger.data['months']['2026-01'].update(kwh='0', lines={}, partial=True, gap_seconds=3600)
        await self.runtime._invoice_completed(NOW)
        self.assertFalse(self.runtime.ledger.data['invoices'])
        self.mail.assert_not_called()

    async def test_targeted_approval_leaves_other_incomplete_month_unissued(self):
        ledger = self.runtime.ledger
        ledger.data['months']['2025-12'] = deepcopy(ledger.data['months']['2026-01'])
        ledger.data['months']['2025-12']['partial'] = True
        ledger.data['months']['2026-01']['gap_seconds'] = 1000
        result = await self.runtime.async_approve_month('2026-01', '3.00', 'AUD')
        self.assertEqual(result['delivery'], 'submitted')
        self.assertEqual(result['gap_seconds'], 1000)
        self.assertTrue(result['approved_incomplete'])
        self.assertEqual(set(ledger.data['invoices']), {'2026-01'})
        self.mail.assert_called_once()
        await self.runtime.async_approve_month('2026-01', '3.00', 'AUD')
        self.mail.assert_called_once()

    async def test_targeted_approval_checks_amount_currency_and_completed_month(self):
        for period, total, currency in [('2026-01', '3.01', 'AUD'), ('2026-01', '3.00', 'USD'),
                                        ('2026-02', '3.00', 'AUD')]:
            with self.assertRaises(ValueError):
                await self.runtime.async_approve_month(period, total, currency)
        self.assertFalse(self.runtime.ledger.data['invoices'])
        self.mail.assert_not_called()

    async def test_targeted_approval_withholds_email_if_pdf_cannot_be_saved(self):
        self.runtime._write_invoice = Mock(side_effect=ValueError('PDF failed'))
        with self.assertRaises(ValueError):
            await self.runtime.async_approve_month('2026-01', '3.00', 'AUD')
        self.assertEqual(self.runtime.ledger.data['delivery']['2026-01'], 'pending')
        self.mail.assert_not_called()

    async def test_targeted_approval_does_not_retry_an_uncertain_email(self):
        await self.runtime.async_approve_month('2026-01', '3.00', 'AUD')
        self.runtime.ledger.data['delivery']['2026-01'] = 'sending'
        result = await self.runtime.async_approve_month('2026-01', '3.00', 'AUD')
        self.assertEqual(result['delivery'], 'sending')
        self.mail.assert_called_once()

    async def test_daily_pdf_sent_once_without_second_monthly_invoice(self):
        from datetime import timedelta
        from decimal import Decimal
        ledger = self.runtime.ledger
        ledger.data['months'] = {}
        config = {**self.runtime.config, 'billing_period': 'daily', 'billing_scope': 'all_time'}
        self.runtime.config = config
        start = NOW - timedelta(hours=1)
        ledger.advance(start, Decimal('1000'), config, timezone.utc)
        ledger.advance(NOW, Decimal('0'), config, timezone.utc)
        await self.runtime._invoice_completed(NOW)
        await self.runtime._invoice_completed(NOW)
        self.mail.assert_called_once()
        self.assertNotIn('2026-01', ledger.data['invoices'])
        self.assertEqual(next(iter(ledger.data['delivery'].values())), 'submitted')

    async def test_daily_pdf_failure_withholds_email(self):
        from datetime import timedelta
        from decimal import Decimal
        ledger = self.runtime.ledger
        ledger.data['months'] = {}
        self.runtime.config.update(billing_period='daily', billing_scope='all_time')
        ledger.advance(NOW - timedelta(hours=1), Decimal('1000'), self.runtime.config, timezone.utc)
        ledger.advance(NOW, Decimal('0'), self.runtime.config, timezone.utc)
        self.runtime._write_invoice = Mock(side_effect=ValueError('PDF failed'))
        await self.runtime._invoice_completed(NOW)
        self.mail.assert_not_called()
        self.assertEqual(next(iter(ledger.data['delivery'].values())), 'pending')

    async def test_save_failure_withholds_email_and_keeps_snapshot_pending(self):
        self.runtime._write_invoice = Mock(side_effect=ValueError('PDF failed'))
        await self.runtime._invoice_completed(NOW)
        self.assertIn('2026-01', self.runtime.ledger.data['invoices'])
        self.assertEqual(self.runtime.ledger.data['delivery']['2026-01'], 'pending')
        self.mail.assert_not_called()

    async def test_pdf_and_html_are_private_and_idempotent(self):
        invoice = self.runtime.ledger.issue('2026-01', '2026-02', 'entry', NOW)
        with TemporaryDirectory() as directory:
            self.hass.config = SimpleNamespace(path=lambda *parts: str(Path(directory).joinpath(*parts)))
            write = runtime_module.BillingRuntime._write_invoice
            write(self.runtime, invoice)
            folder = Path(directory) / 'ev_chargepoint_invoices' / 'entry'
            html = folder / '2026-01.html'
            pdf = folder / '2026-01.pdf'
            self.assertTrue(pdf.read_bytes().startswith(b'%PDF-'))
            original = pdf.read_bytes()
            html.write_text('Existing private invoice', encoding='utf-8')
            write(self.runtime, invoice)
            self.assertEqual(pdf.read_bytes(), original)
            before = deepcopy(self.runtime.ledger.data)
            pdf.with_suffix('.pdf.layout').unlink()
            pdf.write_bytes(b'%PDF-old-spaced-layout')
            write(self.runtime, invoice)
            self.assertNotEqual(pdf.read_bytes(), b'%PDF-old-spaced-layout')
            self.assertEqual(pdf.with_suffix('.pdf.layout').read_text(encoding='utf-8'), 'compact-1')
            self.assertEqual(self.runtime.ledger.data, before)
            self.mail.assert_not_called()
            pdf.unlink()
            write(self.runtime, invoice)
            self.assertTrue(pdf.read_bytes().startswith(b'%PDF-'))
            self.assertEqual(html.read_text(encoding='utf-8'), 'Existing private invoice')

    async def test_pdf_download_returns_archived_bytes_without_sending_or_issuing(self):
        import base64
        invoice = self.runtime.ledger.issue('2026-01', '2026-02', 'entry', NOW)
        before = deepcopy(self.runtime.ledger.data)
        with TemporaryDirectory() as directory:
            self.hass.config = SimpleNamespace(path=lambda *parts: str(Path(directory).joinpath(*parts)))
            self.runtime._write_invoice = runtime_module.BillingRuntime._write_invoice.__get__(self.runtime)
            result = await self.runtime.async_invoice_pdf('2026-01')
            file = Path(directory) / 'ev_chargepoint_invoices/entry/2026-01.pdf'
            self.assertEqual(base64.b64decode(result['pdf_base64']), file.read_bytes())
            self.assertEqual(result['mime_type'], 'application/pdf')
            self.assertEqual(result['filename'], invoice['number'] + '.pdf')
            file.write_bytes(b'%PDF-saved-original')
            second = await self.runtime.async_invoice_pdf('2026-01')
            self.assertEqual(base64.b64decode(second['pdf_base64']), b'%PDF-saved-original')
            file.write_bytes(b'<html>not a PDF</html>')
            with self.assertRaises(ValueError):
                await self.runtime.async_invoice_pdf('2026-01')
        self.assertEqual(before, self.runtime.ledger.data)
        self.mail.assert_not_called()
        with self.assertRaises(ValueError):
            await self.runtime.async_invoice_pdf('2025-12')
    async def test_gmail_oauth_uses_connected_account_without_smtp(self):
        self.runtime.config["smtp_provider"] = "gmail_oauth"
        send = AsyncMock()
        with patch.object(runtime_module, "async_send_gmail_invoice", send):
            await self.runtime._invoice_completed(NOW)
            await self.runtime._invoice_completed(NOW)
        send.assert_awaited_once()
        self.mail.assert_not_called()
        self.assertEqual(self.runtime.ledger.data["delivery"]["2026-01"], "submitted")

    async def test_gmail_authorization_failure_waits_for_explicit_retry(self):
        self.runtime.config["smtp_provider"] = "gmail_oauth"
        send = AsyncMock(side_effect=HAError("Reauthorization required"))
        with patch.object(runtime_module, "async_send_gmail_invoice", send):
            await self.runtime._invoice_completed(NOW)
            await self.runtime._invoice_completed(NOW)
        send.assert_awaited_once()
        self.assertEqual(self.runtime.ledger.data["delivery"]["2026-01"], "failed")

    async def test_sending_marker_saved_before_external_send(self):
        def send(*args, **kwargs):
            saved = self.runtime.store.snapshots[-1]
            self.assertEqual(saved["delivery"]["2026-01"], "sending")
            self.assertIn("2026-01", saved["invoices"])

        self.mail.side_effect = send
        await self.runtime._invoice_completed(NOW)

    async def test_failure_needs_explicit_retry(self):
        self.mail.side_effect = OSError("offline")
        await self.runtime._invoice_completed(NOW)
        await self.runtime._invoice_completed(NOW)
        self.mail.assert_called_once()
        self.assertEqual(self.runtime.ledger.data["delivery"]["2026-01"], "failed")
        self.mail.side_effect = None
        await self.runtime.async_retry()
        self.assertEqual(self.mail.call_count, 2)
        self.assertEqual(len(self.runtime.ledger.data["invoices"]), 1)

    async def test_interrupted_send_is_not_automatically_retried(self):
        self.mail.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.runtime._invoice_completed(NOW)
        self.assertEqual(self.runtime.ledger.data["delivery"]["2026-01"], "sending")
        await self.runtime._invoice_completed(NOW)
        self.mail.assert_called_once()

    async def test_manual_approval_after_automatic_monthly_send_does_not_resend(self):
        self.runtime.ledger.data["months"]["2026-01"]["gap_seconds"] = 60
        await self.runtime._invoice_completed(NOW)
        self.mail.assert_called_once()
        await self.runtime.async_approve()
        self.mail.assert_called_once()

    async def test_auto_email_disabled_keeps_invoice_pending(self):
        self.runtime.config["auto_email"] = False
        await self.runtime._invoice_completed(NOW)
        self.mail.assert_not_called()
        self.assertEqual(self.runtime.ledger.data["delivery"]["2026-01"], "pending")

    async def test_email_uses_invoice_recipient_snapshot(self):
        self.runtime.config["auto_email"] = False
        await self.runtime._invoice_completed(NOW)
        self.runtime.config["customer_email"] = "other@example.com"
        await self.runtime.async_retry()
        call = self.mail.call_args
        self.assertEqual(call.args[1]["settings"]["customer_email"], "customer@example.com")

    async def test_schedule_controls_switch(self):
        self.runtime.config.update(control_switch=True, charger_switch="switch.ev")
        self.hass.states = SimpleNamespace(get=lambda entity: SimpleNamespace(state="off"))
        await self.runtime._control(NOW)
        self.hass.services.async_call.assert_awaited_once_with(
            "switch", "turn_on", {"entity_id": "switch.ev"}, blocking=True
        )

    async def test_idle_manual_charge_off_is_persisted_and_held(self):
        from datetime import timedelta
        self.runtime.config.update(control_switch=True, charger_switch='switch.ev',
                                   schedule_mode='window', start_time='22:00:00', end_time='06:00:00')
        self.runtime.charge_mode = 'Manual charging on'
        outlet = SimpleNamespace(state='on')
        power = SimpleNamespace(state='0', attributes={'unit_of_measurement': 'W'}, last_reported=NOW)
        self.hass.states = SimpleNamespace(get=lambda entity: power if entity == 'sensor.ev' else outlet)

        async def switched(*args, **kwargs):
            if args[1] == 'turn_off':
                self.assertTrue(self.runtime.store.snapshots[-1]['idle_shutoff']['blocked'])
                outlet.state = 'off'
        self.hass.services.async_call.side_effect = switched
        for minute in range(31):
            now = NOW + timedelta(minutes=minute)
            power.last_reported = now
            with patch.object(runtime_module.dt_util, 'utcnow', return_value=now):
                await self.runtime._control(now)
        self.hass.services.async_call.assert_awaited_once_with('switch', 'turn_off', {'entity_id': 'switch.ev'}, blocking=True)
        self.assertEqual(self.runtime.idle.saved['release_at'], NOW.replace(hour=22).isoformat())
        await self.runtime._control(NOW + timedelta(hours=1))
        self.assertEqual(self.hass.services.async_call.await_count, 1)
        self.assertFalse(self.runtime.idle.status(30, 100)['battery_full_confirmed'])
        await self.runtime.async_set_charge_mode('Manual charging on')
        self.assertFalse(self.runtime.idle.saved)
        self.assertEqual(self.hass.services.async_call.await_args.args[1], 'turn_on')

    async def test_active_power_arriving_during_idle_save_cancels_off(self):
        from datetime import timedelta
        self.runtime.config.update(control_switch=True, charger_switch='switch.ev')
        outlet = SimpleNamespace(state='on')
        power = SimpleNamespace(state='0', attributes={'unit_of_measurement': 'kW'}, last_reported=NOW)
        self.hass.states = SimpleNamespace(get=lambda entity: power if entity == 'sensor.ev' else outlet)
        for minute in range(30):
            power.last_reported = NOW + timedelta(minutes=minute)
            await self.runtime._control(power.last_reported)
        now = NOW + timedelta(minutes=30)
        power.last_reported = now
        async def save(_data):
            power.state = '1.5'
        self.runtime.store.async_save = AsyncMock(side_effect=save)
        with patch.object(runtime_module.dt_util, 'utcnow', return_value=now):
            await self.runtime._control(now)
        self.hass.services.async_call.assert_not_awaited()
        self.assertFalse(self.runtime.idle.saved)

    async def test_idle_stale_power_never_shuts_outlet_off(self):
        from datetime import timedelta
        self.runtime.config.update(control_switch=True, charger_switch='switch.ev')
        outlet = SimpleNamespace(state='on')
        power = SimpleNamespace(state='0', attributes={'unit_of_measurement': 'W'}, last_reported=NOW)
        self.hass.states = SimpleNamespace(get=lambda entity: power if entity == 'sensor.ev' else outlet)
        for minute in range(31):
            await self.runtime._control(NOW + timedelta(minutes=minute))
        self.hass.services.async_call.assert_not_awaited()
        self.assertIsNone(self.runtime.idle.since)

    async def test_failed_idle_off_keeps_latch_and_retries(self):
        from datetime import timedelta
        self.runtime.config.update(control_switch=True, charger_switch='switch.ev')
        self.runtime.idle.block(NOW, None)
        self.hass.states = SimpleNamespace(get=lambda _: SimpleNamespace(state='on'))
        self.hass.services.async_call.side_effect = HAError('Offline')
        await self.runtime._control(NOW)
        await self.runtime._control(NOW + timedelta(seconds=30))
        self.assertEqual(self.hass.services.async_call.await_count, 2)
        self.assertTrue(self.runtime.ledger.data['idle_shutoff']['blocked'])
        self.assertTrue(all(c.args[1] == 'turn_off' for c in self.hass.services.async_call.await_args_list))

    async def test_explicit_auto_rearms_without_energising_disabled_schedule(self):
        self.runtime.config.update(control_switch=False, charger_switch='switch.ev')
        self.runtime.idle.block(NOW, None)
        self.hass.states = SimpleNamespace(get=lambda _: SimpleNamespace(state='off'))
        await self.runtime.async_set_charge_mode('Automatic schedule')
        self.assertFalse(self.runtime.idle.saved)
        self.hass.services.async_call.assert_not_awaited()

    async def test_no_email_blocks_automatic_and_manual_delivery(self):
        self.runtime.config.update(smtp_provider="none", auto_email=True)
        await self.runtime._invoice_completed(NOW)
        await self.runtime.async_retry()
        self.mail.assert_not_called()
        self.assertEqual(self.runtime.ledger.data["delivery"]["2026-01"], "pending")
        self.assertIn("2026-01", self.runtime.ledger.data["invoices"])

    async def test_disabled_control_never_toggles_switch(self):
        await self.runtime._control(NOW)
        self.hass.services.async_call.assert_not_awaited()

    async def test_test_email_does_not_mutate_ledger_or_require_auto_email(self):
        before = deepcopy(self.runtime.ledger.data)
        self.runtime.config["auto_email"] = False
        send = Mock()
        with patch.object(runtime_module, "send_test_email", send):
            await self.runtime.async_test_email()
        send.assert_called_once_with(self.runtime.config)
        self.assertEqual(self.runtime.email_test["status"], "submitted")
        self.assertEqual(self.runtime.ledger.data, before)
        self.assertEqual(self.runtime.store.snapshots, [])
        self.mail.assert_not_called()

    async def test_test_email_failure_is_visible_and_not_retried(self):
        send = Mock(side_effect=OSError("offline"))
        with patch.object(runtime_module, "send_test_email", send):
            with self.assertRaises(HAError):
                await self.runtime.async_test_email()
        self.assertEqual(self.runtime.email_test["status"], "failed")
        send.assert_called_once()

    async def test_test_email_has_repeat_guard(self):
        send = Mock()
        with patch.object(runtime_module, "send_test_email", send):
            await self.runtime.async_test_email()
            with self.assertRaises(HAError):
                await self.runtime.async_test_email()
        send.assert_called_once()

    async def test_test_email_disabled_provider_cannot_send(self):
        self.runtime.config["smtp_provider"] = "none"
        send = Mock()
        with patch.object(runtime_module, "send_test_email", send):
            with self.assertRaises(HAError):
                await self.runtime.async_test_email()
        send.assert_not_called()

    async def test_test_email_uses_connected_account_transport(self):
        self.runtime.config["smtp_provider"] = "gmail_oauth"
        send = AsyncMock()
        with patch.object(runtime_module, "async_send_gmail_test", send):
            await self.runtime.async_test_email()
        send.assert_awaited_once_with(self.hass, self.runtime.config)

    async def test_rate_sensor_change_applies_after_event_boundary(self):
        self.runtime.config.update(use_tariff_bands=True, billing_scope="all_time",
            tariff_peak_enabled=True, tariff_peak_start="00:00:00", tariff_peak_end="23:59:00",
            tariff_peak_rate="0.45", tariff_peak_sensor="sensor.rate",
            tariff_peak_sensor_includes_tax=False)
        power = SimpleNamespace(state="1000", attributes={"unit_of_measurement": "W"}, last_reported=NOW)
        rate = SimpleNamespace(state="0.30", attributes={"unit_of_measurement": "AUD/kWh"})
        self.hass.states = SimpleNamespace(get=lambda entity: power if entity=="sensor.ev" else rate)
        self.runtime._sample(NOW)
        rate.state = "0.60"
        from datetime import timedelta
        self.runtime._sample(NOW + timedelta(seconds=30))
        bucket = self.runtime.ledger.data["months"]["2026-02"]
        self.assertAlmostEqual(float(bucket["tariffs"]["peak"]["energy_cost"]), 0.0025)
        self.runtime._sample(NOW + timedelta(seconds=60))
        self.assertAlmostEqual(float(bucket["tariffs"]["peak"]["energy_cost"]), 0.0075)

    async def test_manual_on_survives_schedule_tick_outside_window(self):
        from datetime import timedelta
        self.runtime.config.update(control_switch=True, charger_switch="switch.ev",
                                   schedule_mode="window", start_time="06:00:00", end_time="07:00:00")
        self.hass.states = SimpleNamespace(get=lambda _: SimpleNamespace(state="off"))
        await self.runtime.async_set_charge_mode("Manual charging on")
        await self.runtime._control(NOW + timedelta(seconds=30))
        self.assertEqual(self.runtime.charge_mode, "Manual charging on")
        self.assertEqual(self.runtime.override_until, NOW.replace(hour=6))
        self.assertTrue(all(c.args[1] == "turn_on" for c in self.hass.services.async_call.await_args_list))
        await self.runtime._control(NOW.replace(hour=6))
        self.assertEqual(self.runtime.charge_mode, "Automatic schedule")

    async def test_manual_off_holds_inside_window_and_expires(self):
        from datetime import timedelta
        self.runtime.config.update(control_switch=True, charger_switch="switch.ev",
                                   schedule_mode="window", start_time="00:00:00", end_time="01:00:00")
        self.hass.states = SimpleNamespace(get=lambda _: SimpleNamespace(state="on"))
        await self.runtime.async_set_charge_mode("Manual charging off")
        await self.runtime._control(NOW + timedelta(seconds=30))
        self.assertEqual(self.runtime.charge_mode, "Manual charging off")
        self.assertTrue(all(c.args[1] == "turn_off" for c in self.hass.services.async_call.await_args_list))
        await self.runtime._control(NOW.replace(hour=1))
        self.assertEqual(self.runtime.charge_mode, "Automatic schedule")

    async def test_resume_schedule_restores_outside_window_off(self):
        self.runtime.config.update(control_switch=True, charger_switch="switch.ev",
                                   schedule_mode="window", start_time="06:00:00", end_time="07:00:00")
        self.hass.states = SimpleNamespace(get=lambda _: SimpleNamespace(state="on"))
        self.runtime.charge_mode = "Manual charging on"
        await self.runtime.async_set_charge_mode("Automatic schedule")
        self.assertEqual(self.runtime.charge_mode, "Automatic schedule")
        self.hass.services.async_call.assert_awaited_once_with("switch", "turn_off", {"entity_id":"switch.ev"}, blocking=True)

    async def test_unavailable_switch_rejects_manual_on(self):
        self.runtime.config["charger_switch"] = "switch.ev"
        self.hass.states = SimpleNamespace(get=lambda _: SimpleNamespace(state="unavailable"))
        with self.assertRaises(HAError):
            await self.runtime.async_set_charge_mode("Manual charging on")
        self.hass.services.async_call.assert_not_awaited()
        self.assertEqual(self.runtime.charge_mode, "Automatic schedule")

    async def test_failed_manual_command_does_not_change_mode(self):
        self.runtime.config["charger_switch"] = "switch.ev"
        self.hass.states = SimpleNamespace(get=lambda _: SimpleNamespace(state="off"))
        self.hass.services.async_call.side_effect = HAError("Device offline")
        with self.assertRaises(HAError):
            await self.runtime.async_set_charge_mode("Manual charging on")
        self.assertEqual(self.runtime.charge_mode, "Automatic schedule")

    async def test_manual_control_does_not_wait_for_billing_lock(self):
        self.runtime.config["charger_switch"] = "switch.ev"
        self.hass.states = SimpleNamespace(get=lambda _: SimpleNamespace(state="off"))
        async with self.runtime.lock:
            await asyncio.wait_for(self.runtime.async_set_charge_mode("Manual charging off"), timeout=1)
        self.assertEqual(self.runtime.charge_mode, "Manual charging off")
