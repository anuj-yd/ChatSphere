"""Delivery of due messages, independent of browser activity."""
from django.db import transaction
from django.utils import timezone
from .models import Conversation, ConversationMember, Message, ScheduledMessage


def deliver_due_messages(now=None):
    now = now or timezone.now()
    ids = list(ScheduledMessage.objects.filter(status=ScheduledMessage.Status.PENDING, send_at__lte=now).order_by("send_at").values_list("id", flat=True)[:100])
    delivered = 0
    for item_id in ids:
        with transaction.atomic():
            # A conditional update claims the row even on SQLite, where row locks are unavailable.
            claimed = ScheduledMessage.objects.filter(pk=item_id, status=ScheduledMessage.Status.PENDING, send_at__lte=now).update(status=ScheduledMessage.Status.FAILED, failure_reason="Delivery interrupted.")
            if not claimed:
                continue
            item = ScheduledMessage.objects.select_related("conversation", "sender").get(pk=item_id)
            membership = ConversationMember.objects.filter(conversation=item.conversation, user=item.sender).first()
            allowed = item.sender.is_active and membership and (not item.conversation.restricted or item.conversation.conversation_type != Conversation.Type.GROUP or membership.role in ("OWNER", "ADMIN"))
            if not allowed:
                item.failure_reason = "You no longer have permission to send in this conversation."
                item.save(update_fields=("failure_reason",))
                continue
            message = Message.objects.create(conversation=item.conversation, sender=item.sender, content=item.content)
            Conversation.objects.filter(pk=item.conversation_id).update(updated_at=now)
            item.status = ScheduledMessage.Status.SENT
            item.failure_reason = ""
            item.sent_message = message
            item.save(update_fields=("status", "failure_reason", "sent_message"))
            delivered += 1
    return delivered
