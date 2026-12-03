from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('workouts', '0004_rename_user_id_workout_user'),
    ]

    operations = [
        migrations.RenameField(
            model_name='set',
            old_name='wheight',
            new_name='weight',
        ),
        migrations.AlterField(
            model_name='set',
            name='weight',
            field=models.FloatField(verbose_name='weight'),
        ),
        migrations.AlterField(
            model_name='set',
            name='charge_index',
            field=models.IntegerField(verbose_name='charge_index'),
        ),
    ]
