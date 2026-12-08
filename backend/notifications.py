# Opt-in run emails through one SNS topic. Each account's email subscription filters on its owner key.
import json
import os

import boto3
from botocore.exceptions import ClientError

TOPIC = "NOTIFY_TOPIC_ARN"
GONE = ("NotFound", "NotFoundException", "InvalidParameter")
SUBJECTS = {"complete": "pdbi: your query finished", "needs_resume": "pdbi: your query needs a resume"}


def owner_key(owner):
    return json.dumps([owner["issuer"], owner["subject"]], separators=(",", ":"))


def available():
    return bool(os.environ.get(TOPIC))


def pending(state):
    if state.get("stopped"):
        return None
    if not state.get("owner") or "announced" not in state:
        return None
    if state["complete"]:
        event = "complete"
    elif state.get("finalize_paused") or any(p["paused"] for p in state["sources"].values()):
        generations = [state.get("finalize_generation", 0)] + [
            state["sources"][s].get("generation", 0) for s in sorted(state["sources"])]
        event = "needs_resume:" + ".".join(map(str, generations))
    else:
        return None
    return None if state["announced"] == event else event


def describe(query):
    parts = [f"Taxon {query['organism']}"]
    if query.get("protein_name"):
        parts.append(f"name \"{query['protein_name']}\"")
    if query.get("motif"):
        parts.append(f"motif {query['motif']}")
    return " · ".join(parts)


def message(run, state, event):
    kind = event.split(":")[0]
    intro = {
        "complete": "Your pdbi query finished. Its results are ready to download as Parquet or CSV.",
        "needs_resume": "Your pdbi query paused after repeated source errors. Open it and select Resume run to continue.",
    }[kind]
    body = [intro, "", "Query: " + describe(state["query"]), "Run ID: " + run]
    link = os.environ.get("APP_URL", "").rstrip("/")
    if link:
        body += ["", f"Open the run: {link}/?run={run}"]
    body += ["", "You receive these emails because you turned on run notifications in pdbi.",
             "Turn them off in the workspace or with the unsubscribe link below."]
    return SUBJECTS[kind], "\n".join(body)


def publish(run, state, event):
    if not available():
        return
    subject, body = message(run, state, event)
    boto3.client("sns").publish(
        TopicArn=os.environ[TOPIC], Subject=subject, Message=body,
        MessageAttributes={"owner": {"DataType": "String", "StringValue": owner_key(state["owner"])}})


def verified_email(claims):
    host, _, pool = claims["iss"].removeprefix("https://").partition("/")
    region = host.split(".")[1]
    user = boto3.client("cognito-idp", region_name=region).admin_get_user(
        UserPoolId=pool, Username=claims.get("username") or claims["sub"])
    attributes = {a["Name"]: a["Value"] for a in user["UserAttributes"]}
    if attributes.get("sub") != claims["sub"] or attributes.get("email_verified") != "true":
        return None
    return attributes.get("email")


class Subscriptions:

    def __init__(self, accounts, lookup=verified_email):
        self.accounts = accounts
        self.lookup = lookup
        self.sns = boto3.client("sns")

    def forget(self):
        self.accounts.db.delete_item(TableName=self.accounts.table, Key=self.accounts.key("notifications"))
        return {"available": available(), "status": "off"}

    def status(self):
        item = self.accounts.get("notifications")
        if not item:
            return {"available": available(), "status": "off"}
        try:
            attrs = self.sns.get_subscription_attributes(SubscriptionArn=item["subscription"]["S"])["Attributes"]
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in GONE:
                raise
            # The researcher used the unsubscribe link, or the confirmation request expired.
            return self.forget()
        label = "pending" if attrs.get("PendingConfirmation") == "true" else "on"
        return {"available": True, "status": label, "email": item["email"]["S"]}

    def enable(self, claims):
        current = self.status()
        if current["status"] != "off":
            return current
        email = self.lookup(claims)
        if not email:
            return None
        policy = json.dumps({"owner": [self.accounts.owner]})
        arn = self.sns.subscribe(TopicArn=os.environ[TOPIC], Protocol="email", Endpoint=email,
                                 Attributes={"FilterPolicy": policy}, ReturnSubscriptionArn=True)["SubscriptionArn"]
        self.accounts.db.put_item(TableName=self.accounts.table, Item=dict(
            self.accounts.key("notifications"), subscription={"S": arn}, email={"S": email}))
        return self.status()

    def disable(self):
        item = self.accounts.get("notifications")
        if not item:
            return {"available": available(), "status": "off"}
        try:
            self.sns.unsubscribe(SubscriptionArn=item["subscription"]["S"])
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in GONE:
                raise
        return self.forget()