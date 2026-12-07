from datetime import date, datetime, timezone
from hashlib import sha256
from typing import Callable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from furaha.models import (
    Application,
    ApplicationStatus,
    BookingStatus,
    EmployerProfile,
    Job,
    JobStatus,
    Role,
    SessionStatus,
    VerificationStatus,
    WorkerProfile,
)
from furaha.modules.applications.service import ApplicationService
from furaha.modules.bookings.service import BookingService
from furaha.modules.jobs.service import JobService
from furaha.modules.telecom.ussd.menu_service import UssdMenuService as Menu
from furaha.modules.telecom.ussd.session_service import UssdSessionService
from furaha.modules.telecom.ussd.validation import (
    InvalidInput,
    normalize_ke_phone,
    validate_choice,
    validate_description,
    validate_integer,
    validate_name,
    validate_place,
    validate_short,
    validate_work_date,
)
from furaha.modules.users.service import UserService

Validator = Callable[[str], str | int | date]

COLLECTIONS: dict[str, list[tuple[str, str, Validator]]] = {
    "worker_registration": [
        ("full_name", "Full name:", validate_name),
        ("county", "County:", validate_place),
        ("sub_county", "Sub-county:", validate_place),
        ("town", "Town/location:", validate_place),
        ("skills", "Skills (comma separated):", lambda value: validate_short(value, "Skills", 120)),
        (
            "availability",
            "Availability (e.g. weekdays):",
            lambda value: validate_short(value, "Availability", 40),
        ),
        (
            "experience_years",
            "Years of experience:",
            lambda value: validate_integer(value, "Experience", 0, 80),
        ),
    ],
    "employer_registration": [
        ("full_name", "Your full name:", validate_name),
        ("business_name", "Business name:", lambda value: validate_short(value, "Business name", 80)),
        ("business_type", "Business type:", lambda value: validate_short(value, "Business type")),
        ("county", "County:", validate_place),
        ("town", "Town:", validate_place),
        ("landmark", "Landmark:", lambda value: validate_short(value, "Landmark", 80)),
    ],
    "worker_update": [
        ("town", "New town/location:", validate_place),
        ("skills", "Skills (comma separated):", lambda value: validate_short(value, "Skills", 120)),
        (
            "availability",
            "Availability (e.g. weekdays):",
            lambda value: validate_short(value, "Availability", 40),
        ),
    ],
    "job_posting": [
        ("title", "Job title:", lambda value: validate_short(value, "Title", 28)),
        ("category", "Job category:", lambda value: validate_short(value, "Category", 16)),
        ("description", "Duties:", lambda value: validate_description(value, 80)),
        ("county", "County:", lambda value: validate_short(value, "County", 16)),
        ("town", "Town:", lambda value: validate_short(value, "Town", 16)),
        ("landmark", "Landmark:", lambda value: validate_short(value, "Landmark", 16)),
        ("payment_kes", "Payment in KES:", lambda value: validate_integer(value, "Payment", 1, 500000)),
        ("work_date", "Work date (YYYY-MM-DD):", validate_work_date),
        ("duration", "Duration (e.g. 2 days):", lambda value: validate_short(value, "Duration", 16)),
        (
            "workers_required",
            "Number of workers:",
            lambda value: validate_integer(value, "Workers", 1, 100),
        ),
    ],
}


