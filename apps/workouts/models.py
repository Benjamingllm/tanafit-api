from django.db import models

from apps.users.models import User

# Create your models here.


class MuscleGroup(models.Model):
    name = models.CharField("name", max_length=100, default="MuscleGroup")

    def __str__(self):
        return self.name


class Exercise(models.Model):
    name = models.CharField("name", max_length=100, default="exercise")
    muscle_group = models.ForeignKey(MuscleGroup, on_delete=models.CASCADE)

    def __str__(self):
        return self.name


class Template(models.Model):
    name = models.CharField("name", max_length=100, default="template")
    user = models.ForeignKey(User, on_delete=models.CASCADE)

    def __str__(self):
        return self.name


class Workout(models.Model):
    date = models.DateTimeField("Date")
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    template = models.ForeignKey(Template, null=True, blank=True, on_delete=models.SET_NULL)
    activate = models.BooleanField("activated", default=True)
    name = models.CharField("name", max_length=100, default="workout")

    def __str__(self):
        return self.name


class TemplateExercise(models.Model):
    template = models.ForeignKey(Template, on_delete=models.CASCADE, related_name="exercises")
    exercise = models.ForeignKey(Exercise, on_delete=models.CASCADE)
    set_amount = models.IntegerField("set_amount")
    min_rep_amount = models.IntegerField("min_rep_amount")
    max_rep_amount = models.IntegerField("max_rep_amount")
    position = models.IntegerField("position", default=0)

    class Meta:
        ordering = ["position"]

    def __str__(self):
        return self.exercise.name


class Set(models.Model):
    reps = models.IntegerField("reps", null=True, blank=True)
    weight = models.FloatField("weight", null=True, blank=True)
    is_warmup = models.BooleanField("is_warmup", default=True)
    charge_index = models.IntegerField("charge_index", null=True, blank=True)
    exercise = models.ForeignKey(Exercise, on_delete=models.CASCADE)
    workout = models.ForeignKey(Workout, on_delete=models.CASCADE, related_name="sets")
    position = models.IntegerField("position", default=0)
    previous_reps = models.IntegerField("previous_reps", null=True, blank=True)
    previous_weight = models.FloatField("previous_weight", null=True, blank=True)
    previous_charge_index = models.IntegerField("previous_charge_index", null=True, blank=True)

    class Meta:
        ordering = ["position"]

    def __str__(self):
        return super().__str__()
