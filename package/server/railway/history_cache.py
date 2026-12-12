"""Versioned railway reference cache. Independent, rebuildable SQLite data, no ORM schema changes."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from contextlib import contextmanager, nullcontext
from datetime import date
import threading
import time
from urllib.request import urlopen

from app.utils.github_download import github_url_candidates

DEFAULT_FEED = 'https://raw.githubusercontent.com/LC044/trailsnap-railway-history/main/data/feed/'
MAX_PACK_BYTES = 128 * 1024 * 1024
MAX_JSON_BYTES = 512 * 1024 * 1024

_PROCESS_CACHE_LOCK = threading.Lock()
_PROCESS_RESOLVE_CACHE: dict[tuple, tuple[float, dict]] = {}
_PROCESS_RESOLVE_MAX = 4096
_PROCESS_RESOLVE_TTL_SECONDS = 30 * 60.0  # 30 minutes


def clear_history_process_cache() -> None:
    with _PROCESS_CACHE_LOCK:
        _PROCESS_RESOLVE_CACHE.clear()


try:
    from app.core.read_cache import register_idle_cleanup as _register_idle_cleanup
    _register_idle_cleanup(clear_history_process_cache)
except Exception:
    pass


def release_snapshot_url(descriptor):
    """Only the feed's immutable, content-addressed GitHub Release asset is allowed."""
    url = descriptor.get('url')
    if url is None:
        return None
    digest = descriptor['sha256']
    if not re.fullmatch(r'[a-f0-9]{64}', digest):
        raise ValueError('Invalid snapshot hash')
    expected = ('https://github.com/LC044/trailsnap-railway-history/releases/download/'
                f'snapshot-v2-{digest}/{digest}.json.gz')
    if url != expected or descriptor['file'] != f'packs/{digest}.json.gz':
        raise ValueError('Invalid railway Release snapshot URL')
    return url


def cache_path():
    from app.core.paths import DATA_DIR
    return Path(os.getenv('RAILWAY_HISTORY_DB') or Path(DATA_DIR) / 'railway-history.sqlite')


_SCHEMA_INITIALIZED_PATHS: set[str] = set()


