
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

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
