from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from rest_framework.test import APIClient, APITestCase

from ..models import Link
from ..utils import SHORT_CODE_SEQUENCE

User = get_user_model()

LINKS_URL = '/api/links/'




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
