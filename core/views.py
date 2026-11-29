from django.shortcuts import redirect, render
from django.conf import settings
from django.views.decorators.http import require_POST
from django.utils.http import url_has_allowed_host_and_scheme


def home(request):
    return (
        redirect("chat:dashboard")
        if request.user.is_authenticated
        else render(request, "core/home.html", {
            "contact_name": settings.CONTACT_NAME,
            "contact_email": settings.CONTACT_EMAIL,
            "contact_github_url": settings.CONTACT_GITHUB_URL,
        })
    )


@require_POST
def theme(request):
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        next_url = "core:home"
    response = redirect(next_url)
    value = "dark" if request.COOKIES.get("theme") != "dark" else "light"
    response.set_cookie("theme", value, max_age=31536000, samesite="Lax", secure=request.is_secure())
    return response