class HistoryCache:
    def __init__(self, file=None):
        self.file = Path(file) if file is not None else cache_path()
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self._read_conn = None
        self._read_cache = None
        file_key = str(self.file.resolve())
        if file_key not in _SCHEMA_INITIALIZED_PATHS or not self.file.exists():
            with self.connect() as db:
                db.executescript('''
                    CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS entity (key TEXT PRIMARY KEY, body TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS station_name (name TEXT NOT NULL, code TEXT NOT NULL,
                        PRIMARY KEY(name, code));
                    CREATE TABLE IF NOT EXISTS train_version (code TEXT NOT NULL, hash TEXT NOT NULL,
                        body TEXT NOT NULL, PRIMARY KEY(code, hash));
                    CREATE TABLE IF NOT EXISTS observation (code TEXT NOT NULL, day TEXT NOT NULL, hash TEXT NOT NULL,
                        PRIMARY KEY(code, day, hash));
                    CREATE INDEX IF NOT EXISTS observation_code_day ON observation(code, day);
                    CREATE TABLE IF NOT EXISTS local_coordinates (code TEXT PRIMARY KEY,
                        latitude REAL NOT NULL, longitude REAL NOT NULL, source TEXT,
                        system TEXT, updated_at TEXT);
                ''')
            _SCHEMA_INITIALIZED_PATHS.add(file_key)

    @contextmanager
    def read_session(self):
        """Reuse a single read-only SQLite connection and memoize lookups across a batch."""
        if self._read_conn is not None:
            yield self
            return
        db = sqlite3.connect(self.file, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only = ON')
        self._read_conn = db
        self._read_cache = {
            'stations': {},
            'local_coordinates': {},
            'distance': {},
            'detailed': {},
            'resolve': {},
            'sequence': self._sequence(db),
        }
        try:
            yield self
        finally:
            self._read_conn = None
            self._read_cache = None
            db.close()

    @contextmanager
    def _read_connect(self):
        if self._read_conn is not None:
            yield self._read_conn
            return
        with self.connect() as db:
            yield db

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.file, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _sequence(db):
        row = db.execute("SELECT value FROM meta WHERE key='sequence'").fetchone()
        return int(row[0]) if row else 0

    def status(self):
        with self.connect() as db:
            metadata = db.execute("SELECT value FROM meta WHERE key='metadata'").fetchone()
            schema = db.execute("SELECT value FROM meta WHERE key='feed_schema'").fetchone()
            return {'schema_version': int(schema[0]) if schema else 1,
                    'sequence': self._sequence(db),
                    'metadata': json.loads(metadata[0]) if metadata else {},
                    'stations': db.execute("SELECT count(*) FROM entity WHERE key LIKE 'station:%'").fetchone()[0],
                    'trains': db.execute('SELECT count(DISTINCT code) FROM train_version').fetchone()[0],
                    'versions': db.execute('SELECT count(*) FROM train_version').fetchone()[0]}

    def projected_sequence(self):
        with self.connect() as db:
            schema = db.execute("SELECT value FROM meta WHERE key='station_projection_schema'").fetchone()
            if not schema or schema[0] != '4':
                return 0
            row = db.execute("SELECT value FROM meta WHERE key='station_projection_sequence'").fetchone()
            return int(row[0]) if row else 0

    def mark_projected(self, sequence):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('station_projection_schema', '4')")
            db.execute('''INSERT INTO meta VALUES ('station_projection_sequence', ?)
                ON CONFLICT(key) DO UPDATE SET value =
                max(CAST(meta.value AS INTEGER), CAST(excluded.value AS INTEGER))''', (str(sequence),))

    def store_coordinates(self, code, latitude, longitude, source, system, updated_at=None, *, connection=None):
        from railway.coordinates import valid_coordinates
        coordinates = valid_coordinates(latitude, longitude)
        if coordinates is None:
            raise ValueError('Invalid station coordinates')
        with (self.connect() if connection is None else nullcontext(connection)) as db:
            db.execute('''INSERT INTO local_coordinates VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET latitude=excluded.latitude, longitude=excluded.longitude,
                    source=excluded.source, system=excluded.system, updated_at=excluded.updated_at
                WHERE latitude IS NOT excluded.latitude OR longitude IS NOT excluded.longitude
                    OR source IS NOT excluded.source OR system IS NOT excluded.system
                    OR updated_at IS NOT excluded.updated_at''',
                       (code, *coordinates, source, system, str(updated_at) if updated_at else None))
        clear_history_process_cache()

    def local_coordinates(self, code):
        cache = self._read_cache['local_coordinates'] if self._read_cache is not None else None
        if cache is not None and code in cache:
            return cache[code]
        with self._read_connect() as db:
            row = db.execute('SELECT latitude, longitude FROM local_coordinates WHERE code=?', (code,)).fetchone()
            value = tuple(row) if row else None
        if cache is not None:
            cache[code] = value
        return value

    def sync(self, manifest, loader):
        if manifest.get('schema_version') != 2:
            raise ValueError('Unsupported railway feed schema')
        target = manifest['sequence']
        if type(target) is not int or not 1 <= target <= 10000000:
            raise ValueError('Railway feed rollback or invalid sequence')
        with self.connect() as db:
            cursor = self._sequence(db)
            schema = db.execute("SELECT value FROM meta WHERE key='feed_schema'").fetchone()
            migrating = not schema or schema[0] != '2'
        # A v1 cursor is unrelated to the v2 publication sequence. Never reset it
        # until the complete v2 snapshot has been validated and committed.
        if migrating:
            cursor = 0
        if target < cursor:
            raise ValueError('Railway feed rollback refused')
        if target == cursor:
            return self.status()
        available = (manifest['compact_deltas'] if manifest.get('station_dates_version') == 1
                     else manifest['deltas'])
        deltas = sorted((d for d in available if d['sequence'] > cursor), key=lambda d: d['sequence'])
        contiguous = len(deltas) == target-cursor and all(d['sequence']==cursor+i+1 for i,d in enumerate(deltas))
        if cursor == 0 or not contiguous or sum(d['bytes'] for d in deltas) >= manifest['snapshot']['bytes']:
            deltas = [manifest['snapshot']]
            if deltas[0]['sequence'] != target:
                raise ValueError('Invalid snapshot sequence')
        for descriptor in deltas:
            file = descriptor['file']
            if not re.fullmatch(r'packs/[a-f0-9]{64}\.json\.gz', file):
                raise ValueError('Invalid pack path')
            if 'url' in descriptor:
                if descriptor != manifest['snapshot']:
                    raise ValueError('Only snapshots can use Release URLs')
                release_snapshot_url(descriptor)
            raw = loader(file)
            if len(raw) > MAX_PACK_BYTES or len(raw) != descriptor['bytes'] or hashlib.sha256(raw).hexdigest() != descriptor['sha256']:
                raise ValueError('Railway pack checksum/size mismatch')
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as compressed:
                decoded = compressed.read(MAX_JSON_BYTES + 1)
            if len(decoded) > MAX_JSON_BYTES:
                raise ValueError('Railway pack too large')
            pack = json.loads(decoded)
            if pack.get('schema_version') != 2 or pack['sequence'] != descriptor['sequence']:
                raise ValueError('Invalid pack schema or sequence')
            if descriptor == manifest['snapshot'] and pack.get('full') is not True:
                raise ValueError('Expected full railway snapshot')
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                current = self._sequence(db)
                schema = db.execute("SELECT value FROM meta WHERE key='feed_schema'").fetchone()
                upgrading = not schema or schema[0] != '2'
                if upgrading:
                    if pack.get('full') is not True:
                        raise ValueError('Railway upgrade requires full snapshot')
                    current = 0
                if current >= pack['sequence']:
                    continue
                if current != pack['sequence'] - 1 and not pack.get('full'):
                    raise ValueError('Railway incremental sequence gap')
                self._apply_v2(db, pack)
                if upgrading:
                    db.execute("DELETE FROM meta WHERE key IN ('station_projection_schema', 'station_projection_sequence')")
                db.execute("INSERT OR REPLACE INTO meta VALUES ('feed_schema', '2')")
                db.execute("INSERT OR REPLACE INTO meta VALUES ('sequence', ?)", (str(pack['sequence']),))
                db.execute("INSERT OR REPLACE INTO meta VALUES ('metadata', ?)", (json.dumps(manifest.get('metadata', {})),))
        return self.status()

    @classmethod
    def _apply_v2(cls, db, pack):
        for value in pack['stations']:
            cls._upsert(db, 'station:' + value['telecode'], value)
        for row in pack.get('station_dates', []):
            cls._apply_station_dates(db, row)
        for row in pack['train_versions']:
            value, code = row['value'], row['code']
            if not code or not value['h'] or not isinstance(value['s'], list):
                raise ValueError('Invalid train version')
            # Protocol contents are immutable; dates belong to observation rows.
            content = {k: v for k, v in value.items() if k not in ('dates', 'fd', 'ld', 'observed_at')}
            old = db.execute('SELECT body FROM train_version WHERE code=? AND hash=?', (code, value['h'])).fetchone()
            if old:
                previous = {k: v for k, v in json.loads(old[0]).items() if k not in ('dates', 'fd', 'ld', 'observed_at')}
                if previous != content:
                    raise ValueError('Train version content changed')
            db.execute('INSERT OR REPLACE INTO train_version VALUES (?, ?, ?)',
                       (code, value['h'], json.dumps(content, ensure_ascii=False)))
        for row in pack['observations']:
            code, fingerprint = row['code'], row['hash']
            if not row['dates'] or not db.execute('SELECT 1 FROM train_version WHERE code=? AND hash=?', (code, fingerprint)).fetchone():
                raise ValueError('Observation references missing train version or dates')
            for day in row['dates']:
                date.fromisoformat(day)
                db.execute('INSERT OR IGNORE INTO observation VALUES (?, ?, ?)', (code, day, fingerprint))

    @classmethod
    def _apply_station_dates(cls, db, row):
        """Apply only dates to an existing station; a bad patch rolls back its pack."""
        code = row.get('telecode')
        if not isinstance(code, str) or not re.fullmatch(r'[A-Z]{3}', code):
            raise ValueError('Invalid station date identity')
        existing = db.execute('SELECT body FROM entity WHERE key=?', ('station:' + code,)).fetchone()
        if not existing:
            raise ValueError('Station dates reference missing station')
        value = json.loads(existing[0])
        names, versions = value['names'], value.get('versions', [])
        if (not isinstance(row.get('name_last'), list) or not isinstance(row.get('version_last'), list)
                or len(row['name_last']) != len(names) or len(row['version_last']) != len(versions)):
            raise ValueError('Station date shape mismatch')
        def checked(day, previous=None, first=None):
            if not isinstance(day, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day):
                raise ValueError('Invalid station date')
            date.fromisoformat(day)
            if (previous and day < previous) or (first and day < first):
                raise ValueError('Station date rollback refused')
            return day
        value['last_seen'] = checked(row.get('last_seen'), value.get('last_seen'), value.get('first_seen'))
        for epochs, dates in ((names, row['name_last']), (versions, row['version_last'])):
            for epoch, day in zip(epochs, dates):
                epoch['last'] = checked(day, epoch.get('last'), epoch.get('first'))
                if day > value['last_seen']:
                    raise ValueError('Station observation exceeds last seen date')
        cls._upsert(db, 'station:' + code, value)

    @staticmethod
    def _upsert(db, key, value):
        kind, code = key.split(':', 1)
        if kind == 'station':
            if value['telecode'] != code or not value['names']:
                raise ValueError('Invalid station identity')
            for epoch in value['names']:
                db.execute('INSERT OR IGNORE INTO station_name VALUES (?, ?)', (epoch['name'], code))
        elif kind == 'train':
            if value['code'] != code:
                raise ValueError('Invalid train identity')
            for version in value['versions']:
                days = version.get('dates') or sorted(set([version['fd'], version['ld']]))
                for day in days:
                    date.fromisoformat(day)
                    db.execute('INSERT OR IGNORE INTO observation VALUES (?, ?, ?)', (code, day, version['h']))
                db.execute('INSERT OR REPLACE INTO train_version VALUES (?, ?, ?)',
                           (code, version['h'], json.dumps(version, ensure_ascii=False)))
        else:
            raise ValueError('Unknown railway entity kind')
        db.execute('INSERT OR REPLACE INTO entity VALUES (?, ?)', (key, json.dumps(value, ensure_ascii=False)))

    def stations(self, name_or_code):
        name_or_code = name_or_code.strip()
        cache = self._read_cache['stations'] if self._read_cache is not None else None
        if cache is not None and name_or_code in cache:
            return cache[name_or_code]
        with self._read_connect() as db:
            rows = db.execute('''SELECT body FROM entity WHERE key=? OR key IN
                (SELECT 'station:' || code FROM station_name WHERE name=?) ORDER BY key''',
                ('station:' + name_or_code, name_or_code)).fetchall()
            if not rows and name_or_code.endswith('站'):
                result = self.stations(name_or_code[:-1])
            else:
                result = [json.loads(row[0]) for row in rows]
        if cache is not None:
            cache[name_or_code] = result
        return result

    def _station(self, name_or_code):
        rows = self.stations(name_or_code)
        return rows[0] if len(rows) == 1 else None

    def distance(self, first, second, day=None):
        cache = self._read_cache['distance'] if self._read_cache is not None else None
        cache_key = (first, second, day)
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        st_first = self._station(first)
        st_second = self._station(second)
        single_epoch = (
            len((st_first or {}).get('versions') or ()) <= 1
            and len((st_second or {}).get('versions') or ()) <= 1
        )
        invariant_key = (first, second, None) if single_epoch else None
        if cache is not None and invariant_key is not None and invariant_key in cache:
            result = cache[invariant_key]
            cache[cache_key] = result
            return result
        from railway.coordinates import valid_coordinates
        def coord(station):
            if not station:
                return None
            versions = station.get('versions') or []
            if not versions:
                return self.local_coordinates(station['telecode'])
            if len(versions) == 1:
                selected = versions[0]
            elif day:
                selected = min(versions, key=lambda v: (min(abs((date.fromisoformat(day)-date.fromisoformat(v[k])).days) for k in ('first','last')), v['first']))
            else:
                selected = versions[-1]
            gps = selected['data'].get('gps') or {}
            return valid_coordinates(gps.get('latitude'), gps.get('longitude', gps.get('longitute'))) or self.local_coordinates(station['telecode'])
        a, b = coord(st_first) or self.local_coordinates(first), coord(st_second) or self.local_coordinates(second)
        if a is None or b is None:
            result = None
        else:
            lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
            h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lng2-lng1)/2)**2
            result = round(2*6371.0088*math.asin(math.sqrt(min(1,max(0,h))))*1.2, 1)
        if cache is not None:
            cache[cache_key] = result
            if invariant_key is not None:
                cache[invariant_key] = result
        return result

    def resolve(self, train_code, day, departure=None, arrival=None):
        day = date.fromisoformat(str(day)[:10]).isoformat()
        code = train_code.strip().upper()
        resolve_cache = self._read_cache['resolve'] if self._read_cache is not None else None
        resolve_key = (code, day, departure, arrival)
        if resolve_cache is not None and resolve_key in resolve_cache:
            return resolve_cache[resolve_key]
        proc_key = None
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            seq = self._read_cache['sequence'] if self._read_cache is not None else None
            if seq is not None:
                proc_key = (str(self.file), seq, code, day, departure, arrival)
                now_mono = time.monotonic()
                with _PROCESS_CACHE_LOCK:
                    entry = _PROCESS_RESOLVE_CACHE.get(proc_key)
                if entry is not None and entry[0] > now_mono:
                    cached = entry[1]
                    if resolve_cache is not None:
                        resolve_cache[resolve_key] = cached
                    return cached
        detailed_cache = self._read_cache['detailed'] if self._read_cache is not None else None
        with self._read_connect() as db:
            if detailed_cache is not None and code in detailed_cache:
                detailed = detailed_cache[code]
            else:
                detailed = bool(db.execute("SELECT 1 FROM train_version WHERE code=? AND json_array_length(body,'$.s')>0 LIMIT 1", (code,)).fetchone())
                if detailed_cache is not None:
                    detailed_cache[code] = detailed
            # Nearest observations on either side; never read years of repeated timetable JSON.
            detail_filter = " AND json_array_length(v.body,'$.s')>0" if detailed else ''
            rows = []
            for comparator, ordering in [('<=','DESC'), ('>','ASC')]:
                nearest_day = db.execute(f'''SELECT o.day FROM observation o JOIN train_version v
                    ON v.code=o.code AND v.hash=o.hash WHERE o.code=? AND o.day {comparator} ?
                    {detail_filter} ORDER BY o.day {ordering} LIMIT 1''', (code, day)).fetchone()
                if nearest_day:
                    rows.extend(db.execute(f'''SELECT o.day,v.body FROM observation o JOIN train_version v
                        ON v.code=o.code AND v.hash=o.hash WHERE o.code=? AND o.day=? {detail_filter}
                        ORDER BY o.hash''', (code, nearest_day[0])).fetchall())
            rows.sort(key=lambda r:(abs((date.fromisoformat(r['day'])-date.fromisoformat(day)).days), -date.fromisoformat(r['day']).toordinal()))
        # Select date first; endpoints may disambiguate multiple versions on the SAME nearest date.
        chosen = None
        if rows:
            nearest = abs((date.fromisoformat(rows[0]['day'])-date.fromisoformat(day)).days)
            candidates = [r for r in rows if abs((date.fromisoformat(r['day'])-date.fromisoformat(day)).days) == nearest]
            chosen = candidates[0]
            for candidate in candidates:
                version = json.loads(candidate['body'])
                if self._slice(version['s'], departure, arrival) is not None:
                    chosen = candidate
                    break
        if chosen:
            version = json.loads(chosen['body'])
            if not version['s']:
                departure = departure or version['f']
                arrival = arrival or version['t']
            stops = self._slice(version['s'], departure, arrival)
            if stops is not None:
                result = self._result(code, day, stops, version['no'], 'exact' if chosen['day']==day else 'nearest', chosen['day'])
                result['version'] = version['h']
                if resolve_cache is not None:
                    resolve_cache[resolve_key] = result
                if proc_key is not None:
                    now_mono = time.monotonic()
                    with _PROCESS_CACHE_LOCK:
                        if len(_PROCESS_RESOLVE_CACHE) >= _PROCESS_RESOLVE_MAX:
                            _PROCESS_RESOLVE_CACHE.clear()
                        _PROCESS_RESOLVE_CACHE[proc_key] = (now_mono + _PROCESS_RESOLVE_TTL_SECONDS, result)
                    try:
                        from app.core.read_cache import touch_cache_activity
                        touch_cache_activity()
                    except Exception:
                        pass
                return result
        stops = [{'n':n, 'c':(self._station(n) or {}).get('telecode',''), 'a':None,'d':None,'dd':0}
                 for n in (departure, arrival) if n]
        result = self._result(code, day, stops, None, 'endpoints', None)
        result['duration_minutes'] = None
        result['stops'] = []
        if resolve_cache is not None:
            resolve_cache[resolve_key] = result
        if proc_key is not None:
            now_mono = time.monotonic()
            with _PROCESS_CACHE_LOCK:
                if len(_PROCESS_RESOLVE_CACHE) >= _PROCESS_RESOLVE_MAX:
                    _PROCESS_RESOLVE_CACHE.clear()
                _PROCESS_RESOLVE_CACHE[proc_key] = (now_mono + _PROCESS_RESOLVE_TTL_SECONDS, result)
            try:
                from app.core.read_cache import touch_cache_activity
                touch_cache_activity()
            except Exception:
                pass
        return result

    def _slice(self, stops, departure, arrival):
        if not stops:
            return None
        def match(stop, name):
            name = name.strip()
            if stop['n'] == name or stop.get('c') == name or stop['n'] == name.removesuffix('站'):
                return True
            station = self._station(name)
            return bool(station and station['telecode'] == stop.get('c'))
        if not departure and not arrival:
            return stops
        for i, stop in enumerate(stops):
            if departure and not match(stop, departure):
                continue
            for j in range(i+1,len(stops)):
                if not arrival or match(stops[j], arrival):
                    return stops[i:j+1]
        return None

    def _result(self, code, day, stops, no, match, matched_date):
        total = 0.0 if len(stops)>1 else None
        cumulative = [0.0] if stops else []
        for a,b in zip(stops,stops[1:]):
            segment = self.distance(a.get('c') or a['n'], b.get('c') or b['n'], matched_date or day)
            total = round(total+segment,1) if segment is not None and total is not None else None
            cumulative.append(total)
        duration = None
        if len(stops)>1 and stops[0].get('d') and stops[-1].get('a'):
            def minutes(t):
                h,m = map(int,t.split(':')[:2]); return h*60+m
            # Raw running_time gives unambiguous elapsed minutes even for departures just after midnight.
            def running(stop):
                raw = stop.get('raw') or {}
                t = raw.get('running_time', '')
                return minutes(t) if re.fullmatch(r'\d+:\d{2}',t) else None
            start, end = running(stops[0]), running(stops[-1])
            if start is not None and end is not None:
                dwell = (minutes(stops[0]['d'])-minutes(stops[0]['a'])) % 1440 if stops[0].get('a') else 0
                duration = end-start-dwell
            else:
                departure_day = stops[0]['dd'] + (1 if stops[0].get('a') and minutes(stops[0]['d']) < minutes(stops[0]['a']) else 0)
                duration = (stops[-1]['dd']-departure_day)*1440+minutes(stops[-1]['a'])-minutes(stops[0]['d'])
            if duration<0:
                duration=None
        return {'train_code':code,'query_date':day,'matched_date':matched_date,'match':match,'train_no':no,
                'departure_station':stops[0]['n'] if stops else None,'arrival_station':stops[-1]['n'] if stops else None,
                'distance_km':total,'distance_source':'gps-haversine-x1.2' if total is not None else None,
                'duration_minutes':duration,'stops':[dict(s, accumulated_mileage=cumulative[i]) for i,s in enumerate(stops)]}


