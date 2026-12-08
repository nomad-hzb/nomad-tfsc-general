"""The data of the dashboard: who is logged in, which outdoor tests they may see, and
the tests' data.

Access is checked by NOMAD's search: only tests that the search returns for the user
are read. The archives are read in NOMAD's process, section by section, and cached by
entry and processing time, so a weekly reprocessed test is read again and nothing else.
"""

import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache

#: The entry type the dashboard shows.
TEST_TYPE = 'TFSC_General_OutdoorStabilityTest'
#: At most this many tests are listed.
MAX_TESTS = 1000


@dataclass(frozen=True)
class TestRef:
    """A test the user may see, as the search returns it."""

    entry_id: str
    upload_id: str
    #: When it was last processed: part of the cache key.
    processed: str
    name: str


@dataclass
class TestData:
    """What the dashboard draws of one test."""

    ref: TestRef
    summary: dict = field(default_factory=dict)
    environment: object = None
    tracking: object = None
    jv_parameters: object = None
    daily: object = None
    start: datetime | None = None
    #: cm²: the device's area, for the energy of filtered data.
    area: float | None = None
    #: How the device is loaded, e.g. `MPP`.
    load: str | None = None

    @property
    def sample_id(self) -> str:
        return self.summary.get('sample_id') or self.ref.name

    @property
    def location_code(self) -> str | None:
        return self.summary.get('location_code')

    @property
    def site_name(self) -> str:
        return self.summary.get('site_name') or self.location_code or ''

    @property
    def label(self) -> str:
        """How the test is named in legends: sample and site."""
        return f'{self.sample_id} ({self.site_name})' if self.site_name else self.sample_id


def current_user_id() -> str | None:
    """The NOMAD user of the current request, from the GUI's `Authorization` cookie;
    `None` for a visitor who is not logged in."""
    from flask import request
    from nomad.auth.tokens import get_user_from_keycloak_token

    cookie = request.cookies.get('Authorization')
    if not cookie:
        return None
    token = urllib.parse.unquote(cookie).removeprefix('Bearer ')
    try:
        result = get_user_from_keycloak_token(token)
    except Exception:
        return None
    return result.user.user_id if result is not None else None


@lru_cache(maxsize=1)
def gui_base() -> str:
    """The address of NOMAD's new GUI (as in nomad-ready-pv's `files_app_url`)."""
    from nomad.config import config

    try:
        gui_v2 = config.get_plugin_entry_point('nomad_gui.apis:gui_api')
        return config.services.base_url(True) + gui_v2.get_public_base_path()
    except Exception:
        return config.gui_url('v2')


def entry_url(upload_id: str, entry_id: str) -> str:
    """The page of an entry in the new GUI (nomad-gui 2.0.1 routes an entry below its
    upload, which it calls a project: `/projects/<upload>/entries/<entry>`)."""
    return f'{gui_base().rstrip("/")}/projects/{upload_id}/entries/{entry_id}'


def visible_tests(user_id: str) -> list[TestRef]:
    """The outdoor tests the user may see: own, shared and published."""
    from nomad.search import MetadataPagination, search

    result = search(
        owner='visible',
        user_id=user_id,
        query={'entry_type': TEST_TYPE},
        pagination=MetadataPagination(page_size=MAX_TESTS),
    )
    return [
        TestRef(
            entry_id=hit['entry_id'],
            upload_id=hit['upload_id'],
            processed=str(hit.get('complete_time') or hit.get('last_processing_time') or ''),
            name=hit.get('entry_name') or hit['entry_id'],
        )
        for hit in result.data
    ]


def summary_of(ref: TestRef) -> dict:
    """The test's summary (`OutdoorSummary` as a dict, in its units), cached."""
    return dict(_summary(ref))


def test_data(ref: TestRef) -> TestData:
    """Everything the dashboard draws of the test, cached."""
    return _test_data(ref)


@lru_cache(maxsize=1024)
def _summary(ref: TestRef) -> tuple:
    parts = _read(ref, ['summary', 'device/area'])
    data = dict(parts['summary'] or {})
    data.setdefault('area', parts['device/area'])  # tests processed before the summary had it
    return tuple(data.items())


@lru_cache(maxsize=64)
def _test_data(ref: TestRef) -> TestData:
    from nomad_tfsc_general.schema_packages.outdoor_package import (
        OutdoorDaily,
        OutdoorDevice,
        OutdoorEnvironment,
        series_of,
    )

    parts = _read(ref, ['summary', 'device', 'environment', 'daily', 'datetime'])
    device = _section(OutdoorDevice, parts['device'])
    data = TestData(ref=ref, summary=dict(parts['summary'] or {}))
    data.environment = series_of(_section(OutdoorEnvironment, parts['environment']))
    data.daily = series_of(_section(OutdoorDaily, parts['daily']))
    if device is not None:
        data.tracking = series_of(device.tracking)
        data.jv_parameters = series_of(device.jv_parameters)
        data.area = device.area.to('cm^2').magnitude if device.area is not None else None
        data.load = device.tracking.load if device.tracking is not None else None
    data.start = _datetime(parts['datetime'])
    return data


def _read(ref: TestRef, keys: list[str]) -> dict:
    """The parts `keys` of the test's `data`, as JSON, in one read of the archive;
    `None` for a part it has not. A key may be a path, e.g. `device/area`. Only these
    parts are read from disk."""
    from nomad.archive import to_json
    from nomad.files import UploadFiles

    parts = {}
    with UploadFiles.get(ref.upload_id).read_archive(ref.entry_id) as reader:
        data = reader[ref.entry_id]['data']
        for key in keys:
            value = data
            for name in key.split('/'):
                value = value[name] if hasattr(value, 'keys') and name in value else None
            parts[key] = to_json(value) if hasattr(value, 'keys') else value
    return parts


def _section(section_def, value):
    return section_def.m_from_dict(value) if value else None


def _datetime(value) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
