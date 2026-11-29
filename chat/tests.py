from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image
import json
import sqlite3
import tarfile
from pathlib import Path
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from datetime import timedelta
from django.utils import timezone
from .models import Conversation, ConversationMember, Message, MessageReaction, CallSession, ScheduledMessage
from .scheduled import deliver_due_messages
from .services import get_or_create_private_conversation

private_storage = Message._meta.get_field("attachment").storage

class ChatTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice", password="SecurePass123!")
        self.bob = User.objects.create_user("bob", password="SecurePass123!")
        self.eve = User.objects.create_user("eve", password="SecurePass123!")
        self.client.force_login(self.alice)

    def test_backup_contains_database_and_uploads_without_overwriting(self):
        with TemporaryDirectory() as root:
            root_path = Path(root)
            data = root_path / "data"
            data.mkdir()
            output = root_path / "backups"
            output.mkdir()
            (data / "media").mkdir()
            (data / "private_uploads").mkdir()
            (data / "media" / "avatar.txt").write_text("avatar")
            (data / "private_uploads" / "upload.txt").write_text("private")
            database = data / "db.sqlite3"
            with sqlite3.connect(database) as connection:
                connection.execute("CREATE TABLE sample (value TEXT)")
                connection.execute("INSERT INTO sample VALUES ('hello')")
            with override_settings(DATA_DIR=data), patch.dict(settings.DATABASES["default"], {"NAME": str(database)}):
                call_command("backup_chatsphere", destination=str(output))
                call_command("backup_chatsphere", destination=str(output))
                with self.assertRaises(CommandError):
                    call_command("backup_chatsphere", destination=str(data))
            archives = list(output.glob("*/chatsphere.tar.gz"))
            self.assertEqual(len(archives), 2)
            with tarfile.open(archives[0], "r:gz") as bundle:
                self.assertIn("db.sqlite3", bundle.getnames())
                self.assertEqual(bundle.extractfile("private_uploads/upload.txt").read(), b"private")
                self.assertEqual(bundle.extractfile("media/avatar.txt").read(), b"avatar")

    def test_schedule_delivers_once_and_is_private(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        url = reverse("chat:schedule_message", args=[convo.id])
        due = timezone.now() + timedelta(minutes=2)
        response = self.client.post(url, {"content": "A future hello", "send_at": due.isoformat()})
        self.assertEqual(response.status_code, 201)
        item = ScheduledMessage.objects.get(pk=response.json()["id"])
        self.assertEqual(deliver_due_messages(now=due - timedelta(seconds=1)), 0)
        self.client.force_login(self.bob)
        self.assertNotContains(self.client.get(reverse("chat:scheduled_messages")), "A future hello")
        self.assertEqual(self.client.post(reverse("chat:cancel_scheduled_message", args=[item.id])).status_code, 404)
        self.assertEqual(deliver_due_messages(now=due + timedelta(seconds=1)), 1)
        self.assertEqual(deliver_due_messages(now=due + timedelta(seconds=2)), 0)
        item.refresh_from_db()
        self.assertEqual(item.status, "sent")
        self.assertEqual(Message.objects.filter(content="A future hello").count(), 1)
        self.assertEqual(item.sent_message.sender, self.alice)

    def test_scheduled_messages_validate_time_and_permissions(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        url = reverse("chat:schedule_message", args=[convo.id])
        self.assertEqual(self.client.post(url, {"content": "Hello", "send_at": (timezone.now() - timedelta(minutes=1)).isoformat()}).status_code, 400)
        self.assertEqual(self.client.post(url, {"content": "Hello", "send_at": "2027-02-01T12:00"}).status_code, 400)
        due = timezone.now() + timedelta(minutes=2)
        item = ScheduledMessage.objects.create(conversation=convo, sender=self.alice, content="Not allowed", send_at=due)
        ConversationMember.objects.filter(conversation=convo, user=self.alice).delete()
        self.assertEqual(deliver_due_messages(now=due), 0)
        item.refresh_from_db()
        self.assertEqual(item.status, "failed")
        self.assertFalse(Message.objects.filter(content="Not allowed").exists())
        self.assertEqual(self.client.post(url, {"content": "Hello", "send_at": due.isoformat()}).status_code, 404)

    def test_scheduled_message_cancel_prevents_delivery(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        due = timezone.now() + timedelta(minutes=2)
        item = ScheduledMessage.objects.create(conversation=convo, sender=self.alice, content="Cancel me", send_at=due)
        response = self.client.post(reverse("chat:cancel_scheduled_message", args=[item.id]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(deliver_due_messages(now=due), 0)

    def test_discover_search_matches_username_and_display_name(self):
        self.bob.profile.display_name = "Robert Rivera"
        self.bob.profile.save()
        url = reverse("chat:discover")
        response = self.client.get(url, {"query": "RIV"})
        self.assertContains(response, "Robert Rivera")
        self.assertNotContains(response, "@eve")
        response = self.client.get(url, {"query": "BO"})
        self.assertContains(response, "Robert Rivera")
        self.assertNotContains(response, "@alice")
        self.assertContains(self.client.get(url, {"query": "no-such-user"}), "No people matched your search.")

    def test_message_reactions_toggle_and_are_visible_to_members(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        message = Message.objects.create(conversation=convo, sender=self.bob, content="Nice")
        url = reverse("chat:react_api", args=[message.id])
        response = self.client.post(url, {"emoji": "👍"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reactions"], [{"emoji": "👍", "count": 1, "mine": True}])
        self.assertTrue(MessageReaction.objects.filter(message=message, user=self.alice, emoji="👍").exists())
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("chat:messages_api", args=[convo.id])).json()["reaction_updates"][0]["reactions"], [{"emoji": "👍", "count": 1, "mine": False}])
        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(url, {"emoji": "👍"}).json()["reactions"], [])
        self.assertEqual(self.client.post(url, {"emoji": "not-an-emoji"}).status_code, 400)

    def test_call_history_reports_outcomes_to_each_participant(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        call = CallSession.objects.create(conversation=convo, caller=self.alice, callee=self.bob, kind="audio", status="ended", was_answered=False)
        url = reverse("chat:messages_api", args=[convo.id])
        self.assertEqual(self.client.get(url).json()["calls"][0]["label"], "Unanswered call")
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(url).json()["calls"][0]["label"], "Missed call")
        call.was_answered = None
        call.save(update_fields=["was_answered"])
        self.assertEqual(self.client.get(url).json()["calls"][0]["label"], "Incoming call")
        self.client.force_login(self.eve)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_recent_calls_page_is_private_and_searchable(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        CallSession.objects.create(conversation=convo, caller=self.alice, callee=self.bob, kind="video", status="ended", was_answered=False)
        url = reverse("chat:call_history")
        self.assertContains(self.client.get(url), "Unanswered call")
        fragment = self.client.get(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertContains(fragment, 'data-calls-sidebar')
        self.assertNotContains(fragment, '<!doctype html>')
        self.assertContains(self.client.get(url, {"q": "bob"}), "bob")
        self.assertNotContains(self.client.get(url, {"q": "unmatched"}), "Unanswered call")
        self.client.force_login(self.bob)
        self.assertContains(self.client.get(url), "Missed call")
        self.client.force_login(self.eve)
        self.assertNotContains(self.client.get(url), "alice")

    def test_deleting_call_log_is_personal_and_requires_membership(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        call = CallSession.objects.create(conversation=convo, caller=self.alice, callee=self.bob, kind="audio", status="ended", was_answered=True)
        url = reverse("chat:delete_call_log", args=[call.id])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.force_login(self.eve)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest").status_code, 200)
        self.assertEqual(self.client.get(reverse("chat:messages_api", args=[convo.id])).json()["calls"], [])
        self.assertNotContains(self.client.get(reverse("chat:call_history")), str(call.id))
        self.client.force_login(self.bob)
        self.assertEqual(len(self.client.get(reverse("chat:messages_api", args=[convo.id])).json()["calls"]), 1)
        self.assertContains(self.client.get(reverse("chat:call_history")), str(call.id))

    def test_active_call_log_cannot_be_deleted(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        call = CallSession.objects.create(conversation=convo, caller=self.alice, callee=self.bob, kind="audio", status="ringing")
        self.assertEqual(self.client.post(reverse("chat:delete_call_log", args=[call.id])).status_code, 400)

    def test_message_can_reply_only_within_its_conversation(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        original = Message.objects.create(conversation=convo, sender=self.bob, content="Original")
        response = self.client.post(reverse("chat:send_api", args=[convo.id]), {"content": "Reply", "reply_to": original.id})
        self.assertEqual(response.status_code, 201)
        reply = Message.objects.get(content="Reply")
        self.assertEqual(reply.reply_to_id, original.id)
        self.assertEqual(response.json()["message"]["reply_to"]["content"], "Original")
        other, _ = get_or_create_private_conversation(self.alice, self.eve)
        foreign = Message.objects.create(conversation=other, sender=self.eve, content="Elsewhere")
        self.assertEqual(self.client.post(reverse("chat:send_api", args=[convo.id]), {"content": "No", "reply_to": foreign.id}).status_code, 400)

    def test_private_conversation_is_not_duplicated(self):
        one, _ = get_or_create_private_conversation(self.alice, self.bob)
        two, _ = get_or_create_private_conversation(self.alice, self.bob)
        self.assertEqual(one.pk, two.pk)
        self.assertEqual(Conversation.objects.count(), 1)

    def test_private_chat_info_and_actions_require_membership(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        group = Conversation.objects.create(name="Shared Team", conversation_type="GROUP", created_by=self.alice)
        ConversationMember.objects.create(conversation=group, user=self.alice, role="OWNER")
        ConversationMember.objects.create(conversation=group, user=self.bob)
        Message.objects.create(conversation=convo, sender=self.bob, content="Secret note")
        info_url = reverse("chat:chat_info", args=[convo.id])
        response = self.client.get(info_url)
        self.assertContains(response, "bob")
        self.assertContains(response, "Shared Team")
        self.assertContains(self.client.get(reverse("chat:conversation", args=[convo.id])), info_url)
        self.assertContains(self.client.get(reverse("chat:chat_search", args=[convo.id]), {"q": "Secret"}), "Secret note")
        self.client.post(reverse("chat:chat_favorite", args=[convo.id]))
        self.assertTrue(ConversationMember.objects.get(conversation=convo, user=self.alice).is_favorite)
        self.client.post(reverse("chat:chat_clear", args=[convo.id]))
        self.assertNotContains(self.client.get(reverse("chat:chat_export", args=[convo.id])), "Secret note")
        self.client.force_login(self.bob)
        self.assertContains(self.client.get(reverse("chat:chat_export", args=[convo.id])), "Secret note")
        self.client.force_login(self.eve)
        self.assertEqual(self.client.get(info_url).status_code, 404)

    def test_in_chat_search_respects_membership_and_hidden_messages(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        visible = Message.objects.create(conversation=convo, sender=self.bob, content="Project update")
        hidden = Message.objects.create(conversation=convo, sender=self.bob, content="Project private")
        deleted = Message.objects.create(conversation=convo, sender=self.bob, content="Project removed", is_deleted=True)
        self.client.post(reverse("chat:delete_api", args=[hidden.id]), {"scope": "me"})
        url = reverse("chat:message_search_api", args=[convo.id])
        response = self.client.get(url, {"q": "PROJECT"})
        self.assertEqual([item["id"] for item in response.json()["results"]], [visible.id])
        self.assertEqual(self.client.get(url, {"q": ""}).json()["results"], [])
        self.client.force_login(self.eve)
        self.assertEqual(self.client.get(url, {"q": "Project"}).status_code, 404)

    def test_chat_messages_do_not_appear_as_notifications(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        Message.objects.create(conversation=convo, sender=self.bob, content="A unique chat message")
        response = self.client.get(reverse("chat:conversation", args=[convo.id]))
        self.assertContains(response, '<span class="message-text">A unique chat message</span>')
        self.assertNotContains(response, 'class="alerts"')
        self.assertContains(response, 'class="message-avatar"')

    def test_edit_message_requires_ownership_and_membership(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        message = Message.objects.create(conversation=convo, sender=self.alice, content="Before")
        url = reverse("chat:edit_api", args=[message.id])
        self.assertEqual(self.client.post(url, {"content": "After"}).status_code, 200)
        message.refresh_from_db()
        self.assertEqual(message.content, "After")
        self.assertTrue(message.is_edited)
        self.assertEqual(self.client.post(url, {"content": "   "}).status_code, 400)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(url, {"content": "Not mine"}).status_code, 404)
        self.client.force_login(self.alice)
        ConversationMember.objects.filter(conversation=convo, user=self.alice).delete()
        self.assertEqual(self.client.post(url, {"content": "Left chat"}).status_code, 404)

    def test_deleted_message_cannot_be_edited(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        message = Message.objects.create(conversation=convo, sender=self.alice, content="Original")
        self.client.post(reverse("chat:delete_api", args=[message.id]), {"scope": "everyone"})
        self.assertEqual(self.client.post(reverse("chat:edit_api", args=[message.id]), {"content": "Restore"}).status_code, 404)
        message.refresh_from_db()
        self.assertTrue(message.is_deleted)
        self.assertEqual(message.content, "")
        response = self.client.get(reverse("chat:conversation", args=[convo.id]))
        self.assertContains(response, "This message was deleted.")
        self.assertNotContains(response, 'class="edit-message"')

    def test_delete_for_me_and_everyone(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        message = Message.objects.create(conversation=convo, sender=self.alice, content="Private removal test")
        url = reverse("chat:delete_api", args=[message.id])
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(url, {"scope": "everyone"}).status_code, 403)
        self.assertEqual(self.client.post(url, {"scope": "me"}).status_code, 200)
        self.assertNotContains(self.client.get(reverse("chat:conversation", args=[convo.id])), "Private removal test")
        self.client.force_login(self.alice)
        self.assertContains(self.client.get(reverse("chat:conversation", args=[convo.id])), "Private removal test")
        self.assertEqual(self.client.post(url, {"scope": "everyone"}).status_code, 200)
        message.refresh_from_db()
        self.assertTrue(message.is_deleted)
        self.assertEqual(message.content, "")
        self.client.force_login(self.eve)
        self.assertEqual(self.client.post(url, {"scope": "me"}).status_code, 404)

    def test_pinning_requires_membership_and_respects_hidden_messages(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        message = Message.objects.create(conversation=convo, sender=self.alice, content="Important note")
        pin_url = reverse("chat:pin_message", args=[message.id])
        self.assertEqual(self.client.get(pin_url).status_code, 405)
        self.assertEqual(self.client.post(pin_url, {"action": "pin"}).status_code, 200)
        convo.refresh_from_db()
        self.assertEqual(convo.pinned_message_id, message.id)
        self.client.force_login(self.bob)
        response = self.client.get(reverse("chat:messages_api", args=[convo.id]))
        self.assertEqual(response.json()["pinned"]["content"], "Important note")
        self.client.post(reverse("chat:delete_api", args=[message.id]), {"scope": "me"})
        response = self.client.get(reverse("chat:messages_api", args=[convo.id]))
        self.assertIsNone(response.json()["pinned"])
        self.assertEqual(self.client.post(pin_url, {"action": "pin"}).status_code, 404)
        self.client.force_login(self.eve)
        self.assertEqual(self.client.post(pin_url, {"action": "pin"}).status_code, 404)
        self.client.force_login(self.alice)
        self.client.post(reverse("chat:delete_api", args=[message.id]), {"scope": "everyone"})
        convo.refresh_from_db()
        self.assertIsNone(convo.pinned_message_id)

    def test_send_and_validate_messages(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        url = reverse("chat:send_api", args=[convo.id])
        self.assertEqual(self.client.post(url, {"content": "Hello"}).status_code, 201)
        self.assertEqual(self.client.post(url, {"content": "   "}).status_code, 400)
        self.assertEqual(
            self.client.post(url, {"content": "x" * 2001}).status_code, 400
        )

    def test_presence_and_read_receipts(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        first = Message.objects.create(conversation=convo, sender=self.alice, content="One")
        second = Message.objects.create(conversation=convo, sender=self.alice, content="Two")
        recipient = Client()
        recipient.force_login(self.bob)
        self.bob.profile.last_seen = timezone.now() - timedelta(minutes=5)
        self.bob.profile.save(update_fields=("last_seen",))
        api = reverse("chat:messages_api", args=[convo.id])
        receipt = self.client.get(api).json()["receipt"]
        self.assertFalse(receipt["online"])
        self.assertIsNone(receipt["last_read_id"])
        self.assertEqual(recipient.post(reverse("accounts:heartbeat")).status_code, 200)
        self.assertTrue(self.client.get(api).json()["receipt"]["online"])
        recipient.get(reverse("chat:conversation", args=[convo.id]))
        self.assertIsNone(self.client.get(api).json()["receipt"]["last_read_id"])
        read_url = reverse("chat:read_api", args=[convo.id])
        self.assertEqual(recipient.post(read_url, {"message_id": second.id}).status_code, 200)
        self.assertEqual(self.client.get(api).json()["receipt"]["last_read_id"], second.id)
        recipient.post(read_url, {"message_id": first.id})
        self.assertEqual(self.client.get(api).json()["receipt"]["last_read_id"], second.id)
        other_convo, _ = get_or_create_private_conversation(self.alice, self.eve)
        unrelated = Message.objects.create(conversation=other_convo, sender=self.eve, content="Private")
        self.assertEqual(recipient.post(read_url, {"message_id": unrelated.id}).status_code, 404)
        self.assertEqual(recipient.post(read_url, {"message_id": "invalid"}).status_code, 400)

    def test_presence_requires_authentication_and_csrf(self):
        self.assertEqual(Client().post(reverse("accounts:heartbeat")).status_code, 302)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        self.assertEqual(csrf_client.post(reverse("accounts:heartbeat")).status_code, 403)

    def test_image_attachment_is_private_and_validated(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        url = reverse("chat:send_api", args=[convo.id])
        with TemporaryDirectory() as directory, patch.object(private_storage, "location", directory):
            image = BytesIO()
            Image.new("RGB", (2, 2), "red").save(image, format="PNG")
            upload = SimpleUploadedFile("photo.png", image.getvalue(), content_type="image/png")
            response = self.client.post(url, {"content": "", "attachment": upload})
            self.assertEqual(response.status_code, 201)
            attachment_url = response.json()["message"]["attachment_url"]
            attachment_response = self.client.get(attachment_url)
            self.assertEqual(attachment_response.status_code, 200)
            attachment_response.close()
            self.client.force_login(self.eve)
            self.assertEqual(self.client.get(attachment_url).status_code, 404)
            self.client.force_login(self.alice)
            invalid = SimpleUploadedFile("fake.png", b"not an image", content_type="image/png")
            self.assertEqual(self.client.post(url, {"attachment": invalid}).status_code, 400)

    def test_audio_attachment_upload(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        with TemporaryDirectory() as directory, patch.object(private_storage, "location", directory):
            audio = SimpleUploadedFile("voice.wav", b"RIFF\x04\x00\x00\x00WAVEdata", content_type="audio/wav")
            response = self.client.post(reverse("chat:send_api", args=[convo.id]), {"attachment": audio})
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json()["message"]["attachment_type"], "audio")

    def test_recorded_webm_is_private_and_available_to_members(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        with TemporaryDirectory() as directory, patch.object(private_storage, "location", directory):
            voice = SimpleUploadedFile("voice-message.webm", b"\x1a\x45\xdf\xa3voice", content_type="audio/webm")
            response = self.client.post(reverse("chat:send_api", args=[convo.id]), {"attachment": voice})
            self.assertEqual(response.status_code, 201)
            url = response.json()["message"]["attachment_url"]
            self.client.force_login(self.bob)
            attachment_response = self.client.get(url)
            self.assertEqual(attachment_response.status_code, 200)
            attachment_response.close()
            self.client.force_login(self.eve)
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_access_and_edit_are_authorized(self):
        convo, _ = get_or_create_private_conversation(self.bob, self.eve)
        self.assertEqual(
            self.client.get(reverse("chat:conversation", args=[convo.id])).status_code,
            404,
        )
        mine = Message.objects.create(
            conversation=convo, sender=self.bob, content="private"
        )
        self.assertEqual(
            self.client.post(
                reverse("chat:edit_api", args=[mine.id]), {"content": "oops"}
            ).status_code,
            404,
        )

    def test_group_creation(self):
        response = self.client.post(
            reverse("chat:create_group"),
            {"name": "Study group", "members": [self.bob.id]},
        )
        group = Conversation.objects.get(name="Study group")
        self.assertRedirects(response, reverse("chat:conversation", args=[group.id]))
        self.assertEqual(group.members.count(), 2)

    def test_private_call_signaling_and_authorization(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        start_url = reverse("chat:start_call", args=[convo.id])
        response = self.client.post(start_url, {"kind": "video"})
        self.assertEqual(response.status_code, 201)
        call_id = response.json()["call"]["id"]
        self.assertEqual(self.client.post(start_url, {"kind": "audio"}).status_code, 409)
        action = reverse("chat:call_action", args=[call_id])
        signal = reverse("chat:call_signal", args=[call_id])
        state = reverse("chat:call_state", args=[call_id])
        self.assertEqual(self.client.post(action, {"action": "accept"}).status_code, 403)
        self.client.force_login(self.eve)
        self.assertEqual(self.client.get(state).status_code, 404)
        self.assertEqual(self.client.post(signal, {"kind": "offer", "payload": "{}"}).status_code, 404)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("chat:incoming_call")).json()["call"]["id"], call_id)
        self.assertEqual(self.client.post(action, {"action": "accept"}).status_code, 200)
        self.assertEqual(self.client.post(signal, {"kind": "offer", "payload": json.dumps({"type": "offer", "sdp": "test"})}).status_code, 403)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(signal, {"kind": "offer", "payload": json.dumps({"type": "offer", "sdp": "test"})}).status_code, 200)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(state).json()["signals"][0]["kind"], "offer")
        self.assertEqual(self.client.post(action, {"action": "end"}).status_code, 200)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(state).json()["call"]["status"], "ended")
        self.assertEqual(self.client.post(signal, {"kind": "candidate", "payload": json.dumps({"candidate": "x"})}).status_code, 409)

    def test_calls_require_csrf_and_do_not_support_groups(self):
        convo, _ = get_or_create_private_conversation(self.alice, self.bob)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        self.assertEqual(csrf_client.post(reverse("chat:start_call", args=[convo.id]), {"kind": "audio"}).status_code, 403)
        group = Conversation.objects.create(name="Team", conversation_type="GROUP", created_by=self.alice)
        ConversationMember.objects.create(conversation=group, user=self.alice, role="OWNER")
        self.assertEqual(self.client.post(reverse("chat:start_call", args=[group.id]), {"kind": "audio"}).status_code, 404)

    def test_group_admin_permissions(self):
        group = Conversation.objects.create(name="Team", conversation_type="GROUP", created_by=self.alice)
        ConversationMember.objects.create(conversation=group, user=self.alice, role="OWNER")
        bob = ConversationMember.objects.create(conversation=group, user=self.bob)
        url = reverse("chat:group_members", args=[group.id])
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(url, {"action": "promote", "user_id": self.bob.id}).status_code, 403)
        self.client.force_login(self.eve)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(url, {"action": "promote", "user_id": self.bob.id}).status_code, 302)
        bob.refresh_from_db()
        self.assertEqual(bob.role, "ADMIN")
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(url, {"action": "add", "user_id": self.eve.id}).status_code, 302)
        self.assertTrue(ConversationMember.objects.filter(conversation=group, user=self.eve).exists())
        self.assertEqual(self.client.post(url, {"action": "promote", "user_id": self.eve.id}).status_code, 403)
        self.assertEqual(self.client.post(url, {"action": "remove", "user_id": self.alice.id}).status_code, 403)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(url, {"action": "demote", "user_id": self.bob.id}).status_code, 302)
        bob.refresh_from_db()
        self.assertEqual(bob.role, "MEMBER")
        self.assertEqual(self.client.post(reverse("chat:leave_group", args=[group.id])).status_code, 302)
        self.assertTrue(ConversationMember.objects.filter(conversation=group, user=self.alice, role="OWNER").exists())

    def test_group_info_restrictions_and_personal_controls(self):
        group = Conversation.objects.create(name="Team", conversation_type="GROUP", created_by=self.alice)
        ConversationMember.objects.create(conversation=group, user=self.alice, role="OWNER")
        bob = ConversationMember.objects.create(conversation=group, user=self.bob, role="MEMBER")
        Message.objects.create(conversation=group, sender=self.alice, content="Project notes")
        details = reverse("chat:group_details", args=[group.id])
        self.assertEqual(self.client.post(details, {"name": "New team", "description": "Welcome"}).status_code, 302)
        group.refresh_from_db()
        self.assertEqual(group.description, "Welcome")
        self.client.post(reverse("chat:group_restricted", args=[group.id]))
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(details, {"name": "No", "description": "No"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("chat:send_api", args=[group.id]), {"content": "Hello"}).status_code, 403)
        self.client.post(reverse("chat:group_tag", args=[group.id]), {"tag": "Designer"})
        self.client.post(reverse("chat:group_favorite", args=[group.id]))
        bob.refresh_from_db()
        self.assertEqual(bob.member_tag, "Designer")
        self.assertTrue(bob.is_favorite)
        self.assertContains(self.client.get(reverse("chat:group_search", args=[group.id]), {"q": "notes"}), "Project notes")
        self.assertContains(self.client.get(reverse("chat:group_export", args=[group.id])), "Project notes")
        self.client.post(reverse("chat:group_clear", args=[group.id]))
        self.assertNotContains(self.client.get(reverse("chat:group_export", args=[group.id])), "Project notes")
        self.client.force_login(self.alice)
        self.assertContains(self.client.get(reverse("chat:group_export", args=[group.id])), "Project notes")
        self.client.force_login(self.eve)
        self.assertEqual(self.client.get(reverse("chat:group_export", args=[group.id])).status_code, 404)

    def test_group_icon_permissions_and_validation(self):
        group = Conversation.objects.create(name="Team", conversation_type="GROUP", created_by=self.alice)
        ConversationMember.objects.create(conversation=group, user=self.alice, role="OWNER")
        ConversationMember.objects.create(conversation=group, user=self.bob, role="ADMIN")
        ConversationMember.objects.create(conversation=group, user=self.eve, role="MEMBER")
        url = reverse("chat:update_group_icon", args=[group.id])
        storage = Conversation._meta.get_field("icon").storage
        with TemporaryDirectory() as directory, patch.object(storage, "location", directory):
            data = BytesIO()
            Image.new("RGB", (3, 3), "blue").save(data, format="PNG")
            self.client.force_login(self.eve)
            self.assertEqual(self.client.post(url, {"icon": SimpleUploadedFile("icon.png", data.getvalue(), content_type="image/png")}).status_code, 403)
            self.client.force_login(self.bob)
            self.assertEqual(self.client.post(url, {"icon": SimpleUploadedFile("icon.png", data.getvalue(), content_type="image/png")}).status_code, 302)
            group.refresh_from_db()
            self.assertTrue(group.icon)
            response = self.client.get(reverse("chat:group_icon", args=[group.id]))
            self.assertEqual(response.status_code, 200)
            response.close()
            outsider = User.objects.create_user("outsider", password="SecurePass123!")
            self.client.force_login(outsider)
            self.assertEqual(self.client.get(reverse("chat:group_icon", args=[group.id])).status_code, 404)
            self.client.logout()
            self.assertEqual(self.client.get(reverse("chat:group_icon", args=[group.id])).status_code, 302)
            self.client.force_login(self.bob)
            self.client.post(url, {"icon": SimpleUploadedFile("bad.png", b"not an image", content_type="image/png")})
            old_icon = group.icon.name
            group.refresh_from_db()
            self.assertEqual(group.icon.name, old_icon)

    def test_group_message_shows_sender_in_page_and_poll(self):
        group = Conversation.objects.create(name="Team", conversation_type="GROUP", created_by=self.alice)
        ConversationMember.objects.create(conversation=group, user=self.alice)
        ConversationMember.objects.create(conversation=group, user=self.bob)
        Message.objects.create(conversation=group, sender=self.bob, content="Hello group")
        response = self.client.get(reverse("chat:conversation", args=[group.id]))
        self.assertContains(response, 'class="message-sender">bob</strong>')
        self.assertContains(response, 'class="message-avatar"')
        response = self.client.get(reverse("chat:messages_api", args=[group.id]))
        self.assertEqual(response.json()["messages"][0]["sender_initials"], "B")
