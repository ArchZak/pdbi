import json
import logging
import os
import time

import boto3
from botocore.exceptions import BotoCoreError, ClientError

NAMESPACE = "PDBI"


def _dimensions(extra):
    environment = os.environ.get("METRICS_ENVIRONMENT")
    return None if not environment else {"Environment": environment, **extra}


def emf(name, value, unit="Count", **dimensions):
    """Print one embedded-metric-format record. Lambda's log pipeline turns it into a metric."""
    dimensions = _dimensions(dimensions)
    if dimensions is None:
        return None
    record = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": NAMESPACE,
                "Dimensions": [list(dimensions)],
                "Metrics": [{"Name": name, "Unit": unit}],
            }],
        },
        name: value,
        **dimensions,
    }
    print(json.dumps(record), flush=True)
    return record


def put(name, value, unit="Count", **dimensions):
    """Publish one metric with PutMetricData. Failures are logged, never raised to the caller."""
    dimensions = _dimensions(dimensions)
    if dimensions is None:
        return
    try:
        boto3.client("cloudwatch").put_metric_data(Namespace=NAMESPACE, MetricData=[{
            "MetricName": name, "Value": value, "Unit": unit,
            "Dimensions": [{"Name": k, "Value": str(v)} for k, v in dimensions.items()],
        }])
    except (BotoCoreError, ClientError):
        logging.warning("Could not publish metric %s", name, exc_info=True)