class UssdHandler:
    def handle(
        self,
        db: Session,
        session_id: str,
        service_code: str,
        phone_number: str,
        text: str,
    ) -> str:
        try:
            phone = normalize_ke_phone(phone_number)
        except InvalidInput:
            return Menu.end("Invalid Kenyan phone number.")
        if (
            not session_id
            or len(session_id) > 100
            or not service_code
            or len(service_code) > 40
            or len(text) > 1000
        ):
            return Menu.end("Invalid USSD session.")

        now = datetime.now(timezone.utc)
        text_hash = sha256(text.encode("utf-8")).hexdigest()
        session = UssdSessionService.get_for_update(db, session_id)
        if session and session.phone_number != phone:
            return Menu.end("Invalid USSD session.")
        if session and UssdSessionService.is_expired(session, now):
            session.status = SessionStatus.EXPIRED
            session.answers = {}
            response = Menu.end("Session expired. Dial again to restart.")
            session.last_text_hash = text_hash
            session.last_response = response
            db.commit()
            return response
        if session and session.status == SessionStatus.ENDED:
            if session.last_text_hash == text_hash and session.last_response:
                return session.last_response
            return Menu.end("Session ended. Dial again to restart.")
        if session and session.status == SessionStatus.EXPIRED:
            return Menu.end("Session expired. Dial again to restart.")
        if session and session.last_text_hash == text_hash and session.last_response:
            return session.last_response

        if not session:
            session = UssdSessionService.new(session_id, phone, service_code)
            db.add(session)

        response = self._advance(db, session, phone, text)
        session.last_text_hash = text_hash
        session.last_response = response
        session.expires_at = UssdSessionService.expiry_time(now)
        if response.startswith("END "):
            session.status = SessionStatus.ENDED
            session.answers = {}
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = UssdSessionService.get_for_update(db, session_id)
            if (
                existing
                and existing.phone_number == phone
                and existing.last_text_hash == text_hash
                and existing.last_response
            ):
                return existing.last_response
            raise
        return response

    def _advance(self, db: Session, session, phone: str, text: str) -> str:
        if session.current_step == "start":
            response = self._show_start(db, session, phone)
            if not text:
                return response

        tokens = [] if not text else text.split("*")
        if tokens and len(tokens) <= session.processed_tokens:
            return session.last_response or Menu.end("Session already advanced.")
        response = Menu.con("Please choose an option.")
        for index in range(session.processed_tokens, len(tokens)):
            session.processed_tokens = index + 1
            response = self._process_input(db, session, phone, tokens[index].strip())
            if session.status != SessionStatus.ACTIVE:
                break
        return response

    def _show_start(self, db: Session, session, phone: str) -> str:
        user = UserService.find_by_phone(db, phone)
        if not user:
            session.current_menu = "registration"
            session.current_step = "registration_choice"
            return Menu.registration_menu()
        if user.role == Role.WORKER and user.worker_profile:
            session.current_menu = "worker"
            session.current_step = "worker_menu"
            return Menu.worker_main()
        if user.role == Role.EMPLOYER and user.employer_profile:
            session.current_menu = "employer"
            session.current_step = "employer_menu"
            return Menu.employer_main()
        session.status = SessionStatus.ENDED
        return Menu.end("Profile unavailable. Contact Furaha support.")

    def _process_input(self, db: Session, session, phone: str, value: str) -> str:
        if session.current_step.startswith("collect:"):
            return self._collect(db, session, phone, value)
        step = session.current_step
        if step == "job_confirmation":
            return self._confirm_job_posting(db, session, phone, value)
        if step == "job_review_summary":
            if value == "2":
                return self._finish_with_message(session, "Job posting cancelled.")
            if value == "1":
                session.current_step = "job_review_details"
                answers = session.answers
                return Menu.con(
                    f"Duties: {answers['description']} Loc: {answers['county']}, "
                    f"{answers['town']} {answers['landmark']}. 1 Next 2 Cancel"
                )
            return Menu.con("Invalid choice. 1 Next 2 Cancel")
        if step == "job_review_details":
            if value == "2":
                return self._finish_with_message(session, "Job posting cancelled.")
            if value == "1":
                session.current_step = "job_confirmation"
                answers = session.answers
                return Menu.con(
                    f"KES {answers['payment_kes']}, {answers['work_date']}, "
                    f"{answers['duration']}, {answers['workers_required']} worker(s). "
                    "1 Publish 2 Cancel"
                )
            return Menu.con("Invalid choice. 1 Next 2 Cancel")
        if step == "registration_choice":
            if value == "1":
                return self._begin_collection(session, "worker_registration")
            if value == "2":
                return self._begin_collection(session, "employer_registration")
            if value == "6":
                return Menu.end("Furaha connects workers and employers. Call again to register.")
            return Menu.con("Invalid choice. 1 Worker registration 2 Employer registration 6 Help")
        if step == "worker_menu":
            return self._worker_menu(db, session, phone, value)
        if step == "employer_menu":
            return self._employer_menu(db, session, phone, value)
        if step == "worker_category":
            return self._select_category(db, session, phone, value)
        if step == "worker_job_pick":
            return self._select_worker_job(db, session, phone, value)
        if step == "worker_job_action":
            return self._worker_job_action(db, session, phone, value)
        if step == "worker_offer_pick":
            return self._select_offer(session, value)
        if step == "worker_offer_decision":
            return self._decide_offer(db, session, phone, value)
        if step == "worker_booking_pick":
            return self._select_booking(db, session, phone, value)
        if step == "worker_booking_action":
            return self._booking_action(db, session, phone, value)
        if step == "employer_job_pick":
            return self._select_employer_job(db, session, phone, value)
        if step == "employer_job_action":
            return self._employer_job_action(db, session, phone, value)
        if step == "employer_apps_job_pick":
            return self._select_job_applicants(db, session, phone, value)
        if step == "employer_select_job":
            return self._select_job_to_staff(db, session, phone, value)
        if step == "employer_select_applicant":
            return self._select_applicant(session, value)
        if step == "employer_offer_confirm":
            return self._confirm_worker_offer(db, session, phone, value)
        return Menu.end("Session state unavailable. Dial again to restart.")

    def _begin_collection(self, session, flow: str) -> str:
        session.answers = {}
        session.current_menu = flow
        session.current_step = f"collect:{flow}:0"
        return Menu.con(COLLECTIONS[flow][0][1])

    def _collect(self, db: Session, session, phone: str, value: str) -> str:
        _, flow, raw_index = session.current_step.split(":")
        index = int(raw_index)
        field, prompt, validator = COLLECTIONS[flow][index]
        try:
            answer = validator(value)
        except InvalidInput as error:
            return Menu.con(f"{error} {prompt}")
        if isinstance(answer, date):
            answer = answer.isoformat()
        answers = dict(session.answers or {})
        answers[field] = answer
        session.answers = answers
        next_index = index + 1
        if next_index < len(COLLECTIONS[flow]):
            session.current_step = f"collect:{flow}:{next_index}"
            return Menu.con(COLLECTIONS[flow][next_index][1])
        return self._finish_collection(db, session, phone, flow, answers)

    def _finish_collection(self, db: Session, session, phone: str, flow: str, values) -> str:
        if flow == "worker_registration":
            try:
                UserService.register_worker(db, phone, values)
            except ValueError as error:
                return self._finish_with_error(session, str(error))
            return self._finish_with_message(session, "Registration complete. Dial again to find work.")
        if flow == "employer_registration":
            try:
                UserService.register_employer(db, phone, values)
            except ValueError as error:
                return self._finish_with_error(session, str(error))
            return self._finish_with_message(
                session, "Registered. Verification is pending; you cannot post yet."
            )
        if flow == "worker_update":
            worker = self._worker(db, phone)
            if not worker:
                return self._finish_with_error(session, "Worker profile not found.")
            UserService.update_worker_profile(
                db,
                worker.id,
                {key: values[key] for key in ("town", "skills", "availability")},
            )
            return self._finish_with_message(session, "Profile updated.")
        if flow == "job_posting":
            session.current_step = "job_review_summary"
            return Menu.con(
                f"Job: {values['title']} ({values['category']}). 1 Next 2 Cancel"
            )
        return self._finish_with_error(session, "Session state unavailable.")

    def _finish_with_message(self, session, message: str) -> str:
        session.current_step = "ended"
        session.status = SessionStatus.ENDED
        return Menu.end(message)

    def _finish_with_error(self, session, message: str) -> str:
        session.current_step = "ended"
        session.status = SessionStatus.ENDED
        return Menu.end(message)

    def _confirm_job_posting(self, db: Session, session, phone: str, value: str) -> str:
        if value == "2":
            return self._finish_with_message(session, "Job posting cancelled.")
        if value != "1":
            return Menu.con("Invalid choice. 1 Publish 2 Cancel")
        employer = self._employer(db, phone)
        if not employer:
            return self._finish_with_error(session, "Employer profile unavailable.")
        values = dict(session.answers or {})
        values["work_date"] = date.fromisoformat(values["work_date"])
        try:
            JobService.create_job(db, employer.id, values)
        except ValueError as error:
            return self._finish_with_error(session, str(error))
        return self._finish_with_message(session, "Job published.")

    def _worker_menu(self, db: Session, session, phone: str, value: str) -> str:
        worker = self._worker(db, phone)
        if not worker:
            return Menu.end("Worker profile unavailable.")
        if value == "1":
            return Menu.end("You are already registered as a worker.")
        if value == "2":
            return self._show_categories(db, session, worker.id)
        if value == "3":
            applications = ApplicationService.list_for_worker(db, worker.id)
            if not applications:
                return self._finish_with_message(session, "No applications yet.")
            offers = [item for item in applications if item.status == ApplicationStatus.OFFERED]
            summary = " ".join(
                f"{item.id}:{item.job.title} {item.status.value}" for item in applications[:3]
            )
            if offers:
                session.answers = {"application_ids": [item.id for item in offers]}
                session.current_step = "worker_offer_pick"
                session.current_menu = "worker_applications"
                choices = " ".join(
                    f"{index + 1} {item.job.title}" for index, item in enumerate(offers[:3])
                )
                return Menu.con(f"{summary} Offers: {choices}")
            return self._finish_with_message(session, f"Applications: {summary}")
        if value == "4":
            bookings = BookingService.list_for_worker(db, worker.id)
            if not bookings:
                return self._finish_with_message(session, "No confirmed bookings.")
            session.answers = {"booking_ids": [booking.id for booking in bookings]}
            session.current_step = "worker_booking_pick"
            session.current_menu = "worker_bookings"
            lines = " ".join(
                f"{index + 1} {booking.application.job.title} {booking.status.value}"
                for index, booking in enumerate(bookings[:4])
            )
            return Menu.con(f"Bookings: {lines} Choose one.")
        if value == "5":
            return self._begin_collection(session, "worker_update")
        if value == "6":
            return Menu.end("Furaha help: register, find work, apply and track bookings.")
        return Menu.con("Invalid choice. 1 Register 2 Find work 3 Applications 4 Bookings 5 Update 6 Help")

    def _show_categories(self, db: Session, session, worker_id: int) -> str:
        categories = JobService.list_categories(db)
        available = [
            category
            for category in categories
            if JobService.eligible_jobs(db, worker_id, category=category)
        ]
        if not available:
            return self._finish_with_message(session, "No eligible jobs are available.")
        available = available[:5]
        session.answers = {"categories": available}
        session.current_step = "worker_category"
        session.current_menu = "worker_jobs"
        choices = " ".join(f"{i + 1} {item}" for i, item in enumerate(available))
        return Menu.con(f"Job categories: {choices}")

    def _select_category(self, db: Session, session, phone: str, value: str) -> str:
        categories = (session.answers or {}).get("categories", [])
        try:
            choice = validate_choice(value, len(categories))
        except InvalidInput:
            return Menu.con("Invalid category. Choose a listed number.")
        worker = self._worker(db, phone)
        jobs = JobService.eligible_jobs(db, worker.id, category=categories[choice - 1]) if worker else []
        if not jobs:
            return self._finish_with_message(session, "No eligible jobs in this category.")
        session.answers = {"job_ids": [job.id for job in jobs]}
        session.current_step = "worker_job_pick"
        lines = " ".join(
            f"{index + 1} {job.title} {job.town} KES {job.payment_kes}"
            for index, job in enumerate(jobs)
        )
        return Menu.con(f"Available: {lines} Choose a job.")

    def _select_worker_job(self, db: Session, session, phone: str, value: str) -> str:
        ids = (session.answers or {}).get("job_ids", [])
        try:
            choice = validate_choice(value, len(ids))
        except InvalidInput:
            return Menu.con("Invalid job. Choose a listed number.")
        worker = self._worker(db, phone)
        job_id = ids[choice - 1]
        jobs = JobService.eligible_jobs(db, worker.id, job_id=job_id) if worker else []
        if not jobs:
            return self._finish_with_message(session, "This job is no longer available.")
        job = jobs[0]
        answers = dict(session.answers or {})
        answers["selected_job_id"] = job.id
        session.answers = answers
        session.current_step = "worker_job_action"
        return Menu.con(
            f"1 Apply 2 Back. {job.title} {job.category}, {job.county}, "
            f"{job.town} ({job.landmark}), KES {job.payment_kes}, "
            f"{job.work_date.isoformat()}, {job.duration}."
        )

    def _worker_job_action(self, db: Session, session, phone: str, value: str) -> str:
        if value == "2":
            worker = self._worker(db, phone)
            return self._show_categories(db, session, worker.id) if worker else Menu.end("Profile unavailable.")
        if value != "1":
            return Menu.con("Invalid choice. 1 Apply 2 Back")
        worker = self._worker(db, phone)
        try:
            if not worker:
                raise ValueError("Worker profile unavailable.")
            ApplicationService.apply(db, worker.id, session.answers["selected_job_id"])
        except ValueError as error:
            return self._finish_with_error(session, str(error))
        return self._finish_with_message(session, "Application submitted.")

    def _select_offer(self, session, value: str) -> str:
        ids = (session.answers or {}).get("application_ids", [])
        try:
            choice = validate_choice(value, len(ids))
        except InvalidInput:
            return Menu.con("Invalid offer. Choose a listed number.")
        answers = dict(session.answers or {})
        answers["selected_application_id"] = ids[choice - 1]
        session.answers = answers
        session.current_step = "worker_offer_decision"
        return Menu.con("1 Accept offer 2 Decline offer")

    def _decide_offer(self, db: Session, session, phone: str, value: str) -> str:
        if value not in ("1", "2"):
            return Menu.con("Invalid choice. 1 Accept 2 Decline")
        worker = self._worker(db, phone)
        try:
            if not worker:
                raise ValueError("Worker profile unavailable.")
            ApplicationService.decide_offer(
                db,
                worker.id,
                session.answers["selected_application_id"],
                accept=value == "1",
            )
        except ValueError as error:
            return self._finish_with_error(session, str(error))
        message = "Offer accepted. Booking confirmed." if value == "1" else "Offer declined."
        return self._finish_with_message(session, message)

    def _select_booking(self, db: Session, session, phone: str, value: str) -> str:
        ids = (session.answers or {}).get("booking_ids", [])
        try:
            choice = validate_choice(value, len(ids))
        except InvalidInput:
            return Menu.con("Invalid booking. Choose a listed number.")
        worker = self._worker(db, phone)
        booking = (
            BookingService.get_for_worker(db, worker.id, ids[choice - 1]) if worker else None
        )
        if not booking:
            return self._finish_with_error(session, "Booking not found.")
        job = booking.application.job
        answers = dict(session.answers or {})
        answers["selected_booking_id"] = booking.id
        session.answers = answers
        session.current_step = "worker_booking_action"
        if booking.status == BookingStatus.CONFIRMED:
            action = "1 Confirm attendance"
        elif booking.status == BookingStatus.ATTENDED:
            action = "1 Mark work complete"
        else:
            action = "No further action"
        return Menu.con(
            f"{job.title}, {job.county}/{job.town} {job.landmark}, KES {job.payment_kes}, "
            f"{job.work_date.isoformat()}, {booking.status.value}. {action}"
        )

    def _booking_action(self, db: Session, session, phone: str, value: str) -> str:
        worker = self._worker(db, phone)
        try:
            if not worker:
                raise ValueError("Worker profile unavailable.")
            booking = BookingService.get_for_worker(
                db, worker.id, session.answers["selected_booking_id"]
            )
            if not booking:
                raise ValueError("Booking not found.")
            if value != "1":
                raise ValueError("Choose 1 to confirm attendance or completion.")
            if booking.status == BookingStatus.CONFIRMED:
                BookingService.confirm_attendance(db, worker.id, booking.id)
                message = "Attendance confirmed."
            elif booking.status == BookingStatus.ATTENDED:
                BookingService.complete(db, worker.id, booking.id)
                message = "Work marked complete."
            else:
                raise ValueError("No booking action is available.")
        except ValueError as error:
            return self._finish_with_error(session, str(error))
        return self._finish_with_message(session, message)

    def _employer_menu(self, db: Session, session, phone: str, value: str) -> str:
        employer = self._employer(db, phone)
        if not employer:
            return Menu.end("Employer profile unavailable.")
        if value == "1":
            return Menu.end("You are already registered as an employer.")
        if value == "2":
            if employer.verification_status != VerificationStatus.VERIFIED:
                return Menu.end("Employer verification is pending. Jobs cannot be published.")
            return self._begin_collection(session, "job_posting")
        if value == "3":
            jobs = JobService.get_for_employer(db, employer.id)
            if not jobs:
                return Menu.end("No jobs posted.")
            session.answers = {"job_ids": [job.id for job in jobs]}
            session.current_step = "employer_job_pick"
            lines = " ".join(
                f"{i + 1} {job.title} {job.status.value}" for i, job in enumerate(jobs[:4])
            )
            return Menu.con(f"My jobs: {lines} Choose a job.")
        if value == "4":
            return self._show_employer_app_jobs(db, session, employer.id)
        if value == "5":
            return self._show_jobs_to_staff(db, session, employer.id)
        if value == "6":
            return Menu.end("Furaha employer help: register, verify, post jobs and select workers.")
        return Menu.con("Invalid choice. 1 Register 2 Post 3 Jobs 4 Applications 5 Select worker 6 Help")

    def _select_employer_job(self, db: Session, session, phone: str, value: str) -> str:
        ids = (session.answers or {}).get("job_ids", [])
        try:
            choice = validate_choice(value, len(ids))
        except InvalidInput:
            return Menu.con("Invalid job. Choose a listed number.")
        employer = self._employer(db, phone)
        job = JobService.get_owned_job(db, employer.id, ids[choice - 1]) if employer else None
        if not job:
            return self._finish_with_error(session, "Job not found.")
        answers = dict(session.answers or {})
        answers["selected_job_id"] = job.id
        session.answers = answers
        session.current_step = "employer_job_action"
        return Menu.con(
            f"{job.title}, {job.town}, KES {job.payment_kes}, "
            f"{job.work_date.isoformat()}, {job.status.value}. 1 Applicants 0 Menu"
        )

    def _employer_job_action(self, db: Session, session, phone: str, value: str) -> str:
        if value == "0":
            session.current_step = "employer_menu"
            return Menu.employer_main()
        if value != "1":
            return Menu.con("Invalid choice. 1 Applicants 0 Menu")
        employer = self._employer(db, phone)
        if not employer:
            return Menu.end("Employer profile unavailable.")
        applications = ApplicationService.list_for_employer_job(
            db, employer.id, session.answers["selected_job_id"]
        )
        return self._application_summary(session, applications)

    def _show_employer_app_jobs(self, db: Session, session, employer_id: int) -> str:
        jobs = JobService.get_for_employer(db, employer_id)
        jobs_with_applicants = []
        for job in jobs:
            applications = ApplicationService.list_for_employer_job(db, employer_id, job.id)
            if applications:
                jobs_with_applicants.append(job)
        if not jobs_with_applicants:
            return self._finish_with_message(session, "No applications received.")
        session.answers = {"job_ids": [job.id for job in jobs_with_applicants]}
        session.current_step = "employer_apps_job_pick"
        lines = " ".join(
            f"{i + 1} {job.title}" for i, job in enumerate(jobs_with_applicants[:4])
        )
        return Menu.con(f"Applications for: {lines} Choose a job.")

    def _select_job_applicants(self, db: Session, session, phone: str, value: str) -> str:
        ids = (session.answers or {}).get("job_ids", [])
        try:
            choice = validate_choice(value, len(ids))
        except InvalidInput:
            return Menu.con("Invalid job. Choose a listed number.")
        employer = self._employer(db, phone)
        if not employer:
            return Menu.end("Employer profile unavailable.")
        applications = ApplicationService.list_for_employer_job(
            db, employer.id, ids[choice - 1]
        )
        return self._application_summary(session, applications)

    def _application_summary(self, session, applications: list[Application]) -> str:
        if not applications:
            return self._finish_with_message(session, "No applications received.")
        lines = " ".join(
            f"{application.worker.full_name} {application.status.value}"
            for application in applications[:4]
        )
        return self._finish_with_message(session, f"Applicants: {lines}")

    def _show_jobs_to_staff(self, db: Session, session, employer_id: int) -> str:
        jobs = []
        for job in JobService.get_for_employer(db, employer_id):
            if job.status != JobStatus.ACTIVE:
                continue
            applicants = ApplicationService.list_for_employer_job(db, employer_id, job.id)
            if any(application.status == ApplicationStatus.PENDING for application in applicants):
                jobs.append(job)
        if not jobs:
            return self._finish_with_message(session, "No eligible applicants.")
        session.answers = {"job_ids": [job.id for job in jobs]}
        session.current_step = "employer_select_job"
        lines = " ".join(f"{i + 1} {job.title}" for i, job in enumerate(jobs[:4]))
        return Menu.con(f"Select worker for: {lines} Choose a job.")

    def _select_job_to_staff(self, db: Session, session, phone: str, value: str) -> str:
        ids = (session.answers or {}).get("job_ids", [])
        try:
            choice = validate_choice(value, len(ids))
        except InvalidInput:
            return Menu.con("Invalid job. Choose a listed number.")
        employer = self._employer(db, phone)
        if not employer:
            return Menu.end("Employer profile unavailable.")
        job_id = ids[choice - 1]
        applications = ApplicationService.list_for_employer_job(db, employer.id, job_id)
        eligible = [
            item for item in applications if item.status == ApplicationStatus.PENDING
        ]
        if not eligible:
            return self._finish_with_message(session, "No eligible applicants.")
        session.answers = {
            "selected_job_id": job_id,
            "application_ids": [item.id for item in eligible],
        }
        session.current_step = "employer_select_applicant"
        lines = " ".join(
            f"{i + 1} {item.worker.full_name}" for i, item in enumerate(eligible[:4])
        )
        return Menu.con(f"Applicants: {lines} Choose a worker.")

    def _select_applicant(self, session, value: str) -> str:
        ids = (session.answers or {}).get("application_ids", [])
        try:
            choice = validate_choice(value, len(ids))
        except InvalidInput:
            return Menu.con("Invalid worker. Choose a listed number.")
        answers = dict(session.answers or {})
        answers["selected_application_id"] = ids[choice - 1]
        session.answers = answers
        session.current_step = "employer_offer_confirm"
        return Menu.con("Send this worker a job offer? 1 Confirm 2 Cancel")

    def _confirm_worker_offer(self, db: Session, session, phone: str, value: str) -> str:
        if value == "2":
            return self._finish_with_message(session, "Worker selection cancelled.")
        if value != "1":
            return Menu.con("Invalid choice. 1 Confirm 2 Cancel")
        employer = self._employer(db, phone)
        try:
            if not employer:
                raise ValueError("Employer profile unavailable.")
            ApplicationService.offer_worker(
                db, employer.id, session.answers["selected_application_id"]
            )
        except ValueError as error:
            return self._finish_with_error(session, str(error))
        return self._finish_with_message(session, "Offer sent to worker.")

    @staticmethod
    def _worker(db: Session, phone: str) -> WorkerProfile | None:
        user = UserService.find_by_phone(db, phone)
        return user.worker_profile if user and user.role == Role.WORKER else None

    @staticmethod
    def _employer(db: Session, phone: str) -> EmployerProfile | None:
        user = UserService.find_by_phone(db, phone)
        return user.employer_profile if user and user.role == Role.EMPLOYER else None
