# Rejogada

English | [Português (Brasil)](README.pt-BR.md)

**A hybrid edge–cloud sports replay platform with hardware-accelerated video processing and integrated Pix payments.**

Rejogada lets players at a four-court beach tennis venue find their matches, trim highlights, purchase clips, and download them from their phones without creating an account. Original recordings stay on the local edge server; reusable previews and purchased clips can be distributed through private cloud storage.

**Project status:** private pilot, not yet commercially launched. Cloudflare R2 and production Mercado Pago payments have been integrated. A real R$2.50 purchase using synthetic footage was completed on December 29, 2026. The operator issued a refund, which was recorded locally (`refund_state=confirmed`). New charges remain disabled pending commercial readiness.

## Key features

- Mobile-first virtual video editor with draggable trim handles, a 30-second clip started by the customer, and on-demand buffering instead of downloading an entire recording.
- Continuous recording for four courts, with a rolling 48-hour public catalog and seven-day local retention of originals, subject to unresolved orders.
- Hardware-accelerated video processing using Intel VAAPI and FFmpeg, reusable watermarked previews, and parallel export workers.
- Private Cloudflare R2 storage with a rolling 24-hour hot cache, on-demand caching of older footage for 15 minutes, and local delivery fallback. Original recordings are never uploaded to R2.
- Mercado Pago Orders API integration for Pix payments, authenticated webhooks, and reconciliation. The provider requires an email address, but no Rejogada account is required; a purchase is recovered on another device with that address and a temporary code.
- Bounded speculative exports during payment, separate export and upload queues, and download authorization only after payment confirmation.
- Matches still being recorded appear minute by minute and can be trimmed and purchased up to the last finished minute. This is not live streaming.
- Mandatory acceptance of terms and privacy policy before payment (both still preliminary; real charges stay blocked until they are approved) and a built-in support page.
- Private administrative dashboard and automated regression, browser, and load tests.

## Architecture and technology

| Layer | Technology |
| --- | --- |
| Web application | React, TypeScript, Vite |
| API and business logic | Python, FastAPI, SQLite |
| Recording and video processing | MediaMTX, FFmpeg, FFprobe, Intel VAAPI |
| Cloud media delivery | Cloudflare R2, signed URLs, Cloudflare Tunnel |
| Payments | Mercado Pago Orders API, Pix |
| Deployment and testing | Linux, systemd, Docker, pytest, Node.js tests, Playwright |

See [ARCHITECTURE.md](ARCHITECTURE.md) for the system design, processing pipelines, storage policies, and operational constraints.

## How it works

```text
Cameras -> recorder -> originals on local disk (7 days)
                          |
              30 s blocks prepared ahead of time
              (CPU decodes and filters, GPU encodes)
                          |
      FastAPI + SQLite + React            private R2
    page, Pix, bandwidth-capped video     last 24 h of blocks, purchases
                          \               /
                          customer's phone
```

- **One edge computer for four courts.** Recording outranks everything; then purchases, the block someone is waiting for, read-ahead, and background preparation.
- **Shared blocks.** Many viewers of the same moment cost one encode. Moving trim handles never generates video.
- **One bandwidth ceiling** of 28 Mbps (up to 36 while R2 is idle), with places divided per visit, leaving headroom for the page and payments.
- **Payments handled as money:** intent stored before charging, idempotency, confirmation only by querying the provider, reconciliation, and refunds.

See [ARCHITECTURE.md](ARCHITECTURE.md) (Portuguese).

## Performance

Measured on December 31, 2026 on the venue server (Intel i5-1145G7), with **synthetic** cameras, purchases, and R2:

| | Before optimization | Measured version |
| --- | ---: | ---: |
| 16 people, half the footage prepared: median time to open video | 20.4 s | 8.0 s |
| 16 people, nothing prepared: median time to open video | 21.4 s | 13.5 s |
| 16 people and 8 purchases per minute: purchase ready (p95) | 11.2 s | 12.7 s |
| Purchases delivered in that scenario | 80 of 80 | 80 of 80 |

With nothing prepared, purchases became slower (p95 from 8.7 to 13.2 s). The cause has since been fixed, but the fix has not yet been measured on the server. Full results, including negative ones: [docs/desempenho.md](docs/desempenho.md) (Portuguese) and [raw evidence](docs/benchmarks/README.md).

Physical cameras, venue internet, real phones, and a 72-hour stability test remain pending before commercial launch.

## Business and retention rules

- Recording schedule (`America/Fortaleza`): Monday–Friday, 17:00–00:00; Saturday–Sunday, 15:00–00:00. Total: 53 hours per court per week. Maintenance runs outside recording hours.
- Clip pricing: R$5 per minute, proportional to duration (30 seconds = R$2.50). A complete aligned clock hour costs R$50.
- Purchased clips are available in re-encoded original resolution or a social-media preset up to 720p, at the same price, with a discreet watermark. Previews carry a visible watermark.
- Purchased media remains available for two hours after the paid order is ready. Orders can be recovered on another device with the payment email and a temporary code.

## Local development

Requirements: Python 3.12+, uv, a Node.js version compatible with the Vite lockfile, FFmpeg and FFprobe. The boto3 SDK used by the R2 integration is installed by `uv sync`; R2 itself stays disabled by default. Do not use production credentials or customer data in tests.

```sh
uv sync --locked
uv run --locked python -m pytest -q
(cd frontend && npm ci && npm test && npm run build)
```

To install or update the server, see [docs/implantacao.md](docs/implantacao.md) (Portuguese).

## Documentation

Most detailed project documentation is currently in Brazilian Portuguese.

[Index](docs/README.md) · [Architecture](ARCHITECTURE.md) · [Install, update, roll back](docs/implantacao.md) · [Configuration](docs/configuracao.md) · [Status and pending work](docs/project-status.md) · [Agent instructions](CLAUDE.md)

Detailed documentation is in Portuguese.

## Security and deployment

Keep production secrets outside the repository in `/etc/arena-replay/`, and never commit databases or media from `storage/`. Keep the pilot behind Cloudflare Access, the administrative interface private, and new charges disabled until an explicit release decision. Refer to [SECURITY.md](SECURITY.md) for responsible disclosure.

## License

Copyright © 2026–2027 Luiz Anselmo Medeiros Lima. All rights reserved.

This repository is public as a portfolio and technical demonstration; it is not open source. Viewing and forking on GitHub follow its Terms of Service, but no general permission is given to use, modify, distribute, or commercially exploit the code. Third-party components keep their own licenses. See [LICENSE](LICENSE).
