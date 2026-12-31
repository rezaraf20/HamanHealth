import uuid

NOTE = {"from_at": "2026-12-20T02:00:00+00:00", "to_at": "2026-12-20T03:00:00+00:00", "text": "  Bothered me a lot "}
NIGHT = {"from": "2026-12-19T22:00:00+00:00", "to": "2026-12-20T07:00:00+00:00"}


def test_a_note_is_saved_listed_for_its_night_and_deleted(client, user):
    r = client.post("/api/notes", json=NOTE, headers=user)
    assert r.status_code == 201, r.text
    assert r.json()["text"] == "Bothered me a lot"
    assert [n["id"] for n in client.get("/api/notes", params=NIGHT, headers=user).json()] == [r.json()["id"]]
    other_night = {"from": "2026-12-21T22:00:00+00:00", "to": "2026-12-22T07:00:00+00:00"}
    assert client.get("/api/notes", params=other_night, headers=user).json() == []
    assert client.delete(f"/api/notes/{r.json()['id']}", headers=user).status_code == 204
    assert client.get("/api/notes", params=NIGHT, headers=user).json() == []


def test_notes_are_private_and_need_a_login(client, user):
    note_id = client.post("/api/notes", json=NOTE, headers=user).json()["id"]
    other = client.post("/api/auth/register",
                        json={"email": f"{uuid.uuid4().hex[:10]}@test.dev", "password": "pw-123456"}).json()
    stranger = {"Authorization": f"Bearer {other['access']}"}
    assert client.get("/api/notes", params=NIGHT, headers=stranger).json() == []
    assert client.delete(f"/api/notes/{note_id}", headers=stranger).status_code == 404
    assert client.post("/api/notes", json=NOTE).status_code in (401, 403)


def test_blank_backwards_and_oversized_notes_are_rejected(client, user):
    for bad in ({"text": "   "}, {"to_at": "2026-12-20T01:00:00+00:00"}, {"text": "x" * 1001}):
        assert client.post("/api/notes", json={**NOTE, **bad}, headers=user).status_code == 422