def read_feed(base_url=None):
    base_url = base_url or os.getenv('RAILWAY_HISTORY_FEED_URL') or DEFAULT_FEED
    if not base_url.startswith('https://'):
        raise ValueError('Railway feed requires HTTPS')
    base_url = base_url.rstrip('/')+'/'
    snapshot_file = snapshot_url = None
    def download(file):
        url = snapshot_url if file == snapshot_file else base_url + file
        sources = github_url_candidates(url)
        errors = []
        # Two bounded passes across all mirrors and the origin. Keep size and
        # manifest/pack validation downstream of transport retries.
        for round_number in range(2):
            if round_number:
                import time
                time.sleep(0.5 * (2 ** (round_number - 1)))
            for source in sources:
                try:
                    with urlopen(source, timeout=30) as response:
                        value = response.read(MAX_PACK_BYTES + 1)
                    if len(value) > MAX_PACK_BYTES:
                        raise ValueError('Railway download too large')
                    return value
                except Exception as error:
                    errors.append(f'{source}: {error}')
        raise OSError('Railway feed download failed after retries: ' + '; '.join(errors))
    manifest=json.loads(download('manifest.json'))
    snapshot = manifest['snapshot']
    snapshot_url = release_snapshot_url(snapshot)
    if snapshot_url:
        snapshot_file = snapshot['file']
    return manifest, download


def fetch_feed(base_url=None, cache=None):
    manifest, download = read_feed(base_url)
    return (cache or HistoryCache()).sync(manifest, download)
