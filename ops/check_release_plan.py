"""Check dev additions and application rollouts against the release policy."""
import argparse
import json
import sys


def container_change(before, after, dev):
    old, new = json.loads(before), json.loads(after)
    if len(old) != 1 or len(new) != 1 or new[0].get("name") != "web":
        return False
    for container in (old[0], new[0]):
        if dev and "environment" in container:
            container["environment"] = [
                entry for entry in container["environment"]
                if entry["name"] == "PDBI_INVITE_ONLY" or entry["name"].startswith("COGNITO_")
            ]
        container.pop("image", None)
        for key in ("mountPoints", "systemControls", "volumesFrom"):
            if container.get(key) == []:
                container.pop(key)
        for port in container.get("portMappings", []):
            if port.get("hostPort") == port["containerPort"]:
                port.pop("hostPort", None)
    return old == new


def permitted(resource, dev=False):
    change = resource["change"]
    actions = change["actions"]
    if actions in (["no-op"], ["read"]):
        return True
    before, after = change["before"] or {}, change["after"] or {}
    unknown = change.get("after_unknown", {})
    changed = {key for key in before.keys() | after.keys()
               if before.get(key) != after.get(key) and unknown.get(key) is not True}
    kind = resource["type"]
    if dev and kind == "aws_cloudwatch_dashboard":
        return actions in (["create"], ["update"]) and after.get("dashboard_name") == "pdbi-dev"
    if dev and kind == "aws_cloudwatch_metric_alarm":
        return (actions in (["create"], ["update"])
                and (after.get("alarm_name") or "").startswith("pdbi-dev-alarm-"))
    if dev and actions == ["create"]:
        if kind == "aws_sns_topic":
            return (after.get("name") or "").startswith("pdbi-dev-")
        if kind == "aws_apigatewayv2_route":
            return (after.get("authorization_type") == "JWT"
                    and set(after.get("authorization_scopes") or []) in ({"pdbi/read"}, {"pdbi/write"})
                    and after.get("route_key", "").split(" ", 1)[-1].startswith("/api/"))
    if kind == "aws_lambda_function" and actions == ["update"]:
        return changed <= ({"image_uri", "environment"} if dev else {"image_uri"})
    if kind == "aws_ecs_service" and actions == ["update"]:
        return changed <= {"task_definition"}
    if kind == "aws_ecs_task_definition" and sorted(actions) == ["create", "delete"]:
        for key in ("ipc_mode", "pid_mode"):
            if before.get(key) == "" and after.get(key) is None:
                changed.discard(key)
        return (change.get("replace_paths") == [["container_definitions"]]
                and changed <= {"container_definitions"}
                and isinstance(after.get("container_definitions"), str)
                and container_change(before["container_definitions"], after["container_definitions"], dev))
    return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--environment", choices=("dev", "prod"), required=True)
    args = parser.parse_args()
    for item in json.load(sys.stdin).get("resource_changes", []):
        if not permitted(item, dev=args.environment == "dev"):
            sys.exit(f"Provisioning review required for {item['address']}. See docs/deployment.md.")
