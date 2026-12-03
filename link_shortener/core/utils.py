from django.db import connection

BASE62_ALPHABET = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
SHORT_CODE_SEQUENCE = 'core_link_short_code_seq'
RESERVED_SHORT_CODES = frozenset(
    {
        # Five characters or fewer, so a sequential code can actually spell
        # them: real paths first, then every prefix djoser mounts at the root.
        'api', 'admin', 'health', 'static', 'media', 'ui',
        'users', 'auth', 'token', 'login', 'logout', 'register',
        'activate', 'reset', 'password', 'user', 's',
    },
)


def encode_short_code(value):
    """Encode a non-negative integer as base62, with no padding."""
    digits = []
    while True:
        value, remainder = divmod(value, len(BASE62_ALPHABET))
        digits.append(BASE62_ALPHABET[remainder])
        if value == 0:
            break
    return ''.join(reversed(digits))


def next_short_code():
    """Take the next Short Code from the sequence without touching Links."""
    with connection.cursor() as cursor:
        while True:
            cursor.execute('SELECT nextval(%s)', [SHORT_CODE_SEQUENCE])
            code = encode_short_code(cursor.fetchone()[0])
            if code not in RESERVED_SHORT_CODES:
                return code
