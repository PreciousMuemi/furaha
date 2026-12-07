from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from furaha.models import (
    Application,
    ApplicationStatus,
    Booking,
    BookingStatus,
    EmployerProfile,
    Job,
    SessionStatus,
    UssdSession,
    User,
    VerificationStatus,
)
from furaha.modules.applications.service import ApplicationService
from furaha.modules.telecom.ussd.menu_service import UssdMenuService


def callback(client, session_id: str, phone: str, text: str):
    return client.post(
        "/api/telecom/ussd",
        data={
            "sessionId": session_id,
            "serviceCode": "*384*123#",
            "phoneNumber": phone,
            "text": text,
        },
    )


def input_text(client, session_id: str, phone: str, values: list[str]):
    text = ""
    response = callback(client, session_id, phone, text)
    for value in values:
        text = f"{text}*{value}" if text else value
        response = callback(client, session_id, phone, text)
    return response


def test_new_worker_registration(client, db_factory):
    response = input_text(
        client,
        "worker-registration",
        "0712345678",
        ["1", "Amina Njeri", "Kiambu", "Thika", "Thika", "Farm work", "Weekdays", "2"],
    )
    assert response.text.startswith("END Registration complete")
    with db_factory() as db:
        user = db.scalar(select(User).where(User.phone_number == "254712345678"))
        assert user.worker_profile.full_name == "Amina Njeri"
        assert user.worker_profile.experience_years == 2


def test_existing_worker_login_shows_worker_menu(client, db_factory, factories):
    create_worker, _, _, _ = factories
    with db_factory() as db:
        create_worker(db)
        db.commit()
    response = callback(client, "worker-login", "+254712345678", "")
    assert response.text.startswith("CON Welcome to Furaha")
    assert "2 Find work" in response.text
    assert "3 My applications" in response.text


def test_worker_browses_job_and_duplicate_apply_is_idempotent(
    client, db_factory, factories
):
    create_worker, create_employer, create_job, _ = factories
    with db_factory() as db:
        worker = create_worker(db)
        employer = create_employer(db)
        job = create_job(db, employer)
        db.commit()

    response = input_text(client, "worker-browse", "254712345678", ["2", "1", "1"])
    details = response
    assert "Farm assistant" in details.text
    response = callback(client, "worker-browse", "254712345678", "2*1*1*1")
    assert response.text == "END Application submitted."
    duplicate = callback(client, "worker-browse", "254712345678", "2*1*1*1")
    assert duplicate.text == response.text
    with db_factory() as db:
        applications = list(
            db.scalars(select(Application).where(Application.job_id == job.id))
        )
        assert len(applications) == 1
        assert applications[0].worker_id == worker.id


def test_unverified_jobs_are_not_shown_to_workers(client, db_factory, factories):
    create_worker, create_employer, create_job, _ = factories
    with db_factory() as db:
        create_worker(db)
        employer = create_employer(db, verified=False)
        create_job(db, employer)
        db.commit()
    response = input_text(client, "no-eligible-jobs", "254712345678", ["2"])
    assert response.text == "END No eligible jobs are available."


def test_employer_registration_is_pending(client, db_factory):
    response = input_text(
        client,
        "employer-registration",
        "0722222222",
        ["2", "Brian Kamau", "Green Farm", "Agriculture", "Kiambu", "Thika", "Market"],
    )
    assert response.text.startswith("END Registered.")
    with db_factory() as db:
        user = db.scalar(select(User).where(User.phone_number == "254722222222"))
        assert user.employer_profile.verification_status == VerificationStatus.PENDING


def test_unverified_employer_cannot_publish(client, db_factory, factories):
    _, create_employer, _, _ = factories
    with db_factory() as db:
        create_employer(db, verified=False)
        db.commit()
    response = input_text(client, "unverified-post", "254722222222", ["2"])
    assert response.text.startswith("END Employer verification is pending")
    with db_factory() as db:
        assert db.scalar(select(Job.id)) is None


def test_confirmed_employer_job_is_published_only_after_confirmation(
    client, db_factory, factories
):
    _, create_employer, _, _ = factories
    with db_factory() as db:
        create_employer(db)
        db.commit()
    from datetime import date, timedelta

    date_text = (date.today() + timedelta(days=5)).isoformat()
    answers = [
        "2",
        "Farm assistant",
        "Farm work",
        "Harvest vegetables",
        "Kiambu",
        "Thika",
        "Market",
        "1500",
        date_text,
        "1 day",
        "2",
    ]
    response = input_text(client, "job-posting", "254722222222", answers)
    assert response.text.startswith("CON Job: Farm assistant")
    with db_factory() as db:
        assert db.scalar(select(Job.id)) is None
    review_text = "*".join(answers + ["1"])
    response = callback(client, "job-posting", "254722222222", review_text)
    assert "Duties: Harvest vegetables" in response.text
    with db_factory() as db:
        assert db.scalar(select(Job.id)) is None
    review_text += "*1"
    response = callback(client, "job-posting", "254722222222", review_text)
    assert "1 Publish 2 Cancel" in response.text
    with db_factory() as db:
        assert db.scalar(select(Job.id)) is None
    review_text += "*1"
    response = callback(client, "job-posting", "254722222222", review_text)
    assert response.text == "END Job published."
    with db_factory() as db:
        job = db.scalar(select(Job))
        assert job.status.value == "active"
        assert job.payment_kes == 1500


