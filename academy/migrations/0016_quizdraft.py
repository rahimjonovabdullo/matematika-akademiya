from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("academy", "0015_telegramaccount"),
    ]

    operations = [
        migrations.CreateModel(
            name="QuizDraft",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("answers", models.JSONField(blank=True, default=dict, verbose_name="Belgilangan javoblar")),
                ("current", models.PositiveIntegerField(default=0, verbose_name="Joriy savol")),
                ("seconds", models.PositiveIntegerField(default=0, verbose_name="Qolgan (yoki o'tgan) vaqt, soniya")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Oxirgi saqlangan")),
                ("course", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="drafts", to="academy.course", verbose_name="Test")),
                ("student", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="quiz_drafts", to=settings.AUTH_USER_MODEL, verbose_name="O'quvchi")),
            ],
            options={
                "verbose_name": "Tugallanmagan test",
                "verbose_name_plural": "Tugallanmagan testlar",
                "unique_together": {("student", "course")},
            },
        ),
    ]
