from django.urls import path
from . import views

app_name = "accounts"
urlpatterns = [
    path("heartbeat/", views.heartbeat, name="heartbeat"),
    path("register/", views.register, name="register"),
    path("register/username-availability/", views.username_availability, name="username_availability"),
    path("login/", views.login_view, name="login"),
    path("login/otp/", views.otp_login, name="otp_login"),
    path("otp/request/", views.request_otp, name="request_otp"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.profile, name="profile"),
    path("profile/edit/", views.edit_profile, name="edit_profile"),
    path("password/change/", views.change_password, name="change_password"),
]
