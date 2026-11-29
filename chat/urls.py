from django.urls import path, re_path
from . import views
from . import calls

app_name = "chat"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("calls/", views.call_history, name="call_history"),
    path("calls/<uuid:call_id>/delete-log/", views.delete_call_log, name="delete_call_log"),
    path("scheduled/", views.scheduled_messages, name="scheduled_messages"),
    path("scheduled/<int:scheduled_id>/cancel/", views.cancel_scheduled_message, name="cancel_scheduled_message"),
    path("api/<int:conversation_id>/schedule/", views.schedule_message, name="schedule_message"),
    path("discover/", views.discover, name="discover"),
    path("start/<int:user_id>/", views.start_private, name="start_private"),
    path(
        "conversation/<int:conversation_id>/", views.conversation, name="conversation"
    ),
    path("group/create/", views.create_group, name="create_group"),
    path("conversation/<int:conversation_id>/info/", views.chat_info, name="chat_info"),
    path("conversation/<int:conversation_id>/favorite/", views.group_favorite, name="chat_favorite"),
    path("conversation/<int:conversation_id>/clear/", views.group_clear, name="chat_clear"),
    path("conversation/<int:conversation_id>/export/", views.group_export, name="chat_export"),
    path("conversation/<int:conversation_id>/search/", views.group_search, name="chat_search"),
    path("group/<int:conversation_id>/members/", views.group_members, name="group_members"),
    path("group/<int:conversation_id>/details/", views.group_details, name="group_details"),
    path("group/<int:conversation_id>/tag/", views.group_tag, name="group_tag"),
    path("group/<int:conversation_id>/favorite/", views.group_favorite, name="group_favorite"),
    path("group/<int:conversation_id>/restricted/", views.group_restricted, name="group_restricted"),
    path("group/<int:conversation_id>/clear/", views.group_clear, name="group_clear"),
    path("group/<int:conversation_id>/export/", views.group_export, name="group_export"),
    path("group/<int:conversation_id>/search/", views.group_search, name="group_search"),
    path("group/<int:conversation_id>/similar/", views.similar_group, name="similar_group"),
    path("group/<int:conversation_id>/icon/", views.group_icon, name="group_icon"),
    path("group/<int:conversation_id>/icon/update/", views.update_group_icon, name="update_group_icon"),
    path("group/<int:conversation_id>/leave/", views.leave_group, name="leave_group"),
    re_path(
        r"^user/(?P<username>[\w.@+-]+)/$", views.user_profile, name="user_profile"
    ),
    path("api/conversations/", views.conversations_api, name="conversations_api"),
    path("api/<int:conversation_id>/search/", views.message_search_api, name="message_search_api"),
    path("calls/incoming/", calls.incoming_call, name="incoming_call"),
    path("calls/start/<int:conversation_id>/", calls.start_call, name="start_call"),
    path("calls/<uuid:call_id>/action/", calls.call_action, name="call_action"),
    path("calls/<uuid:call_id>/signal/", calls.send_signal, name="call_signal"),
    path("calls/<uuid:call_id>/state/", calls.call_state, name="call_state"),
    path(
        "api/<int:conversation_id>/messages/", views.messages_api, name="messages_api"
    ),
    path("api/<int:conversation_id>/send/", views.send_api, name="send_api"),
    path("api/<int:conversation_id>/read/", views.read_api, name="read_api"),
    path("api/message/<int:message_id>/edit/", views.edit_api, name="edit_api"),
    path("api/message/<int:message_id>/delete/", views.delete_api, name="delete_api"),
    path("api/message/<int:message_id>/pin/", views.pin_message, name="pin_message"),
    path("api/message/<int:message_id>/react/", views.react_api, name="react_api"),
    path("attachment/<int:message_id>/", views.attachment, name="attachment"),
]
