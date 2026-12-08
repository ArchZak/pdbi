"""Allow only image rollouts against the existing application resources."""
import json
import sys


def image_change(before, after):
    old, new = json.loads(before), json.loads(after)
    if len(old) != 1 or len(new) != 1 or new[0].get("name") != "web":
        return False
    for container in (old[0], new[0]):
        container.pop("image", None)
        for key in ("mountPoints", "systemControls", "volumesFrom"):
            if container.get(key) == []:
                container.pop(key)
        for port in container.get("portMappings", []):
            if port.get("hostPort") == port["containerPort"]:
                port.pop("hostPort", None)
    return old == new


def permitted(resource):
    change = resource["change"]
    actions = change["actions"]
    if actions in (["no-op"], ["read"]):
        return True
    before, after = change["before"] or {}, change["after"] or {}
    unknown = change.get("after_unknown", {})
    changed = {key for key in before.keys() | after.keys()
               if before.get(key) != after.get(key) and unknown.get(key) is not True}
    kind = resource["type"]
    if kind == "aws_lambda_function" and actions == ["update"]:
        return changed <= {"image_uri"}
    if kind == "aws_ecs_service" and actions == ["update"]:
        return changed <= {"task_definition"}
    if kind == "aws_ecs_task_definition" and sorted(actions) == ["create", "delete"]:
        for key in ("ipc_mode", "pid_mode"):
            if before.get(key) == "" and after.get(key) is None:
                changed.discard(key)
        return (change.get("replace_paths") == [["container_definitions"]]
                and changed <= {"container_definitions"}
                and image_change(before["container_definitions"], after["container_definitions"]))
    return False


if __name__ == "__main__":
    for item in json.load(sys.stdin)["resource_changes"]:
        if not permitted(item):
            sys.exit(f"Provisioning review required for {item['address']}. See docs/deployment.md.")
