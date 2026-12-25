"""Pure-branch coverage for the domain revision bus.

The existing ``test_domain_revision_and_etag.py`` exercises the ORM/worker
integration path. This file targets the deterministic helper surface that no
other test touches: table/domain mapping, owner extraction, dirty-owner
bookkeeping, wildcard flush semantics, namespace/coalesce selection and the
worker event filter.
"""

from __future__ import annotations

import uuid

import pytest

from app.core import domain_revision


@pytest.fixture(autouse=True)
def _clean_revision_state():
    domain_revision.clear_domain_revisions()
    yield
    domain_revision.clear_domain_revisions()


class _Owner:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class _TableRow:
    """ORM-like object exposing owner_id as a class attribute (not in __dict__)."""

    __tablename__ = "photos"

    owner_id = "owner-from-attr"


# ---------------------------------------------------------------------------
# domains_for_table
# ---------------------------------------------------------------------------


def test_domains_for_table_maps_known_and_unknown_tables():
    assert domain_revision.domains_for_table(None) == ()
    assert domain_revision.domains_for_table("") == ()
    # Operational / ephemeral tables are intentionally excluded.
    assert domain_revision.domains_for_table("tasks") == ()
    assert domain_revision.domains_for_table("notifications") == ()
    assert domain_revision.domains_for_table("not_a_table") == ()

    photos = domain_revision.domains_for_table("photos")
    assert "photos" in photos and "albums" in photos and "memories" in photos
    assert domain_revision.domains_for_table("album_photos") == ("albums", "photos", "tickets")


# ---------------------------------------------------------------------------
# extract_entity_owner_id
# ---------------------------------------------------------------------------


def test_extract_entity_owner_id_reads_direct_and_nested_owners():
    assert domain_revision.extract_entity_owner_id(_Owner(owner_id=uuid.uuid4())) is not None
    assert domain_revision.extract_entity_owner_id(_Owner(user_id="u-9")) == "u-9"

    nested = _Owner(photo=_Owner(owner_id="owner-of-photo"))
    assert domain_revision.extract_entity_owner_id(nested) == "owner-of-photo"

    assert domain_revision.extract_entity_owner_id(_Owner()) is None


def test_extract_entity_owner_id_falls_back_to_table_attribute():
    assert domain_revision.extract_entity_owner_id(_TableRow()) == "owner-from-attr"


# ---------------------------------------------------------------------------
# record_dirty_domains
# ---------------------------------------------------------------------------


def test_record_dirty_domains_filters_unknown_domains_and_buckets_by_owner():
    session_info: dict = {}
    domain_revision.record_dirty_domains(session_info, "owner-1", ["photos", "not-a-domain"])
    assert session_info["_dirty_domain_owners"] == {"owner-1": {"photos"}}

    # Unknown-only domains must not create a bucket at all.
    domain_revision.record_dirty_domains(session_info, "owner-2", ["nope"])
    assert session_info["_dirty_domain_owners"] == {"owner-1": {"photos"}}

    # owner_id None is tracked under the wildcard key.
    domain_revision.record_dirty_domains(session_info, None, ["albums"])
    assert session_info["_dirty_domain_owners"][None] == {"albums"}

    # Repeating a domain keeps a single bucket entry.
    domain_revision.record_dirty_domains(session_info, "owner-1", ["photos", "albums"])
    assert session_info["_dirty_domain_owners"]["owner-1"] == {"photos", "albums"}


# ---------------------------------------------------------------------------
# flush_committed_domain_owners
# ---------------------------------------------------------------------------


def test_flush_committed_domain_owners_merges_wildcard_domains(monkeypatch):
    calls: list[tuple] = []

    def _record(owner_id, domains, **kwargs):
        calls.append((owner_id, set(domains), kwargs.get("source")))

    monkeypatch.setattr(domain_revision, "bump_user_domains", _record)

    domain_revision.flush_committed_domain_owners(
        {None: {"photos"}, "owner-1": {"photos", "albums"}}
    )
    assert len(calls) == 2
    assert calls[0] == (None, {"photos"}, "rest")
    # "photos" already went out through the wildcard bump, so owner-1 only
    # receives its own additional domains.
    assert calls[1] == ("owner-1", {"albums"}, "rest")


def test_flush_committed_domain_owners_without_wildcard_bumps_each_owner(monkeypatch):
    calls: list[tuple] = []
    monkeypatch.setattr(
        domain_revision,
        "bump_user_domains",
        lambda owner_id, domains, **kwargs: calls.append((owner_id, set(domains))),
    )

    domain_revision.flush_committed_domain_owners({"owner-1": {"photos"}})
    assert calls == [("owner-1", {"photos"})]

    calls.clear()
    domain_revision.flush_committed_domain_owners(None)
    domain_revision.flush_committed_domain_owners({})
    assert calls == []


# ---------------------------------------------------------------------------
# bump_user_domains
# ---------------------------------------------------------------------------


@pytest.fixture()
def _silent_publish(monkeypatch):
    published: list[tuple] = []
    monkeypatch.setattr(
        domain_revision,
        "_publish_domain_rev_event",
        lambda owner_str, revs, domains, source: published.append((owner_str, set(domains), source)),
    )
    return published


