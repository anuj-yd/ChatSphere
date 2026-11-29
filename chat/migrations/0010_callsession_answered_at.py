from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("chat", "0009_message_reply_to_messagereaction")]

    operations = [
        migrations.AddField(
            model_name="callsession", name="answered_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="callsession", name="was_answered",
            field=models.BooleanField(blank=True, null=True),
        ),
    ]
