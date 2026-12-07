from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from furaha.models import (
    Application,
    Booking,
    BookingStatus,
    EmployerProfile,
    Job,
    JobStatus,
    VerificationStatus,
)


class JobService:
    @staticmethod
    def create_job(db: Session, employer_id: int, values: dict[str, object]) -> Job:
        employer = db.get(EmployerProfile, employer_id)
        if not employer or employer.verification_status != VerificationStatus.VERIFIED:
            raise ValueError("Employer verification is required before publishing jobs.")
        job = Job(employer_id=employer_id, status=JobStatus.ACTIVE, **values)
        db.add(job)
        db.flush()
        return job

    @staticmethod
    def list_categories(db: Session) -> list[str]:
        statement = (
            select(Job.category)
            .join(Job.employer)
            .where(
                Job.status == JobStatus.ACTIVE,
                Job.work_date >= date.today(),
                EmployerProfile.verification_status == VerificationStatus.VERIFIED,
            )
            .distinct()
            .order_by(Job.category)
        )
        return list(db.scalars(statement))

    @staticmethod
    def eligible_jobs(
        db: Session,
        worker_id: int,
        category: str | None = None,
        job_id: int | None = None,
    ) -> list[Job]:
        applied = (
            select(Application.id)
            .where(Application.job_id == Job.id, Application.worker_id == worker_id)
            .exists()
        )
        booked_workers = (
            select(func.count(Booking.id))
            .join(Application, Booking.application_id == Application.id)
            .where(
                Application.job_id == Job.id,
                Booking.status != BookingStatus.CANCELLED,
            )
            .scalar_subquery()
        )
        statement = (
            select(Job)
            .join(Job.employer)
            .where(
                Job.status == JobStatus.ACTIVE,
                Job.work_date >= date.today(),
                EmployerProfile.verification_status == VerificationStatus.VERIFIED,
                ~applied,
                booked_workers < Job.workers_required,
            )
            .order_by(Job.work_date, Job.id)
            .limit(5)
        )
        if category:
            statement = statement.where(Job.category == category)
        if job_id:
            statement = statement.where(Job.id == job_id)
        return list(db.scalars(statement))

    @staticmethod
    def get_for_employer(db: Session, employer_id: int) -> list[Job]:
        return list(
            db.scalars(
                select(Job)
                .where(Job.employer_id == employer_id)
                .order_by(Job.created_at.desc(), Job.id.desc())
                .limit(5)
            )
        )

    @staticmethod
    def get_owned_job(db: Session, employer_id: int, job_id: int) -> Job | None:
        return db.scalar(
            select(Job)
            .where(Job.id == job_id, Job.employer_id == employer_id)
        )
