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

    def test_infrastructure_and_initial_creation_require_operator(self):
        for kind, actions in (("aws_iam_role", ["update"]), ("aws_lambda_function", ["create"])):
            self.assertFalse(permitted({"type": kind, "change": {
                "before": {}, "after": {}, "actions": actions}}))
