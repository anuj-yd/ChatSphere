from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import timedelta
from chat.models import Conversation, ConversationMember, Message
from chat.services import get_or_create_private_conversation


class Command(BaseCommand):
    help = "Creates development-only ChatSphere demo data. Password for every account: DemoPass123!"

    def handle(self, *args, **options):
        names = [
            ("maya", "Maya Patel"),
            ("arjun", "Arjun Mehta"),
            ("sana", "Sana Khan"),
            ("dev", "Dev Sharma"),
            ("riya", "Riya Nair"),
        ]
        users = []
        for username, name in names:
            user, created = User.objects.get_or_create(
                username=username, defaults={"email": f"{username}@example.test"}
            )
            if created:
                user.set_password("DemoPass123!")
                user.save()
            user.profile.display_name = name
            user.profile.bio = "Demo account for ChatSphere development."
            user.profile.save()
            users.append(user)
        first, _ = get_or_create_private_conversation(users[0], users[1])
        if not first.messages.exists():
            for sender, text, minutes in [
                (users[0], "Hey Arjun, are you joining the study session?", 50),
                (users[1], "Absolutely. I will be there in ten minutes.", 45),
            ]:
                Message.objects.create(
                    conversation=first,
                    sender=sender,
                    content=text,
                    created_at=timezone.now() - timedelta(minutes=minutes),
                )
        for title, members in [
            ("Project Aurora", users[:3]),
            ("Weekend plans", users[2:]),
        ]:
            group, created = Conversation.objects.get_or_create(
                conversation_type="GROUP", name=title, defaults={"created_by": users[0]}
            )
            if created:
                for index, user in enumerate(members):
                    ConversationMember.objects.create(
                        conversation=group,
                        user=user,
                        role="OWNER" if index == 0 else "MEMBER",
                    )
                Message.objects.create(
                    conversation=group,
                    sender=members[0],
                    content="Welcome — glad we are all here.",
                )
        self.stdout.write(
            self.style.SUCCESS("Demo data is ready. Development password: DemoPass123!")
        )
