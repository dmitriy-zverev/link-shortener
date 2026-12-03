"""The server-rendered UI: sign in, create, list, retire."""

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from ..models import Link

User = get_user_model()

PASSWORD = 'correct horse battery staple'


class UiTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.member = User.objects.create_user(
            username='member',
            email='member@example.com',
            password=PASSWORD,
        )
        self.other = User.objects.create_user(
            username='other',
            email='other@example.com',
            password=PASSWORD,
        )

    def sign_in(self, user=None):
        user = user or self.member
        self.assertTrue(
            self.client.login(username=user.email, password=PASSWORD),
        )


class AnonymousUiTests(UiTestCase):
    def test_dashboard_requires_signing_in(self):
        response = self.client.get('/ui/')

        self.assertRedirects(response, '/ui/login/?next=/ui/')

    def test_login_page_renders(self):
        response = self.client.get('/ui/login/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sign in')

    def test_retire_requires_signing_in(self):
        link = Link.objects.create(
            url='https://example.com/a', short_code='10000',
            owner=self.member,
        )

        response = self.client.post(f'/ui/{link.short_code}/retire/')

        self.assertEqual(response.status_code, 302)
        self.assertIn('/ui/login/', response['Location'])
        link.refresh_from_db()
        self.assertIsNone(link.deleted_at)


