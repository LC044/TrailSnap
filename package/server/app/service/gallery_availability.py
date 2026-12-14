import hashlib
import json
import os
import tempfile
from pathlib import Path

import psutil

from app.core.paths import DATA_DIR
from app.service.gallery_sync import contains_key


def directory_identity(path: str) -> tuple[int, int]:
    """Fingerprint a readable directory, including the filesystem it lives on."""
    with os.scandir(path):
        stat = os.stat(path)
    return stat.st_dev, stat.st_ino


def gallery_path_key(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def mount_inventory():
    inventory = {
        os.path.normcase(os.path.abspath(mount.mountpoint)): [mount.device, mount.fstype]
        for mount in psutil.disk_partitions(all=True)
    }
    if hasattr(os, "listvolumes"):
        # A Windows volume can be mounted at an NTFS directory without a drive letter.
        for volume in os.listvolumes():
            try:
                paths = os.listmounts(volume)
            except OSError:
                continue
            for path in paths:
                key = os.path.normcase(os.path.abspath(path))
                filesystem = inventory[key][1] if key in inventory else ""
                inventory[key] = [volume, filesystem]
    return inventory


def gallery_mounts(root, inventory):
    """Capture the mount containing the root and any independently mounted children."""
    root = gallery_path_key(root)
    parent = max((path for path in inventory if contains_key(path, root)), key=len, default=None)
    return {
        path: identity for path, identity in inventory.items()
        if path == parent or contains_key(root, path)
    }


def is_windows_drive_root_device(mount_key: str, device: object) -> bool:
    """Return whether ``device`` is a bare Windows drive-letter placeholder matching ``mount_key``."""
    if not (len(mount_key) == 3 and mount_key[0].isascii() and mount_key[0].isalpha()
            and mount_key[1] == ":" and mount_key[2] in ("\\", "/")):
        return False
    if not isinstance(device, str):
        return False
    stripped = device.rstrip("\\/")
    return len(stripped) == 2 and stripped.lower() == mount_key[:2].lower()


def is_windows_volume_guid(device: object) -> bool:
    return isinstance(device, str) and device.lower().startswith("\\\\?\\volume{")


def is_legacy_windows_drive_mount(mount_key: str, expected_identity: object, current_identity: object) -> bool:
    """Return whether ``expected_identity`` is a pre-listvolumes bare drive entry upgraded to a Volume GUID."""
    if (not isinstance(expected_identity, (list, tuple)) or len(expected_identity) != 2
            or not isinstance(current_identity, (list, tuple)) or len(current_identity) != 2):
        return False
    exp_device, exp_fs = expected_identity
    cur_device, cur_fs = current_identity
    if exp_fs and cur_fs and str(exp_fs).lower() != str(cur_fs).lower():
        return False
    return is_windows_drive_root_device(mount_key, exp_device) and is_windows_volume_guid(cur_device)


def mount_matches(mount_key: str, expected_identity: object, current_identity: object) -> bool:
    if current_identity is None:
        return False
    return current_identity == expected_identity or is_legacy_windows_drive_mount(
        mount_key, expected_identity, current_identity,
    )


def unavailable_mounts(root, expected, current):
    root_key = gallery_path_key(root)
    return {
        root_key if contains_key(path, root_key) else path
        for path, identity in expected.items()
        if not mount_matches(path, identity, current.get(path))
    }


def gallery_state_path(owner_id, root):
    key = hashlib.sha256(f"{owner_id}\0{os.path.normcase(os.path.abspath(root))}".encode()).hexdigest()
    return Path(DATA_DIR) / "gallery-watch" / f"{key}.json"


def load_gallery_state(path):
    try:
        with path.open(encoding="utf-8") as source:
            state = json.load(source)
    except FileNotFoundError:
        return None
    if (not isinstance(state, dict) or not isinstance(state.get("identity"), list)
            or len(state["identity"]) != 2 or not isinstance(state.get("mounts"), dict)
            or not isinstance(state.get("unverified"), list)):
        raise ValueError(f"Invalid gallery watch state: {path}")
    return state


def save_gallery_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as target:
        temporary = Path(target.name)
        try:
            json.dump(state, target, ensure_ascii=False)
            target.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
