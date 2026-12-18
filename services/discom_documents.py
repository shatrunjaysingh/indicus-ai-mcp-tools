"""Documents on a consumer's file: what was presented, by whom, and where the file is.

A theft or disconnection case ends in paper — a receipt the consumer waves, a
photograph the field team submits, a certificate from a meter test. The
systems of record hold them as attachments; this module stands in for that,
listing each document with a link the platform's Forensic AI tool
(`check_document`) can fetch and examine.

The files themselves are in fixtures/discom-documents, written once by
seeds/make_discom_documents.py and committed, so this service needs no PDF or
image library. Each entry says what the document is *presented as* — that is
the consumer's or the inspector's claim, not a fact this service vouches for.
"""

from __future__ import annotations

import os
from pathlib import Path

FILES = Path(__file__).resolve().parents[1] / "fixtures" / "discom-documents"

#: Where the platform fetches a document from. Inside the compose network that
#: is this service's own name; on a laptop, the loopback address. Distinct from
#: PUBLIC_BASE_URL (a browser link): the platform reads these server-side.
_HOST = os.environ.get("DEMO_HOST", "127.0.0.1")
DOCUMENT_BASE_URL = os.environ.get("DOCUMENT_BASE_URL", f"http://{_HOST}:8304/discom").rstrip("/")

MEDIA_TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}

DOCUMENTS: dict[str, list[dict]] = {
    "CM-5561093": [
        {
            "document_id": "DOC-5561093-1",
            "kind": "payment_receipt",
            "presented_as": "Payment receipt for Rs. 12,300.00 paid by UPI on 30 Aug 2026 towards the provisional assessment raised after the vigilance visit of 25 Aug 2026",
            "submitted_by": "consumer",
            "submitted_on": "2026-09-03",
            "context": "Sent to the division office with a letter saying the assessment is settled and asking that the inspection be dropped.",
            "file": "receipt-CM-5561093.pdf",
        },
        {
            "document_id": "DOC-5561093-2",
            "kind": "meter_photograph",
            "presented_as": "Photograph of meter MT-66210984 taken on 24 Aug 2026 showing the seals intact and reading 04512.7",
            "submitted_by": "consumer",
            "submitted_on": "2026-09-03",
            "context": "Offered as proof that the tamper events recorded on the meter are a meter fault, not interference.",
            "file": "meter-photo-CM-5561093.jpg",
        },
    ],
    "IN-7734021": [
        {
            "document_id": "DOC-7734021-1",
            "kind": "payment_receipt",
            "presented_as": "Payment receipt for Rs. 1,84,620.00 paid by NEFT on 11 Aug 2026",
            "submitted_by": "consumer",
            "submitted_on": "2026-08-12",
            "context": "Attached to the load-surrender application as proof the account was clear.",
            "file": "receipt-IN-7734021.pdf",
        },
        {
            "document_id": "DOC-7734021-2",
            "kind": "meter_photograph",
            "presented_as": "Photograph of meter MT-90011203 taken by the inspecting lineman on 26 Aug 2026, reading 2213904",
            "submitted_by": "field_staff",
            "submitted_on": "2026-08-26",
            "context": "Taken at the load-surrender verification visit.",
            "file": "meter-photo-IN-7734021.jpg",
        },
    ],
}


def for_consumer(consumer_no: str) -> dict:
    docs = DOCUMENTS.get(consumer_no.upper(), [])
    return {
        "consumer_no": consumer_no.upper(),
        "documents": [
            {
                **{k: v for k, v in d.items() if k != "file"},
                "file_name": d["file"],
                "url": f"{DOCUMENT_BASE_URL}/documents/{d['file']}",
            }
            for d in docs
        ],
        "note": (
            "Each document is what the person who submitted it says it is. Nothing here has been "
            "checked; check_document examines a file for signs it was changed after it was made."
            if docs
            else "No documents on file for this consumer."
        ),
    }


def path_of(name: str) -> Path | None:
    """The file for a served name, or None when the name is not one of ours."""
    if "/" in name or "\\" in name or name.startswith("."):
        return None
    path = FILES / name
    return path if path.is_file() else None


def media_type(name: str) -> str:
    return MEDIA_TYPES.get(Path(name).suffix.lower(), "application/octet-stream")
