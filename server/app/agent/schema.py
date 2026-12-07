"""JSON Schema for the providers, from pydantic models."""


def clean_schema(schema: dict) -> dict:
    """Standalone JSON Schema: resolves the $refs and drops the "title"s (useless, and they confuse small models)."""
    defs = schema.get("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                target = defs[node["$ref"].split("/")[-1]]
                return walk({**target, **{k: v for k, v in node.items() if k != "$ref"}})
            # optional field: anyOf [X, null] with default null -> X (just do not pass it)
            any_of = node.get("anyOf")
            if any_of and len(any_of) == 2 and {"type": "null"} in any_of and node.get("default", 0) is None:
                inner = next(x for x in any_of if x != {"type": "null"})
                rest = {k: v for k, v in node.items() if k not in ("anyOf", "default")}
                return walk({**inner, **rest})
            # "title" as a string is an annotation; as a dict it is a field called title
            return {k: walk(v) for k, v in node.items()
                    if k != "$defs" and not (k == "title" and isinstance(v, str))}
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node
    out = walk(schema)
    out.setdefault("properties", {})
    return out
