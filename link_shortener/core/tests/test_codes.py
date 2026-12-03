
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase
from rest_framework.test import APIClient, APITestCase

from ..utils import SHORT_CODE_SEQUENCE, encode_short_code

User = get_user_model()

LINKS_URL = '/api/links/'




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
