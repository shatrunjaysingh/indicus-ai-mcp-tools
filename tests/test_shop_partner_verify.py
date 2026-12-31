"""A delivery partner is checked by the business's own system: the ID they give
must be the one registered on the mobile they call from, and they must be
active (help-line captain verification)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from services import sample_shop_api as shop


def _app(tmp_path, monkeypatch):
    monkeypatch.setattr(shop, "STATE_DIR", tmp_path)
    partners = {
        "MS-P001": {
            "partner_id": "MS-P001",
            "name": "Kaushal Singh",
            "phone": "+919000000777",
            "hub": "Ranchi hub",
        }
    }
    app = shop.store_app("t", {}, {}, slug="t", partners=partners)
    app.dependency_overrides[shop.require_key] = lambda: None
    return TestClient(app), partners


def test_the_right_id_on_the_right_mobile_is_verified(tmp_path, monkeypatch) -> None:
    client, _ = _app(tmp_path, monkeypatch)
    r = client.get(
        "/delivery-partners/verify", params={"phone": "9000000777", "partner_id": "ms-p001"}
    ).json()
    assert (
        r["verified"] is True
        and r["active"] is True
        and r["status"] == "Active"
        and r["name"] == "Kaushal Singh"
    )
    assert "current_trip" in r and "deliveries_in_hand" in r
    # The digits and letters at the end are enough, as said on a call ("P zero zero one").
    assert client.get(
        "/delivery-partners/verify", params={"phone": "+919000000777", "partner_id": "P001"}
    ).json()["verified"]


def test_a_wrong_id_or_unknown_mobile_is_refused_without_telling_the_id(
    tmp_path, monkeypatch
) -> None:
    client, _ = _app(tmp_path, monkeypatch)
    wrong = client.get(
        "/delivery-partners/verify", params={"phone": "+919000000777", "partner_id": "MS-P009"}
    ).json()
    assert wrong["verified"] is False and "MS-P001" not in str(wrong)
    stranger = client.get(
        "/delivery-partners/verify", params={"phone": "+919000000111", "partner_id": "MS-P001"}
    ).json()
    assert stranger["verified"] is False and "No delivery partner" in stranger["reason"]


def test_a_suspended_partner_is_not_verified(tmp_path, monkeypatch) -> None:
    client, partners = _app(tmp_path, monkeypatch)
    assert (
        client.patch("/delivery-partners/MS-P001", json={"status": "suspended"}).status_code == 200
    )
    assert partners["MS-P001"]["status"] == "Suspended"
    r = client.get(
        "/delivery-partners/verify", params={"phone": "+919000000777", "partner_id": "MS-P001"}
    ).json()
    assert r["verified"] is False and r["active"] is False and "suspended" in r["reason"]
    assert client.patch("/delivery-partners/MS-P001", json={"status": "retired"}).status_code == 422
    # Found by mobile, the status is part of the record.
    assert (
        client.get("/delivery-partners", params={"phone": "+919000000777"}).json()["status"]
        == "Suspended"
    )
