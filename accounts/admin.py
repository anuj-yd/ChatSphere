from django.contrib import admin
from .models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "display_name", "last_seen", "updated_at")
    search_fields = ("user__username", "display_name")
    readonly_fields = ("created_at", "updated_at")
