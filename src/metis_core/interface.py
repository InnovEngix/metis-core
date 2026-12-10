"""The transport contract, argument normalization and response adapters."""

import json
import re
from copy import deepcopy
from uuid import UUID

DOC_TYPES = ("architecture", "decision", "spec", "config", "schema",
             "transfer", "runbook", "reference", "other")
SLUG = r"[a-z0-9][a-z0-9_-]{0,127}"
UUID_PATTERN = r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}"
MAX_OFFSET = 2**63 - 1


class Rejection(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def rejected(code, message):
    raise Rejection(code, message)


def dumps(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def success(result):
    return {"ok": True, "result": result}


def failure(error):
    return {"ok": False, "error": {"code": error.code, "message": str(error)}}


def string(value, path, empty=False):
    if not isinstance(value, str) or (not empty and not value.strip()):
        rejected("invalid_input", f"{path} must be a {'string' if empty else 'nonblank string'}.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        rejected("invalid_input", f"{path} must be valid Unicode.")
    if "\x00" in value:
        rejected("invalid_input", f"{path} may not contain U+0000.")
    return value


def field_string(empty=False):
    schema = {"type": "string"}
    if not empty:
        schema["minLength"] = 1
    return schema, lambda value, path: string(value, path, empty)


def field_slug():
    def clean(value, path):
        if not isinstance(value, str) or not re.fullmatch(SLUG, value):
            rejected("invalid_input", f"{path} must be a lowercase ASCII slug.")
        return value
    return {"type": "string", "pattern": "^" + SLUG + "$"}, clean


def field_uuid():
    def clean(value, path):
        if not isinstance(value, str) or not re.fullmatch(UUID_PATTERN, value):
            rejected("invalid_input", f"{path} must be a UUID.")
        return str(UUID(value))
    return {"type": "string", "format": "uuid"}, clean


def field_type():
    def clean(value, path):
        if value not in DOC_TYPES:
            rejected("invalid_input", f"{path} is not a supported document type.")
        return value
    return {"type": "string", "enum": list(DOC_TYPES)}, clean


def field_integer(minimum, maximum):
    def clean(value, path):
        if type(value) is not int or not minimum <= value <= maximum:
            rejected("invalid_input", f"{path} must be an integer from {minimum} to {maximum}.")
        return value
    return {"type": "integer", "minimum": minimum, "maximum": maximum}, clean


def field_boolean():
    def clean(value, path):
        if type(value) is not bool:
            rejected("invalid_input", f"{path} must be a boolean.")
        return value
    return {"type": "boolean"}, clean


def object_schema(required, optional):
    properties = {key: deepcopy(field[0]) for key, field in required.items()}
    for key, (field, default) in optional.items():
        properties[key] = deepcopy(field[0])
        if default is not None:
            properties[key]["default"] = deepcopy(default)
    return {"type": "object", "properties": properties,
            "required": list(required), "additionalProperties": False}


def object_input(value, required, optional, path):
    if not isinstance(value, dict):
        rejected("invalid_input", f"{path} must be an object.")
    for key in required:
        if key not in value:
            rejected("invalid_input", f"{path}.{key} is required.")
    if value.keys() - required.keys() - optional.keys():
        rejected("invalid_input", f"{path} contains unknown fields.")
    data = {key: field[1](value[key], f"{path}.{key}")
            for key, field in required.items()}
    for key, (field, default) in optional.items():
        if key in value:
            data[key] = field[1](value[key], f"{path}.{key}")
        else:
            data[key] = deepcopy(default)
    return data


def field_refs():
    required = {"reference": field_string()}
    optional = {key: (field_string(), None) for key in ("locator", "sha256", "note")}

    def clean(value, path):
        if not isinstance(value, list) or len(value) > 32:
            rejected("invalid_input", f"{path} must be an array with at most 32 source references.")
        return [{key: v for key, v in object_input(
            item, required, optional, f"{path}[{index}]").items() if v is not None}
            for index, item in enumerate(value)]

    return {"type": "array", "maxItems": 32,
            "items": object_schema(required, optional)}, clean


P = {"project_id": field_slug()}
D = {**P, "document_id": field_uuid()}
R = {"request_id": field_uuid()}
C = {"content": field_string(empty=True)}
REFS = {"source_refs": (field_refs(), [])}
PAGE = {"limit": (field_integer(1, 100), 50),
        "offset": (field_integer(0, MAX_OFFSET), 0)}
TYPE_FILTER = {"doc_type": (field_type(), None)}

OPERATIONS = {
    "create_project": ("Create a project.", {**P, "name": field_string(), **R}, {}),
    "list_projects": ("List projects in slug order.", {}, PAGE),
    "create_document": ("Create a document and its immutable first version.",
                        {**P, "title": field_string(), "doc_type": field_type(), **C, **R}, REFS),
    "revise_document": ("Append an immutable version to the current parent.",
                        {**D, "parent_version_id": field_uuid(), **C, **R}, REFS),
    "get_document": ("Fetch current content, or one explicit version.",
                     D, {"version_id": (field_uuid(), None)}),
    "list_documents": ("List current document summaries.", P, {**TYPE_FILTER, **PAGE}),
    "get_history": ("List newest-first versions, including archived history.", D, PAGE),
    "search_documents": ("Find literal text in titles or content.", {**P, "query": field_string()},
                         {**TYPE_FILTER, **PAGE, "include_history": (field_boolean(), False)}),
    "archive_document": ("Archive a document by any of its version IDs.",
                         {**P, "version_id": field_uuid(), **R}, {}),
}


def normalize(operation, payload):
    if operation not in OPERATIONS:
        rejected("unknown_operation", "Unknown operation.")
    _, required, optional = OPERATIONS[operation]
    return object_input(payload, required, optional, "arguments")


def schemas():
    return [{"name": name, "description": description,
             "inputSchema": object_schema(required, optional)}
            for name, (description, required, optional) in OPERATIONS.items()]
