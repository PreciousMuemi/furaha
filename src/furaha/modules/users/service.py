from sqlalchemy import select
from sqlalchemy.orm import Session

from furaha.models import (
    EmployerProfile,
    Role,
    User,
    VerificationStatus,
    WorkerProfile,
)


class UserService:
    @staticmethod
    def find_by_phone(db: Session, phone_number: str) -> User | None:
        return db.scalar(select(User).where(User.phone_number == phone_number))

    @staticmethod
    def register_worker(
        db: Session, phone_number: str, values: dict[str, str | int]
    ) -> WorkerProfile:
        existing = UserService.find_by_phone(db, phone_number)
        if existing:
            if existing.role == Role.WORKER and existing.worker_profile:
                return existing.worker_profile
            raise ValueError("This number is already registered as an employer.")
        user = User(phone_number=phone_number, role=Role.WORKER)
        user.worker_profile = WorkerProfile(**values)
        db.add(user)
        db.flush()
        return user.worker_profile

    @staticmethod
    def register_employer(
        db: Session, phone_number: str, values: dict[str, str]
    ) -> EmployerProfile:
        existing = UserService.find_by_phone(db, phone_number)
        if existing:
            if existing.role == Role.EMPLOYER and existing.employer_profile:
                return existing.employer_profile
            raise ValueError("This number is already registered as a worker.")
        user = User(phone_number=phone_number, role=Role.EMPLOYER)
        user.employer_profile = EmployerProfile(
            **values, verification_status=VerificationStatus.PENDING
        )
        db.add(user)
        db.flush()
        return user.employer_profile

    @staticmethod
    def update_worker_profile(
        db: Session, worker_id: int, values: dict[str, str | int]
    ) -> WorkerProfile:
        profile = db.get(WorkerProfile, worker_id)
        if not profile:
            raise ValueError("Worker profile not found.")
        for field, value in values.items():
            setattr(profile, field, value)
        db.flush()
        return profile
