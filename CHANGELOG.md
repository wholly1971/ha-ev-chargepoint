# Changelog

## 0.6.6 - 2026-12-07

- Split integration settings into independent charging, tariffs, pricing sensors, billing, invoice details, email, and payment pages.

## 0.6.5 - 2026-12-07

- Add Configure > How to pay with optional PayID, BPAY and bank account checkboxes and validated text fields, preserving leading zeros.
- Show selected methods and inline logos in the outgoing bill email footer and plain-text alternative, using immutable invoice payment details. Preserve PDF attachments and delivery records.

## 0.6.4 - 2026-12-07

- Redesign outgoing bills as branded mobile-friendly electricity summaries with subject Your EV Electricity Bill, bill dates, total, payment instructions and daily usage/cost snapshot.
- Use immutable invoice values, disclose missing readings and retain detailed PDF attachments for SMTP and connected Gmail. No invented balances or historical comparisons and no automatic resend on update.

## 0.6.3 - 2026-12-01

- Compact PDF invoice rows and refresh existing PDF presentation from immutable snapshots without resending email.
- Automatically issue monthly invoices from recorded usage despite meter gaps; preserve missing-data disclosures, accounting totals, PDF-save and duplicate-send guards. Do not email zero-energy, zero-total months.
- Replace monthly Incomplete badges with green Billing, Issued, Processing or No charge statuses. Other billing periods retain their review rules.

## 0.6.2 - 2026-12-01

- Fix dashboard invoice downloads to retrieve the archived PDF through authenticated administrator access instead of downloading HTML.
- Add a prominent latest-invoice PDF button, preview, Open and Download controls, and Share/Save where supported.
- Preserve existing invoice snapshots and email states; viewing a PDF never issues or resends an invoice.

## 0.6.1 - 2026-12-01

- Add an administrator-only, single-month approval-and-email command bound to a reviewed total and currency, avoiding approval of unrelated incomplete months.
- Preserve missing-readings disclosures, immutable snapshots, PDF-save guards and duplicate/uncertain-email safeguards. Reject months already covered by billing-cycle invoices.

## 0.6.0 - 2026-11-15

- Add a configurable 30-minute continuous-idle outlet shutoff, with a default 100 W active-charging threshold, applying to automatic and manual charging.
- Persist a shutoff latch to prevent immediate scheduler restart; rearm at the next scheduled start or explicit Start/Resume. Reset idle timing on unknown/stale power and restarts.
- Expose idle timing/reason on the portal without claiming low power proves the battery is full. Preserve billing, tariffs, issued invoices and email states.

## 0.5.1 - 2026-11-11

- Describe weekly billing consistently as Monday to Sunday in configuration, the portal and newly rendered invoice periods. Keep the next-week midnight boundary exclusive internally.
- Verify the final Sunday second, consecutive weeks without overlap, tariff/GST totals, cross-month fee proration and daylight-saving weeks with billing regression tests. No accounting records or delivery states are rewritten.

## 0.5.0 - 2026-11-11

- Add each-charge, daily, weekly and monthly invoice periods with corresponding automatic PDF email delivery. Monthly remains the existing default.
- Add a native Billing period selector for the portal/device and period, power-threshold and idle-delay fields in Invoice Billing Options.
- Preserve tariff/GST evidence and daily graphs across calendar boundaries, DST and restarts. Close unbilled remainders at period changes without invoicing usage twice.
- Prorate calendar monthly fixed fees by elapsed local-month time; require zero monthly fee for each-charge billing. Keep incomplete-period approval and uncertain-email retry guards.

## 0.4.5 - 2026-11-08

- Add a daily kWh bar-chart comparison page to every generated PDF invoice, with calendar days/weekdays, recorded daily total, peak day and average per recorded day.
- Distinguish measured zero, incomplete days and absent daily history; use only immutable invoice evidence without backfilling usage.
- Preserve charges, GST, invoice grouping and submitted delivery states; no update-triggered email or historical file overwrite.

## 0.4.4 - 2026-10-26

- Add Includes GST checkboxes for the default rate, monthly fixed fee and every manual tariff/fallback rate, alongside existing sensor-price tax controls.
- Extract included GST once; support mixed inclusive/exclusive inputs and show GST included in total plus its percentage breakdown on PDF and email invoices.
- Record energy tax bases prospectively so changing GST settings does not retax earlier measured energy. Preserve issued snapshots and previous tax treatment when older unissued ledgers resume.
- Require a positive configured GST percentage for inclusive manual amounts; preserve existing unchecked defaults and tax settings.

## 0.4.3 - 2026-10-25

