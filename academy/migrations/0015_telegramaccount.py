from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("academy", "0014_course_section"),
    ]

    operations = [
        migrations.CreateModel(
            name="TelegramAccount",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("telegram_id", models.BigIntegerField(unique=True, verbose_name="Telegram ID")),
                ("tg_username", models.CharField(blank=True, max_length=64, verbose_name="Telegram username")),
                ("name_ok", models.BooleanField(default=True, verbose_name="Ism tekshirilgan")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Ulangan vaqti")),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="telegram", to=settings.AUTH_USER_MODEL, verbose_name="Foydalanuvchi")),
            ],
            options={
                "verbose_name": "Telegram hisob",
                "verbose_name_plural": "Telegram hisoblar",
            },
        ),
    ]
