"""Draft a supported search or ask for its missing criteria via Bedrock Converse."""
from functools import lru_cache

import boto3
from botocore.config import Config

MODEL = "us.amazon.nova-2-lite-v1:0"
SYSTEM = (
    "Help a researcher fill a UniProt and PDB search form. Return exactly one tool call. "
    "Use draft only when you know the organism's NCBI taxonomy ID and at least one "
    "explicit protein name or literal sequence motif. Use prior turns to resolve follow-ups. "
    "Never invent filters, default to human, or silently drop an unsupported criterion. "
    "When information is missing or ambiguous, ask one short clarification. "
    "A draft is for review. You cannot run searches."
)


def tool(name, description, properties, required):
    schema = dict(type="object", properties=properties, required=required, additionalProperties=False)
    return {"toolSpec": dict(name=name, description=description, inputSchema={"json": schema})}


TOOLS = [
    tool("draft", "Fill the editable search form", {
        "organism": {"type": "integer", "description": "NCBI taxonomy ID"},
        "protein_name": {"type": "string"}, "motif": {"type": "string"}
    }, ["organism"]),
    tool("clarify", "Ask for missing or unsupported criteria",
         {"clarification": {"type": "string"}}, ["clarification"])
]


@lru_cache(maxsize=1)
def client():
    return boto3.Session().client("bedrock-runtime", region_name="us-east-1",
                                  config=Config(connect_timeout=3, read_timeout=20,
                                                retries={"total_max_attempts": 1}))


def draft(text, history):
    messages = [{"role": role, "content": [{"text": content}]}
                for turn in history for role, content in (("user", turn["text"]),
                                                          ("assistant", turn["clarification"]))]
    messages.append({"role": "user", "content": [{"text": text}]})
    result = client().converse(modelId=MODEL,
                               system=[{"text": SYSTEM}], messages=messages,
                               inferenceConfig={"maxTokens": 384, "temperature": 0},
                               toolConfig={"tools": TOOLS, "toolChoice": {"any": {}}})
    calls = [block["toolUse"] for block in result["output"]["message"]["content"] if "toolUse" in block]
    if result["stopReason"] != "tool_use" or len(calls) != 1:
        raise ValueError("Expected one wizard tool call")
    call = calls[0]
    fields = call["input"]
    if call["name"] == "draft" and isinstance(fields, dict) and "organism" in fields:
        return fields
    if call["name"] == "clarify" and isinstance(fields, dict) and set(fields) == {"clarification"}:
        return fields
    raise ValueError("Unexpected wizard tool result")
