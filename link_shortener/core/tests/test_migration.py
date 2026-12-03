
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from ..models import Link

User = get_user_model()

LINKS_URL = '/api/links/'




class FoldClickRowsMigrationTests(TransactionTestCase):
    """Historical per-Click rows become Click Count before their table is dropped."""

    before_fold = [('core', '0005_link_deleted_at')]
    after_fold = [('core', '0006_fold_clicks_and_drop_linkstatistic')]

    def setUp(self):
        cache.clear()
        self.executor = MigrationExecutor(connection)
        self.addCleanup(self._migrate_to_latest)
        self._migrate(self.before_fold)

        old_apps = self.executor.loader.project_state(self.before_fold).apps
        OldUser = old_apps.get_model('users', 'User')
        OldLink = old_apps.get_model('core', 'Link')
        OldLinkStatistic = old_apps.get_model('core', 'LinkStatistic')

        owner = OldUser.objects.create(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        self.folded_link = OldLink.objects.create(
            url='https://example.com/folded',
            short_code='x7Kp2',
            author=owner,
            click_count=7,
        )
        for _ in range(3):
            OldLinkStatistic.objects.create(
                link=self.folded_link,
                user=owner,
            )
        OldLink.objects.create(
            url='https://example.com/countonly',
            short_code='count1',
            author=owner,
            click_count=5,
        )
        OldLink.objects.create(
            url='https://example.com/nevercounted',
            short_code='zero1',
            author=owner,
        )

    def _migrate(self, targets):
        self.executor.loader.build_graph()
        self.executor.migrate(targets)

    def _migrate_to_latest(self):
        self._migrate(self.executor.loader.graph.leaf_nodes())

    def test_per_click_rows_are_added_to_the_click_count(self):
        self._migrate(self.after_fold)

        link = Link.objects.get(short_code='x7Kp2')

        self.assertEqual(link.click_count, 10)

    def test_links_without_per_click_rows_keep_their_count(self):
        self._migrate(self.after_fold)

        self.assertEqual(
            Link.objects.get(short_code='count1').click_count,
            5,
        )
        self.assertEqual(
            Link.objects.get(short_code='zero1').click_count,
            0,
        )

    def test_the_per_click_table_is_gone(self):
        self._migrate(self.after_fold)

        self.assertNotIn(
            'core_linkstatistic',
            connection.introspection.table_names(),
        )

    def test_a_link_without_an_owner_survives(self):
        self._migrate(self.after_fold)

        link = Link.objects.create(
            url='https://example.com/legacy',
            short_code='legacy1',
            owner=None,
        )

        self.assertIsNone(Link.objects.get(pk=link.pk).owner)

    def test_the_redirect_still_answers_302(self):
        self._migrate(self.after_fold)

        response = self.client.get('/x7Kp2')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], 'https://example.com/folded')
