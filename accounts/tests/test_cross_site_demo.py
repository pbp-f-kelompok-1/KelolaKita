from django.conf import settings
from django.test import SimpleTestCase


class CrossSiteDemoConfigTests(SimpleTestCase):
    def test_pages_origin_is_allowed_for_the_web_demo(self):
        self.assertIn(settings.PAGES_ORIGIN, settings.CORS_ALLOWED_ORIGINS)

    def test_cross_site_cookie_flags_stay_consistent(self):
        if settings.SESSION_COOKIE_SAMESITE == "None":
            # Django refuses SameSite=None without Secure.
            self.assertTrue(settings.SESSION_COOKIE_SECURE)
            self.assertIn(settings.PAGES_ORIGIN, settings.CSRF_TRUSTED_ORIGINS)
