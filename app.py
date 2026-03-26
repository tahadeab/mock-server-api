from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
SCHEMA_DIR = BASE_DIR / "schemas"
CONTROL_QUERY_PARAMS = {"limit", "offset", "validate", "latency_ms"}

app = FastAPI(
    title="Mock JSON Server",
    description="Serve mock JSON and NDJSON resources with optional schema validation.",
    version="1.0.0",
)


def available_resources() -> list[dict[str, str]]:
    resources: list[dict[str, str]] = []
    for path in sorted(DATA_DIR.iterdir()):
        if path.suffix not in {".json", ".ndjson"} or not path.is_file():
            continue
        resources.append(
            {
                "name": path.stem,
                "format": path.suffix.lstrip("."),
                "path": str(path.relative_to(BASE_DIR)),
            }
        )
    return resources


def resolve_resource_path(resource_name: str) -> Path:
    candidates = [DATA_DIR / f"{resource_name}.json", DATA_DIR / f"{resource_name}.ndjson"]
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate
    raise HTTPException(status_code=404, detail=f"Mock resource '{resource_name}' not found")


def load_resource(resource_name: str) -> tuple[Any, str]:
    resource_path = resolve_resource_path(resource_name)
    try:
        if resource_path.suffix == ".json":
            with resource_path.open("r", encoding="utf-8") as file_handle:
                return json.load(file_handle), "json"

        records: list[Any] = []
        with resource_path.open("r", encoding="utf-8") as file_handle:
            for line_number, raw_line in enumerate(file_handle, start=1):
                stripped = raw_line.strip()
                if not stripped:
                    continue
                try:
                    records.append(json.loads(stripped))
                except json.JSONDecodeError as exc:
                    raise HTTPException(
                        status_code=500,
                        detail=f"Invalid NDJSON in '{resource_path.name}' at line {line_number}",
                    ) from exc
        return records, "ndjson"
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail=f"Invalid JSON in '{resource_path.name}'") from exc


def load_schema(resource_name: str) -> dict[str, Any] | None:
    schema_path = SCHEMA_DIR / f"{resource_name}.schema.json"
    if not schema_path.exists():
        return None

    try:
        with schema_path.open("r", encoding="utf-8") as file_handle:
            return json.load(file_handle)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Invalid JSON in schema '{schema_path.name}'",
        ) from exc


def validate_resource(resource_name: str, payload: Any) -> None:
    schema = load_schema(resource_name)
    if schema is None:
        return

    try:
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
    except SchemaError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Invalid schema definition for '{resource_name}'",
        ) from exc

    errors = sorted(validator.iter_errors(payload), key=lambda error: list(error.path))
    if not errors:
        return

    formatted_errors = []
    for error in errors:
        path = ".".join(str(part) for part in error.path) or "$"
        formatted_errors.append({"path": path, "message": error.message})

    raise HTTPException(
        status_code=422,
        detail={
            "message": f"Resource '{resource_name}' does not match its schema",
            "errors": formatted_errors,
        },
    )


def apply_filters(data: Any, filters: dict[str, str]) -> Any:
    if not filters or not isinstance(data, list):
        return data

    filtered_data = data
    for key, expected_value in filters.items():
        filtered_data = [
            item
            for item in filtered_data
            if isinstance(item, dict) and str(item.get(key)) == expected_value
        ]
    return filtered_data


def paginate(data: Any, limit: int | None, offset: int) -> dict[str, Any]:
    if not isinstance(data, list):
        return {"items": data, "count": 1}

    total = len(data)
    paginated = data[offset:]
    if limit is not None:
        paginated = paginated[:limit]

    return {
        "items": paginated,
        "count": len(paginated),
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/mock")
def list_resources() -> dict[str, Any]:
    return {"resources": available_resources()}


@app.get("/mock/{resource_name}")
def get_mock_resource(
    resource_name: str,
    request: Request,
    limit: int | None = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    validate: bool = Query(default=True),
    latency_ms: int = Query(default=0, ge=0, le=10000),
) -> JSONResponse:
    payload, source_format = load_resource(resource_name)

    if validate:
        validate_resource(resource_name, payload)

    filters = {
        key: value
        for key, value in request.query_params.items()
        if key not in CONTROL_QUERY_PARAMS
    }

    filtered_payload = apply_filters(payload, filters)
    response_body = paginate(filtered_payload, limit=limit, offset=offset)
    response_body["resource"] = resource_name
    response_body["format"] = source_format
    response_body["filters"] = filters

    if latency_ms:
        time.sleep(latency_ms / 1000)

    return JSONResponse(content=response_body)
