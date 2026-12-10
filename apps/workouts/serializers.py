from django.db import transaction
from rest_framework import serializers

from .models import Exercise, MuscleGroup, Set, Template, Workout


class ExerciseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Exercise
        fields = "__all__"


class MuscleGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = MuscleGroup
        fields = "__all__"


class SetSerializer(serializers.ModelSerializer):
    exercise_name = serializers.CharField(source="exercise.name", read_only=True)
    id = serializers.IntegerField(required=False)

    class Meta:
        model = Set
        fields = "__all__"
        read_only_fields = ["workout", "exercise_name"]

    def validate(self, attrs):
        if "id" in attrs:
            return attrs
        missing = {}
        required = ["reps", "weight", "charge_index", "exercise"]
        for attr in required:
            if attr not in attrs:
                missing[attr] = "Ce champ est obligatoire"
        if missing:
            raise serializers.ValidationError(missing)
        return attrs


class WorkoutSerializer(serializers.ModelSerializer):
    sets = SetSerializer(many=True)

    class Meta:
        model = Workout
        exclude = ["user"]
        read_only_fields = ["activate"]

    def validate_sets(self, value):
        ids = [attr["id"] for attr in value if "id" in attr.keys()]
        if not ids:
            return value
        if self.instance is None:
            raise serializers.ValidationError(
                "une nouvelle séance ne peut pas contenir de séries existantes"
            )
        workouts_set_id = self.instance.sets.values_list("id", flat=True)
        for set_id in ids:
            if set_id not in workouts_set_id:
                raise serializers.ValidationError(
                    f"la série {set_id} n'appartient pas a cette séance "
                )
        return value

    def validate_template(self, value):
        if value is not None and value.user_id != self.context["request"].user.id:
            raise serializers.ValidationError("ce modèle n'appartient pas à ce compte")
        return value

    def create(self, data):
        sets = data.pop("sets", [])
        with transaction.atomic():
            workout = Workout.objects.create(**data)
            for set in sets:
                Set.objects.create(workout=workout, **set)
        return workout

    def update(self, instance, data):
        sets = data.pop("sets", None)
        with transaction.atomic():
            instance = super().update(instance, data)
            if sets is None:
                return instance
            sent_ids = [set_data["id"] for set_data in sets if "id" in set_data]
            instance.sets.exclude(id__in=sent_ids).delete()
            for set_data in sets:
                set_id = set_data.pop("id", None)
                if set_id is None:
                    Set.objects.create(workout=instance, **set_data)
                else:
                    workout_set = instance.sets.get(id=set_id)
                    for field, value in set_data.items():
                        setattr(workout_set, field, value)
                    workout_set.save()
        return instance


class TemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Template
        exclude = ["user"]
