# Coordinated daily storage maintenance

`arena-maintenance.service` starts with the server, as part of `arena-replay.target`, and restarts by itself after a failure. What each rule deletes, and what is never deleted, is in [storage-manager.md](storage-manager.md).

## Schedule

- **Daily cleanup:** 04:00 America/Fortaleza by default, set in the admin panel. If storage is busy, it retries every 30 seconds until 15 minutes before opening (16:45 on weekdays and 14:45 on weekends with the default hours). A server that was off at 04:00 does it after starting, within that window. The last successful local date is kept in `storage/.maintenance-last-success`, so it runs once per day.
- **Purchased videos:** checked every 30 seconds, day and night. Each one is deleted after its two-hour window, counted from the moment it became ready. Orders and payments stay in the database. If a recording, export or download holds the storage, the deletion waits; the site already refuses new downloads by then.

Before the daily cleanup, a verified database backup is made. Without it, or with a missing or unreadable database, nothing is deleted.

## Checking by hand

List what would be deleted, without deleting, while the arena is closed:

```sh
.venv/bin/python -m recorder.maintenance
```

The service itself runs `--scheduled --apply`. Do not start a second copy, and do not write to managed files during maintenance. Status: `systemctl status arena-maintenance`, or Operação in the admin panel.

## Concurrency

The API holds a shared lock through each response, including streamed files; the export worker holds it while it works; the recorder holds it for the whole recording window. Maintenance takes an exclusive lock without waiting, so active work is never interrupted and may postpone the cleanup. Requests that arrive during a cleanup receive HTTP 503 with `Retry-After`. A very long cleanup could delay the start of recording: the 15-minute margin is not a hard deadline. There is no emergency purge when the disk fills up. Unpaid orders follow [their own deadline](pending-payment-expiry.md).

## Damaged and empty recording sessions

Power loss, a killed process or an offline camera can leave a session with a missing, empty or truncated manifest.

- **Catalog:** only the damaged session is withheld; valid sessions of the same court remain on sale. A final row without its line terminator is ignored, finalized rows before it are kept, and no timestamp is ever guessed. While a reconnected camera has a single segment, only that segment waits for confirmation. If nothing of a court can be read because of a disk error, the API still fails instead of reporting an empty court. The admin panel shows the number of isolated sessions per court.
- **Retention:** the same seven days (48 hours for substreams), counted from the latest of session start, listed rows and file modification times. A session is only eligible when idle for more than one hour, not required by any order in that period, and made exclusively of names written by the recorder. Symlinks, unknown files and future timestamps are left for an operator. The candidate is listed as `recording_damaged` in the dry-run.

## Preview cache

When the preview budget is full, a buyer's request first removes expired previews, then those older than 24 hours, then the recent ones, least recently used first, down to 90% of the budget. Previews used in the last 15 minutes are never removed. Background warming removes expired files and, when the budget is full, those older than 24 hours; never the recent ones. A disk below its free reserve also gives up previews older than 24 hours. The budget, the free-disk reserve and the concurrency limits are unchanged, so HTTP 503 is still returned when no safe space exists.
