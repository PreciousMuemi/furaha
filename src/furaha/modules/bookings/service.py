from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from furaha.models import (
    Application,
    Booking,
    BookingStatus,
    WorkerProfile,
)


class BookingService:
    @staticmethod
    def list_for_worker(db: Session, worker_id: int) -> list[Booking]:
        statement = (
            select(Booking)
            .join(Booking.application)
            .options(joinedload(Booking.application).joinedload(Application.job))
            .where(
                Application.worker_id == worker_id,
                Booking.status != BookingStatus.CANCELLED,
            )
            .order_by(Booking.created_at.desc(), Booking.id.desc())
            .limit(5)
        )
        return list(db.scalars(statement).unique())

    @staticmethod
    def get_for_worker(db: Session, worker_id: int, booking_id: int) -> Booking | None:
        statement = (
            select(Booking)
            .join(Booking.application)
            .options(joinedload(Booking.application).joinedload(Application.job))
            .where(
                Booking.id == booking_id,
                Application.worker_id == worker_id,
            )
            .with_for_update()
        )
        return db.scalar(statement)

    @staticmethod
    def confirm_attendance(db: Session, worker_id: int, booking_id: int) -> Booking:
        booking = BookingService.get_for_worker(db, worker_id, booking_id)
        if not booking or booking.status != BookingStatus.CONFIRMED:
            raise ValueError("This booking cannot be confirmed.")
        booking.attendance_confirmed = True
        booking.status = BookingStatus.ATTENDED
        db.flush()
        return booking

    @staticmethod
    def complete(db: Session, worker_id: int, booking_id: int) -> Booking:
        booking = BookingService.get_for_worker(db, worker_id, booking_id)
        if (
            not booking
            or booking.status != BookingStatus.ATTENDED
            or not booking.attendance_confirmed
        ):
            raise ValueError("Confirm attendance before marking work complete.")
        booking.status = BookingStatus.COMPLETED
        db.flush()
        return booking
