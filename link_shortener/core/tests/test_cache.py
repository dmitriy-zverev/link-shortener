
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from ..counting import flush_click_counts
from ..models import Link

User = get_user_model()

LINKS_URL = '/api/links/'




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
