from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import OperationalError, connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient, APITestCase

from ..counting import flush_click_counts, record_click
from ..models import Link

User = get_user_model()

LINKS_URL = '/api/links/'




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
