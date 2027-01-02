"""Public links of this installation, read from its configuration. Absent means not shown."""
import logging
import os
import re

LOG = logging.getLogger(__name__)
PROFILE = re.compile(r'https://(?:www\.)?instagram\.com/[A-Za-z0-9._]{1,30}/?')
VIDEO = re.compile(r'https://(?:www\.)?instagram\.com/(?:[A-Za-z0-9._]{1,30}/)?(?:p|reel|tv)/[A-Za-z0-9_-]{5,40}/?')


def public_links():
    def link(name, shape):
        value = os.getenv(name, '').strip()
        if value and not shape.fullmatch(value):
            LOG.error('%s is not a valid Instagram address; the link is not shown', name)
            return None
        return value or None
    return {'instagram': link('ARENA_INSTAGRAM_URL', PROFILE), 'tutorial_video': link('ARENA_TUTORIAL_VIDEO_URL', VIDEO)}
