from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from furaha.models import (
    Application,
    ApplicationStatus,
    Booking,
    BookingStatus,
    EmployerProfile,
    Job,
    JobStatus,
    VerificationStatus,
)
from furaha.modules.jobs.service import JobService


class ApplicationService:
    @staticmethod
    def apply(db: Session, worker_id: int, job_id: int) -> Application:
        existing = db.scalar(
            select(Application).where(
                Application.job_id == job_id,
                Application.worker_id == worker_id,
            )
        )
        if existing:
            return existing
        if not JobService.eligible_jobs(db, worker_id, job_id=job_id):
            raise ValueError("This job is no longer available.")
        try:
            with db.begin_nested():
                application = Application(
                    job_id=job_id, worker_id=worker_id, status=ApplicationStatus.PENDING
                )
                db.add(application)
                db.flush()
            return application
        except IntegrityError:
            existing = db.scalar(
                select(Application).where(
                    Application.job_id == job_id,
                    Application.worker_id == worker_id,
                )
            )
            if existing:
                return existing
            raise

    @staticmethod
    def list_for_worker(db: Session, worker_id: int) -> list[Application]:
        statement = (
            select(Application)
            .options(joinedload(Application.job))
            .where(Application.worker_id == worker_id)
            .order_by(Application.created_at.desc(), Application.id.desc())
            .limit(5)
        )
        return list(db.scalars(statement).unique())

    @staticmethod
    def list_for_employer_job(
        db: Session, employer_id: int, job_id: int
    ) -> list[Application]:
        statement = (
            select(Application)
            .join(Application.job)
            .join(Job.employer)
            .options(joinedload(Application.worker))
            .where(Job.id == job_id, EmployerProfile.id == employer_id)
            .order_by(Application.created_at, Application.id)
            .limit(5)
        )
        return list(db.scalars(statement).unique())

    @staticmethod
    def offer_worker(
        db: Session, employer_id: int, application_id: int
    ) -> Application:
        candidate = db.scalar(
            select(Application)
            .join(Application.job)
            .where(
                Application.id == application_id,
                Job.employer_id == employer_id,
            )
        )
        if not candidate:
            raise ValueError("This application cannot be selected.")
        job = db.scalar(select(Job).where(Job.id == candidate.job_id).with_for_update())
        if not job or job.status != JobStatus.ACTIVE:
            raise ValueError("This job is no longer available.")
        occupied = db.scalar(
            select(func.count(Booking.id))
            .join(Application, Booking.application_id == Application.id)
            .where(
                Application.job_id == job.id,
                Booking.status != BookingStatus.CANCELLED,
            )
        )
        if occupied >= job.workers_required:
            raise ValueError("All worker positions have been filled.")
        application = db.scalar(
            select(Application)
            .join(Application.job)
            .join(Job.employer)
            .where(
                Application.id == application_id,
                EmployerProfile.id == employer_id,
                Job.status == JobStatus.ACTIVE,
                EmployerProfile.verification_status == VerificationStatus.VERIFIED,
            )
            .with_for_update()
        )
        if not application or application.status != ApplicationStatus.PENDING:
            raise ValueError("This application cannot be selected.")
        application.status = ApplicationStatus.OFFERED
        db.flush()
        return application

    @staticmethod
    def decide_offer(
        db: Session, worker_id: int, application_id: int, accept: bool
    ) -> Application:
        candidate = db.scalar(
            select(Application).where(
                Application.id == application_id,
                Application.worker_id == worker_id,
            )
        )
        if not candidate:
            raise ValueError("This offer is no longer available.")
        job = db.scalar(select(Job).where(Job.id == candidate.job_id).with_for_update())
        if (
            not job
            or job.status != JobStatus.ACTIVE
            or job.employer.verification_status != VerificationStatus.VERIFIED
        ):
            raise ValueError("This job is no longer available.")
        application = db.scalar(
            select(Application)
            .where(
                Application.id == application_id,
                Application.worker_id == worker_id,
            )
            .with_for_update()
        )
        if not application or application.status != ApplicationStatus.OFFERED:
            raise ValueError("This offer is no longer available.")
        if accept:
            occupied = db.scalar(
                select(func.count(Booking.id))
                .join(Application, Booking.application_id == Application.id)
                .where(
                    Application.job_id == job.id,
                    Booking.status != BookingStatus.CANCELLED,
                )
            )
            if occupied >= job.workers_required:
                raise ValueError("This job no longer has an open position.")
            application.status = ApplicationStatus.ACCEPTED
            if not db.scalar(
                select(Booking.id).where(Booking.application_id == application.id)
            ):
                db.add(Booking(application_id=application.id))
        else:
            application.status = ApplicationStatus.DECLINED
        db.flush()
        return application
