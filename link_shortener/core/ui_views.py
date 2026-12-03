"""The small server-rendered UI: sign in, list Links, create one, retire one.

Every write here goes through the same code the API uses — `LinkSerializer`
for creation, the soft delete for retirement — so the two surfaces cannot
disagree about what a Link is.
"""

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST

from .caching import forget_short_code
from .disk import DiskFullError, ensure_capacity
from .models import Link
from .serializers import LinkSerializer
from .ui_forms import EmailAuthenticationForm, LinkForm, RegisterForm

LINKS_SHOWN = 200


class UiLoginView(LoginView):
    template_name = 'core/login.html'
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True


class UiLogoutView(LogoutView):
    next_page = reverse_lazy('ui-login')


@login_required
def dashboard(request):
    """Create a Link and list the caller's own Links with their Click Counts."""
    if request.method == 'POST':
        form = LinkForm(request.POST)
        if form.is_valid():
            serializer = LinkSerializer(data={'url': form.cleaned_data['url']})
            if serializer.is_valid():
                try:
                    ensure_capacity()
                except DiskFullError:
                    form.add_error(
                        None,
                        'The data volume is full. No new Links are being '
                        'accepted right now.',
                    )
                else:
                    link = serializer.save(owner=request.user)
                    messages.success(
                        request,
                        f'Short Link created: /{link.short_code}',
                    )
                    return redirect('ui-dashboard')
            else:
                form.add_error('url', serializer.errors['url'][0])
    else:
        form = LinkForm()

    links = (
        Link.objects
        .filter(owner=request.user, deleted_at__isnull=True)
        .order_by('-created_at')[:LINKS_SHOWN]
    )
    return render(request, 'core/dashboard.html', {
        'form': form,
        'links': links,
        'short_link_base': request.build_absolute_uri('/'),
    })


@login_required
@require_POST
def retire_link(request, short_code):
    """Soft-delete one of the caller's Links; its Click Count is kept."""
    link = get_object_or_404(
        Link,
        short_code=short_code,
        owner=request.user,
        deleted_at__isnull=True,
    )
    link.deleted_at = timezone.now()
    link.save(update_fields=['deleted_at', 'updated_at'])
    forget_short_code(short_code)

    messages.success(
        request,
        f'{short_code} retired. It now answers 410 Gone; its Click Count is '
        f'kept.',
    )
    return redirect('ui-dashboard')


def register(request):
    if request.user.is_authenticated:
        return redirect('ui-dashboard')

    form = RegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user,
              backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, 'Account created.')
        return redirect('ui-dashboard')

    return render(request, 'core/register.html', {'form': form})
