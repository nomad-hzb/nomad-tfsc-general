"""Outdoor monitoring files, recognized and read per location (outdoor site).

Each site writes its own combination of files, e.g. a weather station file, one file
per device, or one file for everything. One module `location_<code>.py` per site
knows its files; `location_template.py` describes the interface and is the model for
new sites. `LOCATIONS` lists the modules that are asked, in order.
"""

from types import ModuleType
from zoneinfo import ZoneInfo

from nomad_tfsc_general.schema_packages.file_parser.outdoor import location_2, location_template
from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import (
    OutdoorFileData,
    check,
)

LOCATIONS: tuple[ModuleType, ...] = (location_2, location_template)

#: The time zone files are read in where neither the site entry nor the location module
#: gives one.
UTC = ZoneInfo('UTC')


def default_zone(module: ModuleType | None):
    """The location module's default time zone, or UTC. Real sites keep theirs in their
    site entry (`TFSC_General_OutdoorSite`); only made-up sites have defaults here."""
    return getattr(module, 'TIME_ZONE', None) or UTC


def site_defaults_of(module: ModuleType | None) -> dict:
    """The location module's defaults of a site entry (`SITE`), or none."""
    return dict(getattr(module, 'SITE', None) or {})


def location(code: str | None) -> ModuleType | None:
    """The location module of `code`, or `None`."""
    return next((module for module in LOCATIONS if module.LOCATION == code), None)


def _in_folder(path: str, code: str) -> bool:
    folders = path.replace('\\', '/').split('/')[:-1]
    return code.lower() in (folder.lower() for folder in folders)


def recognize(path: str, head: str | None) -> tuple[ModuleType, str] | None:
    """The location module and the kind of the file at `path`, from its name and its
    first bytes `head`; `None` if no location knows it. A location whose folder the
    file is in is asked first. A module that raises counts as not recognizing."""
    ordered = sorted(LOCATIONS, key=lambda module: not _in_folder(path, module.LOCATION))
    for module in ordered:
        try:
            kind = module.recognize(path, head)
        except Exception:
            kind = None
        if kind:
            return module, kind
    return None


def read(path: str, content: bytes, zone=None) -> OutdoorFileData | None:
    """Everything in the file at `path` with `content`, checked, with local times read in
    `zone` (default: the location module's, else UTC); `None` if no location recognizes
    it. Raises where the location's reader or the check fails."""
    found = recognize(path, content[:12000].decode('utf-8', errors='replace'))
    if found is None:
        return None
    module, kind = found
    data = module.read(kind, content, path, zone)
    check(data)
    return data
