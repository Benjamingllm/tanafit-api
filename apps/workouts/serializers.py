from django.db import transaction
from rest_framework import serializers

from apps.core.nested import check_item_ids, require_fields, sync_items, with_positions

from .models import Exercise, MuscleGroup, Set, Template, TemplateExercise, Workout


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
        read_only_fields = [
            "workout",
            "exercise_name",
            "position",
            "previous_reps",
            "previous_weight",
            "previous_charge_index",
        ]

    def validate(self, attrs):
        if "id" not in attrs:
            require_fields(attrs, ["reps", "weight", "charge_index", "exercise"])
        return attrs


class WorkoutSerializer(serializers.ModelSerializer):
    sets = SetSerializer(many=True)

    class Meta:
        model = Workout
        exclude = ["user"]
        read_only_fields = ["activate"]

    def validate_sets(self, value):
        check_item_ids(value, self.instance, "sets")
        return value

    def validate_template(self, value):
        if value is not None and value.user_id != self.context["request"].user.id:
            raise serializers.ValidationError("ce modèle n'appartient pas à ce compte")
        return value

    def create(self, data):
        sets = data.pop("sets", [])
        with transaction.atomic():
            workout = super().create(data)
            sync_items(workout.sets, with_positions(sets))
        return workout

    def update(self, instance, data):
        sets = data.pop("sets", None)
        with transaction.atomic():
            workout = super().update(instance, data)
            if sets is not None:
                sync_items(workout.sets, with_positions(sets))
        return workout


class TemplateExerciseSerializer(serializers.ModelSerializer):
    exercise_name = serializers.CharField(source="exercise.name", read_only=True)
    id = serializers.IntegerField(required=False)

    class Meta:
        model = TemplateExercise
        exclude = ["template"]
        read_only_fields = ["position"]
        extra_kwargs = {
            "set_amount": {"min_value": 1},
            "min_rep_amount": {"min_value": 1},
            "max_rep_amount": {"min_value": 1},
        }

    def validate(self, attrs):
        if "id" not in attrs:
            require_fields(attrs, ["exercise", "set_amount", "min_rep_amount", "max_rep_amount"])
        if "min_rep_amount" in attrs and "max_rep_amount" in attrs:
            if attrs["min_rep_amount"] > attrs["max_rep_amount"]:
                raise serializers.ValidationError(
                    {"min_rep_amount": "ne peut pas dépasser max_rep_amount"}
                )
        return attrs


class TemplateSerializer(serializers.ModelSerializer):
    exercises = TemplateExerciseSerializer(many=True, required=False)

    class Meta:
        model = Template
        exclude = ["user"]

    def validate_exercises(self, value):
        check_item_ids(value, self.instance, "exercises")
        return value

    def create(self, data):
        exercises = data.pop("exercises", [])
        with transaction.atomic():
            template = super().create(data)
            sync_items(template.exercises, with_positions(exercises))
        return template

    def update(self, instance, data):
        exercises = data.pop("exercises", None)
        with transaction.atomic():
            template = super().update(instance, data)
            if exercises is not None:
                sync_items(template.exercises, with_positions(exercises))
        return template


class ExerciseHistorySetSerializer(serializers.ModelSerializer):
    class Meta:
        model = Set
        fields = ["id", "position", "reps", "weight", "charge_index", "is_warmup"]


class ExerciseHistorySerializer(serializers.ModelSerializer):
    sets = ExerciseHistorySetSerializer(many=True, read_only=True)

    class Meta:
        model = Workout
        fields = ["id", "date", "name", "sets"]
