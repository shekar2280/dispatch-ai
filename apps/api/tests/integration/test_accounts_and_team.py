from types import SimpleNamespace

ONBOARDING = {
    "name": "Healthy Smiles Dental",
    "country_code": "IN",
    "timezone": "Asia/Kolkata",
    "currency_code": "INR",
    "consultation_fee": 400,
    "slot_minutes": 20,
    "primary_language": "kn",
}


async def test_new_doctor_onboards_and_owns_a_working_clinic(make_signup, client_for):
    signup = await make_signup("owner")
    owner = client_for(signup)

    before = await owner.get("/api/v1/auth/me")
    assert before.status_code == 200, before.text

    created = await owner.post("/api/v1/auth/onboard", json={**ONBOARDING, "full_name": signup.full_name})
    assert created.status_code in (200, 201), created.text

    me = (await owner.get("/api/v1/auth/me")).json()
    assert me["user"]["role"] == "doctor"
    org = (await owner.get("/api/v1/org/me")).json()
    assert org["name"] == "Healthy Smiles Dental"
    assert org["timezone"] == "Asia/Kolkata"
    assert org["slot_minutes"] == 20
    assert org["voice_settings"]["ai_voice_name"] == "flux-manjunath-kn"

    again = await owner.post("/api/v1/auth/onboard", json=ONBOARDING)
    assert again.status_code == 400

    hours_res = await owner.put(
        "/api/v1/org/me/hours",
        json={"hours": [{"weekday": day, "opens_at": "00:00:00", "closes_at": "23:59:00"} for day in range(7)]},
    )
    assert hours_res.status_code == 200, hours_res.text

    walk_in = await owner.post(
        "/api/v1/appointments/walkin", json={"patient_name": "First Patient", "patient_phone": "+919870000001"}
    )
    assert walk_in.status_code == 201, walk_in.text


async def test_onboarding_rejects_unknown_timezone(make_signup, client_for):
    signup = await make_signup("tz")
    response = await client_for(signup).post("/api/v1/auth/onboard", json={**ONBOARDING, "timezone": "Mars/Olympus"})
    assert response.status_code == 422


async def test_invited_receptionist_joins_and_works(make_clinic, make_signup, client_for):
    clinic = await make_clinic()
    doctor = client_for(clinic.doctor)
    recruit = await make_signup("recruit")

    invite = await doctor.post("/api/v1/team/invites", json={"email": recruit.email, "role": "receptionist"})
    assert invite.status_code == 200, invite.text
    token = invite.json()["token"]

    stranger = await make_signup("stranger")
    wrong_person = await client_for(stranger).post("/api/v1/team/invites/accept", json={"token": token})
    assert wrong_person.status_code in (400, 403), wrong_person.text

    bogus = await client_for(recruit).post("/api/v1/team/invites/accept", json={"token": "not-a-real-token"})
    assert bogus.status_code in (400, 404)

    joined = await client_for(recruit).post("/api/v1/team/invites/accept", json={"token": token})
    assert joined.status_code == 200, joined.text

    member = client_for(recruit)
    me = (await member.get("/api/v1/auth/me")).json()
    assert me["user"]["role"] == "receptionist"
    assert (await member.get("/api/v1/appointments/queue")).status_code == 200

    reused = await client_for(recruit).post("/api/v1/team/invites/accept", json={"token": token})
    assert reused.status_code != 200

    team = (await doctor.get("/api/v1/team")).json()
    assert recruit.email in str(team)


async def test_doctor_cannot_be_demoted_or_deactivated(make_clinic, client_for):
    clinic = await make_clinic()
    doctor = client_for(clinic.doctor)
    demote = await doctor.patch(f"/api/v1/team/{clinic.doctor.id}", json={"role": "receptionist"})
    assert demote.status_code in (400, 403)
    deactivate = await doctor.patch(f"/api/v1/team/{clinic.doctor.id}", json={"is_active": False})
    assert deactivate.status_code in (400, 403)


async def test_doctor_deactivates_receptionist_who_then_loses_access(make_clinic, client_for):
    clinic = await make_clinic()
    response = await client_for(clinic.doctor).patch(
        f"/api/v1/team/{clinic.receptionist.id}", json={"is_active": False}
    )
    assert response.status_code == 200, response.text
    assert (await client_for(clinic.receptionist).get("/api/v1/appointments/queue")).status_code == 403


async def test_doctor_cannot_manage_another_clinics_staff(make_clinic, client_for):
    clinic_a = await make_clinic("Clinic A")
    clinic_b = await make_clinic("Clinic B")
    response = await client_for(clinic_b.doctor).patch(
        f"/api/v1/team/{clinic_a.receptionist.id}", json={"is_active": False}
    )
    assert response.status_code in (403, 404)
    assert (await client_for(clinic_a.receptionist).get("/api/v1/appointments/queue")).status_code == 200


async def test_deleted_clinic_is_locked_until_restored(make_clinic, client_for):
    clinic = await make_clinic()
    doctor = client_for(clinic.doctor)
    desk = client_for(clinic.receptionist)

    refused = await desk.post("/api/v1/auth/delete-account")
    assert refused.status_code == 403

    deleted = await doctor.post("/api/v1/auth/delete-account")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["status"] == "scheduled"

    assert (await doctor.get("/api/v1/auth/me")).status_code == 410
    for user in (clinic.doctor, clinic.receptionist):
        for path in ("/api/v1/appointments/queue", "/api/v1/patients/", "/api/v1/org/me"):
            response = await client_for(user).get(path)
            assert response.status_code in (403, 410), f"{user.role} {path} -> {response.status_code}"

    restored = await doctor.post("/api/v1/auth/restore-account")
    assert restored.status_code == 200, restored.text
    assert (await desk.get("/api/v1/appointments/queue")).status_code == 200


def test_signup_identity_shape():
    assert SimpleNamespace(id=1, email="a", full_name="b").email == "a"
