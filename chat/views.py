from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q, Count, Prefetch
from django.http import JsonResponse, HttpResponse, HttpResponseForbidden, FileResponse, Http404
from django.urls import reverse
from pathlib import Path
from datetime import timedelta
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from .forms import GroupForm, GroupIconForm, GroupDetailsForm, MessageForm, MessageEditForm, SearchForm
from .models import Conversation, ConversationMember, Message, HiddenMessage, MessageReaction, CallSession, HiddenCall, ScheduledMessage
from django.utils.dateparse import parse_datetime
from .services import get_or_create_private_conversation


def membership_or_403(user, conversation_id):
    return get_object_or_404(
        Conversation.objects.prefetch_related("memberships__user__profile"),
        pk=conversation_id,
        memberships__user=user,
    )


def serialize_reactions(message, user):
    reactions = (
        message.reactions.values("emoji")
        .annotate(count=Count("id"), mine=Count("id", filter=Q(user=user)))
        .order_by("emoji")
    )
    return [
        {"emoji": reaction["emoji"], "count": reaction["count"], "mine": bool(reaction["mine"])}
        for reaction in reactions
    ]


def serialize_call_log(call, user):
    outgoing = call.caller_id == user.id
    if call.status == "ringing":
        label = "Outgoing call" if outgoing else "Incoming call"
    elif call.status == "accepted":
        label = "Call in progress"
    elif call.was_answered is False:
        label = "Unanswered call" if outgoing else "Missed call"
    else:
        label = "Outgoing call" if outgoing else "Incoming call"
    return {"id": str(call.id), "kind": call.kind, "label": label, "outgoing": outgoing,
            "missed": call.status == "ended" and call.was_answered is False and not outgoing,
            "created_at": call.created_at.isoformat(),
            "time": timezone.localtime(call.created_at).strftime("%I:%M %p")}


def serialize_message(message, user):
    return {
        "id": message.id,
        "content": (
            "This message was deleted." if message.is_deleted else message.content
        ),
        "sender_id": message.sender_id,
        "sender": message.sender.profile.display_name or message.sender.username,
        "sender_initials": message.sender.profile.initials,
        "sender_avatar": message.sender.profile.avatar.url if message.sender.profile.avatar else None,
        "created_at": message.created_at.isoformat(),
        "time": message.created_at.strftime("%I:%M %p"),
        "is_edited": message.is_edited,
        "is_deleted": message.is_deleted,
        "mine": message.sender_id == user.id,
        "attachment_url": reverse("chat:attachment", args=[message.id]) if message.attachment and not message.is_deleted else None,
        "attachment_type": message.attachment_type if not message.is_deleted else "",
        "reactions": serialize_reactions(message, user) if not message.is_deleted else [],
        "reply_to": (
            {
                "id": message.reply_to_id,
                "sender": message.reply_to.sender.profile.display_name or message.reply_to.sender.username,
                "content": "This message was deleted." if message.reply_to.is_deleted else (message.reply_to.content or "Attachment"),
            }
            if message.reply_to_id else None
        ),
    }


def visible_pinned_message(conversation, user):
    if not conversation.pinned_message_id:
        return None
    return conversation.messages.filter(pk=conversation.pinned_message_id, is_deleted=False).exclude(hidden_by__user=user).select_related("sender__profile").first()


def private_receipt(conversation, user):
    """Return aggregate recipient activity and the oldest read cursor."""
    recipients = list(conversation.memberships.exclude(user=user).select_related("user__profile", "last_read_message"))
    is_group = conversation.conversation_type == Conversation.Type.GROUP
    if not recipients and not is_group:
        return None
    cutoff = timezone.now() - timedelta(seconds=45)
    online = bool(recipients) and all(member.user.is_active and member.user.last_login and member.user.profile.last_seen >= cutoff for member in recipients)
    cursors = [member.last_read_message_id if member.last_read_message and member.last_read_message.conversation_id == conversation.id else None for member in recipients]
    last_read_id = min(cursors) if cursors and all(cursor is not None for cursor in cursors) else None
    return {"online": bool(online), "last_read_id": last_read_id, "is_group": is_group}


