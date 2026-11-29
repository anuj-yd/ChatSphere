from django.test import TestCase, override_settings
from django.urls import reverse
from django.template.loader import render_to_string


class CoreTests(TestCase):
    @override_settings(CONTACT_NAME="Alex", CONTACT_EMAIL="alex@example.com", CONTACT_GITHUB_URL="https://github.com/anuj-yd/ChatSphere")
    def test_landing_contact_details(self):
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "Designed by Alex")
        self.assertContains(response, "mailto:alex@example.com")
        self.assertContains(response, "https://github.com/anuj-yd/ChatSphere")

    def test_error_templates_render_their_own_code(self):
        for code in (400, 403, 404, 500):
            with self.subTest(code=code):
                html = render_to_string(f"{code}.html")
                self.assertIn(f"ERROR {code}", html)
                self.assertIn("error-face", html)
                self.assertIn('href="/"', html)

    def test_theme_cookie(self):
        response = self.client.post(reverse("core:theme"), {"next": "/"})
        self.assertIn("theme", response.cookies)

    def test_theme_redirect_rejects_external_urls(self):
        response = self.client.post(reverse("core:theme"), {"next": "https://example.com/"})
        self.assertRedirects(response, reverse("core:home"))
