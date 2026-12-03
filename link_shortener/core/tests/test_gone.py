
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient, APITestCase

from ..counting import flush_click_counts
from ..models import Link

User = get_user_model()

LINKS_URL = '/api/links/'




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