@login_required
def dashboard(request):
    conversations = (
        Conversation.objects.filter(memberships__user=request.user)
        .select_related("created_by")
        .prefetch_related("memberships__user__profile", Prefetch("messages", queryset=Message.objects.exclude(hidden_by__user=request.user), to_attr="visible_messages"))
        .order_by("-memberships__is_favorite", "-updated_at")
        .distinct()
    )
    last_id = request.session.get("last_conversation_id")
    active = next((c for c in conversations if c.id == last_id), conversations.first())
    return render(
        request,
        "chat/dashboard.html",
        {"conversations": conversations, "active": active, "search_form": SearchForm()},
    )


@login_required
@require_GET
def call_history(request):
    query = request.GET.get("q", "").strip()[:100]
    calls = CallSession.objects.filter(
        conversation__memberships__user=request.user
    ).filter(Q(caller=request.user) | Q(callee=request.user)).exclude(hidden_by__user=request.user).select_related(
        "caller__profile", "callee__profile", "conversation"
    ).order_by("-created_at")
    entries = []
    for call in calls:
        other = call.callee if call.caller_id == request.user.id else call.caller
        name = other.profile.display_name or other.username
        if query and query.casefold() not in name.casefold() and query.casefold() not in other.username.casefold():
            continue
        entries.append({"call": call, "other": other, "name": name, "details": serialize_call_log(call, request.user)})
    favorites = ConversationMember.objects.filter(
        user=request.user, is_favorite=True, conversation__conversation_type=Conversation.Type.PRIVATE
    ).select_related("conversation").prefetch_related("conversation__memberships__user__profile")
    favorite_entries = []
    for membership in favorites:
        other = next((member.user for member in membership.conversation.memberships.all() if member.user_id != request.user.id), None)
        if other:
            favorite_entries.append({"conversation": membership.conversation, "other": other})
    context = {"entries": entries, "favorites": favorite_entries, "query": query}
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return render(request, "includes/calls_sidebar.html", context)
    context["calls_active"] = True
    return render(request, "chat/dashboard.html", context)


@login_required
@require_POST
def delete_call_log(request, call_id):
    call = get_object_or_404(CallSession.objects.filter(Q(caller=request.user) | Q(callee=request.user)), pk=call_id, conversation__memberships__user=request.user)
    if call.status != CallSession.Status.ENDED:
        return JsonResponse({"error": "You can delete the call log after the call ends."}, status=400)
    HiddenCall.objects.get_or_create(call=call, user=request.user)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"deleted": True})
    messages.success(request, "Call removed from your history.")
    return redirect("chat:call_history")


@login_required
@require_GET
def scheduled_messages(request):
    entries = ScheduledMessage.objects.filter(sender=request.user, status__in=("pending", "failed")).select_related("conversation").prefetch_related("conversation__memberships__user__profile").order_by("send_at", "id")
    context = {"scheduled_entries": entries}
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return render(request, "includes/scheduled_sidebar.html", context)
    context["scheduled_active"] = True
    return render(request, "chat/dashboard.html", context)


@login_required
@require_POST
def schedule_message(request, conversation_id):
    convo = membership_or_403(request.user, conversation_id)
    member = get_object_or_404(ConversationMember, conversation=convo, user=request.user)
    if convo.conversation_type == Conversation.Type.GROUP and convo.restricted and member.role not in ("OWNER", "ADMIN"):
        return JsonResponse({"error": "Only group admins can send messages in this group."}, status=403)
    content = request.POST.get("content", "").strip()
    if not content or len(content) > 2000:
        return JsonResponse({"error": "Enter a message of up to 2,000 characters."}, status=400)
    try:
        send_at = parse_datetime(request.POST.get("send_at", ""))
    except (ValueError, OverflowError):
        send_at = None
    if not send_at or timezone.is_naive(send_at) or send_at <= timezone.now():
        return JsonResponse({"error": "Choose a valid future date and time."}, status=400)
    item = ScheduledMessage.objects.create(conversation=convo, sender=request.user, content=content, send_at=send_at)
    return JsonResponse({"id": item.id, "send_at": item.send_at.isoformat()}, status=201)


@login_required
@require_POST
def cancel_scheduled_message(request, scheduled_id):
    item = get_object_or_404(ScheduledMessage, pk=scheduled_id, sender=request.user)
    changed = ScheduledMessage.objects.filter(pk=item.pk, sender=request.user, status=ScheduledMessage.Status.PENDING).update(status=ScheduledMessage.Status.CANCELLED)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"cancelled": bool(changed)}, status=200 if changed else 409)
    messages.info(request, "Scheduled message cancelled." if changed else "This message is no longer pending.")
    return redirect("chat:scheduled_messages")


