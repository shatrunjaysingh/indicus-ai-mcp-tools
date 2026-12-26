"""Write the documents the DISCOM demo's consumers "submitted", for Forensic AI.

    .venv/bin/python seeds/make_discom_documents.py        # needs pypdf, Pillow, numpy

Four files into fixtures/discom-documents, served by services/discom_api.py
under /documents/{name} and listed per consumer by getConsumerDocuments
(services/discom_documents.py). They are committed, so the demo server needs
none of the libraries above; run this again only to change them.

The forgeries are made the way people make them, not by writing a report:

* receipt-CM-5561093.pdf — a payment receipt from the gateway, then opened in
  an online editor and the amount typed over (2,300.00 → 12,300.00, the whole
  outstanding) and saved on top of the original. Forensic AI sees the second
  save with the changed number, the number in a font the rest of the page does
  not use, the editor's name, and a modified-after-issue date.
* meter-photo-CM-5561093.jpg — the "meter photograph" offered as proof the
  seals were intact on 24 Aug 2026. It was taken in Nov 2025, passed through
  an editing app, and saved again nine months later.
* receipt-IN-7734021.pdf and meter-photo-IN-7734021.jpg — the counter-case's
  genuine receipt (one save, the gateway's own metadata) and a phone photo as
  the camera wrote it. Forensic AI finds nothing, which is the point: the
  documented load surrender stands.
"""

from __future__ import annotations

import io
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "fixtures" / "discom-documents"

GATEWAY = "DISCOM Payment Gateway 5.2"


# --- receipts ----------------------------------------------------------------


def receipt_pdf(lines: list[str], *, created: str) -> bytes:
    """A one-page receipt as a payment gateway prints it: Helvetica, one save."""
    body = (
        "BT /F1 11 Tf 50 750 Td 14 TL "
        + " ".join(
            "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for ln in lines
        )
        + " ET"
    )
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(body)} >>\nstream\n{body}\nendstream",
        f"<< /Producer ({GATEWAY}) /Creator ({GATEWAY}) /CreationDate ({created}) /ModDate ({created}) >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 6 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out.getvalue()


def _positions(data: bytes) -> dict[str, tuple[float, float, float]]:
    from pypdf import PdfReader

    out: dict[str, tuple[float, float, float]] = {}

    def visit(text, cm, tm, font, size):
        t = text.strip()
        if t and t not in out:
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            out[t] = (x, y, size * tm[0] * cm[0] or size)

    PdfReader(io.BytesIO(data)).pages[0].extract_text(visitor_text=visit)
    return out


