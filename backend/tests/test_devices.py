import pytest

from tests.test_admin import make_admin, register

HC = "health_connect"
CONNECT = {"consent": True, "scopes": ["steps", "sleep", "heart_rate"], "consent_version": "1"}


def steps(client, user, day, value, source, reading_id=None):
    body = {"readings": [{"reading_id": reading_id or f"steps:{source}:{day}",
                          "measured_at": f"{day}T00:00:00+01:00", "measured_until": f"{day}T23:59:00+01:00",
                          "timezone": "Europe/Amsterdam", "source": source,
                          "values": [{"metric": "activity.steps", "value": value}]}]}
    return client.post("/api/observations", headers=user, json=body)


def sleep(client, user, start, end, hours, source, reading_id):
    return client.post("/api/observations", headers=user, json={"readings": [{
        "reading_id": reading_id, "measured_at": start, "measured_until": end,
        "timezone": "Europe/Amsterdam", "source": source,
        "values": [{"metric": "sleep.duration", "value": hours}]}]})


def daily(client, user, metric, day):
    r = client.get("/api/reports/daily", headers=user, params={"from": day, "to": day, "metric": metric}).json()
    return r[0]["value"] if r else None


# ── consent ──────────────────────────────────────────────────────────────────

def test_readings_from_a_health_store_need_an_active_connection(client):
    _, user = register(client)
    r = steps(client, user, "2026-11-16", 8000, HC)
    assert r.status_code == 403 and r.json()["detail"] == "device_not_connected"
    # Typed-in readings never needed a connection.
    assert steps(client, user, "2026-11-16", 3000, "manual").status_code == 201

    assert client.put(f"/api/devices/{HC}", headers=user, json=CONNECT).status_code == 200
    assert steps(client, user, "2026-11-16", 8000, HC).status_code == 201
    # Connecting Health Connect does not open HealthKit.
    assert steps(client, user, "2026-11-16", 8000, "healthkit").status_code == 403


def test_connecting_needs_real_consent_and_known_scopes(client):
    _, user = register(client)
    assert client.put(f"/api/devices/{HC}", headers=user, json={**CONNECT, "consent": False}).status_code == 422
    assert client.put(f"/api/devices/{HC}", headers=user, json={**CONNECT, "scopes": ["location"]}).status_code == 422
    assert client.put(f"/api/devices/{HC}", headers=user, json={**CONNECT, "scopes": []}).status_code == 422
    assert client.put("/api/devices/fitbit", headers=user, json=CONNECT).status_code == 404
    assert client.get("/api/devices", headers=user).json() == []
    assert client.put(f"/api/devices/{HC}", json=CONNECT).status_code == 401      # no login


def test_connection_state_and_last_sync(client):
    _, user = register(client)
    conn = client.put(f"/api/devices/{HC}", headers=user, json=CONNECT).json()
    assert conn["connected"] is True and conn["scopes"] == ["heart_rate", "sleep", "steps"]
    assert conn["last_sync_at"] is None
    steps(client, user, "2026-11-16", 8000, HC)
    listed = client.get("/api/devices", headers=user).json()
    assert [c["platform"] for c in listed] == [HC] and listed[0]["last_sync_at"] is not None


def test_disconnect_stops_imports_and_can_erase_what_was_imported(client):
    _, user = register(client)
    client.put(f"/api/devices/{HC}", headers=user, json=CONNECT)
    steps(client, user, "2026-11-16", 8000, HC)
    steps(client, user, "2026-11-16", 3000, "manual")

    kept = client.delete(f"/api/devices/{HC}", headers=user).json()
    assert kept["deleted_readings"] == 0
    assert steps(client, user, "2026-11-17", 100, HC).status_code == 403
    assert client.get("/api/devices", headers=user).json()[0]["connected"] is False
    assert len(client.get("/api/observations", headers=user).json()) == 2

    erased = client.delete(f"/api/devices/{HC}", headers=user, params={"delete_data": True}).json()
    assert erased["deleted_readings"] == 1
    left = client.get("/api/observations", headers=user).json()
    assert [o["source"] for o in left] == ["manual"]            # typed-in data is untouched

    # Reconnecting is a fresh consent and works again.
    assert client.put(f"/api/devices/{HC}", headers=user, json=CONNECT).json()["connected"] is True
    assert steps(client, user, "2026-11-17", 100, HC).status_code == 201