@login_required
def discover(request):
    form = SearchForm(request.GET)
    users = User.objects.exclude(pk=request.user.pk).select_related("profile")
    if form.is_valid() and form.cleaned_data["query"]:
        q = form.cleaned_data["query"]
        users = users.filter(
            Q(username__icontains=q) | Q(profile__display_name__icontains=q)
        )
    return render(request, "chat/discover.html", {"users": users, "form": form})


@login_required
@require_POST
def start_private(request, user_id):
    other = get_object_or_404(User, pk=user_id)
    if other == request.user:
        messages.error(request, "You cannot start a chat with yourself.")
        return redirect("chat:discover")
    conversation, _ = get_or_create_private_conversation(request.user, other)
    return redirect("chat:conversation", conversation_id=conversation.id)


@login_required
def conversation(request, conversation_id):
    convo = membership_or_403(request.user, conversation_id)
    conversations = (
        Conversation.objects.filter(memberships__user=request.user)
        .prefetch_related("memberships__user__profile", Prefetch("messages", queryset=Message.objects.exclude(hidden_by__user=request.user), to_attr="visible_messages"))
        .order_by("-memberships__is_favorite", "-updated_at")
        .distinct()
    )
    request.session["last_conversation_id"] = convo.id
    messages_qs = convo.messages.exclude(hidden_by__user=request.user).select_related("sender__profile", "reply_to__sender__profile")
    return render(
        request,
        "chat/conversation.html",
        {"conversation": convo, "conversations": conversations, "active": convo, "chat_messages": messages_qs, "pinned_message": visible_pinned_message(convo, request.user), "message_form": MessageForm(), "can_send": not convo.restricted or ConversationMember.objects.filter(conversation=convo, user=request.user, role__in=("OWNER", "ADMIN")).exists()},
    )


