from django.db import migrations

SEQUENCE_NAME = 'core_link_short_code_seq'

# 62^4: the first value that encodes to five base62 characters.
FIRST_FIVE_CHARACTER_CODE = 62 ** 4


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0006_fold_clicks_and_drop_linkstatistic'),
    ]

    operations = [
        # Allocation is nextval + encode, so the sequence is the only source
        # of Short Codes and collisions cannot happen.
        migrations.RunSQL(
            sql=(
                f'CREATE SEQUENCE {SEQUENCE_NAME} '
                f'START WITH {FIRST_FIVE_CHARACTER_CODE}'
            ),
            reverse_sql=f'DROP SEQUENCE {SEQUENCE_NAME}',
        ),
    ]