def test_bump_user_domains_ignores_unknown_domains(monkeypatch):
    invalidated: list[tuple] = []
    monkeypatch.setattr(
        domain_revision,
        "invalidate_user_cache",
        lambda owner_id, namespaces=None, **kwargs: invalidated.append((owner_id, namespaces)),
    )

    assert domain_revision.bump_user_domains("owner-1", ["not-a-domain"]) == {}
    assert invalidated == []


def test_bump_user_domains_invalidates_domain_namespaces_and_uses_worker_coalesce(monkeypatch, _silent_publish):
    invalidated: list[tuple] = []
    monkeypatch.setattr(
        domain_revision,
        "invalidate_user_cache",
        lambda owner_id, namespaces=None, **kwargs: invalidated.append(
            (owner_id, set(namespaces or ()), kwargs.get("coalesce_window"))
        ),
    )

    domain_revision.bump_user_domains("owner-1", ["photos"])
    owner, namespaces, window = invalidated[-1]
    assert owner == "owner-1"
    assert namespaces == set(domain_revision.DOMAIN_TO_CACHE_NAMESPACES["photos"])
    # REST writes evict immediately.
    assert window == 0.0

    domain_revision.bump_user_domains("owner-1", ["memories"], source="worker")
    owner, namespaces, window = invalidated[-1]
    assert namespaces == set(domain_revision.DOMAIN_TO_CACHE_NAMESPACES["memories"])
    # Worker completions coalesce into a bounded window.
    assert window == domain_revision.WORKER_COALESCE_WINDOW_SECONDS


def test_bump_user_domains_without_owner_updates_every_tracked_owner(monkeypatch, _silent_publish):
    domain_revision.get_user_revisions("owner-a")
    domain_revision.get_user_revisions("owner-b")

    invalidated: list[str] = []
    monkeypatch.setattr(
        domain_revision,
        "invalidate_user_cache",
        lambda owner_id, namespaces=None, **kwargs: invalidated.append(str(owner_id)),
    )

    snapshots = domain_revision.bump_user_domains(None, ["photos"])
    assert {"owner-a", "owner-b"} <= set(snapshots)
    assert {"owner-a", "owner-b"} <= set(invalidated)


# ---------------------------------------------------------------------------
# handle_worker_task_event
# ---------------------------------------------------------------------------


def test_handle_worker_task_event_filters_non_bumping_events(monkeypatch):
    bumped: list[tuple] = []
    monkeypatch.setattr(
        domain_revision,
        "bump_user_domains",
        lambda owner_id, domains, **kwargs: bumped.append((owner_id, set(domains))),
    )

    domain_revision.handle_worker_task_event("task.updated", None)
    domain_revision.handle_worker_task_event("task.updated", "not-a-dict")
    domain_revision.handle_worker_task_event("task.updated", {"type": "UNKNOWN_TASK"})
    domain_revision.handle_worker_task_event("task.updated", {"type": "SCAN_FOLDER", "status": "running"})
    domain_revision.handle_worker_task_event(
        "task.updated", {"type": "SCAN_FOLDER", "status": "running", "processed_items": 0}
    )
    assert bumped == []


def test_handle_worker_task_event_bumps_on_completion_and_scan_progress(monkeypatch):
    bumped: list[tuple] = []
    monkeypatch.setattr(
        domain_revision,
        "bump_user_domains",
        lambda owner_id, domains, **kwargs: bumped.append((owner_id, set(domains), kwargs.get("source"))),
    )

    domain_revision.handle_worker_task_event(
        "task.completed", {"type": "PROCESS_BASIC", "status": "completed", "owner_id": "owner-1"}
    )
    assert bumped and bumped[-1][0] == "owner-1"
    assert bumped[-1][2] == "worker"

    domain_revision.handle_worker_task_event(
        "task.updated",
        {"type": "SCAN_FOLDER", "status": "running", "processed_items": 5, "owner_id": "owner-1"},
    )
    assert bumped[-1][1] == set(domain_revision.TASK_TYPE_TO_DOMAINS["SCAN_FOLDER"])


# ---------------------------------------------------------------------------
# revision bookkeeping
# ---------------------------------------------------------------------------


def test_get_user_revisions_without_owner_returns_seed_snapshot():
    revs = domain_revision.get_user_revisions(None)
    assert set(revs) == set(domain_revision.DOMAINS)
    # A wildcard read must not register a tracked owner.
    assert domain_revision._USER_REVISIONS == {}


def test_tracked_users_are_capped_and_oldest_entry_is_dropped(monkeypatch):
    monkeypatch.setattr(domain_revision, "_MAX_TRACKED_USERS", 2)

    domain_revision.get_user_revisions("owner-a")
    domain_revision.get_user_revisions("owner-b")
    domain_revision.get_user_revisions("owner-c")

    tracked = domain_revision._USER_REVISIONS
    assert "owner-a" not in tracked
    assert "owner-b" in tracked and "owner-c" in tracked