@login_required
def create_group(request):
    initial = {}
    source_id = request.GET.get("from")
    if request.method == "GET" and source_id and source_id.isdigit():
        source = membership_or_403(request.user, int(source_id))
        if source.conversation_type != Conversation.Type.GROUP:
            raise Http404
        initial = {"members": source.members.exclude(pk=request.user.pk).values_list("pk", flat=True)}
    form = GroupForm(request.POST or None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            convo = form.save(commit=False)
            convo.conversation_type = Conversation.Type.GROUP
            convo.created_by = request.user
            convo.save()
            ConversationMember.objects.create(
                conversation=convo,
                user=request.user,
                role=ConversationMember.Role.OWNER,
            )
            ConversationMember.objects.bulk_create(
                [
                    ConversationMember(conversation=convo, user=user)
                    for user in form.cleaned_data["members"]
                ]
            )
        return redirect("chat:conversation", conversation_id=convo.id)
    return render(request, "chat/create_group.html", {"form": form})


@login_required
@require_POST
def leave_group(request, conversation_id):
    convo = membership_or_403(request.user, conversation_id)
    if convo.conversation_type != Conversation.Type.GROUP:
        return JsonResponse({"error": "Not a group."}, status=400)
    if ConversationMember.objects.filter(conversation=convo, user=request.user, role=ConversationMember.Role.OWNER).exists():
        messages.error(request, "The group owner cannot leave the group.")
        return redirect("chat:group_members", conversation_id=convo.id)
    ConversationMember.objects.filter(conversation=convo, user=request.user).delete()
    messages.info(request, "You left the group.")
    return redirect("chat:dashboard")


@login_required
@require_http_methods(["GET", "POST"])
def group_members(request, conversation_id):
    convo = membership_or_403(request.user, conversation_id)
    if convo.conversation_type != Conversation.Type.GROUP:
        raise Http404
    actor = get_object_or_404(ConversationMember, conversation=convo, user=request.user)
    if request.method == "POST":
        action = request.POST.get("action")
        if actor.role not in (ConversationMember.Role.OWNER, ConversationMember.Role.ADMIN):
            return HttpResponseForbidden("Only group owners and admins can manage members.")
        try:
            user_id = int(request.POST.get("user_id", ""))
        except (TypeError, ValueError):
            return JsonResponse({"error": "Choose a valid member."}, status=400)
        with transaction.atomic():
            # Lock the acting membership and target while applying permission checks.
            actor = get_object_or_404(ConversationMember.objects.select_for_update(), conversation=convo, user=request.user)
            if actor.role not in (ConversationMember.Role.OWNER, ConversationMember.Role.ADMIN):
                return HttpResponseForbidden("You no longer manage this group.")
            if action == "add":
                user = get_object_or_404(User, pk=user_id, is_active=True)
                _, created = ConversationMember.objects.get_or_create(conversation=convo, user=user)
                messages.success(request, "Member added." if created else "That person is already a member.")
            elif action in ("promote", "demote"):
                if actor.role != ConversationMember.Role.OWNER:
                    return HttpResponseForbidden("Only the owner can change admin roles.")
                member = get_object_or_404(ConversationMember.objects.select_for_update(), conversation=convo, user_id=user_id)
                if member.role == ConversationMember.Role.OWNER:
                    return HttpResponseForbidden("The owner role cannot be changed.")
                member.role = ConversationMember.Role.ADMIN if action == "promote" else ConversationMember.Role.MEMBER
                member.save(update_fields=("role",))
                messages.success(request, "Group role updated.")
            elif action == "remove":
                member = get_object_or_404(ConversationMember.objects.select_for_update(), conversation=convo, user_id=user_id)
                if member.role == ConversationMember.Role.OWNER or member.user_id == actor.user_id or (actor.role == ConversationMember.Role.ADMIN and member.role == ConversationMember.Role.ADMIN):
                    return HttpResponseForbidden("You cannot remove this member.")
                member.delete()
                messages.success(request, "Member removed.")
            else:
                return JsonResponse({"error": "Invalid action."}, status=400)
        return redirect("chat:group_members", conversation_id=convo.id)
    memberships = convo.memberships.select_related("user__profile").order_by("joined_at")
    available_users = User.objects.filter(is_active=True).exclude(conversation_memberships__conversation=convo).select_related("profile").order_by("username")
    return render(request, "chat/group_members.html", {"conversation": convo, "membership": actor, "memberships": memberships, "available_users": available_users})


def group_and_member(user, conversation_id):
    convo = membership_or_403(user, conversation_id)
    if convo.conversation_type != Conversation.Type.GROUP:
        raise Http404
    member = get_object_or_404(ConversationMember, conversation=convo, user=user)
    return convo, member


def conversation_and_member(user, conversation_id):
    convo = membership_or_403(user, conversation_id)
    return convo, get_object_or_404(ConversationMember, conversation=convo, user=user)


@login_required
@require_GET
def chat_info(request, conversation_id):
    convo, member = conversation_and_member(request.user, conversation_id)
    if convo.conversation_type == Conversation.Type.GROUP:
        return redirect("chat:group_members", conversation_id=convo.id)
    other = get_object_or_404(convo.members.exclude(pk=request.user.pk).select_related("profile"))
    shared_groups = Conversation.objects.filter(conversation_type=Conversation.Type.GROUP, memberships__user=request.user).filter(memberships__user=other).distinct().order_by("name")
    media = convo.messages.filter(is_deleted=False, attachment_type="image").exclude(hidden_by__user=request.user).order_by("-id")[:6]
    return render(request, "chat/chat_info.html", {"conversation": convo, "membership": member, "other": other, "media": media, "shared_groups": shared_groups})


@login_required
@require_http_methods(["GET", "POST"])
def group_details(request, conversation_id):
    convo, member = group_and_member(request.user, conversation_id)
    if member.role not in (ConversationMember.Role.OWNER, ConversationMember.Role.ADMIN):
        return HttpResponseForbidden("Only group admins can edit group details.")
    form = GroupDetailsForm(request.POST or None, instance=convo)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Group details updated.")
        return redirect("chat:group_members", conversation_id=convo.id)
    return render(request, "chat/group_details.html", {"form": form, "conversation": convo})


@login_required
@require_POST
def group_tag(request, conversation_id):
    convo, member = group_and_member(request.user, conversation_id)
    tag = request.POST.get("tag", "").strip()
    if len(tag) > 40:
        messages.error(request, "Member tags must be 40 characters or fewer.")
    else:
        member.member_tag = tag
        member.save(update_fields=("member_tag",))
        messages.success(request, "Your member tag was updated.")
    return redirect("chat:group_members", conversation_id=convo.id)


@login_required
@require_POST
def group_favorite(request, conversation_id):
    convo, member = conversation_and_member(request.user, conversation_id)
    member.is_favorite = not member.is_favorite
    member.save(update_fields=("is_favorite",))
    messages.success(request, "Favorites updated.")
    return redirect("chat:chat_info", conversation_id=convo.id)


@login_required
@require_POST
def group_restricted(request, conversation_id):
    convo, member = group_and_member(request.user, conversation_id)
    if member.role not in (ConversationMember.Role.OWNER, ConversationMember.Role.ADMIN):
        return HttpResponseForbidden("Only group admins can change this setting.")
    convo.restricted = not convo.restricted
    convo.save(update_fields=("restricted",))
    messages.success(request, "Group posting permissions updated.")
    return redirect("chat:group_members", conversation_id=convo.id)


@login_required
@require_POST
def group_clear(request, conversation_id):
    convo, _ = conversation_and_member(request.user, conversation_id)
    ids = convo.messages.values_list("id", flat=True)
    HiddenMessage.objects.bulk_create([HiddenMessage(message_id=message_id, user=request.user) for message_id in ids], ignore_conflicts=True)
    messages.success(request, "Chat cleared for you. Other members still have their messages.")
    return redirect("chat:conversation", conversation_id=convo.id)


@login_required
@require_GET
def group_export(request, conversation_id):
    convo, _ = conversation_and_member(request.user, conversation_id)
    lines = [f"ChatSphere conversation: {convo.name or 'Private chat'}", ""]
    for msg in convo.messages.exclude(hidden_by__user=request.user).select_related("sender__profile").iterator():
        text = "[Message deleted]" if msg.is_deleted else msg.content or "[Attachment]"
        lines.append(f"[{timezone.localtime(msg.created_at):%Y-%m-%d %H:%M}] {msg.sender.profile.display_name or msg.sender.username}: {text}")
        if msg.attachment and not msg.is_deleted and msg.content:
            lines.append("[Attachment omitted from export]")
    response = HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="chatsphere-group.txt"'
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_GET
def group_search(request, conversation_id):
    convo, _ = conversation_and_member(request.user, conversation_id)
    query = request.GET.get("q", "").strip()[:200]
    results = convo.messages.none()
    if query:
        results = convo.messages.exclude(hidden_by__user=request.user).filter(is_deleted=False, content__icontains=query).select_related("sender__profile")
    return render(request, "chat/group_search.html", {"conversation": convo, "query": query, "results": results})


@login_required
@require_GET
def message_search_api(request, conversation_id):
    convo = membership_or_403(request.user, conversation_id)
    query = request.GET.get("q", "").strip()[:200]
    results = []
    if query:
        found = convo.messages.exclude(hidden_by__user=request.user).filter(is_deleted=False, content__icontains=query).select_related("sender__profile").order_by("-id")[:100]
        results = [{"id": message.id, "sender": message.sender.profile.display_name or message.sender.username, "content": message.content, "time": timezone.localtime(message.created_at).strftime("%b %d, %Y · %I:%M %p")} for message in found]
    response = JsonResponse({"results": results})
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_GET
def similar_group(request, conversation_id):
    convo, _ = group_and_member(request.user, conversation_id)
    return redirect(f"{reverse('chat:create_group')}?from={convo.pk}")


@login_required
@require_POST
def update_group_icon(request, conversation_id):
    convo = membership_or_403(request.user, conversation_id)
    if convo.conversation_type != Conversation.Type.GROUP:
        raise Http404
    with transaction.atomic():
        membership = get_object_or_404(ConversationMember.objects.select_for_update(), conversation=convo, user=request.user)
        if membership.role not in (ConversationMember.Role.OWNER, ConversationMember.Role.ADMIN):
            return HttpResponseForbidden("Only group owners and admins can change the group icon.")
        form = GroupIconForm(request.POST, request.FILES)
        if form.is_valid():
            convo.icon = form.cleaned_data["icon"]
            convo.save(update_fields=("icon",))
            messages.success(request, "Group icon updated.")
        else:
            messages.error(request, " ".join(form.errors.get("icon", ["Could not update the group icon."])))
    return redirect("chat:group_members", conversation_id=convo.id)


@login_required
@require_GET
def group_icon(request, conversation_id):
    convo = membership_or_403(request.user, conversation_id)
    if convo.conversation_type != Conversation.Type.GROUP or not convo.icon:
        raise Http404
    types = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    try:
        response = FileResponse(convo.icon.open("rb"), content_type=types.get(Path(convo.icon.name).suffix.lower(), "application/octet-stream"))
    except FileNotFoundError:
        raise Http404
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
def user_profile(request, username):
    user = get_object_or_404(User.objects.select_related("profile"), username=username)
    return render(
        request, "accounts/profile.html", {"profile": user.profile, "public": True}
    )


@login_required
@require_GET
def messages_api(request, conversation_id):
    convo = membership_or_403(request.user, conversation_id)
    after = request.GET.get("after", "0")
    try:
        after = int(after)
    except ValueError:
        return JsonResponse({"error": "Invalid message cursor."}, status=400)
    qs = convo.messages.filter(id__gt=after).exclude(hidden_by__user=request.user).select_related("sender__profile", "reply_to__sender__profile")
    pinned = visible_pinned_message(convo, request.user)
    return JsonResponse(
        {
            "messages": [serialize_message(msg, request.user) for msg in qs],
            "reaction_updates": [
                {"id": msg.id, "reactions": serialize_reactions(msg, request.user)}
                for msg in convo.messages.exclude(hidden_by__user=request.user).filter(is_deleted=False)
            ],
            "deleted_ids": list(convo.messages.filter(id__lte=after, is_deleted=True).values_list("id", flat=True)),
            "pinned": serialize_message(pinned, request.user) if pinned else None,
            "receipt": private_receipt(convo, request.user),
            "calls": [serialize_call_log(call, request.user) for call in convo.calls.exclude(hidden_by__user=request.user).filter(Q(caller=request.user) | Q(callee=request.user)).order_by("created_at")],
        }
    )


@login_required
@require_POST
def send_api(request, conversation_id):
    convo = membership_or_403(request.user, conversation_id)
    if convo.conversation_type == Conversation.Type.GROUP and convo.restricted and not ConversationMember.objects.filter(conversation=convo, user=request.user, role__in=("OWNER", "ADMIN")).exists():
        return JsonResponse({"errors": {"__all__": ["Only group admins can send messages in this group."]}}, status=403)
    form = MessageForm(request.POST, request.FILES)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)
    message = form.save(commit=False)
    message.conversation = convo
    message.sender = request.user
    message.attachment_type = getattr(form, "attachment_type", "")
    reply_to_id = request.POST.get("reply_to")
    if reply_to_id:
        try:
            message.reply_to = convo.messages.exclude(hidden_by__user=request.user).get(pk=int(reply_to_id), is_deleted=False)
        except (ValueError, Message.DoesNotExist):
            return JsonResponse({"errors": {"reply_to": ["Choose a message from this conversation."]}}, status=400)
    message.save()
    Conversation.objects.filter(pk=convo.pk).update(updated_at=timezone.now())
    return JsonResponse(
        {"message": serialize_message(message, request.user)}, status=201
    )


