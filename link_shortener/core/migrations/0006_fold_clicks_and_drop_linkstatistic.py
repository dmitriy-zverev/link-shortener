from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


FOLD_CLICK_ROWS_SQL = """
UPDATE core_link AS link
SET click_count = link.click_count + stats.total
FROM (
    SELECT link_id, COUNT(*) AS total
    FROM core_linkstatistic
    GROUP BY link_id
) AS stats
WHERE link.id = stats.link_id
"""


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0005_link_deleted_at'),
    ]

    operations = [
        # Fold before anything is dropped: Links without per-Click rows are
        # never matched, so their existing Click Count is left untouched.
        migrations.RunSQL(
            sql=FOLD_CLICK_ROWS_SQL,
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.DeleteModel(
            name='LinkStatistic',
        ),
        migrations.RenameField(
            model_name='link',
            old_name='author',
            new_name='owner',
        ),
        migrations.AlterField(
            model_name='link',
            name='owner',
            field=models.ForeignKey(
                blank=True,
                db_index=False,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='link',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name='link',
            name='url',
            field=models.TextField(),
        ),
        migrations.AlterField(
            model_name='link',
            name='short_code',
            field=models.CharField(max_length=11, unique=True),
        ),
    ]
