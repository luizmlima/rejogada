# Coordinated daily storage maintenance

The retention policy is unchanged: seven days for complete recording sessions, 48 hours for local API previews (24 hours until 2026-12-31; R2 keeps its own 24-hour rule); unresolved orders pin source sessions and purchased exports are not removed. The scheduler runs at 04:00 America/Fortaleza (retry window until 16:45 on weekdays and 14:45 on weekends with the new default schedule, polling every 30 seconds). It persists the last successful local date in `storage/.maintenance-last-success`. An absent database or malformed index fails safely. Only run on local Linux storage and upgrade **all** cooperating processes together.

From the repository root, restart the backend and recorder using the new code. Check the current storage without deleting anything:

```sh
uv run python -m recorder.maintenance
```

Explicitly enable daily deletion in a separate terminal:

```sh
uv run python -m recorder.maintenance --scheduled --apply
```

Outside the window the process waits, logging `outside_window`. If busy, it retries; after a successful run, it will not repeat that day. Ctrl+C stops the scheduler. No automatic start on reboot yet. The existing manual `recorder.storage_manager` command remains dry-run by default. Do not start multiple old/new versions or write directly to managed files during maintenance.

Concurrency: the API holds a shared lock through each API response, including streamed files, and the fulfillment worker holds it during claim/processing/commit. The recorder holds a shared lock for the entire active recording window and releases it only after FFmpeg shutdown. The demo and catalog CLIs also cooperate. Maintenance takes an exclusive nonblocking lock before planning and deleting. New API requests during cleanup receive HTTP 503 with Retry-After; existing operations finish before cleanup can acquire the lock. Active recording or long downloads may defer cleanup; no forced deletion. An unusually long maintenance run could delay recording startup; the 15-minute guard interval is not a hard execution deadline. Monitor logs and disk space. Unpaid orders expire after 30 minutes (see pending-payment-expiry.md) and purchased exports after their two-hour window. No emergency purge. Automatic start with systemd and performance/long-running tests are future deployment work.

## Damaged and empty recording sessions

Power loss, a killed process or an offline camera can leave a session with a missing, empty or truncated manifest.

- **Catalog:** only the damaged session is withheld; valid sessions of the same court remain on sale. A final row without its line terminator is ignored, finalized rows before it are kept, and no timestamp is ever guessed. While a reconnected camera has a single segment, only that segment waits for confirmation. If nothing of a court can be read because of a disk error, the API still fails instead of reporting an empty court. The admin panel shows the number of isolated sessions per court.
- **Retention:** the same seven days (48 hours for substreams), counted from the latest of session start, listed rows and file modification times. A session is only eligible when idle for more than one hour, not required by any order in that period, and made exclusively of names written by the recorder. Symlinks, unknown files and future timestamps are left for an operator. The candidate is listed as `recording_damaged` in the dry-run.
- **First run after upgrading:** old damaged sessions that were never removed become eligible. Review the dry-run before enabling `--apply`.

## Preview cache

When the preview budget is full, a buyer's request first removes expired previews, then those older than 24 hours, then the recent ones, least recently used first, down to 90% of the budget. Previews used in the last 15 minutes are never removed. Background warming removes expired files and, when the budget is full, those older than 24 hours; never the recent ones. A disk below its free reserve also gives up previews older than 24 hours. The budget, the free-disk reserve and the concurrency limits are unchanged, so HTTP 503 is still returned when no safe space exists.
