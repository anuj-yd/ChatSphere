"""Authenticated polling-based signaling for one-to-one WebRTC calls."""
import json
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from .models import CallSession, CallSignal, Conversation


def expire_stale_calls():
    now = timezone.now()
    CallSession.objects.filter(status=CallSession.Status.RINGING, created_at__lt=now - timedelta(seconds=90)).update(status=CallSession.Status.ENDED, was_answered=False)
    CallSession.objects.filter(status=CallSession.Status.ACCEPTED, last_activity__lt=now - timedelta(seconds=90)).update(status=CallSession.Status.ENDED, was_answered=True)
    CallSignal.objects.filter(call__status=CallSession.Status.ENDED, call__last_activity__lt=now - timedelta(minutes=10)).delete()


def permitted_call(user, call_id):
    return get_object_or_404(CallSession.objects.select_related("caller__profile", "callee__profile", "conversation").filter(Q(caller=user) | Q(callee=user), conversation__memberships__user=user), pk=call_id)


def describe(call, user):
    other = call.callee if call.caller_id == user.id else call.caller
    return {"id": str(call.id), "conversation_id": call.conversation_id, "kind": call.kind, "status": call.status, "caller": call.caller_id == user.id, "other": other.profile.display_name or other.username, "url": reverse("chat:conversation", args=[call.conversation_id])}


@login_required
@require_POST
def start_call(request, conversation_id):
    expire_stale_calls()
    convo = get_object_or_404(Conversation, pk=conversation_id, conversation_type=Conversation.Type.PRIVATE, memberships__user=request.user)
    kind = request.POST.get("kind")
    if kind not in ("audio", "video"):
        return JsonResponse({"error": "Choose an audio or video call."}, status=400)
    members = list(convo.members.filter(is_active=True))
    if len(members) != 2:
        return JsonResponse({"error": "Both people must be available for a call."}, status=400)
    other = next((user for user in members if user.pk != request.user.pk), None)
    if other is None:
        raise Http404
    try:
        with transaction.atomic():
            call = CallSession.objects.create(conversation=convo, caller=request.user, callee=other, kind=kind)
    except IntegrityError:
        return JsonResponse({"error": "A call is already in progress in this chat."}, status=409)
    return JsonResponse({"call": describe(call, request.user), "ice_servers": settings.WEBRTC_ICE_SERVERS}, status=201)


@login_required
@require_GET
def incoming_call(request):
    expire_stale_calls()
    call = CallSession.objects.filter(callee=request.user, status=CallSession.Status.RINGING, conversation__memberships__user=request.user).select_related("caller__profile", "callee__profile").order_by("-created_at").first()
    response = JsonResponse({"call": describe(call, request.user) if call else None})
    response["Cache-Control"] = "no-store"
    return response


@login_required
@require_POST
def call_action(request, call_id):
    expire_stale_calls()
    call = permitted_call(request.user, call_id)
    action = request.POST.get("action")
    if action == "accept":
        if call.callee_id != request.user.id:
            return JsonResponse({"error": "Only the recipient can answer."}, status=403)
        updated = CallSession.objects.filter(pk=call.pk, status=CallSession.Status.RINGING).update(status=CallSession.Status.ACCEPTED, answered_at=timezone.now(), was_answered=True, last_activity=timezone.now())
        if not updated:
            return JsonResponse({"error": "This call has ended."}, status=409)
        call.refresh_from_db()
    elif action == "end":
        CallSession.objects.filter(pk=call.pk, status=CallSession.Status.RINGING).update(status=CallSession.Status.ENDED, was_answered=False, last_activity=timezone.now())
        CallSession.objects.filter(pk=call.pk, status=CallSession.Status.ACCEPTED).update(status=CallSession.Status.ENDED, was_answered=True, last_activity=timezone.now())
        call.signals.all().delete()
        call.status = CallSession.Status.ENDED
    else:
        return JsonResponse({"error": "Invalid action."}, status=400)
    return JsonResponse({"call": describe(call, request.user), "ice_servers": settings.WEBRTC_ICE_SERVERS})


@login_required
@require_POST
def send_signal(request, call_id):
    expire_stale_calls()
    call = permitted_call(request.user, call_id)
    if call.status != CallSession.Status.ACCEPTED:
        return JsonResponse({"error": "Call is not active."}, status=409)
    kind, raw = request.POST.get("kind"), request.POST.get("payload", "")
    if kind not in ("offer", "answer", "candidate") or len(raw) > 50000:
        return JsonResponse({"error": "Invalid signal."}, status=400)
    if (kind == "offer" and call.caller_id != request.user.id) or (kind == "answer" and call.callee_id != request.user.id):
        return JsonResponse({"error": "Invalid signaling role."}, status=403)
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError
        if kind in ("offer", "answer") and (payload.get("type") != kind or not isinstance(payload.get("sdp"), str)):
            raise ValueError
        if kind == "candidate" and not isinstance(payload.get("candidate"), str):
            raise ValueError
    except (ValueError, TypeError):
        return JsonResponse({"error": "Invalid signaling data."}, status=400)
    CallSignal.objects.create(call=call, sender=request.user, kind=kind, payload=payload)
    return JsonResponse({"ok": True})


@login_required
@require_GET
def call_state(request, call_id):
    expire_stale_calls()
    call = permitted_call(request.user, call_id)
    try:
        after = max(0, int(request.GET.get("after", "0")))
    except ValueError:
        return JsonResponse({"error": "Invalid cursor."}, status=400)
    if call.status != CallSession.Status.ENDED:
        CallSession.objects.filter(pk=call.pk, status__in=("ringing", "accepted")).update(last_activity=timezone.now())
    signals = call.signals.filter(id__gt=after).exclude(sender=request.user).order_by("id")[:100]
    response = JsonResponse({"call": describe(call, request.user), "signals": [{"id": signal.id, "kind": signal.kind, "payload": signal.payload} for signal in signals], "ice_servers": settings.WEBRTC_ICE_SERVERS})
    response["Cache-Control"] = "no-store"
    return response
