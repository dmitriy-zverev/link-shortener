import logging
import sys
import threading
import time

from django.db import connection, transaction

from .models import Link

logger = logging.getLogger(__name__)

FLUSH_INTERVAL_SECONDS = 1.0

_pending = {}
_buffer_lock = threading.Lock()
_flush_lock = threading.Lock()
_flusher_started = False


def record_click(short_code):
    """Remember one Click for a Short Code until the next flush."""
    with _buffer_lock:
        _pending[short_code] = _pending.get(short_code, 0) + 1


def flush_click_counts():
    """Apply every buffered Click Count in one statement and return the total.

    The buffer is cleared only after the statement commits, so a failed flush
    leaves the pending counts intact and a retry applies each of them once.
    """
    with _flush_lock:
        with _buffer_lock:
            if not _pending:
                return 0
            batch = dict(_pending)

        table = connection.ops.quote_name(Link._meta.db_table)
        short_code_column = connection.ops.quote_name(
            Link._meta.get_field('short_code').column,
        )
        click_count_column = connection.ops.quote_name(
            Link._meta.get_field('click_count').column,
        )

        rows = ', '.join('(%s, %s)' for _ in batch)
        parameters = []
        for short_code, delta in batch.items():
            parameters.extend([short_code, delta])

        sql = (
            f'UPDATE {table} '
            f'SET {click_count_column} = {click_count_column} + pending.delta '
            f'FROM (VALUES {rows}) AS pending(short_code, delta) '
            f'WHERE {table}.{short_code_column} = pending.short_code'
        )

        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql, parameters)

        with _buffer_lock:
            for short_code, delta in batch.items():
                remaining = _pending.get(short_code, 0) - delta
                if remaining:
                    _pending[short_code] = remaining
                else:
                    _pending.pop(short_code, None)

        return sum(batch.values())


def start_click_flusher():
    """Start the daemon that applies pending Click Counts once a second."""
    global _flusher_started
    if _flusher_started or 'test' in sys.argv:
        return
    _flusher_started = True
    thread = threading.Thread(
        target=_flush_loop,
        name='click-count-flusher',
        daemon=True,
    )
    thread.start()


def _flush_loop():
    while True:
        time.sleep(FLUSH_INTERVAL_SECONDS)
        try:
            flush_click_counts()
        except Exception:
            logger.exception(
                'Click Count flush failed; buffered counts kept for retry',
            )
            connection.close()
