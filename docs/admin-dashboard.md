# Private administration v0.2.1

## Install and start
Stop both old backend and scheduled recorder/maintenance before extracting the update.
Run `uv run python -m pytest -q`. This update does not modify the React player UI.

From the repository root, run once:

    uv run python -m backend.admin_auth

Choose a unique 16–128 character password and confirm it. No authenticator is
required in this local-only password mode. Never share the password or the
credentials file. Credentials are kept in `storage/config/admin-credentials.json`
(0600), outside Git. Password uses scrypt with a random salt. If migrating from
v0.2 credentials (TOTP), stop admin service and run the same command with
`--reset`. Legacy credentials are rejected until explicitly replaced; the reset
replaces only the credentials file, not operational settings or orders.

Private administration:

    uv run python -m uvicorn backend.admin_server:app --host 127.0.0.1 --port 8001 --no-proxy-headers

Open http://127.0.0.1:8001/admin. Public API on port 8000 has NO administrative
routes. No public proxy must forward to port 8001. Use the local computer only
for now. For future remote administration, configure an authenticated private
SSH tunnel or equivalent private VPN and test firewall/network isolation. Never
bind the admin service to 0.0.0.0. Use HTTPS if serving over a network. HTTP
loopback cookies intentionally omit Secure, so remote HTTP access is unsupported.
Sessions expire after 30 minutes; login/logout and attempts are logged, in-memory
rate limiting after five failures in five minutes. Only one active session.
Rate limits and sessions are process-local; restarting
clears them. A real production security review, host/service privilege isolation,
HTTPS for the customer-facing API, backup and security tests remain mandatory.

Public API (local simulation only):

    ARENA_TEST_PAYMENTS=1 uv run python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

## Operation
The four editable times are saved atomically in `storage/config/operations.json`.
New installations default to 17:00–00:00 Monday–Friday and 15:00–00:00 Saturday–Sunday, maintenance 04:00, seven-day retention. Existing daily settings are preserved until explicitly saved in the admin panel. Maintenance must be
outside recording and more than 15 minutes before recording starts. Settings are
read every two seconds by scheduled recorder and every 30 seconds by maintenance.
Explicit CLI `--start`/`--end` override respective configured settings; do not use
those overrides during normal operation. The services must run independently;
saving settings does not launch stopped processes.

    uv run python -m recorder.continuous --check-schedule
    uv run python -m recorder.continuous --scheduled
    uv run python -m recorder.maintenance --scheduled --apply

Keep maintenance and recording on the same storage root as the APIs. Changing the
maintenance hour does not force a second execution on an already completed date.
Sales use the order creation date, not the bank settlement date; the panel never
exposes buyer tokens. Details show selection ranges,
order status, duration, delivery format and price. No manual payment approval,
cancellation, deletion, reprocessing, real payment or price editing is added.
Disk numbers use decimal GB from the API's byte fields. Last segment is not live
camera connectivity. The existing SQLite orders and media are not replaced.

## Sections and where each number comes from

| Section | Data | Source |
| --- | --- | --- |
| Visão geral | Alerts, unsettled payments, gross sales for today/week/month, 30-day chart, arena status | `overview`, `sales` |
| Vendas | Gross sales by day (30), week (12) or month (12), average ticket, court, payment states, refunds | `sales` (SQLite, read-only) |
| Pedidos | History, date presets, court, status, payment and refund filters | `orders` |
| Operação | Cameras, recorded share of the scheduled window, damaged sessions, queue, services, CPU, RAM, temperature, disk, hardware encoding, maintenance, backups | `overview`, `monitoring` |
| Nuvem R2 | Occupancy and limits, local versus R2 answers, preview reuse, transfers, free tier estimate | `overview`, `monitoring` |

`overview` keeps its 15-second refresh while the page is visible. `sales` and
`monitoring` run only while a section that uses them is open, at most once a
minute, or when Atualizar is pressed. All of them require the admin session.

Real Pix and test/legacy sales are never added together. Weeks start on Monday;
days follow America/Fortaleza. An unpaid order without a Pix charge has no known
environment and is reported as "sem Pix gerado".

**Not recorded, therefore not shown as numbers:** Mercado Pago fees and net
revenue, and provider refusals as a separate state. A charge closed without
payment counts as expired; an unexpected result stays under review.

**New local files, with no customer data:**
- `storage/.usage.json`: daily counters written by the API at most once a minute,
  kept for 62 days. They start at zero when this version is installed.
- `storage/.maintenance-health.json`: last sign of life of the maintenance service.
- `.media-delivery.json` also carries the encoder state and the R2 inventory the
  API already keeps in memory. The panel makes no request to R2.

Services show "Sem registro" until each one has been restarted with this version.
CPU use is the average between two panel refreshes. Temperature needs an Intel
`coretemp` sensor. The recorded share compares manifests with the schedule now in
force, so it is inaccurate on the day the schedule is changed.

The free tier estimate follows the [Cloudflare R2 pricing rules](https://developers.cloudflare.com/r2/pricing/):
average of each day's peak over 30 days, 10 GB-month, 1 million class A and 10
million class B operations. Days without measurements are stated, not filled in.
Reads are a minimum: one per authorized link. Other buckets are not included.

Alerts: camera without recent recording inside the schedule, silent site or
maintenance, failed maintenance, last backup older than 48 hours, disk from 80%,
memory from 90%, processor from 85 °C, hardware encoding unavailable or failing,
R2 without inventory after an error, and R2 occupancy from 90% of its limit.

## Pending refunds and uncertain charges

The overview lists unsettled money, oldest first, with source (simulated,
sandbox Pix, real Pix) and the recommended action. `Reembolso na fila` and
`Reembolso solicitado` are automatic. A refund becomes `review` when the provider
no longer reports a refundable payment, or 30 minutes after submission without
confirmation. It is never submitted twice; the system keeps checking by GET every
10 minutes, so a refund completed in the Mercado Pago panel is recognized without
editing the database. Uncertain charges are listed from the start and require
action after 35 minutes. The panel cannot approve, cancel or refund.

`Consultar pagamento`, in the order details, registers a request that the API answers
with one GET; the panel service never receives the Mercado Pago credential. Badges
tell refused, expired, under review, refunded, disputed and unreconciled payments
apart. A rejected credential, a rate limit or a provider outage is also an alert on
the first screen. Rules, limits and texts: [Pix states and errors](pix-estados-e-erros.md).

The banner states the environment from the ledger: production once the API has run
with production Pix credentials on this database, test otherwise.

## Validation
Check public `/admin` and `/api/admin/overview` return 404; private APIs reject
unauthenticated access. Test password-only login, logout, filters and details, valid
and invalid schedule changes, refresh/restart persistence, mobile layout at 390px.
Restore the default schedule after testing if desired. Do not expose either server
to the internet while test payments are enabled.

Password-only authentication is intentionally weaker than MFA. Keep the private
service on loopback; do not publish it. Reassess MFA before remote administration.
