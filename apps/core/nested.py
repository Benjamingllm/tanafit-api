from rest_framework import serializers


def item_ids(items):
    return [item["id"] for item in items if "id" in item]


def require_fields(attrs, fields):
    missing = {field: "Ce champ est obligatoire" for field in fields if field not in attrs}
    if missing:
        raise serializers.ValidationError(missing)


def check_item_ids(items, parent, related_name):

    ids = item_ids(items)
    if not ids:
        return
    if parent is None:
        raise serializers.ValidationError(
            "un nouvel objet ne peut pas contenir d'éléments existants"
        )
    existing_ids = set(getattr(parent, related_name).values_list("id", flat=True))
    for child_id in ids:
        if child_id not in existing_ids:
            raise serializers.ValidationError(f"l'élément {child_id} n'appartient pas à cet objet")


def with_positions(items):
    return [{**item, "position": index} for index, item in enumerate(items)]


def sync_items(children, items):

    children.exclude(id__in=item_ids(items)).delete()
    for item in items:
        data = dict(item)
        child_id = data.pop("id", None)
        if child_id is None:
            children.create(**data)
        else:
            child = children.get(id=child_id)
            for field, value in data.items():
                setattr(child, field, value)
            child.save()
