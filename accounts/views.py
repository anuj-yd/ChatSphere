from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.core.mail import send_mail
from django.db import transaction
from django.http import JsonResponse
from django.conf import settings
from django.utils.crypto import salted_hmac, constant_time_compare
from datetime import timedelta
import secrets
import logging
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from .models import Profile, EmailOTP
from .forms import LoginForm, ProfileForm, RegistrationForm

logger = logging.getLogger(__name__)


@require_GET
def username_availability(request):
    field = RegistrationForm().fields["username"]
    try:
        username = field.clean(request.GET.get("username", ""))
    except ValidationError as error:
        return JsonResponse({"valid": False, "available": False, "message": error.messages[0]})
    available = not User.objects.filter(username__iexact=username).exists()
    return JsonResponse({"valid": True, "available": available})


def otp_digest(email, purpose, session_key, code):
    return salted_hmac("accounts.email-otp", f"{email}|{purpose}|{session_key}|{code}", algorithm="sha256").hexdigest()


def verify_otp(request, email, purpose, code):
    """Consume a correct code; persist failed attempts even on failure."""
    now = timezone.now()
    with transaction.atomic():
        challenge = EmailOTP.objects.select_for_update().filter(email=email, purpose=purpose).first()
        if not challenge or challenge.expires_at <= now or challenge.attempts >= 5:
            return False
        if challenge.session_key != request.session.session_key:
            return False
        challenge.attempts += 1
        expected = otp_digest(email, purpose, challenge.session_key, code)
        valid = constant_time_compare(challenge.code_hash, expected)
        if valid:
            challenge.delete()
        else:
            challenge.save(update_fields=("attempts",))
        return valid


@require_POST
def request_otp(request):
    if request.user.is_authenticated:
        return JsonResponse({"error": "You are already signed in."}, status=400)
    email = request.POST.get("email", "").strip().lower()
    purpose = request.POST.get("purpose", "")
    try:
        validate_email(email)
    except ValidationError:
        return JsonResponse({"error": "Enter a valid email address."}, status=400)
    if purpose not in ("register", "login"):
        return JsonResponse({"error": "Invalid request."}, status=400)
    if not request.session.session_key:
        request.session.create()
    now = timezone.now()
    # The response for login does not reveal whether an account exists.
    generic = "If this email is eligible, a code has been sent. It expires in 2 minutes."
    with transaction.atomic():
        challenge = EmailOTP.objects.select_for_update().filter(email=email, purpose=purpose).first()
        if challenge and challenge.sent_at > now - timedelta(seconds=60):
            return JsonResponse({"error": "Please wait 60 seconds before requesting another code."}, status=429)
        matching = User.objects.filter(email__iexact=email)
        eligible = not matching.exists() if purpose == "register" else matching.filter(is_active=True).count() == 1 and matching.count() == 1
        code = f"{secrets.randbelow(1000000):06d}"
        digest = otp_digest(email, purpose, request.session.session_key, code)
        EmailOTP.objects.update_or_create(email=email, purpose=purpose, defaults={"code_hash": digest, "session_key": request.session.session_key, "expires_at": now + timedelta(minutes=2), "sent_at": now, "attempts": 0})
        if eligible:
            try:
                if settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend" and not settings.EMAIL_HOST:
                    raise RuntimeError("SMTP host is not configured")
                send_mail("Your ChatSphere verification code", f"Your ChatSphere verification code is {code}. It expires in 2 minutes. If you didn't request this, ignore this email.", settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)
            except Exception:
                logger.exception("OTP email could not be sent")
                transaction.set_rollback(True)
                return JsonResponse({"error": "Email delivery is unavailable. Please try again later."}, status=503)
    return JsonResponse({"message": generic})


def register(request):
    if request.user.is_authenticated:
        return redirect("chat:dashboard")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if verify_otp(request, form.cleaned_data["email"], "register", form.cleaned_data["otp"]):
            user = form.save()
            login(request, user)
            messages.success(request, "Welcome to ChatSphere. Start a conversation.")
            return redirect("chat:dashboard")
        form.add_error("otp", "Invalid or expired code. Request a new code and try again.")
    return render(request, "accounts/register.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect("chat:dashboard")
    form = LoginForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.get_user())
        request.session.set_expiry(
            1209600 if form.cleaned_data.get("remember_me") else 0
        )
        next_url = request.POST.get("next", "")
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
            return redirect(next_url)
        return redirect("chat:dashboard")
    return render(request, "accounts/login.html", {"form": form})


def otp_login(request):
    if request.user.is_authenticated:
        return redirect("chat:dashboard")
    error = ""
    email = request.POST.get("email", "").strip().lower() if request.method == "POST" else ""
    if request.method == "POST":
        code = request.POST.get("otp", "").strip()
        users = list(User.objects.filter(email__iexact=email, is_active=True)[:2])
        all_count = User.objects.filter(email__iexact=email).count()
        if len(users) == 1 and all_count == 1 and len(code) == 6 and code.isascii() and code.isdigit() and verify_otp(request, email, "login", code):
            login(request, users[0], backend="django.contrib.auth.backends.ModelBackend")
            request.session.set_expiry(1209600 if request.POST.get("remember_me") else 0)
            next_url = request.POST.get("next", "")
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
                return redirect(next_url)
            return redirect("chat:dashboard")
        error = "Invalid or expired code. Check your email and try again."
    return render(request, "accounts/otp_login.html", {"email": email, "error": error})


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "You have been signed out.")
    return redirect("core:home")


@login_required
def profile(request):
    return render(request, "accounts/profile.html", {"profile": request.user.profile})


@login_required
def edit_profile(request):
    form = ProfileForm(
        request.POST or None, request.FILES or None, instance=request.user.profile
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your profile was updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/edit_profile.html", {"form": form})


@login_required
def change_password(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        update_session_auth_hash(request, request.user)
        messages.success(request, "Password changed.")
        return redirect("accounts:profile")
    return render(
        request, "accounts/edit_profile.html", {"form": form, "password_form": True}
    )


@login_required
@require_POST
def heartbeat(request):
    Profile.objects.filter(user=request.user).update(last_seen=timezone.now())
    from django.http import JsonResponse
    response = JsonResponse({"ok": True})
    response["Cache-Control"] = "no-store"
    return response