def test_connections_belong_to_their_user(client):
    _, a = register(client)
    _, b = register(client)
    client.put(f"/api/devices/{HC}", headers=a, json=CONNECT)
    assert client.get("/api/devices", headers=b).json() == []
    assert steps(client, b, "2026-11-16", 8000, HC).status_code == 403
    assert client.delete(f"/api/devices/{HC}", headers=b).status_code == 404


# ── no double counting ───────────────────────────────────────────────────────

def test_a_watch_and_a_typed_number_are_not_added_together(client):
    _, user = register(client)
    client.put(f"/api/devices/{HC}", headers=user, json=CONNECT)
    steps(client, user, "2026-11-16", 3000, "manual")
    assert daily(client, user, "activity.steps", "2026-11-16") == 3000       # only the typed-in number exists
    steps(client, user, "2026-11-16", 8000, HC)
    assert daily(client, user, "activity.steps", "2026-11-16") == 8000       # the watch wins, not 11000
    # Syncing the same day again updates it instead of adding another row.
    steps(client, user, "2026-11-16", 9500, HC)
    assert daily(client, user, "activity.steps", "2026-11-16") == 9500
    rows = [o for o in client.get("/api/observations", headers=user).json() if o["source"] == HC]
    assert len(rows) == 1
    # Both stay stored; the typed-in one is just not counted.
    assert len(client.get("/api/observations", headers=user, params={"metric": "activity.steps"}).json()) == 2


def test_other_days_and_other_metrics_are_not_affected_by_the_rule(client):
    _, user = register(client)
    client.put(f"/api/devices/{HC}", headers=user, json=CONNECT)
    steps(client, user, "2026-11-15", 4000, "manual")
    steps(client, user, "2026-11-16", 8000, HC)
    assert daily(client, user, "activity.steps", "2026-11-15") == 4000
    # Averaged metrics keep averaging every reading.
    for value, src in ((80.0, "manual"), (82.0, HC)):
        client.post("/api/observations", headers=user, json={"readings": [{
            "measured_at": "2026-11-16T07:00:00+01:00", "timezone": "Europe/Amsterdam", "source": src,
            "values": [{"metric": "body.weight", "value": value}]}]})
    assert daily(client, user, "body.weight", "2026-11-16") == 81.0


# ── sleep ────────────────────────────────────────────────────────────────────

def test_sleep_belongs_to_the_morning_the_person_woke_up(client):
    _, user = register(client)
    client.put(f"/api/devices/{HC}", headers=user, json=CONNECT)
    r = sleep(client, user, "2026-11-16T23:10:00+01:00", "2026-11-17T06:40:00+01:00", 7.5, HC, "sleep:abc")
    assert r.status_code == 201 and r.json()[0]["local_date"] == "2026-11-17"
    assert daily(client, user, "sleep.duration", "2026-11-17") == 7.5
    assert daily(client, user, "sleep.duration", "2026-11-16") is None
    # Timezone matters: 23:30 UTC on the 16th is already the 17th in Amsterdam.
    r = sleep(client, user, "2026-11-16T22:00:00+00:00", "2026-11-16T23:30:00+00:00", 1.5, HC, "sleep:nap")
    assert r.json()[0]["local_date"] == "2026-11-17"