class RegisterTests(UiTestCase):
    def test_register_creates_an_account_and_signs_in(self):
        response = self.client.post('/ui/register/', {
            'email': 'New.Person@Example.com',
            'password': PASSWORD,
        })

        self.assertRedirects(response, '/ui/')
        user = User.objects.get(email='new.person@example.com')
        self.assertEqual(user.username, 'new.person')
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(
            int(self.client.session['_auth_user_id']), user.pk,
        )

    def test_register_rejects_a_duplicate_email(self):
        response = self.client.post('/ui/register/', {
            'email': 'member@example.com',
            'password': PASSWORD,
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already exists')
        self.assertEqual(User.objects.count(), 2)

    def test_register_rejects_a_weak_password(self):
        response = self.client.post('/ui/register/', {
            'email': 'weak@example.com',
            'password': '12345678',
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email='weak@example.com').exists())

    def test_register_derives_a_unique_username(self):
        User.objects.create_user(
            username='clash', email='clash@elsewhere.test', password=PASSWORD,
        )

        self.client.post('/ui/register/', {
            'email': 'clash@example.com',
            'password': PASSWORD,
        })

        user = User.objects.get(email='clash@example.com')
        self.assertNotEqual(user.username, 'clash')


class SignInTests(UiTestCase):
    def test_login_accepts_the_email(self):
        response = self.client.post('/ui/login/', {
            'username': 'member@example.com',
            'password': PASSWORD,
        })

        self.assertRedirects(response, '/ui/')

    def test_login_rejects_a_wrong_password(self):
        response = self.client.post('/ui/login/', {
            'username': 'member@example.com',
            'password': 'wrong',
        })

        self.assertEqual(response.status_code, 200)


class DashboardTests(UiTestCase):
    def test_lists_only_the_callers_active_links(self):
        mine = Link.objects.create(
            url='https://example.com/mine', short_code='10000',
            owner=self.member, click_count=7,
        )
        Link.objects.create(
            url='https://example.com/theirs', short_code='10001',
            owner=self.other,
        )
        Link.objects.create(
            url='https://example.com/gone', short_code='10002',
            owner=self.member, deleted_at=mine.created_at,
        )

        self.sign_in()
        response = self.client.get('/ui/')

        self.assertContains(response, '10000')
        self.assertContains(response, '>7<', html=False)
        self.assertNotContains(response, '10001')
        self.assertNotContains(response, '10002')

    def test_creates_a_link_owned_by_the_caller(self):
        self.sign_in()

        response = self.client.post('/ui/', {
            'url': 'https://example.com/campaign',
        })

        self.assertRedirects(response, '/ui/')
        link = Link.objects.get(owner=self.member)
        self.assertEqual(link.url, 'https://example.com/campaign')
        self.assertEqual(len(link.short_code), 5)

    def test_creation_counts_a_click(self):
        self.sign_in()
        self.client.post('/ui/', {'url': 'https://example.com/campaign'})
        code = Link.objects.get(owner=self.member).short_code

        response = self.client.get(f'/{code}')
        from ..counting import flush_click_counts
        flush_click_counts()

        self.assertEqual(response.status_code, 302)
        link = Link.objects.get(short_code=code)
        self.assertEqual(link.click_count, 1)

    def test_rejects_a_non_http_url(self):
        self.sign_in()

        response = self.client.post('/ui/', {'url': 'javascript:alert(1)'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Only http and https')
        self.assertFalse(Link.objects.exists())

    def test_rejects_a_scheme_relative_url(self):
        self.sign_in()

        response = self.client.post('/ui/', {'url': '//evil.example/path'})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Link.objects.exists())


class RetireTests(UiTestCase):
    def setUp(self):
        super().setUp()
        self.link = Link.objects.create(
            url='https://example.com/retire', short_code='10000',
            owner=self.member, click_count=42,
        )

    def test_retire_soft_deletes_and_answers_410(self):
        self.sign_in()

        response = self.client.post(f'/ui/{self.link.short_code}/retire/')

        self.assertRedirects(response, '/ui/')
        self.link.refresh_from_db()
        self.assertIsNotNone(self.link.deleted_at)
        self.assertEqual(self.link.click_count, 42)
        self.assertEqual(
            self.client.get(f'/{self.link.short_code}').status_code, 410,
        )

    def test_retire_is_post_only(self):
        self.sign_in()

        response = self.client.get(f'/ui/{self.link.short_code}/retire/')

        self.assertEqual(response.status_code, 405)
        self.link.refresh_from_db()
        self.assertIsNone(self.link.deleted_at)

    def test_cannot_retire_someone_elses_link(self):
        theirs = Link.objects.create(
            url='https://example.com/theirs', short_code='10001',
            owner=self.other,
        )
        self.sign_in()

        response = self.client.post(f'/ui/{theirs.short_code}/retire/')

        self.assertEqual(response.status_code, 404)
        theirs.refresh_from_db()
        self.assertIsNone(theirs.deleted_at)

    def test_retiring_twice_is_a_404(self):
        self.sign_in()
        self.client.post(f'/ui/{self.link.short_code}/retire/')

        response = self.client.post(f'/ui/{self.link.short_code}/retire/')

        self.assertEqual(response.status_code, 404)


class RootPathsStillWinTests(UiTestCase):
    def test_ui_prefix_is_not_a_short_code(self):
        response = self.client.get('/ui/login/')

        self.assertEqual(response.status_code, 200)

    def test_health_still_answers(self):
        self.assertEqual(self.client.get('/health/').status_code, 200)

    def test_redirect_still_works(self):
        Link.objects.create(
            url='https://example.com/dest', short_code='10000',
            owner=self.member,
        )

        response = self.client.get('/10000')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], 'https://example.com/dest')


class UiAssetTests(UiTestCase):
    """The UI carries its own styles: no CDN, no script, no /static/ route."""

    def test_pages_ship_no_external_assets(self):
        self.sign_in()

        page = self.client.get('/ui/').content.decode()

        self.assertNotIn('<script', page)
        self.assertNotIn('rel="stylesheet"', page)
        self.assertNotIn('cdn.', page)

    def test_the_framework_css_is_inlined(self):
        self.sign_in()

        page = self.client.get('/ui/').content.decode()

        self.assertIn('--pico-primary', page)

    def test_each_cell_is_labelled_for_the_card_layout(self):
        Link.objects.create(
            url='https://example.com/labelled',
            short_code='10000',
            owner=self.member,
            click_count=3,
        )
        self.sign_in()

        page = self.client.get('/ui/').content.decode()

        for label in ('Short Link', 'Destination', 'Clicks', 'Created'):
            self.assertIn(f'data-label="{label}"', page)
