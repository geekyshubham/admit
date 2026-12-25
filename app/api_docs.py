from typing import Any

from app.config import Settings
from app.csv_parser import MAX_LENGTHS

BATCH_ID = "72d3489a-b092-469e-83e4-578146b7eba6"

DESCRIPTION = (
    "Import up to 20 hospitals from a CSV file into the Hospital Directory. "
    "Every hospital is created in one batch, checked, then activated together."
)

TAGS = [
    {"name": "Bulk import", "description": "Upload, validate, follow, resume and discard batches."},
    {"name": "Directory", "description": "Search and page through every hospital."},
    {"name": "Health", "description": "Check this service and the directory behind it."},
]

BATCH_EXAMPLE: dict[str, Any] = {
    "batch_id": BATCH_ID,
    "total_hospitals": 2,
    "processed_hospitals": 2,
    "failed_hospitals": 0,
    "processing_time_seconds": 5.9,
    "batch_activated": True,
    "status": "completed",
    "resumable": False,
    "message": None,
    "filename": "hospitals.csv",
    "created_at": "2026-01-15T09:30:00Z",
    "updated_at": "2026-01-15T09:30:05.9Z",
    "hospitals": [
        {
            "row": 1,
            "hospital_id": 101,
            "name": "General Hospital",
            "status": "created_and_activated",
            "error": None,
        },
        {
            "row": 2,
            "hospital_id": 102,
            "name": "Harbour Clinic",
            "status": "created_and_activated",
            "error": None,
        },
    ],
}

RUNNING_EXAMPLE: dict[str, Any] = {
    **BATCH_EXAMPLE,
    "processed_hospitals": 1,
    "processing_time_seconds": 5.3,
    "batch_activated": False,
    "status": "creating",
    "hospitals": [
        {**BATCH_EXAMPLE["hospitals"][0], "status": "created"},
        {**BATCH_EXAMPLE["hospitals"][1], "hospital_id": None, "status": "creating"},
    ],
}

DISCARDED_EXAMPLE: dict[str, Any] = {
    **RUNNING_EXAMPLE,
    "status": "discarded",
    "message": "The batch was discarded and its hospitals were removed.",
}

VALIDATION_EXAMPLE: dict[str, Any] = {
    "valid": False,
    "total_rows": 1,
    "max_rows": 20,
    "rows": [{"row": 1, "line": 2, "name": "", "address": "123 Main St", "phone": "555-1234"}],
    "errors": [
        {"code": "required", "message": "Add a name.", "row": 1, "line": 2, "column": "name"}
    ],
    "warnings": [],
}

DIRECTORY_EXAMPLE: dict[str, Any] = {
    "items": [
        {
            "id": 101,
            "name": "General Hospital",
            "address": "123 Main St",
            "phone": "555-1234",
            "creation_batch_id": BATCH_ID,
            "active": True,
            "created_at": "2026-01-15T09:30:05.3Z",
        }
    ],
    "page": 1,
    "page_size": 20,
    "total": 1,
    "pages": 1,
}

ERRORS: dict[str, tuple[int, str, str]] = {
    "cross_site_request": (
        403,
        "Requests from other websites aren't allowed.",
        "A page on another site tried to change data from a visitor's browser.",
    ),
    "batch_not_found": (
        404,
        "This batch doesn't exist or has expired.",
        "The ID is wrong, the batch is over 24 hours old, or the service restarted.",
    ),
    "upload_timeout": (
        408,
        "The upload took too long. Try again.",
        "The file didn't finish arriving in time.",
    ),
    "not_resumable": (
        409,
        "Only failed batches can be resumed. This one is completed.",
        "The batch is running, completed or discarded.",
    ),
    "not_discardable": (
        409,
        "Only failed batches can be discarded. This one is completed.",
        "The batch is running, completed or already discarded.",
    ),
    "file_too_large": (
        413,
        "The upload is over the 256 KB limit.",
        "The request body passed the size limit.",
    ),
    "invalid_csv": (
        422,
        "Nothing was imported because the file has problems to fix.",
        "At least one CSV rule failed. Each problem is listed in details.",
    ),
    "idempotency_mismatch": (
        422,
        "This Idempotency-Key was used for another file.",
        "Use a new key for each different file.",
    ),
    "invalid_request": (
        422,
        "The request is missing or has invalid fields.",
        "A parameter is missing, malformed or out of range.",
    ),
    "rate_limited": (
        429,
        "Too many requests. Try again in 6 seconds.",
        "You passed a per-minute limit. Wait for Retry-After seconds.",
    ),
    "too_many_running": (
        429,
        "You already have 3 imports running. Wait for one to finish.",
        "One client has reached its share of running imports.",
    ),
    "internal_error": (
        500,
        "Something went wrong on our side. Try again.",
        "An unexpected fault. Quote the request_id when you report it.",
    ),
    "directory_unavailable": (
        502,
        "Couldn't reach the hospital directory.",
        "The Hospital Directory didn't answer after several tries.",
    ),
    "at_capacity": (
        503,
        "Too many imports are running. Try again in a few seconds.",
        "The service is running as many imports as it can.",
    ),
}