@login_required
@require_POST
def read_api(request, conversation_id):
    convo = membership_or_403(request.user, conversation_id)
    raw = request.POST.get("message_id")
    if raw:
        try:
            message_id = int(raw)
        except ValueError:
            return JsonResponse({"error": "Invalid message ID."}, status=400)
        last = get_object_or_404(convo.messages.exclude(hidden_by__user=request.user), pk=message_id)
    else:
        last = convo.messages.exclude(hidden_by__user=request.user).order_by("id").last()
    if last:
        ConversationMember.objects.filter(conversation=convo, user=request.user).filter(Q(last_read_message__isnull=True) | Q(last_read_message_id__lt=last.id)).update(last_read_message=last)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def edit_api(request, message_id):
    message = get_object_or_404(Message, pk=message_id, sender=request.user, conversation__memberships__user=request.user, is_deleted=False)
    form = MessageEditForm(request.POST, instance=message)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)
    changed = Message.objects.filter(pk=message.pk, sender=request.user, is_deleted=False, conversation__memberships__user=request.user).update(content=form.cleaned_data["content"], is_edited=True, updated_at=timezone.now())
    if not changed:
        raise Http404
    message.refresh_from_db()
    return JsonResponse({"message": serialize_message(message, request.user)})


@login_required
@require_POST
def delete_api(request, message_id):
    message = get_object_or_404(Message, pk=message_id, conversation__memberships__user=request.user)
    scope = request.POST.get("scope", "everyone")
    if scope == "me":
        HiddenMessage.objects.get_or_create(message=message, user=request.user)
        return JsonResponse({"id": message.id, "scope": "me"})
    if scope != "everyone":
        return JsonResponse({"error": "Invalid deletion option."}, status=400)
    if message.sender_id != request.user.id:
        return JsonResponse({"error": "Only the sender can delete for everyone."}, status=403)
    message.content = ""
    message.is_deleted = True
    message.save(update_fields=("content", "is_deleted", "updated_at"))
    Conversation.objects.filter(pk=message.conversation_id, pinned_message=message).update(pinned_message=None)
    return JsonResponse({"id": message.id, "deleted": True, "scope": "everyone"})


