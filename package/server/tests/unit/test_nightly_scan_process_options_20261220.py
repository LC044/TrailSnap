"""Unit tests for the scan strategy entrypoint options (REQ-327).

REQ-327 (master c6d13886) reworked ``ScanFolderStrategy.process`` so the
per-user scan call is configured through an explicit ``scan_options`` dict
instead of separate positional arguments.  The rewrite moved three
decisions into ``process`` and they are easy to regress:

  * ``import_only`` in the payload switches the scan into import-only mode
    and wins over ``watch_scopes`` when both are present
  * ``watch_scopes`` entries are enriched with the per-root ``watch_guards``
    from the payload before they reach the scanner
  * the strategy advertises a one hour timeout, because a whole network
    library needs longer than the five minute default

The tests pin these decisions without touching the filesystem or a real
database: the strategy's ``_scan_for_user`` is replaced by an ``AsyncMock``
and the SQLAlchemy session is a plain ``MagicMock``.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.service.task_strategy import BaseTaskStrategy
from app.service.tasks.scan import ScanFolderStrategy


pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


def _strategy():
    return ScanFolderStrategy()


def _worker():
    return SimpleNamespace(scan_status={"message": "", "total_files": 0, "deleted": 0})


def _db_with_user():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = SimpleNamespace(
        id="target-user"
    )
    return db


def _task(**payload):
    base = {"user_id": "target-user", "scan_roots": ["E:/photos"]}
    base.update(payload)
    return SimpleNamespace(payload=base, owner_id="target-user")


class TestScanProcessOptions:
    @pytest.mark.asyncio
    async def test_import_only_is_forwarded_to_the_scanner(self):
        strategy = _strategy()
        strategy._scan_for_user = AsyncMock(
            return_value={"new_files": 0, "deleted_files": 0}
        )

        await strategy.process(_worker(), _task(import_only=True), _db_with_user())

        kwargs = strategy._scan_for_user.await_args.kwargs
        assert kwargs["import_only"] is True
        assert "watch_scopes" not in kwargs

    @pytest.mark.asyncio
    async def test_import_only_wins_over_watch_scopes(self):
        """``import_only`` and ``watch_scopes`` are mutually exclusive
        modes; the payload check must not enable both at once."""
        strategy = _strategy()
        strategy._scan_for_user = AsyncMock(
            return_value={"new_files": 0, "deleted_files": 0}
        )

        task = _task(
            import_only=True,
            watch_scopes={"E:/photos": {"root": "E:/photos"}},
        )

        await strategy.process(_worker(), task, _db_with_user())

        kwargs = strategy._scan_for_user.await_args.kwargs
        assert kwargs["import_only"] is True
        assert "watch_scopes" not in kwargs

    @pytest.mark.asyncio
    async def test_watch_guards_are_merged_into_watch_scopes(self):
        strategy = _strategy()
        strategy._scan_for_user = AsyncMock(
            return_value={"new_files": 0, "deleted_files": 0}
        )

        task = _task(
            watch_scopes={"E:/photos": {"root": "E:/photos"}},
            watch_guards={"E:/photos": {"max_depth": 2}},
        )

        await strategy.process(_worker(), task, _db_with_user())

        kwargs = strategy._scan_for_user.await_args.kwargs
        assert kwargs["watch_scopes"] == {
            "E:/photos": {"root": "E:/photos", "max_depth": 2}
        }
        assert "import_only" not in kwargs

    @pytest.mark.asyncio
    async def test_watch_guards_only_apply_to_their_own_root(self):
        strategy = _strategy()
        strategy._scan_for_user = AsyncMock(
            return_value={"new_files": 0, "deleted_files": 0}
        )

        task = _task(
            watch_scopes={
                "E:/photos": {"root": "E:/photos"},
                "E:/videos": {"root": "E:/videos"},
            },
            watch_guards={"E:/photos": {"max_depth": 2}},
        )

        await strategy.process(_worker(), task, _db_with_user())

        scopes = strategy._scan_for_user.await_args.kwargs["watch_scopes"]
        assert scopes["E:/photos"] == {"root": "E:/photos", "max_depth": 2}
        assert scopes["E:/videos"] == {"root": "E:/videos"}

    @pytest.mark.asyncio
    async def test_scan_roots_are_passed_positionally(self):
        """The roots stay the fourth positional argument; only the mode
        flags are keyword options."""
        strategy = _strategy()
        strategy._scan_for_user = AsyncMock(
            return_value={"new_files": 0, "deleted_files": 0}
        )

        await strategy.process(_worker(), _task(), _db_with_user())

        args = strategy._scan_for_user.await_args.args
        assert args[3] == ["E:/photos"]

    @pytest.mark.asyncio
    async def test_totals_are_accumulated_across_users(self):
        db = MagicMock()
        users = [SimpleNamespace(id="u1"), SimpleNamespace(id="u2")]
        db.query.return_value.all.return_value = users
        strategy = _strategy()
        strategy._scan_for_user = AsyncMock(
            side_effect=[
                {"new_files": 3, "deleted_files": 1},
                {"new_files": 2, "deleted_files": 0},
            ]
        )

        task = SimpleNamespace(payload={"scan_roots": ["E:/photos"]}, owner_id=None)

        result = await strategy.process(_worker(), task, db)

        assert result == {"new_files": 5, "deleted_files": 1}


class TestScanTimeout:
    def test_network_scan_uses_a_one_hour_timeout(self):
        assert _strategy().timeout == 60 * 60

    def test_timeout_exceeds_the_five_minute_default(self):
        default = BaseTaskStrategy.timeout.fget(BaseTaskStrategy)
        assert _strategy().timeout > default
