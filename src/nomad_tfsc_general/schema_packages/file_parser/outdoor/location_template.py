"""A made-up outdoor site, the model for every real location module.

Copy this file to `location_<code>.py` for a new site, fill in the constants and
write `recognize` and `read` for its files, then add the module to `LOCATIONS` in
`__init__.py`. Try it on real files with

    python -m nomad_tfsc_general.schema_packages.file_parser.outdoor <files>

A location module has no NOMAD imports. It provides:

- `LOCATION`: short code of the site, also the name of its folder in an upload.
- `SITE`: defaults of the site's entry (`TFSC_General_OutdoorSite`): `name`,
  `latitude`, `longitude`, `altitude`, `tilt`, `azimuth`, all optional but `name`.
  They fill a new site entry and its empty fields; the entry, editable in the ELN, wins.
- `TIME_ZONE`: where the logger's clock runs, for times written without zone: the
  default of the site entry's `time_zone`, which wins. `read` gets the site entry's
  zone as `zone`.
- `DEFAULT_STANDARD`: the ISOS outdoor protocol the site's tests follow (`ISOS-O-1`,
  `ISOS-O-2` or `ISOS-O-3`), with its choices in parentheses where any, e.g.
  `ISOS-O-2 (MPP)`, or `None`; the default of the site entry's `default_standard`
  (a dropdown) and `default_variant`.
- `recognize(path, head) -> kind | None`: the kind of file at `path` from its name
  and its first bytes `head` (text, `None` for a binary file); `None` if it is no
  file of this site. Must be fast and must never raise.
- `read(kind, content, path, zone=None) -> OutdoorFileData`: everything in the file,
  with values in the units of `common.py` and times in `zone` (default `TIME_ZONE`).

The three kinds of this site show the usual combinations: one file for the weather
station, one file per device, and one file for the weather and all devices together.
A fourth kind holds the figures of merit of periodic J–V scans. Every file starts
with the line `# TFSC outdoor template: <kind>`.
"""

import io
import re
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import (
    DeviceData,
    OutdoorFileData,
    decode,
    series_from_times,
)

LOCATION = 'TEMPLATE'

SITE = {
    'name': 'Template test site',
    'latitude': 52.43,  # degrees north
    'longitude': 13.53,  # degrees east
    'altitude': 40.0,  # m
    'tilt': 35.0,  # degrees from horizontal
    'azimuth': 180.0,  # degrees from north, 180 = south
}

TIME_ZONE = ZoneInfo('Europe/Berlin')

DEFAULT_STANDARD = 'ISOS-O-3'

KINDS = ('weather', 'device', 'jv parameters', 'combined')

#: The first line of each file, with its kind and, for a device's file, its sample.
FIRST_LINE = re.compile(rf'^# TFSC outdoor template: (?P<kind>{"|".join(KINDS)})(?:\s+(?P<sample>\S+))?\s*$')

#: Columns of the weather station -> environment channels.
WEATHER_COLUMNS = {
    'poa_irradiance_W_m2': 'irradiance',
    'ambient_temperature_C': 'ambient_temperature',
    'relative_humidity_percent': 'relative_humidity',
    'wind_speed_m_s': 'wind_speed',
}

#: Columns of a device's tracking -> tracking channels.
DEVICE_COLUMNS = {
    'voltage_V': 'voltage',
    'current_density_mA_cm2': 'current_density',
    'module_temperature_C': 'module_temperature',
}

#: Columns of the J–V parameter file -> J–V parameter channels.
JV_COLUMNS = {
    'Voc_V': 'open_circuit_voltage',
    'Jsc_mA_cm2': 'short_circuit_current_density',
    'FF_percent': 'fill_factor',
    'PCE_percent': 'efficiency',
}


def recognize(path: str, head: str | None) -> str | None:
    if not head or not head.strip() or not path.lower().endswith('.csv'):
        return None
    match = FIRST_LINE.match(head.splitlines()[0])
    return match.group('kind') if match else None


def read(kind: str, content: bytes, path: str, zone=None) -> OutdoorFileData:
    zone = zone or TIME_ZONE
    text = decode(content)
    lines = text.splitlines()
    header = FIRST_LINE.match(lines[0])
    sample = header.group('sample') if header else None
    # `# key: value` lines after the first one
    meta = {}
    for line in lines[1:]:
        if not line.startswith('#'):
            break
        key, _, value = line[1:].partition(':')
        meta[key.strip()] = value.strip()
    table = pd.read_csv(io.StringIO(text), comment='#')
    data = OutdoorFileData(location=LOCATION, kind=kind)

    if kind == 'weather':
        data.environment = _series(table, WEATHER_COLUMNS, zone)
    elif kind == 'device':
        data.devices.append(_device(sample, table, DEVICE_COLUMNS, meta.get('load'), zone))
    elif kind == 'jv parameters':
        series = _series(table, JV_COLUMNS, zone, labels={'direction': 'scan_direction'})
        data.devices.append(DeviceData(sample_id=sample, jv_parameters=series))
    elif kind == 'combined':
        data.environment = _series(table, WEATHER_COLUMNS, zone)
        # device columns are written `<sample> <column>`
        samples = sorted({c.split(' ')[0] for c in table.columns if ' ' in c})
        for each in samples:
            columns = {f'{each} {column}': name for column, name in DEVICE_COLUMNS.items()}
            data.devices.append(_device(each, table, columns, meta.get('load'), zone))
    return data


def _series(table, columns: dict, zone, labels: dict | None = None):
    channels = {name: table[column] for column, name in columns.items() if column in table}
    texts = {
        name: table[column].astype(str).tolist() for column, name in (labels or {}).items() if column in table
    }
    return series_from_times(table['time'], zone, channels, texts)


def _device(sample: str, table, columns: dict, load: str | None, zone) -> DeviceData:
    tracking = _series(table, columns, zone)
    voltage = tracking.channels.get('voltage')
    current_density = tracking.channels.get('current_density')
    if voltage is not None and current_density is not None:
        # V × mA/cm² = mW/cm²
        tracking.channels['power_density'] = np.asarray(voltage * current_density)
    return DeviceData(sample_id=sample, tracking=tracking, load=load)
