"""The one rule for what a Link may point at.

The API and the UI both validate against this function, so the two surfaces
cannot drift apart.
"""

from urllib.parse import urlparse

from django.core.exceptions import ValidationError

MESSAGE = 'Only http and https URLs are accepted.'


def validate_http_url(value):
    """Accept an absolute http(s) URL with a host, and nothing else."""
    parsed = urlparse(value)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise ValidationError(MESSAGE)
    return value
