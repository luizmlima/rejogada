"""Loopback-only pilot UI and API; never serve the storage tree."""
from pathlib import Path
import os
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from backend.main import create_app
from backend.r2_cache import Config
from backend.pix_live import environment as pix_environment


def create_pilot_app(dist: Path = Path('frontend/dist'), storage: Path = Path('storage'),
                     *, test_payments: bool | None = None, pix_provider=None, pix_webhook_secret: str | None = None, legal=None):
    dist = dist.resolve(strict=True)
    index = dist / 'index.html'
    if not index.is_file() or index.is_symlink():
        raise RuntimeError('Build the frontend before starting the pilot site.')
    if pix_provider is None and test_payments is None:
        pix_provider, pix_webhook_secret = pix_environment()
    cfg = Config.environment()
    cloud_origin = ' '+cfg.endpoint if cfg else ''
    app = create_app(storage, test_payments=test_payments, pix_provider=pix_provider, pix_webhook_secret=pix_webhook_secret, recording_window_hours=48,
                     trust_cloudflare=os.getenv('ARENA_TRUST_CLOUDFLARE') == '1', catalog_cache_seconds=5, expose_docs=False, legal=legal)
    app.mount('/assets', StaticFiles(directory=dist/'assets', follow_symlink=False), name='assets')

    @app.get('/atendimento', include_in_schema=False)
    @app.get('/', include_in_schema=False)
    def site():
        return FileResponse(index, media_type='text/html', headers={
            'Cache-Control': 'no-store',
            'Content-Security-Policy': f"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:{cloud_origin}; connect-src 'self'{cloud_origin}; font-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; object-src 'none'",
            'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
        })

    return app
