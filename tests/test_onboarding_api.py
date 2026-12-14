from __future__ import annotations

import os
from fastapi.testclient import TestClient

from tests.test_iam_security import _register_and_login_owner, iam_client  # noqa: F401


def test_country_directory_and_dynamic_statutory_schemas(iam_client: TestClient):
    countries = iam_client.get("/api/p2/onboarding/countries")
    assert countries.status_code == 200
    assert len(countries.json()["countries"]) >= 240

    in_detail = iam_client.get("/api/p2/onboarding/countries/IN")
    assert in_detail.status_code == 200
    assert in_detail.json()["configuration_status"] == "verified"

    in_pvt = iam_client.get("/api/p2/onboarding/statutory-schema?country_code=IN&entity_type=private_limited")
    assert in_pvt.status_code == 200
    keys_pvt = [f["key"] for f in in_pvt.json()["fields"]]
    assert "cin" in keys_pvt and "llpin" not in keys_pvt

    in_llp = iam_client.get("/api/p2/onboarding/statutory-schema?country_code=IN&entity_type=llp")
    assert in_llp.status_code == 200
    keys_llp = [f["key"] for f in in_llp.json()["fields"]]
    assert "llpin" in keys_llp and "cin" not in keys_llp

    # Unsupported country returns explicit unsupported status (never fabricated)
    zw = iam_client.get("/api/p2/onboarding/statutory-schema?country_code=ZW&entity_type=private_limited")
    assert zw.status_code == 200
    assert zw.json()["configuration_status"] == "unsupported"
    assert zw.json()["fields"] == []


def test_statutory_validation_country_change_address_and_files(iam_client: TestClient, tmp_path, monkeypatch):
    monkeypatch.setenv("P2_UPLOAD_DIR", str(tmp_path / "uploads"))
    _, _, tok1, _ = _register_and_login_owner(iam_client, email="onb1@acme.com", org_name="Acme Onb 1")
    _, _, tok2, _ = _register_and_login_owner(iam_client, email="onb2@acme.com", org_name="Acme Onb 2")
    h1 = {"Authorization": f"Bearer {tok1}"}
    h2 = {"Authorization": f"Bearer {tok2}"}

    # Switch org 1 to IN
    cc = iam_client.post(
        "/api/p2/onboarding/country-change",
        headers=h1,
        json={"country_code": "IN", "timezone": "Asia/Kolkata", "entity_type": "private_limited"},
    )
    assert cc.status_code == 200
    assert cc.json()["default_currency"] == "INR"

    # Cross-country / invalid format rejected
    bad_stat = iam_client.put(
        "/api/p2/onboarding/statutory",
        headers=h1,
        json={"country_code": "IN", "entity_type": "private_limited", "values": {"cin": "BAD", "pan": "BAD", "gst_registered": False}},
    )
    assert bad_stat.status_code == 422

    # Valid India Private Limited statutory identifiers
    ok_stat = iam_client.put(
        "/api/p2/onboarding/statutory",
        headers=h1,
        json={
            "country_code": "IN",
            "entity_type": "private_limited",
            "values": {
                "cin": "U72900KA2020PTC134567",
                "pan": "ABCDE1234F",
                "gst_registered": True,
                "gstin": "29ABCDE1234F1Z5",
            },
        },
    )
    assert ok_stat.status_code == 200
    assert ok_stat.json()["verification_status"] == "FORMAT_VALIDATED"

    # Address validation
    ok_addr = iam_client.put(
        "/api/p2/onboarding/address",
        headers=h1,
        json={"line1": "100 MG Road", "city": "Bengaluru", "state": "Karnataka", "postal_code": "560001", "country_code": "IN"},
    )
    assert ok_addr.status_code == 200

    # Valid PNG upload + spoofed MIME rejection + cross-tenant download isolation
    valid_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    up_logo = iam_client.post("/api/p2/onboarding/files/logo", headers=h1, files={"file": ("logo.png", valid_png, "image/png")})
    assert up_logo.status_code == 200
    file_id = up_logo.json()["id"]

    spoofed = iam_client.post("/api/p2/onboarding/files/logo", headers=h1, files={"file": ("evil.png", b"#!/bin/sh\nrm -rf /", "image/png")})
    assert spoofed.status_code == 415

    cross_dl = iam_client.get(f"/api/p2/onboarding/files/{file_id}", headers=h2)
    assert cross_dl.status_code == 404

    # Server-computed onboarding status
    st = iam_client.get("/api/p2/onboarding/status", headers=h1)
    assert st.status_code == 200
    assert st.json()["steps"]["statutory_registration"] is True
    assert st.json()["steps"]["company_branding"] is True
