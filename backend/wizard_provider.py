"""Replace draft_query with a provider that returns query fields or a clarification."""
import re


def draft_query(text):
    """Translate the sample name and motif prompts into editable query fields."""
    prompt = " ".join(text.split()).rstrip(".!")
    match = re.fullmatch(r"(?:find|show)(?: me)? (human|mouse) proteins (.+)", prompt, re.I)
    if match:
        organism, criteria = match.groups()
        query = {"organism": {"human": 9606, "mouse": 10090}[organism.lower()]}
        motif = re.search(r"(?:^| )(?:containing|with motif) ([a-z]+)$", criteria, re.I)
        if motif:
            query["motif"] = motif[1].upper()
            criteria = criteria[:motif.start()].strip()
        name = re.fullmatch(r"named (.+)", criteria, re.I)
        if name:
            query["protein_name"] = name[1]
        if name or (motif and not criteria):
            return query
    return {"clarification": 'Try “Find human proteins named hemoglobin” or “Find human proteins containing ACD”.'}