def test_typed_in_sleep_still_uses_when_it_was_entered_and_the_watch_overrides_it(client):
    _, user = register(client)
    client.put(f"/api/devices/{HC}", headers=user, json=CONNECT)
    manual = client.post("/api/observations", headers=user, json={"readings": [{
        "measured_at": "2026-11-17T08:00:00+01:00", "timezone": "Europe/Amsterdam", "source": "manual",
        "values": [{"metric": "sleep.duration", "value": 6.0}]}]})
    assert manual.json()[0]["local_date"] == "2026-11-17"       # no end time: dated by the entry
    assert daily(client, user, "sleep.duration", "2026-11-17") == 6.0
    sleep(client, user, "2026-11-16T23:00:00+01:00", "2026-11-17T06:30:00+01:00", 7.5, HC, "sleep:abc")
    assert daily(client, user, "sleep.duration", "2026-11-17") == 7.5
    # The dashboard reads the same number.
    dash = client.get("/api/dashboard", headers=user, params={"range": 90}).json()
    point = next(p for p in dash["points"] if p["date"] == "2026-11-17")
    assert point["sleepHours"] == 7.5


@pytest.mark.parametrize("bad", [
    dict(metric="sleep.duration", value=30),        # more than a day
    dict(metric="activity.steps", value=500_000),
    dict(metric="heart.rate", value=400),
    dict(metric="spo2", value=120),
])
def test_absurd_device_values_are_rejected(client, bad):
    _, user = register(client)
    client.put(f"/api/devices/{HC}", headers=user, json=CONNECT)
    r = client.post("/api/observations", headers=user, json={"readings": [{
        "measured_at": "2026-11-16T07:00:00+01:00", "source": HC, "values": [bad]}]})
    assert r.status_code == 422


def test_an_interval_cannot_end_before_it_starts(client):
    _, user = register(client)
    client.put(f"/api/devices/{HC}", headers=user, json=CONNECT)
    r = sleep(client, user, "2026-11-17T06:40:00+01:00", "2026-11-16T23:10:00+01:00", 7.5, HC, "sleep:bad")
    assert r.status_code == 422


def test_resting_heart_rate_is_a_known_metric(client):
    _, user = register(client)
    client.put(f"/api/devices/{HC}", headers=user, json=CONNECT)
    r = client.post("/api/observations", headers=user, json={"readings": [{
        "reading_id": "rhr:2026-11-16", "measured_at": "2026-11-16T06:00:00+01:00", "source": HC,
        "values": [{"metric": "heart.rate.resting", "value": 58}]}]})
    assert r.status_code == 201 and r.json()[0]["unit"] == "/min"


# ── admin report ─────────────────────────────────────────────────────────────

def test_admin_sees_how_many_people_connected_a_watch_without_seeing_who(client):
    admin = make_admin(client)
    _, a = register(client)
    _, b = register(client)
    before = client.get("/api/admin/reports/devices", headers=admin).json()
    client.put(f"/api/devices/{HC}", headers=a, json=CONNECT)
    client.put(f"/api/devices/{HC}", headers=b, json=CONNECT)
    steps(client, a, "2026-11-16", 8000, HC)
    client.delete(f"/api/devices/{HC}", headers=b)

    r = client.get("/api/admin/reports/devices", headers=admin).json()
    hc = next(p for p in r["platforms"] if p["platform"] == HC)
    old = next((p for p in before["platforms"] if p["platform"] == HC),
               {"connected_users": 0, "revoked_users": 0, "synced_last_7d": 0})
    assert hc["connected_users"] == old["connected_users"] + 1
    assert hc["revoked_users"] == old["revoked_users"] + 1
    assert hc["synced_last_7d"] == old["synced_last_7d"] + 1
    assert r["users_with_device"] == before["users_with_device"] + 1
    assert "email" not in str(r) and "user_id" not in str(r)

    csv_r = client.get("/api/admin/reports/export/devices.csv", headers=admin)
    assert csv_r.status_code == 200 and "platform,connected_users" in csv_r.text
    assert client.get("/api/admin/reports/devices", headers=a).status_code == 403
