import json
import unittest

from check_release_plan import permitted


class ReleasePlan(unittest.TestCase):
    def test_task_revision_can_change_only_the_image(self):
        container = {"name": "web", "image": "old", "entryPoint": ["gunicorn"]}
        before = {"container_definitions": json.dumps([container]), "revision": 3}
        container["image"] = "new"
        after = {"container_definitions": json.dumps([container])}
        resource = {"type": "aws_ecs_task_definition", "change": {
            "before": before, "after": after, "after_unknown": {"revision": True},
            "actions": ["delete", "create"], "replace_paths": [["container_definitions"]]}}
        self.assertTrue(permitted(resource))
        container["entryPoint"] = ["other"]
        after["container_definitions"] = json.dumps([container])
        self.assertFalse(permitted(resource))

    def test_aws_defaults_do_not_block_image_change(self):
        before = {"name": "web", "image": "old", "mountPoints": [], "volumesFrom": [],
                  "systemControls": [], "portMappings": [{"containerPort": 8080, "hostPort": 8080}]}
        after = {"name": "web", "image": "new", "portMappings": [{"containerPort": 8080}]}
        resource = {"type": "aws_ecs_task_definition", "change": {
            "before": {"container_definitions": json.dumps([before]), "ipc_mode": "", "pid_mode": ""},
            "after": {"container_definitions": json.dumps([after])},
            "actions": ["delete", "create"], "replace_paths": [["container_definitions"]]}}
        self.assertTrue(permitted(resource))
        after["portMappings"][0]["hostPort"] = 9000
        resource["change"]["after"]["container_definitions"] = json.dumps([after])
        self.assertFalse(permitted(resource))

    def test_infrastructure_and_initial_creation_require_operator(self):
        for kind, actions in (("aws_iam_role", ["update"]), ("aws_lambda_function", ["create"])):
            self.assertFalse(permitted({"type": kind, "change": {
                "before": {}, "after": {}, "actions": actions}}))

    def test_dev_can_add_topics_and_authenticated_routes(self):
        for kind, after in (
            ("aws_sns_topic", {"name": "pdbi-dev-runs"}),
            ("aws_apigatewayv2_route", {
                "route_key": "POST /api/notifications", "authorization_type": "JWT",
                "authorization_scopes": ["pdbi/write"]}),
        ):
            change = {"actions": ["create"], "before": None, "after": after}
            resource = {"type": kind, "change": change}
            self.assertTrue(permitted(resource, dev=True))
            self.assertFalse(permitted(resource))
            change["actions"] = ["delete"]
            self.assertFalse(permitted(resource, dev=True))
        change["actions"] = ["create"]
        after["authorization_type"] = "NONE"
        self.assertFalse(permitted(resource, dev=True))

    def test_dev_keeps_cognito_and_invite_only_configuration(self):
        base = {"name": "web", "image": "old", "environment": [
            {"name": "PDBI_INVITE_ONLY", "value": "true"}]}
        updated = {"name": "web", "image": "new", "environment": base["environment"] + [
            {"name": "NOTIFY_TOPIC_ARN", "value": "topic"}]}
        change = {"actions": ["delete", "create"], "replace_paths": [["container_definitions"]],
                  "before": {"container_definitions": json.dumps([base])},
                  "after": {"container_definitions": json.dumps([updated])}}
        resource = {"type": "aws_ecs_task_definition", "change": change}
        self.assertTrue(permitted(resource, dev=True))
        self.assertFalse(permitted(resource))
        updated["environment"] = [{"name": "PDBI_INVITE_ONLY", "value": "false"}]
        change["after"]["container_definitions"] = json.dumps([updated])
        self.assertFalse(permitted(resource, dev=True))

    def test_dev_can_manage_its_own_monitoring(self):
        for kind, key, name in (
            ("aws_cloudwatch_dashboard", "dashboard_name", "pdbi-dev"),
            ("aws_cloudwatch_metric_alarm", "alarm_name", "pdbi-dev-alarm-wizard"),
        ):
            change = {"actions": ["create"], "before": None, "after": {key: name}}
            resource = {"type": kind, "change": change}
            self.assertTrue(permitted(resource, dev=True))
            self.assertFalse(permitted(resource))
            change["actions"] = ["update"]
            self.assertTrue(permitted(resource, dev=True))
            change["after"][key] = name.replace("dev", "prod")
            self.assertFalse(permitted(resource, dev=True))
            change["after"][key] = name
            change["actions"] = ["delete"]
            self.assertFalse(permitted(resource, dev=True))