- Add a final Invoice Billing Options page for itemised daily tariff/rate charging, combined daily charges, monthly tariff totals or a single monthly energy total.
- Use the chosen presentation in automatically populated branded PDF attachments and matching email bodies, without changing billing totals or sending cadence.
- Snapshot daily evidence and layout when issuing invoices; retain clearly labelled older usage without daily detail and preserve existing issued invoices.
- Keep fees/tax separate and avoid inventing a unit rate for combined charges.

## 0.4.2 - 2026-10-25

- Add branded, paginated A4 PDF invoices with seller/customer details, tariff rows, tax totals, billing notes and payment instructions.
- Attach PDFs to invoice email through SMTP/Gmail app passwords and the existing authorized Google Mail client, without copying OAuth credentials.
- Save PDFs beside private HTML invoices using immutable accounting snapshots; preserve historical amounts, recipients and submitted-send status.
- Withhold email if invoice files cannot be generated; retain explicit retry safeguards. Test email remains a connectivity test without an invoice.
- Add ReportLab dependency and regressions for PDF generation, legacy rate rows, attachment MIME data and private idempotent storage.

## 0.4.1 — 2026-10-25

- Add Manual charge On/Off and Resume schedule controls through a native Charging mode selector. Overrides return to automatic at the next charging-schedule transition and reset on restart/reload.
- Add a current charge-rate sensor and dashboard display using the active tariff, sensor/fallback source and configured invoice tax.
- Keep manual control responsive while email submission is running, with a separate control lock.

## Dashboard revision 2026.10.24.1 — 2026-10-24

- Add the Revisions dashboard page with installed/latest integration versions, bundled release history, official release links and CSV export.
- Dashboard-only update; integration package version remains 0.4.0.

## 0.4.0 — 2026-10-24

- Add configurable Peak, Off Peak, Shoulder 1, Shoulder 2 and EV Night windows, each with a manual rate, optional rate sensor and sensor tax-inclusion setting. Enabled windows must not overlap; overnight windows work.
- Add explicit all-measured-charging billing scope, independent of charger schedule control, with an option to retain legacy schedule-only billing.
- Record daily/monthly band kWh, energy costs, outside-schedule charging and sensor-fallback usage. Immutable invoices include the recorded band/rate breakdown; old energy is not reclassified.
- Add Charge rates dashboard tables and CSV export. Unavailable sensors use the configured manual fallback; unmatched windows use the default rate.

## 0.3.3 — 2026-10-23

- Fix the README logo inside HACS with an absolute HTTPS asset URL.
- Document the separate HACS 2.0.5 repository-list icon limitation; bundled Home Assistant brand assets remain included.

## 0.3.2 — 2026-10-23

- Add an explicit Send test email button for SMTP, Gmail app passwords and connected Google Mail, with submission/failure status and a 60-second repeat guard. Tests never create invoices or alter delivery records.
- Add an optional AGL/Haggle reference-pricing module with unit rate, daily supply charge and solar feed-in rate sensor selections. Invoice tariffs remain unchanged.
- Add a pricing tab and email-test controls to the operations dashboard, keeping the live charger graph.

## 0.3.1 — 2026-10-23

- Separate email setup by provider so Gmail app-password setup never asks for a connected Google Mail account.
- Show only relevant email fields in a second setup step and explain provider-specific validation errors.
- Keep existing billing, schedule and email settings when editing. No email is sent during configuration.

## 0.3.0 — 2026-10-23

- Publish numbered GitHub releases so HACS displays `0.3.0` instead of commit hashes.
- Derive the downloadable package name from the integration manifest version.
- Include only the integration and its bundled branding in the installation ZIP.
- Add automatic monthly invoice delivery through a connected Home Assistant Google Mail account, without SMTP server settings. Google OAuth authorization and an invoice recipient are required; email remains off until configured.
- Add historical monthly billing totals, invoice summaries, administrator-only invoice downloads, and durable daily billing records without inventing historical readings.
- Document the operations dashboard, missing-data handling, schedule controls and branding compatibility.

### Updating from a commit-based installation

In HACS, open EV ChargePoint, use **Redownload**, and select release **0.3.0** rather than `main` or a commit hash. Restart Home Assistant once the download finishes. A restart-required message is expected until the new Python code is loaded.

Existing settings, ledger records and issued invoices are retained. Review the selected schedule after upgrading. Window mode keeps the outlet off outside its configured period; all-day mode deliberately permits charging all day.

### Known limitations

- Older HACS update cards may use the public brands CDN rather than the bundled local logo. See the README branding workaround; a missing image does not mean the packaged logo is absent.
- Incomplete billing months require explicit review before invoices are issued. Missing readings are never backfilled.
- No SMTP or Gmail delivery was exercised against a real recipient for this release.
