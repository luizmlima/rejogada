# Reusable preview pages — package 5

Long explicitly selected clips are partitioned at absolute clock boundaries
(00 and 30 seconds), keeping the exact start and end. Selections of up to 30
seconds and the initial browsing preview retain their exact requested ranges.
Subsequent browsing pages align with the same clock. No background prefetch is
introduced: the next page is requested only at natural playback completion.

This makes identical interior pages shareable between browsing and cart users.
The existing MP4 playback path, watermark, file UUIDs, no-store response policy,
48-hour local TTL, recording retention and media delivery limits remain unchanged.
This is not HLS and does not introduce a cloud backend or shared CDN cache.

The optional local reuse index is `storage/previews/reuse.sqlite3`. It holds
only fingerprints, opaque file IDs and timestamps; cache entries are bounded
and expired entries are pruned when a new one is recorded. Fingerprints include
source file identity and preview encoding settings. Restarting the API does not
extend a file's TTL. A missing/corrupt index or a missing/expired media file
falls back to normal on-demand generation. No credentials or order records
are stored in the index. The current cache budget is not increased.

Future cloud support should use a separately configured, private media store,
short-lived authorization, a deletion worker and an explicit cost/traffic
budget; do not send raw recordings or rely on the public Cloudflare Tunnel
for commercial video distribution. Seven hours of low-resolution content is a
candidate retention window, not a configured policy in this package.
