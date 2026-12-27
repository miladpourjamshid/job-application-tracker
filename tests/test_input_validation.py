from datetime import UTC, datetime, timedelta, timezone

import pytest

HUGE = 99999999999999999999
TOO_LARGE_FOR_POSTGRES = 2**31


@pytest.fixture()
def application_id(client):
    created = client.post("/applications", json={"company": "Acme", "role": "Developer"})
    return created.json()["id"]


def _add_interview(client, application_id, scheduled_at):
    return client.post(
        f"/applications/{application_id}/interviews",
        json={"interview_type": "phone", "scheduled_at": scheduled_at},
    )


@pytest.mark.parametrize(
    ("sent", "expected"),
    [
        ("2099-01-01T10:00:00+05:00", "2099-01-01T05:00:00Z"),
        ("2099-01-01T22:00:00-05:00", "2099-01-02T03:00:00Z"),
        ("2099-01-01T10:00:00Z", "2099-01-01T10:00:00Z"),
        ("2099-01-01T10:00:00", "2099-01-01T10:00:00Z"),
    ],
)
def test_interview_time_is_stored_and_returned_in_utc(client, application_id, sent, expected):
    created = _add_interview(client, application_id, sent)
    assert created.status_code == 201
    assert created.json()["scheduled_at"] == expected

    listed = client.get(f"/applications/{application_id}/interviews").json()
    assert [item["scheduled_at"] for item in listed] == [expected]


def test_dashboard_compares_interview_times_across_time_zones(client, application_id):
    now = datetime.now(UTC)
    ahead, behind = timezone(timedelta(hours=5)), timezone(timedelta(hours=-5))
    past = (now - timedelta(hours=1)).astimezone(ahead).isoformat()
    future = (now + timedelta(hours=1)).astimezone(behind).isoformat()

    assert _add_interview(client, application_id, past).status_code == 201
    assert client.get("/dashboard").json()["upcoming_interviews"] == 0
    assert _add_interview(client, application_id, future).status_code == 201
    assert client.get("/dashboard").json()["upcoming_interviews"] == 1


def test_interview_time_outside_supported_range_is_rejected(client, application_id):
    response = _add_interview(client, application_id, "0001-01-01T00:00:00+05:00")
    assert response.status_code == 422


@pytest.mark.parametrize("value", [None, 123, ["Acme"]])
def test_text_fields_reject_other_types(client, application_id, value):
    company_id = client.post("/companies", json={"name": "Acme"}).json()["id"]
    responses = [
        client.post("/companies", json={"name": value}),
        client.post(f"/companies/{company_id}/contacts", json={"name": value}),
        client.post("/applications", json={"company": value, "role": "Developer"}),
        client.post("/applications", json={"company": "Acme", "role": value}),
        client.patch(f"/applications/{application_id}", json={"company": value}),
    ]
    assert [response.status_code for response in responses] == [422] * len(responses)


@pytest.mark.parametrize("number", [HUGE, -HUGE, TOO_LARGE_FOR_POSTGRES])
def test_out_of_range_numbers_are_rejected(client, application_id, number):
    application = {"company": "Acme", "role": "Developer", "company_id": number}
    interview = {
        "interview_type": "phone",
        "scheduled_at": "2099-01-01T10:00:00Z",
        "contact_id": number,
    }
    responses = [
        client.get(f"/applications?page={number}"),
        client.get(f"/applications/{number}"),
        client.patch(f"/applications/{number}", json={"role": "Developer"}),
        client.delete(f"/applications/{number}"),
        client.get(f"/applications/{number}/history"),
        client.get(f"/applications/{number}/interviews"),
        client.post(f"/applications/{number}/interviews", json={**interview, "contact_id": None}),
        client.get(f"/companies/{number}"),
        client.get(f"/companies/{number}/contacts"),
        client.post(f"/companies/{number}/contacts", json={"name": "Jane"}),
        client.post("/applications", json=application),
        client.patch(f"/applications/{application_id}", json={"company_id": number}),
        client.post(f"/applications/{application_id}/interviews", json=interview),
    ]
    assert [response.status_code for response in responses] == [422] * len(responses)


def test_largest_page_number_is_accepted(client, application_id):
    response = client.get(f"/applications?page={2**31 - 1}&page_size=100")
    assert response.status_code == 200
    assert response.json()["items"] == []
