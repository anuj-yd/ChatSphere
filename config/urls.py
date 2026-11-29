from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.defaults import (
    bad_request,
    permission_denied,
    page_not_found,
    server_error,
)

handler400 = "config.urls.error_400"
handler403 = "config.urls.error_403"
handler404 = "config.urls.error_404"
handler500 = "config.urls.error_500"
urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("chat/", include("chat.urls")),
    path("", include("core.urls")),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)


def error_400(request, exception=None):
    return bad_request(request, exception, template_name="400.html")


def error_403(request, exception=None):
    return permission_denied(request, exception, template_name="403.html")


def error_404(request, exception=None):
    return page_not_found(request, exception, template_name="404.html")


def error_500(request):
    return server_error(request, template_name="500.html")
