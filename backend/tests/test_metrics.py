import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import boto3
from botocore.exceptions import ClientError
from moto import mock_aws

import metrics


class EmbeddedMetrics(unittest.TestCase):
    def test_disabled_without_environment(self):
        out = io.StringIO()
        with patch.dict(os.environ):
            os.environ.pop("METRICS_ENVIRONMENT", None)
            with redirect_stdout(out):
                self.assertIsNone(metrics.emf("PagesFetched", 1, Source="uniprot"))
        self.assertEqual(out.getvalue(), "")

    def test_record_declares_metric_and_dimensions(self):
        out = io.StringIO()
        with patch.dict(os.environ, METRICS_ENVIRONMENT="pdbi-test"), redirect_stdout(out):
            metrics.emf("RowsFetched", 25, Source="pdb")
        record = json.loads(out.getvalue())
        directive = record["_aws"]["CloudWatchMetrics"][0]
        self.assertEqual(directive["Namespace"], "PDBI")
        self.assertEqual(directive["Dimensions"], [["Environment", "Source"]])
        self.assertEqual(directive["Metrics"], [{"Name": "RowsFetched", "Unit": "Count"}])
        self.assertEqual((record["RowsFetched"], record["Environment"], record["Source"]), (25, "pdbi-test", "pdb"))
        self.assertGreater(record["_aws"]["Timestamp"], 10**12)  # milliseconds, not seconds


@mock_aws
class PublishedMetrics(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, AWS_DEFAULT_REGION="us-east-1", METRICS_ENVIRONMENT="pdbi-test")
        env.start()
        self.addCleanup(env.stop)

    def test_put_publishes_with_environment_dimension(self):
        metrics.put("WizardRequests", 1, Outcome="drafted")
        found = boto3.client("cloudwatch").list_metrics(Namespace="PDBI")["Metrics"]
        self.assertEqual([m["MetricName"] for m in found], ["WizardRequests"])
        self.assertCountEqual(found[0]["Dimensions"], [
            {"Name": "Environment", "Value": "pdbi-test"}, {"Name": "Outcome", "Value": "drafted"}])

    def test_put_failure_is_logged_not_raised(self):
        denied = ClientError({"Error": {"Code": "AccessDenied", "Message": "denied"}}, "PutMetricData")
        with patch("metrics.boto3.client") as client, self.assertLogs(level="WARNING"):
            client.return_value.put_metric_data.side_effect = denied
            metrics.put("WizardRequests", 1, Outcome="drafted")