# Private administration panel

Served by `arena-admin.service` on `127.0.0.1:8001`, separate from the public site.
The public API on port 8000 has no administrative routes. Installation and updates
follow [implantacao.md](implantacao.md); the panel needs no separate upgrade steps.

## Access

The panel is never published: no public proxy, tunnel hostname or firewall rule may
point to port 8001, and the service must not bind to another address. Open it on the
server itself or through an SSH tunnel, as described in [operacao.md](operacao.md):

    ssh -L 18001:127.0.0.1:8001 arena

Then open http://localhost:18001/admin.

Set the password once, on the server, from the repository root:

    .venv/bin/python -m backend.admin_auth

Use a unique password of 16 to 128 characters. To replace it, stop `arena-admin`, run
the same command with `--reset` and start the service again; orders and settings are
not touched. Only a salted scrypt hash is kept, in `storage/config/admin-credentials.json`
(0600), outside Git and outside the database backups.

Sessions last 30 minutes and only one is active at a time. Five wrong passwords in
five minutes block new attempts for that period. Sessions and this counter are in
memory: restarting the service clears them. Login, logout and failures are logged.
There is no second factor, which is one more reason to keep the panel private.
Loopback cookies omit `Secure` on purpose, so plain HTTP over a network is unsupported.

## What can be changed here

| Action | Effect |
| --- | --- |
| Operating hours | Opening on weekdays, opening on weekends, closing and maintenance time |
| Consultar pagamento | Asks the API for one read-only query to Mercado Pago |
| Retry a failed export | Puts an eligible paid order back in the queue, without a new charge ([rules](order-refunds.md)) |
| Answer a support request | One reply, which cannot be edited ([rules](termos-e-atendimento.md#atendimento)) |

The panel cannot approve, cancel, refund or delete an order, nor change a price.
Order details never show buyer tokens, recovery codes or credentials.

Hours are saved in `storage/config/operations.json`. New installations start with
17:00–00:00 on weekdays, 15:00–00:00 on weekends and maintenance at 04:00. Maintenance
must be outside recording and more than 15 minutes before it starts. The recorder reads
changes every two seconds and maintenance every 30; saving does not start a stopped
service, and changing the maintenance time does not repeat a day already done.

Sales use the order creation date, not the settlement date. Disk sizes are decimal GB.
"Last segment" is the last finished minute of recording, not proof of a live camera.

## Sections and where each number comes from

| Section | Data | Source |
| --- | --- | --- |
| Visão geral | Alerts, unsettled payments, gross sales for today/week/month, 30-day chart, arena status | `overview`, `sales` |
| Vendas | Gross sales by day (30), week (12) or month (12), average ticket, court, payment states, refunds | `sales` (SQLite, read-only) |
| Pedidos | History, date presets, court, status, payment and refund filters; support requests | `orders`, `support` |
| Operação | Cameras, recorded share of the scheduled window, damaged sessions, queue, services, CPU, RAM, temperature, disk, hardware encoding, maintenance, backups | `overview`, `monitoring` |
| Nuvem R2 | Occupancy and limits, local versus R2 answers, preview reuse, transfers, free tier estimate | `overview`, `monitoring` |
| Configurações | Operating hours | `overview`, `settings` |

`overview` keeps its 15-second refresh while the page is visible. `sales` and
`monitoring` run only while a section that uses them is open, at most once a
minute, or when Atualizar is pressed. All of them require the admin session.

Real Pix and test/legacy sales are never added together. Weeks start on Monday;
days follow America/Fortaleza. An unpaid order without a Pix charge has no known
environment and is reported as "sem Pix gerado".

**Not recorded, therefore not shown as numbers:** Mercado Pago fees and net
revenue, and provider refusals as a separate state. A charge closed without
payment counts as expired; an unexpected result stays under review.

**Local files behind these numbers, with no customer data:**
- `storage/.usage.json`: daily counters written by the API at most once a minute,
  kept for 62 days. They start at zero on a new installation.
- `storage/.maintenance-health.json`: last sign of life of the maintenance service.
- `.media-delivery.json` also carries the encoder state and the R2 inventory the
  API already keeps in memory. The panel makes no request to R2.

Services show "Sem registro" until each one reports for the first time.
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
Alerts appear only on this page; nothing is sent outside it
([external monitoring](preparacao-operacional.md#3-monitoramento-externo)).

## Pending refunds and uncertain charges

The overview lists unsettled money, oldest first, with source (simulated,
sandbox Pix, real Pix) and the recommended action. `Reembolso na fila` and
`Reembolso solicitado` are automatic. A refund becomes `review` when the provider
no longer reports a refundable payment, or 30 minutes after submission without
confirmation. It is never submitted twice; the system keeps checking by GET every
10 minutes, so a refund completed in the Mercado Pago panel is recognized without
editing the database. Uncertain charges are listed from the start and require
action after 35 minutes.

`Consultar pagamento`, in the order details, registers a request that the API answers
with one GET; the panel service never receives the Mercado Pago credential. Badges
tell refused, expired, under review, refunded, disputed and unreconciled payments
apart. A rejected credential, a rate limit or a provider outage is also an alert on
the first screen. Rules, limits and texts: [Pix states and errors](pix-estados-e-erros.md).

The banner states the environment from the ledger: production once the API has run
with production Pix credentials on this database, test otherwise.

## Validation

After an update, check that `/admin` and `/api/admin/overview` return 404 on port 8000,
that the private API rejects unauthenticated access, and that login, logout, filters and
order details work at 390 px. The full list is in [homologacao.md](homologacao.md).
