from django.conf import settings
from django.db import models
from django.utils import timezone


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    display_name = models.CharField(max_length=80, blank=True)
    avatar = models.ImageField(upload_to="avatars/", blank=True)
    bio = models.TextField(max_length=300, blank=True)
    last_seen = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.display_name or self.user.username

    @property
    def initials(self):
        return "".join(
            word[0].upper()
            for word in (self.display_name or self.user.username).split()[:2]
        )


class EmailOTP(models.Model):
    email = models.EmailField()
    purpose = models.CharField(max_length=12)
    code_hash = models.CharField(max_length=64)
    session_key = models.CharField(max_length=40)
    expires_at = models.DateTimeField()
    sent_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("email", "purpose"), name="unique_email_otp_purpose")]
