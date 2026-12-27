def _register_and_login(client, email: str) -> dict[str, str]:
    registered = client.post(
        "/auth/register", json={"email": email, "password": "strong-password"}
    )
    assert registered.status_code == 201
    login = client.post(
        "/auth/login",
        data={"username": email, "password": "strong-password"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_users_can_only_access_their_own_applications(raw_client):
    first_headers = _register_and_login(raw_client, "first@example.com")
    second_headers = _register_and_login(raw_client, "second@example.com")

    created = raw_client.post(
        "/applications",
        headers=first_headers,
        json={"company": "Private Co", "role": "Developer"},
    )
    assert created.status_code == 201
    application_id = created.json()["id"]

    own_list = raw_client.get("/applications", headers=first_headers)
    assert own_list.status_code == 200
    assert [item["id"] for item in own_list.json()["items"]] == [application_id]

    other_list = raw_client.get("/applications", headers=second_headers)
    assert other_list.status_code == 200
    assert other_list.json()["items"] == []

    assert raw_client.get(
        f"/applications/{application_id}", headers=second_headers
    ).status_code == 404
    assert raw_client.patch(
        f"/applications/{application_id}",
        headers=second_headers,
        json={"status": "interview"},
    ).status_code == 404
    assert raw_client.delete(
        f"/applications/{application_id}", headers=second_headers
    ).status_code == 404

    assert raw_client.get(
        f"/applications/{application_id}", headers=first_headers
    ).status_code == 200


def test_users_can_only_access_their_own_companies_and_contacts(raw_client):
    first_headers = _register_and_login(raw_client, "first@example.com")
    second_headers = _register_and_login(raw_client, "second@example.com")

    company = raw_client.post(
        "/companies", headers=first_headers, json={"name": "Acme"}
    )
    assert company.status_code == 201
    company_id = company.json()["id"]
    contacts_url = f"/companies/{company_id}/contacts"
    contact = raw_client.post(
        contacts_url, headers=first_headers, json={"name": "Private Recruiter"}
    )
    assert contact.status_code == 201

    assert raw_client.get("/companies", headers=second_headers).json() == []
    assert raw_client.get(
        f"/companies/{company_id}", headers=second_headers
    ).status_code == 404
    assert raw_client.get(contacts_url, headers=second_headers).status_code == 404
    assert raw_client.post(
        contacts_url, headers=second_headers, json={"name": "Intruder"}
    ).status_code == 404

    linked = raw_client.post(
        "/applications",
        headers=second_headers,
        json={"company": "Acme", "company_id": company_id, "role": "Developer"},
    )
    assert linked.status_code == 404

    application = raw_client.post(
        "/applications",
        headers=second_headers,
        json={"company": "Acme", "role": "Developer"},
    )
    application_url = f"/applications/{application.json()['id']}"
    assert raw_client.patch(
        application_url, headers=second_headers, json={"company_id": company_id}
    ).status_code == 404
    interview = raw_client.post(
        f"{application_url}/interviews",
        headers=second_headers,
        json={
            "contact_id": contact.json()["id"],
            "interview_type": "phone",
            "scheduled_at": "2027-01-01T15:00:00Z",
        },
    )
    assert interview.status_code == 404

    contacts = raw_client.get(contacts_url, headers=first_headers).json()
    assert [item["name"] for item in contacts] == ["Private Recruiter"]


def test_users_can_register_the_same_company_name(raw_client):
    for email in ("first@example.com", "second@example.com"):
        headers = _register_and_login(raw_client, email)
        response = raw_client.post("/companies", headers=headers, json={"name": "Acme"})
        assert response.status_code == 201
