"""2026-12-25 nightly coverage for the owned ticket wallet listing pages.

``app/service/ticket_wallet.py`` serves the wallet through
``list_tickets_page`` (paginated summaries with narrow relationship
hydration) and ``get_ticket_detail`` (one ticket plus its linked photos).
The pagination window, the album/memory scoping and the album / candidate
link buckets are asserted here on a real SQLite session.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.db.models import Album, FlightTicket, TrainTicket, User
from app.db.models.album import AlbumPhoto
from app.db.models.memory import Memory, MemoryStatus, MemoryTicket
from app.db.models.photo import FileType, Photo
from app.db.models.ticket_wallet import AlbumTicket
from app.service import ticket_wallet as wallet

pytestmark = [pytest.mark.smoke, pytest.mark.module_ticket]


@pytest.fixture()
def wallet_db(face_sqlite_session):
    db = face_sqlite_session
    owner = User(id=uuid4(), username="page-owner", hashed_password="x")
    stranger = User(id=uuid4(), username="page-other", hashed_password="x")
    db.add_all([owner, stranger])
    db.flush()
    return db, owner, stranger


def _train(db, owner, code, when):
    ticket = TrainTicket(
        id=str(uuid4()),
        owner_id=owner.id,
        train_code=code,
        departure_station="北京南",
        arrival_station="杭州东",
        date_time=when,
        carriage="3",
        seat_num="4A",
        price=100,
        seat_type="二等座",
        name="旅人",
    )
    db.add(ticket)
    return ticket


def _flight(db, owner, code, when):
    ticket = FlightTicket(
        id=str(uuid4()),
        owner_id=owner.id,
        flight_code=code,
        departure_city="上海",
        arrival_city="杭州",
        date_time=when,
        price=200,
        name="旅人",
    )
    db.add(ticket)
    return ticket


def _album(db, owner, name="杭州之旅"):
    album = Album(id=uuid4(), name=name, owner_id=owner.id, type="user")
    db.add(album)
    return album


def _memory(db, owner, title="西湖回忆", status=MemoryStatus.CONFIRMED):
    memory = Memory(id=uuid4(), title=title, owner_id=owner.id, status=status)
    db.add(memory)
    return memory


def _photo(db, owner, filename, when, deleted=False):
    photo = Photo(
        id=uuid4(),
        owner_id=owner.id,
        filename=filename,
        photo_time=when,
        file_path=f"/photos/{filename}",
        file_type=FileType.image,
        is_deleted=deleted,
    )
    db.add(photo)
    return photo


def test_list_tickets_page_paginates_across_ticket_types(wallet_db):
    """Paginated listings merge both ticket kinds and cut the merged window."""
    db, owner, _ = wallet_db
    train_a = _train(db, owner, "G1", datetime(2026, 6, 1, 9))
    train_b = _train(db, owner, "G2", datetime(2026, 6, 3, 9))
    flight_c = _flight(db, owner, "MU1", datetime(2026, 6, 4, 9))
    flight_d = _flight(db, owner, "MU2", datetime(2026, 6, 2, 9))
    db.commit()

    first, total = wallet.list_tickets_page(db, owner.id, limit=2, skip=0)
    assert total == 4
    assert [item["key"] for item in first] == [f"flight:{flight_c.id}", f"train:{train_b.id}"]

    second, total = wallet.list_tickets_page(db, owner.id, limit=2, skip=2)
    assert total == 4
    assert [item["key"] for item in second] == [f"flight:{flight_d.id}", f"train:{train_a.id}"]

    beyond, total = wallet.list_tickets_page(db, owner.id, limit=2, skip=10)
    assert beyond == []
    assert total == 4


def test_list_tickets_page_scopes_to_an_owned_album(wallet_db):
    """The album filter only keeps the tickets linked to that album."""
    db, owner, stranger = wallet_db
    album = _album(db, owner)
    linked_train = _train(db, owner, "G1", datetime(2026, 6, 1, 9))
    linked_flight = _flight(db, owner, "MU1", datetime(2026, 6, 2, 9))
    _train(db, owner, "G2", datetime(2026, 6, 3, 9))
    db.add_all(
        [
            AlbumTicket(album_id=album.id, ticket_type="train", ticket_id=linked_train.id),
            AlbumTicket(album_id=album.id, ticket_type="flight", ticket_id=linked_flight.id),
        ]
    )
    db.commit()

    items, total = wallet.list_tickets_page(db, owner.id, album_id=str(album.id))
    assert total == 2
    assert {item["key"] for item in items} == {f"train:{linked_train.id}", f"flight:{linked_flight.id}"}

    foreign = _album(db, stranger, name="他人相册")
    db.commit()
    with pytest.raises(HTTPException) as excinfo:
        wallet.list_tickets_page(db, owner.id, album_id=str(foreign.id))
    assert excinfo.value.status_code == 404


def test_list_tickets_page_attaches_album_and_memory_links(wallet_db):
    """Owned albums and confirmed memories are split into the link buckets."""
    db, owner, stranger = wallet_db
    ticket = _train(db, owner, "G1", datetime(2026, 6, 1, 9))
    album = _album(db, owner)
    foreign_album = _album(db, stranger, name="他人相册")
    confirmed = _memory(db, owner, "西湖回忆", MemoryStatus.CONFIRMED)
    pending = _memory(db, owner, "待确认记忆", MemoryStatus.CONFIRMED)
    draft = _memory(db, owner, "候选记忆", MemoryStatus.CANDIDATE)
    db.add_all(
        [
            AlbumTicket(album_id=album.id, ticket_type="train", ticket_id=ticket.id),
            AlbumTicket(album_id=foreign_album.id, ticket_type="train", ticket_id=ticket.id),
            MemoryTicket(memory_id=confirmed.id, ticket_type="train", ticket_id=ticket.id, is_confirmed=True),
            MemoryTicket(memory_id=pending.id, ticket_type="train", ticket_id=ticket.id, is_confirmed=False),
            MemoryTicket(memory_id=draft.id, ticket_type="train", ticket_id=ticket.id, is_confirmed=True),
        ]
    )
    db.commit()

    items, _ = wallet.list_tickets_page(db, owner.id)
    assert len(items) == 1
    item = items[0]
    assert [album_ref["title"] for album_ref in item["albums"]] == ["杭州之旅"]
    assert [memory_ref["title"] for memory_ref in item["memories"]] == ["西湖回忆"]
    assert [memory_ref["title"] for memory_ref in item["candidates"]] == ["待确认记忆"]


def test_get_ticket_detail_returns_linked_photos(wallet_db):
    """The detail view hydrates the photos reachable through album and memory."""
    db, owner, stranger = wallet_db
    ticket = _train(db, owner, "G1", datetime(2026, 6, 1, 9))
    album = _album(db, owner)
    memory = _memory(db, owner)
    kept = _photo(db, owner, "kept.jpg", datetime(2026, 6, 1, 8))
    dropped = _photo(db, owner, "dropped.jpg", datetime(2026, 6, 1, 7), deleted=True)
    db.add_all(
        [
            AlbumTicket(album_id=album.id, ticket_type="train", ticket_id=ticket.id),
            MemoryTicket(memory_id=memory.id, ticket_type="train", ticket_id=ticket.id, is_confirmed=True),
            AlbumPhoto(album_id=album.id, photo_id=kept.id),
            AlbumPhoto(album_id=album.id, photo_id=dropped.id),
        ]
    )
    db.commit()

    detail = wallet.get_ticket_detail(db, owner.id, "train", ticket.id)
    assert detail["key"] == f"train:{ticket.id}"
    assert [photo["filename"] for photo in detail["photos"]] == ["kept.jpg"]

    foreign_ticket = _train(db, stranger, "G9", datetime(2026, 6, 5, 9))
    db.commit()
    with pytest.raises(HTTPException) as excinfo:
        wallet.get_ticket_detail(db, owner.id, "train", foreign_ticket.id)
    assert excinfo.value.status_code == 404
