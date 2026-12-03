import hashlib
import json
import threading
from datetime import date

from agent_framework import tool
from pydantic import BaseModel, Field


class MockShowtimeRequest(BaseModel):
    city: str = Field(min_length=1, max_length=100)
    movie: str = Field(min_length=1, max_length=150)
    date: str = Field(min_length=10, max_length=10, pattern=r"^\d{4}-\d{2}-\d{2}$")


class MockShowtime(BaseModel):
    showtime_id: str
    city: str
    movie: str
    date: str
    cinema: str
    time: str
    price_per_ticket: int
    seats_remaining: int


class MockBookingRequest(BaseModel):
    showtime_id: str = Field(min_length=1)
    ticket_count: int = Field(ge=1, le=10)


class MockBookingReceipt(BaseModel):
    booking_id: str
    showtime_id: str
    city: str
    movie: str
    date: str
    cinema: str
    time: str
    ticket_count: int
    total_price: int
    demo: bool = True
    notice: str = "Demo only. No real tickets were booked and no payment was taken."


_lock = threading.RLock()
_showtimes: dict[str, MockShowtime] = {}
_bookings: dict[str, MockBookingReceipt] = {}


def find_mock_showtimes(city: str, movie: str, show_date: str) -> list[MockShowtime]:
    if not city.strip() or not movie.strip():
        raise ValueError("City and movie are required.")
    parsed_date = date.fromisoformat(show_date)
    if parsed_date.isoformat() != show_date:
        raise ValueError("Date must use YYYY-MM-DD format.")
    if parsed_date < date.today():
        raise ValueError("Choose today or a future date.")

    slots = [
        ("Demo Central Cinema", "13:15", 220, 14),
        ("Demo Riverside Screens", "17:45", 280, 12),
        ("Demo Grand Multiplex", "21:00", 350, 10),
    ]
    results: list[MockShowtime] = []

    with _lock:
        for cinema, time, price, seats in slots:
            identity = "|".join((city.casefold(), movie.casefold(), show_date, cinema, time))
            showtime_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12].upper()
            showtime = _showtimes.get(showtime_id)
            if showtime is None:
                showtime = MockShowtime(
                    showtime_id=showtime_id,
                    city=city.strip(),
                    movie=movie.strip(),
                    date=show_date,
                    cinema=cinema,
                    time=time,
                    price_per_ticket=price,
                    seats_remaining=seats,
                )
                _showtimes[showtime_id] = showtime
            results.append(showtime.model_copy())

    return results


def create_mock_booking(showtime_id: str, ticket_count: int) -> MockBookingReceipt:
    if not 1 <= ticket_count <= 10:
        raise ValueError("Ticket count must be between 1 and 10.")

    with _lock:
        showtime = _showtimes.get(showtime_id)
        if showtime is None:
            raise ValueError("Search for demo showtimes before booking.")
        if ticket_count > showtime.seats_remaining:
            raise ValueError("Not enough demo seats remain for that ticket count.")

        updated_showtime = showtime.model_copy(
            update={"seats_remaining": showtime.seats_remaining - ticket_count}
        )
        _showtimes[showtime_id] = updated_showtime
        booking_id = f"DEMO-{len(_bookings) + 1:04d}"
        receipt = MockBookingReceipt(
            booking_id=booking_id,
            showtime_id=showtime.showtime_id,
            city=showtime.city,
            movie=showtime.movie,
            date=showtime.date,
            cinema=showtime.cinema,
            time=showtime.time,
            ticket_count=ticket_count,
            total_price=showtime.price_per_ticket * ticket_count,
        )
        _bookings[booking_id] = receipt
        return receipt.model_copy()


def search_mock_showtimes_tool(city: str, movie: str, show_date: str) -> str:
    """Search synthetic demo showtimes; these are not real cinema listings."""
    results = find_mock_showtimes(city, movie, show_date)
    return json.dumps([item.model_dump() for item in results])


def create_mock_booking_tool(showtime_id: str, ticket_count: int) -> str:
    """Create a simulated reservation only; never buys real tickets or takes payment."""
    receipt = create_mock_booking(showtime_id, ticket_count)
    return json.dumps(receipt.model_dump())


search_showtimes_tool = tool(
    name="search_demo_showtimes",
    description=(
        "Search synthetic showtimes in the demo catalog. All returned venues, times, "
        "prices, and seat counts are fictional."
    ),
)(search_mock_showtimes_tool)

create_booking_tool = tool(
    name="create_demo_reservation",
    description=(
        "Create a fictional demo reservation after the user clearly asks to book. "
        "This never issues real tickets or charges money."
    ),
)(create_mock_booking_tool)
