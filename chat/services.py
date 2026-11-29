from django.db import IntegrityError, transaction
from .models import Conversation, ConversationMember


def get_or_create_private_conversation(user, other):
    key = ":".join(map(str, sorted((user.pk, other.pk))))
    try:
        with transaction.atomic():
            conversation, created = Conversation.objects.get_or_create(
                participant_key=key,
                defaults={
                    "conversation_type": Conversation.Type.PRIVATE,
                    "created_by": user,
                },
            )
            if created:
                ConversationMember.objects.bulk_create(
                    [
                        ConversationMember(
                            conversation=conversation, user=user, role="OWNER"
                        ),
                        ConversationMember(conversation=conversation, user=other),
                    ]
                )
            return conversation, created
    except IntegrityError:
        return Conversation.objects.get(participant_key=key), False
