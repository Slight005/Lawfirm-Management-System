import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0002_mattermessageread"),
    ]

    operations = [
        migrations.AddField(
            model_name="mattermessage",
            name="reply_to",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="replies",
                to="portal.mattermessage",
            ),
        ),
    ]
