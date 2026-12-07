"""Sample claim images for Dental AI's X-ray check: six made-up radiographs and photos.

    python services/recover_images.py        # needs Pillow and numpy; writes fixtures/recover-images/

Run once; the pictures are committed, so a deployment needs neither library. They
are synthetic patterns, not images of anyone's teeth. Each one is planted to show
one thing a payer's image review flags (services/recover_sample.py lists what the
X-ray check should say about each):

    bw_19.jpg            a clean bitewing, dated before treatment         ready to send
    bw_19_copy.jpg       the same picture, sent again with another claim  flagged: reused
    pa_14_edited.jpg     saved by Photoshop                               flagged: edited
    fmx_2024.jpg         taken in March 2024                              fix: too old
    pano_screenshot.png  a 380 x 260 screenshot                           fix: too small
    intraoral_photo.jpg  a colour photo sent as a radiograph              fix: not a radiograph
"""

from __future__ import annotations

import io
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "fixtures" / "recover-images"


def _grey(w: int, h: int, seed: int):
    import numpy as np

    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w]
    base = 120 + 60 * np.sin(x / (37 + seed)) * np.cos(y / (23 + seed)) + rng.normal(0, 18, (h, w))
    return np.clip(base, 0, 255).astype("uint8")


def _jpeg(arr, *, software: str = "", taken: str = "", mode: str = "L") -> bytes:
    from PIL import Image

    im = Image.fromarray(arr, mode)
    ex = Image.Exif()
    ex[0x010F] = "Sample Imaging Co."  # make: an invented sensor maker
    if software:
        ex[0x0131] = software
    if taken:
        ex.get_ifd(0x8769)[0x9003] = taken
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88, exif=ex)
    return buf.getvalue()


def build() -> dict[str, bytes]:
    import numpy as np
    from PIL import Image

    clean = _jpeg(_grey(900, 700, 5), taken="2026:08:20 09:30:00")
    small = io.BytesIO()
    Image.fromarray(_grey(380, 260, 11), "L").save(small, "PNG")
    g = _grey(960, 720, 13).astype(int)
    colour = np.stack([np.clip(g + 70, 0, 255), np.clip(g - 20, 0, 255), np.clip(g - 60, 0, 255)], axis=2)
    return {
        "bw_19.jpg": clean,
        "bw_19_copy.jpg": clean,
        "pa_14_edited.jpg": _jpeg(_grey(880, 680, 7), software="Adobe Photoshop 25.0 (Windows)",
                                  taken="2026:09:02 10:15:00"),
        "fmx_2024.jpg": _jpeg(_grey(900, 700, 9), taken="2024:03:11 14:05:00"),
        "pano_screenshot.png": small.getvalue(),
        "intraoral_photo.jpg": _jpeg(colour.astype("uint8"), taken="2026:09:10 11:00:00", mode="RGB"),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in build().items():
        (OUT / name).write_bytes(data)
        print(f"  {name:<22} {len(data) / 1024:>6.1f} KB")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
