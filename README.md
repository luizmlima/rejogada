# Rejogada

English | [Português (Brasil)](README.pt-BR.md)

**A hybrid edge–cloud sports replay platform with hardware-accelerated video processing and integrated Pix payments.**

Rejogada lets players at a four-court beach tennis venue find their matches, trim highlights, purchase clips, and download them from their phones without creating an account. Original recordings stay on the local edge server; reusable previews and purchased clips can be distributed through private cloud storage.

**Project status:** private pilot, not yet commercially launched. Cloudflare R2 and production Mercado Pago payments have been integrated. A real R$2.50 purchase using synthetic footage was completed on December 29, 2026. The operator issued a refund, which was recorded locally (`refund_state=confirmed`). New charges remain disabled pending commercial readiness.

## Key features

- Mobile-first virtual video editor with draggable trim handles, an initial 30-second selection, and on-demand buffering instead of downloading an entire recording.
- Continuous recording for four courts, with a rolling 48-hour public catalog and seven-day local retention of originals, subject to unresolved orders.
- Hardware-accelerated video processing using Intel VAAPI and FFmpeg, reusable watermarked previews, and parallel export workers.
- Private Cloudflare R2 storage with a rolling 24-hour hot cache, on-demand caching of older footage for 15 minutes, and local delivery fallback. Original recordings are never uploaded to R2.
- Mercado Pago Orders API integration for Pix payments, authenticated webhooks, reconciliation, and private order recovery links or codes. The provider requires an email address, but no Rejogada account is required.
- Bounded speculative exports during payment, separate export and upload queues, and download authorization only after payment confirmation.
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

## Validation and performance

The reviewed December 2026 baseline passed **609 automated tests** (481 Python and 128 JavaScript). End-to-end scenarios were also exercised with real R2 storage and simulated payments. A separate controlled purchase and refund used real Pix payments.

In synthetic load tests, a corrected configuration served 16 concurrent clients with four concurrent purchases without definitive errors. Subsequent queue optimizations reduced mean post-payment readiness from 39.83 seconds to 3.03 seconds, but the latest run still recorded three HTTP 503 preview failures and relied on local delivery for initial purchase downloads. The latter run is not a full performance pass. These are synthetic measurements, not guarantees of commercial capacity.

Raw selected benchmark evidence, including regressions, is available in [docs/benchmarks/](docs/benchmarks/README.md). See the [validation report](docs/homologacao-2026-12-29.md) for methodology and limitations.

Physical camera calibration, venue network measurements, real-device testing, and a 72-hour stability test remain pending before commercial launch.

## Business and retention rules

- Recording schedule (`America/Fortaleza`): Monday–Friday, 17:00–00:00; Saturday–Sunday, 15:00–00:00. Total: 53 hours per court per week. Maintenance runs outside recording hours.
- Clip pricing: R$5 per minute, proportional to duration (30 seconds = R$2.50). A complete aligned clock hour costs R$50.
- Purchased clips are available in re-encoded original resolution or a social-media preset up to 720p, at the same price, with a discreet watermark. Previews carry a visible watermark.
- Purchased media remains available for two hours after the paid order is ready. Orders can be recovered through a private link or code.

## Local development

Requirements: Python 3.12+, uv, a Node.js version compatible with the Vite lockfile, FFmpeg and FFprobe. The boto3 SDK used by the R2 integration is installed by `uv sync`; R2 itself stays disabled by default. Do not use production credentials or customer data in tests.

```sh
uv sync --locked
uv run --locked python -m pytest -q
(cd frontend && npm ci && npm test && npm run build)
```

On an already configured edge server, use `.venv/bin/python -m pytest -q` and preserve the existing environment. `uv sync` may remove optional SDKs installed outside the lockfile; see [R2 setup](docs/r2-piloto.md) before updating server dependencies.

## Documentation

Most detailed project documentation is currently in Brazilian Portuguese.

- [Architecture](ARCHITECTURE.md)
- [Security and responsible disclosure](SECURITY.md) · [Public repository guidelines](docs/publication.md)
- [Coding agent instructions](CLAUDE.md)
- [Project status and pending work](docs/project-status.md) · [Release checklist](docs/site-release.md)
- [Validation report](docs/homologacao-2026-12-29.md) · [Selected benchmark evidence](docs/benchmarks/README.md)
- [Production Pix integration](docs/pix-producao.md) · [R2 setup](docs/r2-piloto.md) · [Queue optimization](docs/otimizacao-fila-final.md)

Earlier documents are historical records. For current rules and status, the README, architecture, agent instructions, project status, and release checklist take precedence.

## Security and deployment

Keep production secrets outside the repository in `/etc/arena-replay/`, and never commit databases or media from `storage/`. Keep the pilot behind Cloudflare Access, the administrative interface private, and new charges disabled until an explicit release decision. Refer to [SECURITY.md](SECURITY.md) for responsible disclosure.