CSV_RULES = [
    ("empty_file, no_rows", "The file has a header and at least one hospital."),
    ("missing_columns", "The header has name and address. Order and capitals don't matter."),
    ("repeated_columns", "Each column appears once."),
    ("wrong_delimiter", "Columns are separated by commas, not semicolons."),
    ("not_csv, not_utf8", "The file is UTF-8 text, not an Excel workbook."),
    ("malformed_csv", "Every opening quote has a closing quote."),
    ("too_many_rows", "The file has at most 20 hospitals."),
    ("too_many_cells", "No line has more values than the header."),
    ("required", "name and address are filled in and contain a letter or number."),
    (
        "too_long",
        "name is up to {name} characters, address {address}, phone {phone}.".format(**MAX_LENGTHS),
    ),
    ("invalid_characters", "There are no control, hidden or direction-changing characters."),
    ("unsafe_start", "name and address don't start with =, +, - or @, which spreadsheets run."),
    ("invalid_phone", "phone is blank or has 3 to 20 digits, with an optional extension."),
]

WEBSOCKET = {
    "path": "/hospitals/bulk/{batch_id}/ws",
    "summary": "Follow a batch live",
    "description": (
        "Sends the full batch as JSON when you connect, then again on every change, at most ten "
        "times a second. The server closes the connection when the batch completes, fails or is "
        "discarded. Messages you send are ignored."
    ),
    "close_codes": [
        {"code": 1000, "meaning": "The batch finished."},
        {"code": 1008, "meaning": "You passed the read limit."},
        {"code": 4404, "meaning": "The batch doesn't exist or has expired."},
    ],
}


def errors(*codes: str) -> dict[int | str, dict[str, Any]]:
    responses: dict[int | str, dict[str, Any]] = {}
    for code in codes:
        status, message, when = ERRORS[code]
        response = responses.setdefault(
            status,
            {
                "description": when,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/ErrorResponse"},
                        "examples": {},
                    }
                },
            },
        )
        response["content"]["application/json"]["examples"][code] = {
            "summary": when,
            "value": {
                "error": {
                    "code": code,
                    "message": message,
                    "request_id": "9f86d081884c4d659a2feaa0c55ad015",
                    "details": VALIDATION_EXAMPLE["errors"] if code == "invalid_csv" else [],
                }
            },
        }
    return responses


def success(example: Any, description: str) -> dict[str, Any]:
    return {"description": description, "content": {"application/json": {"example": example}}}


def extensions(settings: Settings) -> dict[str, Any]:
    return {
        "x-websocket": {**WEBSOCKET, "example": RUNNING_EXAMPLE},
        "x-errors": [
            {"code": code, "status": status, "when": when}
            for code, (status, _, when) in ERRORS.items()
        ],
        "x-csv-rules": [{"code": code, "rule": rule} for code, rule in CSV_RULES],
        "x-limits": [
            {
                "name": "Imports, resumes and discards",
                "limit": f"{settings.rate_limit_import_per_minute} per minute",
            },
            {
                "name": "Validations",
                "limit": f"{settings.rate_limit_validate_per_minute} per minute",
            },
            {
                "name": "Reads and live connections",
                "limit": f"{settings.rate_limit_read_per_minute} per minute",
            },
            {
                "name": "Your imports running at once",
                "limit": str(settings.max_active_batches_per_client),
            },
            {
                "name": "Everyone's imports running at once",
                "limit": str(settings.max_active_batches),
            },
            {"name": "Hospitals per file", "limit": str(settings.max_rows)},
            {"name": "Upload size", "limit": f"{settings.max_upload_bytes // 1024} KB"},
        ],
    }