def test_employer_views_applications_received(client, db_factory, factories):
    create_worker, create_employer, create_job, create_application = factories
    with db_factory() as db:
        worker = create_worker(db)
        employer = create_employer(db)
        job = create_job(db, employer)
        create_application(db, worker, job)
        db.commit()
    response = input_text(client, "received-apps", "254722222222", ["4", "1"])
    assert response.text.startswith("END Applicants: Amina Njeri pending")


def test_employer_selects_eligible_worker_and_worker_accepts_offer(
    client, db_factory, factories
):
    create_worker, create_employer, create_job, create_application = factories
    with db_factory() as db:
        worker = create_worker(db)
        employer = create_employer(db)
        job = create_job(db, employer)
        application = create_application(db, worker, job)
        db.commit()
        application_id = application.id

    response = input_text(
        client, "select-worker", "254722222222", ["5", "1", "1", "1"]
    )
    assert response.text == "END Offer sent to worker."
    with db_factory() as db:
        assert db.get(Application, application_id).status == ApplicationStatus.OFFERED

    response = input_text(client, "accept-offer", "254712345678", ["3", "1", "1"])
    assert response.text == "END Offer accepted. Booking confirmed."
    with db_factory() as db:
        application = db.get(Application, application_id)
        assert application.status == ApplicationStatus.ACCEPTED
        assert application.booking.status == BookingStatus.CONFIRMED


def test_worker_can_confirm_attendance_and_completion(client, db_factory, factories):
    create_worker, create_employer, create_job, create_application = factories
    with db_factory() as db:
        worker = create_worker(db)
        employer = create_employer(db)
        job = create_job(db, employer)
        application = create_application(db, worker, job, ApplicationStatus.ACCEPTED)
        booking = Booking(application=application, status=BookingStatus.CONFIRMED)
        db.add(booking)
        db.commit()
        booking_id = booking.id

    response = input_text(client, "attendance", "254712345678", ["4", "1", "1"])
    assert response.text == "END Attendance confirmed."
    with db_factory() as db:
        booking = db.get(Booking, booking_id)
        assert booking.status == BookingStatus.ATTENDED
        assert booking.attendance_confirmed is True

    response = input_text(client, "completion", "254712345678", ["4", "1", "1"])
    assert response.text == "END Work marked complete."
    with db_factory() as db:
        assert db.get(Booking, booking_id).status == BookingStatus.COMPLETED


def test_invalid_menu_choice_and_invalid_phone_are_ended_safely(client):
    response = input_text(client, "invalid-choice", "0712345678", ["9"])
    assert response.text.startswith("CON Invalid choice.")
    bad_phone = callback(client, "bad-phone", "123", "")
    assert bad_phone.text == "END Invalid Kenyan phone number."


def test_ussd_responses_respect_character_limit():
    response = UssdMenuService.con("x" * 500)
    assert response.startswith("CON ")
    assert len(response) <= 182


def test_expired_session_is_persisted_and_ended(client, db_factory, factories):
    create_worker, _, _, _ = factories
    with db_factory() as db:
        create_worker(db)
        db.add(
            UssdSession(
                session_id="expired-session",
                phone_number="254712345678",
                service_code="*384*123#",
                current_menu="worker",
                current_step="worker_menu",
                answers={},
                status=SessionStatus.ACTIVE,
                expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            )
        )
        db.commit()
    response = callback(client, "expired-session", "254712345678", "2")
    assert response.text.startswith("END Session expired.")
    with db_factory() as db:
        assert db.get(UssdSession, 1).status == SessionStatus.EXPIRED


def test_duplicate_callback_returns_cached_response(client, db_factory, factories):
    create_worker, _, _, _ = factories
    with db_factory() as db:
        create_worker(db)
        db.commit()
    first = callback(client, "duplicate-callback", "254712345678", "")
    retry = callback(client, "duplicate-callback", "254712345678", "")
    assert retry.text == first.text
    with db_factory() as db:
        assert len(list(db.scalars(select(UssdSession)))) == 1


def test_late_duplicate_callback_does_not_end_active_session(client, db_factory, factories):
    create_worker, create_employer, create_job, _ = factories
    with db_factory() as db:
        create_worker(db)
        employer = create_employer(db)
        create_job(db, employer)
        db.commit()
    callback(client, "late-duplicate", "254712345678", "")
    categories = callback(client, "late-duplicate", "254712345678", "2")
    jobs = callback(client, "late-duplicate", "254712345678", "2*1")
    retry = callback(client, "late-duplicate", "254712345678", "2")
    assert categories.text.startswith("CON Job categories:")
    assert jobs.text.startswith("CON Available:")
    assert retry.text.startswith("CON Available:")
    details = callback(client, "late-duplicate", "254712345678", "2*1*1")
    assert details.text.startswith("CON 1 Apply 2 Back. Farm assistant")


def test_unrelated_employer_cannot_offer_worker(db_factory, factories):
    create_worker, create_employer, create_job, _ = factories
    with db_factory() as db:
        worker = create_worker(db)
        owner = create_employer(db)
        other_employer = create_employer(db, phone="254733333333")
        job = create_job(db, owner)
        application = Application(job_id=job.id, worker_id=worker.id)
        db.add(application)
        db.flush()
        try:
            ApplicationService.offer_worker(db, other_employer.id, application.id)
        except ValueError as error:
            assert "cannot be selected" in str(error)
        else:
            raise AssertionError("A different employer must not select this applicant.")

