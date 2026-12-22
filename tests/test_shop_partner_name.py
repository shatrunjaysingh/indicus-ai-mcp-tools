"""A delivery partner's name is never saved as an API page's placeholder.

The help line greeted the demo rider as "नमस्ते string" (19 Dec 2026): the
API reference's Try it out fills "string" into a field left alone, and the
edit saved it."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from services import sample_shop_api as shop


def _app(tmp_path, monkeypatch, saved: dict | None = None):
    monkeypatch.setattr(shop, "STATE_DIR", tmp_path)
    if saved is not None:
        (tmp_path / "t.json").write_text(json.dumps(saved))
    partners = {"P1": {"partner_id": "P1", "name": "Ravi Kumar", "phone": "+919000000777"}}
    app = shop.store_app("t", {}, {}, slug="t", partners=partners)
    app.dependency_overrides[shop.require_key] = lambda: None
    return TestClient(app), partners


def test_an_edit_with_the_placeholder_name_keeps_the_real_one(tmp_path, monkeypatch) -> None:
    client, partners = _app(tmp_path, monkeypatch)
    r = client.patch("/delivery-partners/P1", json={"phone": "+919771417285", "name": "string"})
    assert r.status_code == 200 and partners["P1"]["name"] == "Ravi Kumar"
    assert partners["P1"]["phone"] == "+919771417285"
    client.patch("/delivery-partners/P1", json={"name": "Asha Rao"})
    assert partners["P1"]["name"] == "Asha Rao"


def test_a_placeholder_name_saved_before_is_dropped_on_load(tmp_path, monkeypatch) -> None:
    saved = {"customers": {}, "orders": {}, "partners": {"P1": {"name": "string", "phone": "+919771417285"}}}
    _, partners = _app(tmp_path, monkeypatch, saved)
    assert partners["P1"]["name"] == "Ravi Kumar" and partners["P1"]["phone"] == "+919771417285"
