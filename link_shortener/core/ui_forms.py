"""Forms for the server-rendered UI.

Link creation still goes through `LinkSerializer`, so Short Code allocation,
URL rules and the disk ceiling keep one implementation.
"""

import re

from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from .validation import validate_http_url

User = get_user_model()


class EmailAuthenticationForm(AuthenticationForm):
    """Django's login form, labelled for an email-first user model."""

    username = forms.EmailField(
        label='Email',
        widget=forms.EmailInput(attrs={'autofocus': True,
                                       'autocomplete': 'email'}),
    )


class RegisterForm(forms.Form):
    email = forms.EmailField(
        max_length=254,
        widget=forms.EmailInput(attrs={'autofocus': True,
                                       'autocomplete': 'email'}),
    )
    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
        help_text='At least 8 characters, not entirely numeric.',
    )

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError(
                'An account with that email already exists.',
            )
        return email

    def clean_password(self):
        password = self.cleaned_data['password']
        password_validation.validate_password(password)
        return password

    def save(self):
        email = self.cleaned_data['email']
        return User.objects.create_user(
            username=self._available_username(email),
            email=email,
            password=self.cleaned_data['password'],
        )

    @staticmethod
    def _available_username(email):
        """Derive a unique username; the UI never asks for one."""
        base = re.sub(r'[^A-Za-z0-9._+-]', '', email.split('@')[0])[:140]
        base = base or 'user'
        candidate, suffix = base, 1
        while User.objects.filter(username=candidate).exists():
            suffix += 1
            candidate = f'{base}{suffix}'
        return candidate


class LinkForm(forms.Form):
    url = forms.CharField(
        max_length=2048,
        widget=forms.TextInput(attrs={
            'placeholder': 'https://example.com/campaign',
            'autocomplete': 'off',
            'autofocus': True,
        }),
    )

    def clean_url(self):
        url = self.cleaned_data['url'].strip()
        validate_http_url(url)
        return url
