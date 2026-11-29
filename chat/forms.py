from django import forms
from django.contrib.auth.models import User
from .models import Conversation, Message
from pathlib import Path
from PIL import Image, UnidentifiedImageError


class MessageForm(forms.ModelForm):
    content = forms.CharField(required=False, max_length=2000, widget=forms.Textarea(attrs={"rows": 1, "placeholder": "Say something nice...", "aria-label": "Message"}))
    attachment = forms.FileField(required=False)
    class Meta:
        model = Message
        fields = ("content", "attachment")
        widgets = {
            "content": forms.Textarea(
                attrs={"rows": 1, "placeholder": "Say something nice...", "aria-label": "Message"}
            )
        }

    def clean_content(self):
        value = self.cleaned_data["content"].strip()
        if len(value) > 2000:
            raise forms.ValidationError("Messages cannot exceed 2,000 characters.")
        return value

    def clean_attachment(self):
        upload = self.cleaned_data.get("attachment")
        if not upload:
            return upload
        if upload.size > 10 * 1024 * 1024:
            raise forms.ValidationError("Files must be 10 MB or smaller.")
        extension = Path(upload.name).suffix.lower()
        header = upload.read(16)
        upload.seek(0)
        if extension in (".jpg", ".jpeg", ".png", ".webp"):
            try:
                image = Image.open(upload)
                image.verify()
                if image.format != {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}[extension]:
                    raise ValueError()
            except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
                raise forms.ValidationError("Please choose a valid JPEG, PNG, or WebP image.")
            finally:
                upload.seek(0)
            self.attachment_type = "image"
        elif ((extension == ".mp3" and (header.startswith(b"ID3") or header[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")))
              or (extension == ".wav" and header.startswith(b"RIFF") and header[8:12] == b"WAVE")
              or (extension == ".ogg" and header.startswith(b"OggS"))
              or (extension == ".m4a" and header[4:8] == b"ftyp")
              or (extension == ".webm" and header.startswith(b"\x1a\x45\xdf\xa3"))):
            self.attachment_type = "audio"
        else:
            raise forms.ValidationError("Choose a valid JPEG, PNG, WebP, MP3, WAV, OGG, M4A, or WebM file.")
        return upload

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("content") and not cleaned.get("attachment"):
            raise forms.ValidationError("Write a message or choose a file.")
        return cleaned


class MessageEditForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ("content",)

    def clean_content(self):
        content = self.cleaned_data["content"].strip()
        if not content:
            raise forms.ValidationError("A message cannot be empty.")
        return content


class GroupForm(forms.ModelForm):
    members = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(), required=False, widget=forms.CheckboxSelectMultiple
    )

    class Meta:
        model = Conversation
        fields = ("name", "members")

    def __init__(self, *args, **kwargs):
        user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        self.fields["members"].queryset = (
            User.objects.exclude(pk=user.pk) if user else User.objects.none()
        )

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Give your group a name.")
        return name


class GroupIconForm(forms.Form):
    icon = forms.ImageField(required=True)

    def clean_icon(self):
        image = self.cleaned_data["icon"]
        if image.size > 2 * 1024 * 1024:
            raise forms.ValidationError("The group icon must be 2 MB or smaller.")
        expected = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
        if expected.get(Path(image.name).suffix.lower()) != image.image.format:
            raise forms.ValidationError("Choose a valid JPEG, PNG, or WebP image.")
        return image


class GroupDetailsForm(forms.ModelForm):
    class Meta:
        model = Conversation
        fields = ("name", "description")
        widgets = {"description": forms.Textarea(attrs={"rows": 3, "maxlength": 500})}

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Give your group a name.")
        return name


class SearchForm(forms.Form):
    query = forms.CharField(max_length=80, required=False, widget=forms.TextInput(attrs={"type": "search", "placeholder": "Search by name or username...", "autocomplete": "off"}))
