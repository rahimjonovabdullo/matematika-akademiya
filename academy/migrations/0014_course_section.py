from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("academy", "0013_question_explanation_image"),
    ]

    operations = [
        migrations.AddField(
            model_name="course",
            name="section",
            field=models.CharField(
                choices=[("mavzu", "Mavzu bo'yicha test"), ("mock", "To'liq imtihon (Full Mock)")],
                default="mock", max_length=10, verbose_name="Test turi",
            ),
        ),
    ]
