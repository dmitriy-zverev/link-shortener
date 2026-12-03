from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import OperationalError, connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient, APITestCase

from .counting import flush_click_counts, record_click
from .models import Link
from .utils import (
    SHORT_CODE_SEQUENCE,
    encode_short_code, )

User = get_user_model()

LINKS_URL = '/api/links/'


class LinkAPITests(APITestCase):
    """The Link API lives at /api/links/ and answers in JSON."""

    def setUp(self):
        self.member = self._create_user('member@example.com')
        self.other = self._create_user('other@example.com')
        self.staff = self._create_user('staff@example.com', is_staff=True)

    def _create_user(self, email, **extra):
        return User.objects.create_user(
            username=email.split('@')[0],
            email=email,
            password='correct horse battery staple',
            first_name='Test',
            last_name='User',
            **extra,
        )

    def _client_for(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def _create_link(self, client, url='https://example.com/campaign'):
        response = client.post(LINKS_URL, {'url': url}, format='json')
        self.assertEqual(response.status_code, 201)
        return response.json()

    def test_member_creates_a_link(self):
        client = self._client_for(self.member)

        response = client.post(
            LINKS_URL,
            {'url': 'https://example.com/campaign'},
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertTrue(body['short_code'])
        self.assertEqual(body['url'], 'https://example.com/campaign')

    def test_member_lists_only_their_links(self):
        self._create_link(
            self._client_for(self.member),
            'https://example.com/member',
        )
        self._create_link(
            self._client_for(self.other),
            'https://example.com/other',
        )

        response = self._client_for(self.member).get(LINKS_URL)

        self.assertEqual(response.status_code, 200)
        urls = [link['url'] for link in response.json()['results']]
        self.assertEqual(urls, ['https://example.com/member'])

    def test_staff_lists_every_link(self):
        self._create_link(
            self._client_for(self.member),
            'https://example.com/member',
        )
        self._create_link(
            self._client_for(self.other),
            'https://example.com/other',
        )

        response = self._client_for(self.staff).get(LINKS_URL)

        self.assertEqual(response.status_code, 200)
        urls = sorted(link['url'] for link in response.json()['results'])
        self.assertEqual(
            urls,
            ['https://example.com/member', 'https://example.com/other'],
        )

    def test_member_reads_one_link_as_json(self):
        link = self._create_link(self._client_for(self.member))

        response = self._client_for(self.member).get(
            f'{LINKS_URL}{link["short_code"]}/',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json')
        body = response.json()
        self.assertEqual(body['short_code'], link['short_code'])
        self.assertEqual(body['url'], 'https://example.com/campaign')

    def test_member_deletes_their_link(self):
        client = self._client_for(self.member)
        link = self._create_link(client)

        response = client.delete(f'{LINKS_URL}{link["short_code"]}/')

        self.assertEqual(response.status_code, 204)
        self.assertEqual(
            client.get(f'{LINKS_URL}{link["short_code"]}/').status_code,
            200,
        )

    def test_former_link_paths_are_gone(self):
        link = self._create_link(self._client_for(self.member))
        code = link['short_code']
        client = self._client_for(self.member)

        for path in ('/s/', f'/s/{code}/', f'/s/{code}/details/'):
            with self.subTest(path=path):
                self.assertEqual(client.get(path).status_code, 404)

    def test_token_authentication_on_the_new_api(self):
        client = APIClient()
        login = client.post(
            '/auth/token/login/',
            {
                'email': self.member.email,
                'password': 'correct horse battery staple',
            },
            format='json',
        )
        self.assertEqual(login.status_code, 200)

        client.credentials(
            HTTP_AUTHORIZATION=f'Token {login.json()["auth_token"]}',
        )

        response = client.post(
            LINKS_URL,
            {'url': 'https://example.com/token'},
            format='json',
        )

        self.assertEqual(response.status_code, 201)

    def test_session_authentication_on_the_new_api(self):
        client = APIClient()
        self.assertTrue(
            client.login(
                email=self.member.email,
                password='correct horse battery staple',
            ),
        )

        self.assertEqual(client.get(LINKS_URL).status_code, 200)


class ShortCodeAllocationTests(APITestCase):
    """A new Link gets a five-character base62 Short Code from the sequence."""

    def setUp(self):
        self.member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.member)

    def _create_link(self, url='https://example.com/campaign'):
        response = self.client.post(LINKS_URL, {'url': url}, format='json')
        self.assertEqual(response.status_code, 201)
        return response.json()

    def test_a_new_code_is_five_characters(self):
        self.assertEqual(len(self._create_link()['short_code']), 5)

    def test_a_new_code_is_base62_only(self):
        code = self._create_link()['short_code']

        self.assertRegex(code, r'^[0-9A-Za-z]{5}$')

    def test_two_links_get_different_codes(self):
        first = self._create_link('https://example.com/first')['short_code']
        second = self._create_link('https://example.com/second')['short_code']

        self.assertNotEqual(first, second)

    def test_encoding_sixty_two_to_the_fifth_is_six_characters(self):
        self.assertEqual(encode_short_code(62 ** 5), '100000')
        self.assertEqual(len(encode_short_code(62 ** 5)), 6)


class LinkURLValidationTests(APITestCase):
    """Creation accepts http and https only."""

    def setUp(self):
        self.member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.member)

    def test_javascript_url_is_rejected(self):
        response = self.client.post(
            LINKS_URL,
            {'url': 'javascript:alert(1)'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_data_url_is_rejected(self):
        response = self.client.post(
            LINKS_URL,
            {'url': 'data:text/html,hello'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_file_url_is_rejected(self):
        response = self.client.post(
            LINKS_URL,
            {'url': 'file:///etc/passwd'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_scheme_less_url_is_rejected(self):
        response = self.client.post(
            LINKS_URL,
            {'url': 'example.com/campaign'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_http_and_https_urls_are_accepted(self):
        for url in ('http://example.com/a', 'https://example.com/b'):
            with self.subTest(url=url):
                response = self.client.post(
                    LINKS_URL,
                    {'url': url},
                    format='json',
                )
                self.assertEqual(response.status_code, 201)


class ReservedShortCodeTests(TransactionTestCase):
    """The allocator skips a sequence value that spells a real path."""

    ADMIN_VALUE = 541430177

    def test_a_reserved_word_is_never_allocated(self):
        self.assertEqual(encode_short_code(self.ADMIN_VALUE), 'admin')
        with connection.cursor() as cursor:
            cursor.execute(
                'SELECT setval(%s, %s, false)',
                [SHORT_CODE_SEQUENCE, self.ADMIN_VALUE],
            )

        member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        client = APIClient()
        client.force_authenticate(user=member)

        response = client.post(
            LINKS_URL,
            {'url': 'https://example.com/campaign'},
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        code = response.json()['short_code']
        self.assertEqual(len(code), 5)
        self.assertNotEqual(code, 'admin')


class ShortLinkRedirectTests(APITestCase):
    """A Short Link is a plain GET at the root: it sends the browser to the long URL."""

    def setUp(self):
        cache.clear()
        self.member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        self.link = Link.objects.create(
            url='https://example.com/campaign',
            short_code='x7Kp2',
            owner=self.member,
        )

    def test_short_link_redirects_to_the_long_url(self):
        response = self.client.get('/x7Kp2')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], 'https://example.com/campaign')

    def test_short_link_is_never_cached(self):
        response = self.client.get('/x7Kp2')

        self.assertEqual(response['Cache-Control'], 'private, no-store')

    def test_unknown_short_code_is_not_found(self):
        response = self.client.get('/not-a-link')

        self.assertEqual(response.status_code, 404)

    def test_legacy_eleven_character_code_still_redirects(self):
        """Codes created before this change are 11 characters and may contain - or _."""
        Link.objects.create(
            url='https://example.com/legacy',
            short_code='Ab-cd_efGH1',
            owner=self.member,
        )

        response = self.client.get('/Ab-cd_efGH1')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], 'https://example.com/legacy')

    def test_code_longer_than_eleven_characters_is_not_found(self):
        response = self.client.get('/Ab-cd_efGH12')

        self.assertEqual(response.status_code, 404)

    def test_reserved_paths_are_not_shadowed_by_a_colliding_link(self):
        """A Link whose code spells a real path must never capture that path."""
        for reserved in ('api', 'admin', 'media'):
            Link.objects.create(
                url='https://example.com/hijacked',
                short_code=reserved,
                owner=self.member,
            )

        api_root = self.client.get('/api/')
        admin_index = self.client.get('/admin/')
        media_index = self.client.get('/media/')

        hijacked = 'https://example.com/hijacked'
        for response in (api_root, admin_index, media_index):
            self.assertNotEqual(response.get('Location'), hijacked)


class LinkDeletionTests(APITestCase):
    """A deleted Link answers 410, stops counting, and keeps its Click Count."""

    def setUp(self):
        cache.clear()
        flush_click_counts()
        self.member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        self.other = User.objects.create_user(
            username='other',
            email='other@example.com',
            password='correct horse battery staple',
        )
        self.staff = User.objects.create_user(
            username='staff',
            email='staff@example.com',
            password='correct horse battery staple',
            is_staff=True,
        )
        self.links = Link.objects.create(
            url='https://example.com/campaign',
            short_code='x7Kp2',
            owner=self.member,
        )
        self.api = APIClient()
        self.api.force_authenticate(user=self.member)

    def _delete_as(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client.delete(f'{LINKS_URL}x7Kp2/')

    def _read_link(self, user=None):
        client = APIClient()
        client.force_authenticate(user=user or self.member)
        return client.get(f'{LINKS_URL}x7Kp2/')

    def test_owner_deletes_and_the_short_code_answers_gone(self):
        self.assertEqual(self._delete_as(self.member).status_code, 204)

        response = self.client.get('/x7Kp2')

        self.assertEqual(response.status_code, 410)

    def test_staff_may_delete_a_link(self):
        self.assertEqual(self._delete_as(self.staff).status_code, 204)

        self.assertEqual(self.client.get('/x7Kp2').status_code, 410)

    def test_non_owner_cannot_delete_a_link(self):
        response = self._delete_as(self.other)

        self.assertIn(response.status_code, (403, 404))
        self.assertEqual(self.client.get('/x7Kp2').status_code, 302)

    def test_gone_does_not_count_a_click(self):
        for _ in range(2):
            self.assertEqual(self.client.get('/x7Kp2').status_code, 302)
        self.assertEqual(flush_click_counts(), 2)

        self.assertEqual(self._delete_as(self.member).status_code, 204)
        for _ in range(3):
            self.assertEqual(self.client.get('/x7Kp2').status_code, 410)

        self.assertEqual(flush_click_counts(), 0)
        self.assertEqual(self._read_link().json()['click_count'], 2)

    def test_click_count_is_still_readable_after_deletion(self):
        for _ in range(3):
            self.client.get('/x7Kp2')
        flush_click_counts()

        self.assertEqual(self._delete_as(self.member).status_code, 204)

        response = self._read_link()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['click_count'], 3)

    def test_never_existing_code_is_still_not_found(self):
        self.assertEqual(self._delete_as(self.member).status_code, 204)

        self.assertEqual(self.client.get('/x7Kp2').status_code, 410)
        self.assertEqual(self.client.get('/noSuch1').status_code, 404)

    def test_deleted_links_are_not_listed(self):
        self.assertEqual(self._delete_as(self.member).status_code, 204)

        response = self.api.get(LINKS_URL)

        self.assertEqual(response.status_code, 200)
        codes = [link['short_code'] for link in response.json()['results']]
        self.assertNotIn('x7Kp2', codes)


class ClickCountingHTTPTests(APITestCase):
    """A Click is visible as a Click Count through the API."""

    def setUp(self):
        cache.clear()
        flush_click_counts()
        self.member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        self.api = APIClient()
        self.api.force_authenticate(user=self.member)

    def _read_count(self, code):
        response = self.api.get(f'{LINKS_URL}{code}/')
        self.assertEqual(response.status_code, 200)
        return response.json()['click_count']

    def test_create_follow_and_read_back_one_click(self):
        created = self.api.post(
            LINKS_URL,
            {'url': 'https://example.com/campaign'},
            format='json',
        ).json()
        code = created['short_code']

        followed = self.client.get(f'/{code}')

        self.assertEqual(followed.status_code, 302)
        self.assertEqual(flush_click_counts(), 1)
        self.assertEqual(self._read_count(code), 1)

    def test_n_requests_raise_the_count_by_n(self):
        Link.objects.create(
            url='https://example.com/campaign',
            short_code='x7Kp2',
            owner=self.member,
        )

        for _ in range(5):
            self.assertEqual(self.client.get('/x7Kp2').status_code, 302)

        self.assertEqual(flush_click_counts(), 5)
        self.assertEqual(self._read_count('x7Kp2'), 5)

    def test_unknown_short_code_does_not_count(self):
        Link.objects.create(
            url='https://example.com/campaign',
            short_code='x7Kp2',
            owner=self.member,
        )

        self.assertEqual(self.client.get('/noSuch1').status_code, 404)

        self.assertEqual(flush_click_counts(), 0)
        self.assertEqual(self._read_count('x7Kp2'), 0)


class ClickCountFlushTests(APITestCase):
    """The flush callable applies the in-memory buffer to the database."""

    def setUp(self):
        cache.clear()
        flush_click_counts()
        self.member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        self.link = Link.objects.create(
            url='https://example.com/campaign',
            short_code='flush1',
            owner=self.member,
        )
        self.api = APIClient()
        self.api.force_authenticate(user=self.member)

    def _read_count(self, code='flush1'):
        response = self.api.get(f'{LINKS_URL}{code}/')
        self.assertEqual(response.status_code, 200)
        return response.json()['click_count']

    def test_flush_applies_buffered_counts_once(self):
        record_click('flush1')
        record_click('flush1')
        record_click('flush1')

        self.assertEqual(flush_click_counts(), 3)
        self.assertEqual(self._read_count(), 3)
        self.assertEqual(flush_click_counts(), 0)
        self.assertEqual(self._read_count(), 3)

    def test_flush_applies_every_pending_code(self):
        Link.objects.create(
            url='https://example.com/other',
            short_code='flush2',
            owner=self.member,
        )
        record_click('flush1')
        record_click('flush2')
        record_click('flush2')

        self.assertEqual(flush_click_counts(), 3)
        self.assertEqual(self._read_count('flush1'), 1)
        self.assertEqual(self._read_count('flush2'), 2)

    def test_failed_flush_keeps_the_buffer_for_an_exact_retry(self):
        record_click('flush1')
        record_click('flush1')

        with mock.patch(
            'core.counting.connection.cursor',
            side_effect=OperationalError('database is unavailable'),
        ):
            with self.assertRaises(OperationalError):
                flush_click_counts()

        self.assertEqual(self._read_count(), 0)

        self.assertEqual(flush_click_counts(), 2)
        self.assertEqual(self._read_count(), 2)
        self.assertEqual(flush_click_counts(), 0)

    def test_empty_buffer_issues_no_query(self):
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(flush_click_counts(), 0)

        self.assertEqual(len(queries), 0)


class DiskCeilingTests(APITestCase):
    """A full volume refuses new Links and leaves everything else working."""

    def setUp(self):
        self.member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        self.api = APIClient()
        self.api.force_authenticate(user=self.member)
        self.link = Link.objects.create(
            url='https://example.com/campaign',
            short_code='x7Kp2',
            owner=self.member,
        )

    def _usage(self, percent):
        return mock.patch(
            'core.disk.disk_usage_percent',
            return_value=percent,
        )

    def test_creation_returns_507_at_ninety_nine_percent(self):
        with self._usage(99.0):
            response = self.api.post(
                LINKS_URL,
                {'url': 'https://example.com/new'},
                format='json',
            )

        self.assertEqual(response.status_code, 507)
        self.assertFalse(
            Link.objects.filter(url='https://example.com/new').exists(),
        )

    def test_refused_creation_does_not_burn_a_sequence_value(self):
        with connection.cursor() as cursor:
            cursor.execute(f'SELECT last_value FROM {SHORT_CODE_SEQUENCE}')
            before = cursor.fetchone()[0]

        with self._usage(99.0):
            self.assertEqual(
                self.api.post(
                    LINKS_URL,
                    {'url': 'https://example.com/new'},
                    format='json',
                ).status_code,
                507,
            )

        with connection.cursor() as cursor:
            cursor.execute(f'SELECT last_value FROM {SHORT_CODE_SEQUENCE}')
            after = cursor.fetchone()[0]

        self.assertEqual(before, after)

    def test_redirect_and_reads_work_at_ninety_nine_percent(self):
        with self._usage(99.0):
            redirect = self.client.get('/x7Kp2')
            listing = self.api.get(LINKS_URL)
            detail = self.api.get(f'{LINKS_URL}x7Kp2/')

        self.assertEqual(redirect.status_code, 302)
        self.assertEqual(redirect['Location'], self.link.url)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(detail.status_code, 200)

    def test_creation_succeeds_and_alerts_at_ninety_percent(self):
        with self._usage(90.0):
            with self.assertLogs('core.disk', level='ERROR') as logs:
                response = self.api.post(
                    LINKS_URL,
                    {'url': 'https://example.com/alert'},
                    format='json',
                )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(logs.records), 1)

    def test_no_alert_below_ninety_percent(self):
        with self._usage(89.9):
            with self.assertNoLogs('core.disk', level='ERROR'):
                response = self.api.post(
                    LINKS_URL,
                    {'url': 'https://example.com/quiet'},
                    format='json',
                )

        self.assertEqual(response.status_code, 201)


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


class RedirectCacheTests(APITestCase):
    """A Redirect is answered from the worker's in-process cache."""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        flush_click_counts()
        self.member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        self.api = APIClient()
        self.api.force_authenticate(user=self.member)
        self.link = Link.objects.create(
            url='https://example.com/campaign',
            short_code='cache1',
            owner=self.member,
        )

    def test_a_cached_redirect_outlives_its_row_until_the_ttl_expires(self):
        self.assertEqual(self.client.get('/cache1').status_code, 302)

        Link.objects.filter(short_code='cache1').delete()

        still_cached = self.client.get('/cache1')

        self.assertEqual(still_cached.status_code, 302)
        self.assertEqual(
            still_cached['Location'],
            'https://example.com/campaign',
        )

        with override_settings(SHORT_CODE_CACHE_TTL=0):
            self.assertEqual(self.client.get('/cache1').status_code, 404)

    def test_a_miss_is_not_cached(self):
        self.assertEqual(self.client.get('/fresh1').status_code, 404)

        Link.objects.create(
            url='https://example.com/fresh',
            short_code='fresh1',
            owner=self.member,
        )

        response = self.client.get('/fresh1')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], 'https://example.com/fresh')

    def test_an_update_changes_the_redirect_on_the_serving_worker(self):
        self.assertEqual(
            self.client.get('/cache1')['Location'],
            'https://example.com/campaign',
        )

        response = self.api.patch(
            f'{LINKS_URL}cache1/',
            {'url': 'https://example.com/updated'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.client.get('/cache1')['Location'],
            'https://example.com/updated',
        )

    def test_a_delete_answers_gone_on_the_serving_worker(self):
        self.assertEqual(self.client.get('/cache1').status_code, 302)

        response = self.api.delete(f'{LINKS_URL}cache1/')

        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.client.get('/cache1').status_code, 410)

    def test_a_cached_redirect_still_records_a_click(self):
        for _ in range(3):
            self.assertEqual(self.client.get('/cache1').status_code, 302)

        self.assertEqual(flush_click_counts(), 3)


class HealthEndpointTests(APITestCase):
    """/health/ answers 200 only while PostgreSQL answers."""

    def test_health_is_ok_when_the_database_answers(self):
        self.assertEqual(self.client.get('/health/').status_code, 200)

    def test_health_is_unavailable_when_the_database_fails(self):
        with mock.patch(
            'core.views._database_answers',
            side_effect=OperationalError('database is unavailable'),
        ):
            response = self.client.get('/health/')

        self.assertEqual(response.status_code, 503)

    def test_a_short_code_cannot_shadow_health(self):
        Link.objects.create(
            url='https://example.com/hijacked',
            short_code='health',
        )

        for path in ('/health/', '/health'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotEqual(
                    response.get('Location'),
                    'https://example.com/hijacked',
                )


class RedirectMethodTests(APITestCase):
    """A Click is a browser GET; other methods must not count or redirect."""

    def setUp(self):
        cache.clear()
        self.member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password='correct horse battery staple',
        )
        self.link = Link.objects.create(
            url='https://example.com/campaign',
            short_code='m3thd',
            owner=self.member,
        )

    def test_head_request_is_not_a_click(self):
        response = self.client.head('/m3thd')

        self.assertEqual(response.status_code, 405)
        self.link.refresh_from_db()
        self.assertEqual(self.link.click_count, 0)

    def test_post_request_is_not_a_click(self):
        response = self.client.post('/m3thd')

        self.assertEqual(response.status_code, 405)
        self.link.refresh_from_db()
        self.assertEqual(self.link.click_count, 0)
