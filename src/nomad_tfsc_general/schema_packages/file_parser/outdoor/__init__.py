"""Outdoor monitoring files, recognized and read per location (outdoor site).

Each site writes its own combination of files, e.g. a weather station file, one file
per device, or one file for everything. One module `location_<code>.py` per site
knows its files: adding a site is adding such a module, which registers itself
(`LOCATIONS`). `location_template.py` describes the interface and is the model for new
sites. A site's details (name, coordinates, time zone, ISOS standard) are not kept in
code but in its site entry, `TFSC_General_OutdoorSite`, made in the ELN.

No NOMAD imports here or in the modules, so that readers stay simple to test.
"""

import importlib
import pkgutil
from types import ModuleType
from zoneinfo import ZoneInfo

from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import (
    OutdoorFileData,
    check,
)


def _location_modules() -> tuple[ModuleType, ...]:
    """Every `location_<code>` module of this package, the template last (it is asked
    last when recognizing files)."""
    names = sorted(info.name for info in pkgutil.iter_modules(__path__) if info.name.startswith('location_'))
    names.sort(key=lambda name: name == 'location_template')
    return tuple(importlib.import_module(f'{__name__}.{name}') for name in names)


#: The location modules that are asked, in order.
LOCATIONS: tuple[ModuleType, ...] = _location_modules()

#: The time zone files are read in where neither the site entry nor the location module
#: gives one.
UTC = ZoneInfo('UTC')


def valid_zone(name: str | None) -> ZoneInfo | None:
    """The time zone of the IANA name `name`, e.g. `Europe/Helsinki`; `None` if there is
    none of that name."""
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except Exception:
        return None


def default_zone(module: ModuleType | None) -> ZoneInfo:
    """The location module's default time zone, or UTC. Real sites keep theirs in their
    site entry; only the made-up template has a default here."""
    return getattr(module, 'TIME_ZONE', None) or UTC


def module_site(module: ModuleType | None) -> dict:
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
