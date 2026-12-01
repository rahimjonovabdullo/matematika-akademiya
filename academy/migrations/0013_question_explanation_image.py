from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("academy", "0012_question_explanation"),
    ]

    operations = [
        migrations.AddField(
            model_name="question",
            name="explanation_image_data",
            field=models.BinaryField(blank=True, null=True, editable=False),
        ),
        migrations.AddField(
            model_name="question",
            name="explanation_image_type",
            field=models.CharField(blank=True, default="", max_length=50),
        ),
    ]
