from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from .models import Profile
from django.core.files.uploadedfile import UploadedFile


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    otp = forms.CharField(label="Email verification code", min_length=6, max_length=6, widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "pattern": "[0-9]{6}"}))

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account already uses this email.")
        return email

    def clean_otp(self):
        value = self.cleaned_data["otp"]
        if not value.isascii() or not value.isdigit():
            raise forms.ValidationError("Enter the six-digit code.")
        return value


class LoginForm(AuthenticationForm):
    remember_me = forms.BooleanField(required=False)


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("display_name", "avatar", "bio")
        widgets = {"bio": forms.Textarea(attrs={"rows": 4, "placeholder": "Tell people a little about yourself"})}

    def clean_avatar(self):
        image = self.cleaned_data.get("avatar")
        if isinstance(image, UploadedFile):
            if image.size > 2 * 1024 * 1024:
                raise forms.ValidationError("Image must be 2 MB or smaller.")
            if getattr(image, "content_type", "") not in (
                "image/jpeg",
                "image/png",
                "image/webp",
            ):
                raise forms.ValidationError("Use a JPEG, PNG, or WebP image.")
        return image
