from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from furaha.core.database import Base, get_db
from furaha.main import create_app
from furaha.models import (
    Application,
    ApplicationStatus,
    EmployerProfile,
    Job,
    JobStatus,
    Role,
    User,
    VerificationStatus,
    WorkerProfile,
)


@pytest.fixture
def db_factory() -> Generator[sessionmaker[Session], None, None]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client(db_factory: sessionmaker[Session]) -> Generator[TestClient, None, None]:
    app = create_app()

    def override_get_db():
        db = db_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client


def create_worker(db: Session, phone: str = "254712345678") -> WorkerProfile:
    user = User(phone_number=phone, role=Role.WORKER)
    user.worker_profile = WorkerProfile(
        full_name="Amina Njeri",
        county="Kiambu",
        sub_county="Thika",
        town="Thika",
        skills="Farm work",
        availability="Weekdays",
        experience_years=2,
    )
    db.add(user)
    db.flush()
    return user.worker_profile


def create_employer(
    db: Session,
    phone: str = "254722222222",
    verified: bool = True,
) -> EmployerProfile:
    user = User(phone_number=phone, role=Role.EMPLOYER)
    user.employer_profile = EmployerProfile(
        full_name="Brian Kamau",
        business_name="Green Farm",
        business_type="Agriculture",
        county="Kiambu",
        town="Thika",
        landmark="Market",
        verification_status=(
            VerificationStatus.VERIFIED if verified else VerificationStatus.PENDING
        ),
    )
    db.add(user)
    db.flush()
    return user.employer_profile


def create_job(db: Session, employer: EmployerProfile, **overrides) -> Job:
    from datetime import date, timedelta

    values = {
        "title": "Farm assistant",
        "category": "Farm work",
        "description": "Harvest vegetables",
        "county": "Kiambu",
        "town": "Thika",
        "landmark": "Market",
        "payment_kes": 1500,
        "work_date": date.today() + timedelta(days=5),
        "duration": "1 day",
        "workers_required": 2,
        "status": JobStatus.ACTIVE,
    }
    values.update(overrides)
    job = Job(employer_id=employer.id, **values)
    db.add(job)
    db.flush()
    return job


def create_application(
    db: Session,
    worker: WorkerProfile,
    job: Job,
    status: ApplicationStatus = ApplicationStatus.PENDING,
) -> Application:
    application = Application(job_id=job.id, worker_id=worker.id, status=status)
    db.add(application)
    db.flush()
    return application


@pytest.fixture
def factories():
    return create_worker, create_employer, create_job, create_application