@login_required
@require_POST
def pin_message(request, message_id):
    action = request.POST.get("action")
    if action not in ("pin", "unpin"):
        return JsonResponse({"error": "Invalid pin action."}, status=400)
    with transaction.atomic():
        message = get_object_or_404(Message.objects.select_for_update().exclude(hidden_by__user=request.user), pk=message_id, conversation__memberships__user=request.user, is_deleted=False)
        convo = get_object_or_404(Conversation.objects.select_for_update(), pk=message.conversation_id, memberships__user=request.user)
        if action == "pin":
            convo.pinned_message = message
            convo.save(update_fields=("pinned_message",))
        elif convo.pinned_message_id == message.id:
            convo.pinned_message = None
            convo.save(update_fields=("pinned_message",))
    pinned = visible_pinned_message(convo, request.user)
    return JsonResponse({"pinned": serialize_message(pinned, request.user) if pinned else None})


@login_required
@require_POST
def react_api(request, message_id):
    emoji = request.POST.get("emoji", "")
    allowed = {"👍", "❤️", "😂", "😮", "😢", "🙏"}
    if emoji not in allowed:
        return JsonResponse({"error": "Choose a supported reaction."}, status=400)
    message = get_object_or_404(
        Message.objects.exclude(hidden_by__user=request.user),
        pk=message_id,
        conversation__memberships__user=request.user,
        is_deleted=False,
    )
    reaction, created = MessageReaction.objects.get_or_create(message=message, user=request.user, emoji=emoji)
    if not created:
        reaction.delete()
    return JsonResponse({"id": message.id, "reactions": serialize_reactions(message, request.user)})


