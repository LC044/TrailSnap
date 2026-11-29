"""Nightly coverage for the external-gallery availability helpers.

The gallery watch feature (#528) added app/service/gallery_availability.py with
several failure branches that no unit test exercised yet: unreadable state
files, volumes that cannot be enumerated, and mount inventories that drift
between two scans.
"""
import json
import os
from types import SimpleNamespace

import pytest

from app.service import gallery_availability

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def _valid_state():
    return {"identity": [1, 2], "mounts": {"c:\\nas": ["dev", "nfs"]}, "unverified": []}


def test_missing_state_file_returns_none(tmp_path):
    assert gallery_availability.load_gallery_state(tmp_path / "absent.json") is None


@pytest.mark.parametrize("state", [
    [],
    {"identity": [1, 2], "mounts": {}, "unverified": "not-a-list"},
    {"identity": [1], "mounts": {}, "unverified": []},
    {"identity": "12", "mounts": {}, "unverified": []},
    {"identity": [1, 2], "mounts": [], "unverified": []},
])
def test_corrupted_state_file_is_rejected(tmp_path, state):
    path = tmp_path / "state.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ValueError):
        gallery_availability.load_gallery_state(path)


def test_valid_state_round_trips_through_disk(tmp_path):
    path = tmp_path / "nested" / "state.json"
    state = _valid_state()
    gallery_availability.save_gallery_state(path, state)
    assert gallery_availability.load_gallery_state(path) == state
    # The atomic write must not leave temporary files behind.
    assert sorted(item.name for item in path.parent.iterdir()) == ["state.json"]


def test_state_path_is_stable_per_owner_and_root(tmp_path, monkeypatch):
    monkeypatch.setattr(gallery_availability, "DATA_DIR", str(tmp_path))
    root = str(tmp_path / "gallery")
    first = gallery_availability.gallery_state_path("owner-a", root)
    second = gallery_availability.gallery_state_path("owner-a", root)
    other = gallery_availability.gallery_state_path("owner-b", root)
    assert first == second
    assert first != other
    assert first.parent == tmp_path / "gallery-watch"


def test_directory_identity_reports_device_and_inode(tmp_path):
    identity = gallery_availability.directory_identity(str(tmp_path))
    assert isinstance(identity, tuple) and len(identity) == 2
    with pytest.raises(OSError):
        gallery_availability.directory_identity(str(tmp_path / "missing"))


def test_mount_inventory_merges_volumes_and_partitions(tmp_path, monkeypatch):
    base = _key(str(tmp_path / "base"))
    extra = _key(str(tmp_path / "extra"))
    monkeypatch.setattr(
        gallery_availability.psutil, "disk_partitions",
        lambda all: [SimpleNamespace(mountpoint=base, device="dev-1", fstype="ext4")],
    )
    monkeypatch.setattr(os, "listvolumes", lambda: ["volume-guid"], raising=False)
    monkeypatch.setattr(os, "listmounts", lambda volume: [base, extra], raising=False)
    inventory = gallery_availability.mount_inventory()
    assert inventory[base] == ["volume-guid", "ext4"]
    assert inventory[extra] == ["volume-guid", ""]


def test_mount_inventory_skips_volumes_that_cannot_be_listed(tmp_path, monkeypatch):
    monkeypatch.setattr(gallery_availability.psutil, "disk_partitions", lambda all: [])
    monkeypatch.setattr(os, "listvolumes", lambda: ["broken"], raising=False)

    def _raise(volume):
        raise OSError("volume is unavailable")

    monkeypatch.setattr(os, "listmounts", _raise, raising=False)
    assert gallery_availability.mount_inventory() == {}


def test_gallery_mounts_tracks_parent_and_child_mounts(tmp_path, monkeypatch):
    root = str(tmp_path / "gallery")
    child = str(tmp_path / "gallery" / "album")
    (tmp_path / "gallery" / "album").mkdir(parents=True)
    parent_key = gallery_availability.gallery_path_key(str(tmp_path))
    child_key = gallery_availability.gallery_path_key(child)
    inventory = {parent_key: ["dev-1", "ext4"], child_key: ["dev-2", "nfs"]}
    mounts = gallery_availability.gallery_mounts(root, inventory)
    assert mounts == {parent_key: ["dev-1", "ext4"], child_key: ["dev-2", "nfs"]}


def test_unavailable_mounts_maps_parent_mount_onto_root(tmp_path):
    root = gallery_availability.gallery_path_key(str(tmp_path / "gallery"))
    parent = gallery_availability.gallery_path_key(str(tmp_path))
    expected = {parent: ["dev-1", "ext4"], "z:\\other": ["dev-9", "nfs"]}
    missing = gallery_availability.unavailable_mounts(root, expected, {})
    assert missing == {root, "z:\\other"}
    assert gallery_availability.unavailable_mounts(root, expected, expected) == set()
