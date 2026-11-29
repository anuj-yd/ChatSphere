from django.conf import settings
from django.db import models
from django.core.files.storage import FileSystemStorage
from pathlib import Path
from uuid import uuid4
from django.db.models import Q

def get_private_storage():
    return FileSystemStorage(location=Path(settings.DATA_DIR) / "private_uploads", base_url=None)

private_storage = get_private_storage()

def attachment_path(instance, filename):
    return f"chat/{uuid4().hex}{Path(filename).suffix.lower()}"

def group_icon_path(instance, filename):
    return f"group_icons/{uuid4().hex}{Path(filename).suffix.lower()}"


class Conversation(models.Model):
    class Type(models.TextChoices):
        PRIVATE = "PRIVATE", "Private"
        GROUP = "GROUP", "Group"

    conversation_type = models.CharField(max_length=10, choices=Type.choices)
    name = models.CharField(max_length=100, blank=True)
    description = models.TextField(max_length=500, blank=True)
    restricted = models.BooleanField(default=False)
    pinned_message = models.ForeignKey("Message", on_delete=models.SET_NULL, null=True, blank=True, related_name="pinned_in")
    icon = models.ImageField(upload_to=group_icon_path, storage=get_private_storage, blank=True)
    participant_key = models.CharField(
        max_length=100, blank=True, unique=True, null=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="created_conversations",
    )
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through="ConversationMember",
        related_name="conversations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)

    def __str__(self):
        return self.name or f"Private conversation #{self.pk}"


class ConversationMember(models.Model):
    class Role(models.TextChoices):
        OWNER = "OWNER", "Owner"
        ADMIN = "ADMIN", "Admin"
        MEMBER = "MEMBER", "Member"

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conversation_memberships",
    )
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)
    is_favorite = models.BooleanField(default=False)
    member_tag = models.CharField(max_length=40, blank=True)
    joined_at = models.DateTimeField(auto_now_add=True)
    last_read_message = models.ForeignKey(
        "Message",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="read_by_members",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("conversation", "user"), name="unique_conversation_member"
            )
        ]

    def __str__(self):
        return f"{self.user} in {self.conversation}"


class Message(models.Model):
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_messages"
    )
    content = models.TextField(max_length=2000)
    attachment = models.FileField(upload_to=attachment_path, storage=get_private_storage, blank=True)
    attachment_type = models.CharField(max_length=10, blank=True)
    reply_to = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="replies"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_edited = models.BooleanField(default=False)
    is_deleted = models.BooleanField(default=False)

    class Meta:
        ordering = ("created_at", "id")
        indexes = [
            models.Index(fields=("conversation", "id")),
            models.Index(fields=("conversation", "created_at")),
        ]

    def __str__(self):
        return f"{self.sender}: {self.content[:40]}"


class ScheduledMessage(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="scheduled_messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="scheduled_messages")
    content = models.TextField(max_length=2000)
    send_at = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    failure_reason = models.CharField(max_length=200, blank=True)
    sent_message = models.OneToOneField(Message, on_delete=models.SET_NULL, null=True, blank=True, related_name="schedule")
    created_at = models.DateTimeField(auto_now_add=True)


class MessageReaction(models.Model):
    """One chosen emoji per person and message."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="message_reactions")
    emoji = models.CharField(max_length=16)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("message", "user", "emoji"), name="unique_message_reaction"),
        ]


class HiddenMessage(models.Model):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="hidden_by")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="hidden_messages")

    class Meta:
        constraints = [models.UniqueConstraint(fields=("message", "user"), name="unique_hidden_message_user")]


class CallSession(models.Model):
    class Status(models.TextChoices):
        RINGING = "ringing", "Ringing"
        ACCEPTED = "accepted", "Accepted"
        ENDED = "ended", "Ended"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="calls")
    caller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="outgoing_calls")
    callee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="incoming_calls")
    kind = models.CharField(max_length=5, choices=(("audio", "Audio"), ("video", "Video")))
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RINGING)
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    was_answered = models.BooleanField(null=True, blank=True)
    last_activity = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("conversation",), condition=Q(status__in=("ringing", "accepted")), name="one_active_call_per_conversation")]


class HiddenCall(models.Model):
    call = models.ForeignKey(CallSession, on_delete=models.CASCADE, related_name="hidden_by")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="hidden_calls")

    class Meta:
        constraints = [models.UniqueConstraint(fields=("call", "user"), name="unique_hidden_call_user")]


class CallSignal(models.Model):
    call = models.ForeignKey(CallSession, on_delete=models.CASCADE, related_name="signals")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=10, choices=(("offer", "Offer"), ("answer", "Answer"), ("candidate", "Candidate")))
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
