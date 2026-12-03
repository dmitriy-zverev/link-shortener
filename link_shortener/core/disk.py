"""Refuse new Links when the data volume is nearly full.

The service never deletes a Link to reclaim space; it refuses to create new
ones once the volume reaches the refusal threshold.
"""

import logging
import shutil

from django.conf import settings

logger = logging.getLogger(__name__)


class DiskFullError(Exception):
    """The data volume is at or above the refusal threshold."""


def disk_usage_percent():
    """Report how much of the data volume's space is in use, as a percentage."""
    usage = shutil.disk_usage(settings.DATA_VOLUME)
    return usage.used / usage.total * 100


def ensure_capacity():
    """Refuse creation at the ceiling and alert above the alert threshold."""
    percent = disk_usage_percent()

    if percent >= settings.DISK_REFUSE_PERCENT:
        raise DiskFullError(
            f'disk usage {percent:.1f}% is at or above the refusal threshold',
        )

    if percent >= settings.DISK_ALERT_PERCENT:
        logger.error(
            'Disk usage on %s is %.1f%%; new Links will be refused at %s%%.',
            settings.DATA_VOLUME,
            percent,
            settings.DISK_REFUSE_PERCENT,
        )
