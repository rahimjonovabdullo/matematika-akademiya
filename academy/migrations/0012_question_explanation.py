from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("academy", "0011_course_parent"),
    ]

    operations = [
        migrations.AddField(
            model_name="question",
            name="explanation",
            field=models.TextField(blank=True, default="", verbose_name="Yechim / izoh"),
        ),
    ]