@login_required
@require_GET
def attachment(request, message_id):
    message = get_object_or_404(Message.objects.exclude(hidden_by__user=request.user), pk=message_id, conversation__memberships__user=request.user, is_deleted=False)
    if not message.attachment:
        raise Http404
    content_types = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".m4a": "audio/mp4", ".webm": "audio/webm"}
    try:
        response = FileResponse(message.attachment.open("rb"), content_type=content_types.get(Path(message.attachment.name).suffix.lower(), "application/octet-stream"))
    except FileNotFoundError:
        raise Http404
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_GET
def conversations_api(request):
    conversations = (
        Conversation.objects.filter(memberships__user=request.user)
        .prefetch_related("messages", "memberships__user__profile")
        .distinct()
    )
    data = []
    for convo in conversations:
        visible = convo.messages.exclude(hidden_by__user=request.user)
        last = visible.last()
        member = convo.memberships.get(user=request.user)
        unread = (
            visible.filter(id__gt=(member.last_read_message_id or 0))
            .exclude(sender=request.user)
            .count()
        )
        title = (
            convo.name
            if convo.conversation_type == Conversation.Type.GROUP
            else next(
                (
                    m.user.profile.display_name or m.user.username
                    for m in convo.memberships.all()
                    if m.user_id != request.user.id
                ),
                "Conversation",
            )
        )
        data.append(
            {
                "id": convo.id,
                "title": title,
                "preview": ("This message was deleted." if last.is_deleted else last.content or "Attachment") if last else "No messages yet.",
                "last_message_id": last.id if last else None,
                "last_message_mine": bool(last and last.sender_id == request.user.id and not last.is_deleted),
                "receipt": private_receipt(convo, request.user),
                "unread": unread,
            }
        )
    return JsonResponse({"conversations": data})
