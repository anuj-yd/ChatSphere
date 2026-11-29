from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]
    operations = [
        migrations.CreateModel(
            name="EmailOTP",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("email", models.EmailField(max_length=254)),
                ("purpose", models.CharField(max_length=12)),
                ("code_hash", models.CharField(max_length=64)),
                ("session_key", models.CharField(max_length=40)),
                ("expires_at", models.DateTimeField()),
                ("sent_at", models.DateTimeField()),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
            ],
            options={"constraints": [models.UniqueConstraint(fields=("email", "purpose"), name="unique_email_otp_purpose")]},
        ),
    ]
