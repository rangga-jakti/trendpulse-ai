"""
TrendPulse AI - Authentication Views
"""
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST


def _safe_next_url(request):
    """Return the post-login target, rejecting off-site redirects."""
    next_url = request.POST.get('next') or request.GET.get('next') or '/'
    if url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return '/'


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard:index')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            return redirect(_safe_next_url(request))
        messages.error(request, 'Username atau password salah.')

    return render(request, 'accounts/login.html')


def register_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard:index')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        password1 = request.POST.get('password1', '')
        password2 = request.POST.get('password2', '')
        full_name = request.POST.get('full_name', '').strip()

        # Validation. Username and email checks are case-insensitive so
        # "Rangga" and "rangga" cannot become two different accounts.
        if not username or not password1:
            messages.error(request, 'Username dan password wajib diisi.')
        elif password1 != password2:
            messages.error(request, 'Password tidak cocok.')
        elif User.objects.filter(username__iexact=username).exists():
            messages.error(request, 'Username sudah dipakai.')
        elif email and User.objects.filter(email__iexact=email).exists():
            messages.error(request, 'Email sudah terdaftar.')
        else:
            candidate = User(username=username, email=email)
            try:
                validate_password(password1, user=candidate)
            except ValidationError as exc:
                for message in exc.messages:
                    messages.error(request, message)
            else:
                try:
                    user = User.objects.create_user(
                        username=username,
                        email=email,
                        password=password1,
                    )
                except IntegrityError:
                    # Lost a race against a simultaneous registration.
                    messages.error(request, 'Username sudah dipakai.')
                else:
                    if full_name:
                        parts = full_name.split(' ', 1)
                        user.first_name = parts[0]
                        user.last_name = parts[1] if len(parts) > 1 else ''
                        user.save(update_fields=['first_name', 'last_name'])

                    login(request, user)
                    messages.success(
                        request,
                        f'Selamat datang di TrendPulse, {user.first_name or username}!',
                    )
                    return redirect('dashboard:index')

    return render(request, 'accounts/register.html')


@require_POST
def logout_view(request):
    # POST only: a plain link (GET) would let any site log a visitor
    # out by embedding the logout URL in an image tag.
    logout(request)
    return redirect('accounts:login')
