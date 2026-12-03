from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import OperationalError
from rest_framework.test import APITestCase

from ..models import Link

User = get_user_model()

LINKS_URL = '/api/links/'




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
