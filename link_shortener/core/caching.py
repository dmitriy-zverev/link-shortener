"""Per-worker Short Code cache for Redirects.

The cache is Django's `LocMemCache`, so it lives inside one worker process. An
edit or delete is visible to the worker that served it immediately and to the
others within `SHORT_CODE_CACHE_TTL` seconds.
"""

from django.conf import settings
from django.core.cache import cache

REDIRECT = 'redirect'
GONE = 'gone'

_KEY_PREFIX = 'short-code:'


def _cache_key(short_code):
    return f'{_KEY_PREFIX}{short_code}'


def _ttl():
    return settings.SHORT_CODE_CACHE_TTL


def _enabled():
    # A non-positive TTL switches the cache off, matching Django's convention
    # that a zero timeout means "do not cache".
    return _ttl() > 0


async def cached_state(short_code):
    """Return ("redirect", url) or ("gone", None), or None when not cached.

    A Short Code that is not in the cache is not a cacheable miss: a Link
    created moments ago must resolve on every worker, not briefly answer 404.
    """
    if not _enabled():
        return None
    return await cache.aget(_cache_key(short_code))


async def remember_redirect(short_code, url):
    if not _enabled():
        return
    await cache.aset(_cache_key(short_code), (REDIRECT, url), _ttl())


async def remember_gone(short_code):
    if not _enabled():
        return
    await cache.aset(_cache_key(short_code), (GONE, None), _ttl())


def forget_short_code(short_code):
    """Drop the entry on this worker so its next Lookup reads the database."""
    cache.delete(_cache_key(short_code))