def typed_over(src: bytes, edits: list[tuple[str, str, str]], *, editor: str, saved: str) -> bytes:
    """`src` with each (line, old, new) covered by a white box and `new` typed on
    top in Courier, saved as a change on top of the original by `editor`."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject

    where = _positions(src)
    writer = PdfWriter(io.BytesIO(src), incremental=True)
    page = writer.pages[0]
    ops = []
    for line, old, new in edits:
        x, y, size = where[line]
        # Where `old` sits inside its line, in Helvetica widths (about 0.55 em a character).
        start = x + len(line[: line.index(old)]) * size * 0.55
        width = len(old) * size * 0.6
        ops.append(f"q 1 1 1 rg {start - 2:.1f} {y - 3:.1f} {width + 6:.1f} {size + 4:.1f} re f Q")
        ops.append(f"BT /FCour {size:.2f} Tf 0 0 0 rg {start:.1f} {y:.1f} Td ({new}) Tj ET")
    mine = DecodedStreamObject()
    mine.set_data("\n".join(ops).encode())
    q, Q = DecodedStreamObject(), DecodedStreamObject()
    q.set_data(b"q\n")
    Q.set_data(b"\nQ\n")
    contents = page["/Contents"]
    old_streams = list(contents) if isinstance(contents, list) else [page.raw_get("/Contents")]
    page[NameObject("/Contents")] = ArrayObject(
        [writer._add_object(q), *old_streams, writer._add_object(Q), writer._add_object(mine)]
    )
    courier = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Courier-Bold"),
        }
    )
    page["/Resources"]["/Font"][NameObject("/FCour")] = writer._add_object(courier)
    writer.add_metadata({"/Producer": editor, "/ModDate": saved})
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def receipt_lines(consumer_no: str, name: str, *, receipt_no: str, paid_on: str, amount: str, mode: str, ref: str) -> list[str]:
    return [
        "ODISHA DISTRIBUTION COMPANY LIMITED",
        "Payment receipt",
        "",
        f"Receipt number      {receipt_no}",
        f"Consumer number     {consumer_no}",
        f"Consumer name       {name}",
        f"Payment date        {paid_on}",
        f"Payment mode        {mode}",
        f"Transaction ref     {ref}",
        "",
        f"Amount received     Rs. {amount}",
        "",
        "Towards             Electricity charges, current dues",
        "",
        "This is a system-generated receipt and does not need a signature.",
        f"Printed by {GATEWAY}",
    ]


# --- photographs -------------------------------------------------------------


def meter_photo(seed: int, reading: str, meter_no: str) -> "Image.Image":
    """A photograph-like picture of a meter face: gradient wall, sensor noise, a
    grey meter with a reading and a number plate."""
    import numpy as np
    from PIL import Image, ImageDraw

    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:900, 0:1200]
    wall = np.stack([x / 1200 * 60 + 150, y / 900 * 50 + 140, (x + y) / 2100 * 40 + 120], -1)
    wall = wall + rng.normal(0, 5, (900, 1200, 3))
    im = Image.fromarray(np.clip(wall, 0, 255).astype("uint8"))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((380, 200, 820, 700), radius=24, fill=(58, 60, 66), outline=(30, 30, 34), width=6)
    draw.rectangle((430, 260, 770, 340), fill=(190, 205, 170))
    draw.text((450, 285), reading, fill=(20, 25, 20))
    draw.rectangle((430, 380, 770, 430), fill=(235, 235, 230))
    draw.text((445, 395), meter_no, fill=(40, 40, 40))
    draw.ellipse((560, 520, 640, 600), fill=(200, 60, 50), outline=(120, 20, 20), width=4)  # the seal
    # Sensor noise over the whole frame, meter face included: a camera does not
    # draw flat colour, and a flat patch beside a noisy wall reads as pasted.
    grain = np.asarray(im, dtype=np.float32) + rng.normal(0, 7, (900, 1200, 3))
    return Image.fromarray(np.clip(grain, 0, 255).astype("uint8"))


def camera_jpeg(im, *, make: str, model: str, taken: str, saved: str | None = None, software: str | None = None, quality: int = 88) -> bytes:
    from PIL import Image

    exif = Image.Exif()
    exif[0x010F] = make
    exif[0x0110] = model
    exif[0x0132] = saved or taken  # DateTime: the last save
    exif[0x9003] = taken  # DateTimeOriginal
    if software:
        exif[0x0131] = software
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, exif=exif)
    return buf.getvalue()


# --- the four files --------------------------------------------------------------


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # CM-5561093, Sunrise Cold Storage: the ledger has Rs. 2,300.00 received on
    # 30 Aug 2026 (discom_data.PAYMENTS); the receipt presented says 12,300.00,
    # the whole outstanding. Typed over in an online editor, saved three days later.
    genuine = receipt_pdf(
        receipt_lines("CM-5561093", "Sunrise Cold Storage", receipt_no="PR-26083018841", paid_on="30 Aug 2026",
                      amount="2,300.00", mode="UPI", ref="UPI-6217-448813"),
        created="D:20260830114207+05'30'",
    )
    forged = typed_over(
        genuine,
        [("Amount received     Rs. 2,300.00", "2,300.00", "12,300.00")],
        editor="iLovePDF",
        saved="D:20260902213350+05'30'",
    )
    (OUT / "receipt-CM-5561093.pdf").write_bytes(forged)

    # Its "meter photograph": taken Nov 2025, passed through Snapseed, saved
    # again the night before the inspection it was meant to answer.
    recycled = camera_jpeg(
        meter_photo(7, "04512.7", "MT-66210984"),
        make="samsung", model="SM-A525F", taken="2025:11:02 10:14:33",
        saved="2026:08:23 22:41:10", software="Snapseed 2.21",
    )
    (OUT / "meter-photo-CM-5561093.jpg").write_bytes(recycled)

    # IN-7734021, Kalinga Polymers: the genuine receipt for the bill it did pay,
    # and the inspector's photo as the phone wrote it.
    (OUT / "receipt-IN-7734021.pdf").write_bytes(
        receipt_pdf(
            receipt_lines("IN-7734021", "Kalinga Polymers Pvt Ltd", receipt_no="PR-26081109522", paid_on="11 Aug 2026",
                          amount="1,84,620.00", mode="NEFT", ref="NEFT-HDFC-R82026081100421"),
            created="D:20260811160915+05'30'",
        )
    )
    (OUT / "meter-photo-IN-7734021.jpg").write_bytes(
        camera_jpeg(meter_photo(11, "2213904", "MT-90011203"), make="Xiaomi", model="22101316I",
                    taken="2026:08:26 11:02:48")
    )
    for path in sorted(OUT.iterdir()):
        print(f"{path.name:<32}{path.stat().st_size:>8} bytes")


if __name__ == "__main__":
    main()
