from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.test import override_settings
from tempfile import TemporaryDirectory
from io import BytesIO
from PIL import Image
from django.core import mail
from django.utils import timezone
from datetime import timedelta
import re
from .models import EmailOTP


class AccountTests(TestCase):
    def test_live_username_availability_matches_registration(self):
        User.objects.create_user("Nora", password="SecurePass123!")
        url = reverse("accounts:username_availability")
        self.assertFalse(self.client.get(url, {"username": "nora"}).json()["available"])
        self.assertTrue(self.client.get(url, {"username": "new_user"}).json()["available"])
        self.assertFalse(self.client.get(url, {"username": "invalid name!"}).json()["valid"])
        self.assertFalse(self.client.get(url, {"username": ""}).json()["valid"])
        self.assertEqual(self.client.post(url, {"username": "new_user"}).status_code, 405)

    def test_login_redirect_is_safe(self):
        User.objects.create_user("nora", password="SecurePass123!")
        response = self.client.post(reverse("accounts:login"), {"username": "nora", "password": "SecurePass123!", "next": "/accounts/profile/"})
        self.assertRedirects(response, reverse("accounts:profile"))
        self.client.logout()
        response = self.client.post(reverse("accounts:login"), {"username": "nora", "password": "SecurePass123!", "next": "https://example.com/"})
        self.assertRedirects(response, reverse("chat:dashboard"))
    def test_profile_edit_preserves_existing_photo(self):
        user = User.objects.create_user("nora", password="SecurePass123!")
        self.client.force_login(user)
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            data = BytesIO()
            Image.new("RGB", (2, 2), "red").save(data, format="PNG")
            avatar = SimpleUploadedFile("avatar.png", data.getvalue(), content_type="image/png")
            response = self.client.post(reverse("accounts:edit_profile"), {"display_name": "Nora", "bio": "Hello", "avatar": avatar})
            self.assertRedirects(response, reverse("accounts:profile"))
            response = self.client.post(reverse("accounts:edit_profile"), {"display_name": "Nora Updated", "bio": "Hello again"})
            self.assertRedirects(response, reverse("accounts:profile"))
            user.profile.refresh_from_db()
            self.assertTrue(user.profile.avatar)
            self.assertEqual(user.profile.display_name, "Nora Updated")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_registration_creates_profile(self):
        self.client.post(reverse("accounts:request_otp"), {"email": "nora@example.com", "purpose": "register"})
        code = re.search(r"\b\d{6}\b", mail.outbox[0].body).group()
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "nora",
                "email": "nora@example.com",
                "password1": "SecurePass123!",
                "password2": "SecurePass123!",
                "otp": code,
            },
        )
        self.assertRedirects(response, reverse("chat:dashboard"))
        self.assertTrue(User.objects.get(username="nora").profile)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_otp_login_expiry_attempts_and_single_use(self):
        user = User.objects.create_user("nora", email="nora@example.com", password="SecurePass123!")
        request_url = reverse("accounts:request_otp")
        verify_url = reverse("accounts:otp_login")
        self.client.post(request_url, {"email": user.email, "purpose": "login"})
        code = re.search(r"\b\d{6}\b", mail.outbox[-1].body).group()
        self.assertEqual(self.client.post(request_url, {"email": user.email, "purpose": "login"}).status_code, 429)
        invalid = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertContains(self.client.post(verify_url, {"email": user.email, "otp": invalid}), "Invalid or expired")
        self.assertContains(self.client.post(verify_url, {"email": user.email, "otp": code}), "Invalid or expired")
        challenge = EmailOTP.objects.get(email=user.email, purpose="login")
        challenge.sent_at = timezone.now() - timedelta(seconds=61)
        challenge.save(update_fields=("sent_at",))
        self.client.post(request_url, {"email": user.email, "purpose": "login"})
        code = re.search(r"\b\d{6}\b", mail.outbox[-1].body).group()
        challenge.refresh_from_db()
        challenge.expires_at = timezone.now() - timedelta(seconds=1)
        challenge.save(update_fields=("expires_at",))
        self.assertContains(self.client.post(verify_url, {"email": user.email, "otp": code}), "Invalid or expired")
        challenge.expires_at = timezone.now() + timedelta(seconds=30)
        challenge.save(update_fields=("expires_at",))
        self.assertRedirects(self.client.post(verify_url, {"email": user.email, "otp": code}), reverse("chat:dashboard"))
        self.client.logout()
        self.assertContains(self.client.post(verify_url, {"email": user.email, "otp": code}), "Invalid or expired")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_registration_requires_matching_session_and_email(self):
        self.client.post(reverse("accounts:request_otp"), {"email": "nora@example.com", "purpose": "register"})
        code = re.search(r"\b\d{6}\b", mail.outbox[0].body).group()
        data = {"username": "nora", "email": "nora@example.com", "password1": "SecurePass123!", "password2": "SecurePass123!", "otp": code}
        from django.test import Client
        self.assertContains(Client().post(reverse("accounts:register"), data), "Invalid or expired")
        data["email"] = "other@example.com"
        self.assertContains(self.client.post(reverse("accounts:register"), data), "Invalid or expired")
        self.assertFalse(User.objects.filter(username="nora").exists())

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_otp_login_does_not_expose_unknown_email(self):
        response = self.client.post(reverse("accounts:request_otp"), {"email": "missing@example.com", "purpose": "login"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(getattr(mail, "outbox", [])), 0)

    def test_duplicate_username_rejected(self):
        User.objects.create_user("nora", password="SecurePass123!")
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "nora",
                "email": "x@example.com",
                "password1": "SecurePass123!",
                "password2": "SecurePass123!",
            },
        )
        self.assertContains(response, "already exists")

    def test_login_and_remember_me(self):
        User.objects.create_user("nora", password="SecurePass123!")
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "nora", "password": "SecurePass123!", "remember_me": "on"},
        )
        self.assertRedirects(response, reverse("chat:dashboard"))
        self.assertGreater(self.client.session.get_expiry_age(), 1000)

    def test_protected_profile(self):
        self.assertRedirects(
            self.client.get(reverse("accounts:profile")),
            "/accounts/login/?next=/accounts/profile/",
        )
