"""prepare() 的早期护栏：磁盘根目录、已有便携图库、新 userdata 已有数据、程序版本无效与已发布日志的身份校验。"""
from pathlib import Path
import uuid

import pytest

from app.utils import automatic_upgrade as upgrade
from app.utils.portable_library import write_json

pytestmark = [pytest.mark.smoke, pytest.mark.module_system, pytest.mark.module_automatic_upgrade]


@pytest.fixture
def root(tmp_path, monkeypatch):
    root = tmp_path / '行影集'
    root.mkdir()
    local = tmp_path / 'local'
    local.mkdir()
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    write_json(root / 'portable.json', {'schemaVersion': 1, 'activeBuild': 'test-build'})
    return root


def fake_discovery(monkeypatch, candidates, notices=None):
    def discover(*_args, **_kwargs):
        return {'candidates': list(candidates), 'notices': list(notices or [])}
    monkeypatch.setattr(upgrade, 'discover_libraries', discover)


def legacy_source(tmp_path, name='旧图库'):
    source = tmp_path / name
    source.mkdir()
    return source


def test_prepare_refuses_a_disk_root_source(root, monkeypatch):
    fake_discovery(monkeypatch, [{'path': Path(root.anchor).as_posix(), 'error': None}])
    with pytest.raises(ValueError, match='磁盘根目录'):
        upgrade.prepare(root)
    assert not (root / 'instance.json').exists()
    assert not (root / 'userdata').exists()


def test_prepare_refuses_a_source_that_is_already_a_portable_library(root, tmp_path, monkeypatch):
    source = legacy_source(tmp_path)
    write_json(source / 'library.json', {'libraryId': 'already-portable'})
    fake_discovery(monkeypatch, [{'path': str(source), 'error': None}])
    with pytest.raises(ValueError, match='已有便携图库'):
        upgrade.prepare(root)
    assert not (root / 'instance.json').exists()


def test_prepare_refuses_non_empty_new_userdata(root, tmp_path, monkeypatch):
    source = legacy_source(tmp_path)
    (root / 'userdata').mkdir()
    (root / 'userdata' / 'keep').write_text('existing', encoding='utf-8')
    fake_discovery(monkeypatch, [{'path': str(source), 'error': None}])
    with pytest.raises(ValueError, match='已有数据'):
        upgrade.prepare(root)
    assert (root / 'userdata' / 'keep').read_text(encoding='utf-8') == 'existing'
    assert not (root / 'instance.json').exists()


def test_prepare_refuses_an_invalid_active_build(root, tmp_path, monkeypatch):
    source = legacy_source(tmp_path)
    write_json(root / 'portable.json', {'schemaVersion': 1, 'activeBuild': 'build:2026'})
    fake_discovery(monkeypatch, [{'path': str(source), 'error': None}])
    with pytest.raises(ValueError, match='程序版本无效'):
        upgrade.prepare(root)
    assert not (root / 'instance.json').exists()
    assert not (root / 'maintenance' / 'automatic-upgrade.json').exists()


def test_prepare_stops_when_a_published_journal_no_longer_matches_the_instance(root, tmp_path, monkeypatch):
    source = legacy_source(tmp_path)
    job = {'schemaVersion': 1, 'id': str(uuid.uuid4()), 'source': str(source.resolve()),
           'phase': 'published', 'instance': {'instanceId': 'a' * 36,
                                              'dataRoot': {'kind': 'relative', 'path': 'userdata'}}}
    write_json(root / 'maintenance' / 'automatic-upgrade.json', job)
    write_json(root / 'instance.json', {'instanceId': 'b' * 36,
                                        'dataRoot': {'kind': 'relative', 'path': 'userdata'}})
    with pytest.raises(ValueError, match='身份或位置已改变'):
        upgrade.prepare(root)
    assert json_phase(root) == 'published'


def test_prepare_returns_a_matching_published_journal_without_copying(root, tmp_path, monkeypatch):
    source = legacy_source(tmp_path)
    instance = {'instanceId': 'c' * 36, 'dataRoot': {'kind': 'relative', 'path': 'userdata'}}
    job = {'schemaVersion': 1, 'id': str(uuid.uuid4()), 'source': str(source.resolve()),
           'phase': 'published', 'instance': instance}
    write_json(root / 'maintenance' / 'automatic-upgrade.json', job)
    write_json(root / 'instance.json', instance)
    assert upgrade.prepare(root) == job
    assert not (root / 'userdata').exists()


def test_prepare_reports_no_phase_when_the_install_already_has_an_instance(root):
    write_json(root / 'instance.json', {'instanceId': 'd' * 36})
    assert upgrade.prepare(root) == {'phase': 'none'}
    assert not (root / 'maintenance' / 'automatic-upgrade.json').exists()


def json_phase(root):
    import json
    return json.loads((root / 'maintenance' / 'automatic-upgrade.json').read_text(encoding='utf-8'))['phase']
