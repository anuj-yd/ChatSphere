from django.contrib import admin
from .models import Conversation, ConversationMember, Message


class MemberInline(admin.TabularInline):
    model = ConversationMember
    extra = 0


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "conversation_type", "created_by", "updated_at")
    list_filter = ("conversation_type",)
    search_fields = ("name", "created_by__username")
    inlines = (MemberInline,)
    readonly_fields = ("created_at", "updated_at")


@admin.register(ConversationMember)
class ConversationMemberAdmin(admin.ModelAdmin):
    list_display = ("conversation", "user", "role", "joined_at")
    list_filter = ("role",)
    search_fields = ("user__username",)


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "conversation",
        "sender",
        "created_at",
        "is_edited",
        "is_deleted",
    )
    list_filter = ("is_edited", "is_deleted", "created_at")
    search_fields = ("content", "sender__username")
    date_hierarchy = "created_at"
    readonly_fields = ("created_at", "updated_at")
