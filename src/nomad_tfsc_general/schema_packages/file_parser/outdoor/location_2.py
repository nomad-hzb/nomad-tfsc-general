"""Location 2: the outdoor test site with periodic J–V scans of modules and a weather
station.

Its lifetime files hold, per module, one row per J–V scan under sunlight (about every
19 min in daylight), each with the figures of merit of the scan and the weather at that
moment. The first line is the column header and starts with `Time<TAB>H elapsed<TAB>`:

    Time                         YYYYMMDD_HHMMSS, local time of the site
    H elapsed                    hours since the start of the test
    ISC[A]:, JSC [mA/cm2]:       negative while the module delivers power
    Voc [V]:, Vmpp [V]:
    Pmpp [mW]:, Impp [A]:        Impp negative, like ISC
    FF:                          a fraction
    PCE [%]:                     Pmpp / (Solar intensity × area); noise in low light
    Solar Cell Area [mm2]:       the same in every row
    Corr. ISC of ref. Cell [mA]: 0 so far, not read
    Solar intensity [mW/cm2]:    pyranometer
    Tempnow, C / Airpressure, mbar / Humidity, % / Precipitation1h, mm /
    Precipitation1d, mm / Windspeed, m/s: the weather station

File names (user, 2026-12-02), and the sample taken from them, in this order:

1. `<NOMAD id>.<rest>`: the NOMAD id before the first dot, as for the other TFSC files.
   It names the sample entry where the logger's name is older than the lab's naming,
   e.g. `PERS_VTT_250_J_1_C-1.Ch04_Jun26_Mar25-Rp-54H_outdoor_Lifetime_…` ->
   `PERS_VTT_250_J_1_C-1`.
2. `<channel>_<…>_<Mon><YY>-<sample>[_<word>]_Lifetime_<YYYYMMDD>_<HHMMSS>.txt`: what
   follows the first `<Mon><YY>-` after the channel, up to the word before `_Lifetime`
   (`outdoor`, `test3`, …, or none); the sample may contain `-` and `_`, e.g.
   `Ch04_Jun26_Mar25-Rp-54H_outdoor_Lifetime_20260813_132504.txt` -> `Rp-54H`,
   `Ch04_Jun26_Mar25-Rp-54H_test3_Lifetime_20260629_153016.txt` -> `Rp-54H`.
3. Else the part before `_outdoor` or `_Lifetime`.

The single J–V sweeps of this site (`*.jv.txt` with a `Voltage (V)` table) are read
by `get_jv_data_location_2_outdoor` in `jv_parser.py` and stay with
`TFSCGeneralParser`; this module does not recognize them.
"""

import io
import os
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

LOCATION = 'LOCATION_2'

# Defaults of the site entry; the details can also be entered there, in the ELN.
# TODO: name, coordinates, tilt and azimuth of the site.
SITE = {'name': 'Location 2'}

# The default of the site entry's time zone, which wins; the daylight in the data fits
# central Europe in October. TODO: confirm.
TIME_ZONE = ZoneInfo('Europe/Berlin')

# The default of the site entry's standard (a dropdown there); ISOS-O-3 (user, 2026-12-02).
DEFAULT_STANDARD = 'ISOS-O-3'

#: The start of the header line of a lifetime file.
HEADER_START = 'Time\tH elapsed\t'

#: Columns that are the same in every row and say which device: read once.
AREA_COLUMN = 'Solar Cell Area [mm2]:'

#: Columns of the J–V scans -> (channel, factor to the channel's unit). Factor −1 turns
#: the negative currents of the file into delivered currents.
JV_COLUMNS = {
    'ISC[A]:': ('short_circuit_current', -1.0),
    'JSC [mA/cm2]:': ('short_circuit_current_density', -1.0),
    'Voc [V]:': ('open_circuit_voltage', 1.0),
    'Pmpp [mW]:': ('maximum_power', 1.0),
    'Vmpp [V]:': ('voltage_at_maximum_power_point', 1.0),
    'Impp [A]:': ('current_at_maximum_power_point', -1.0),
    'FF:': ('fill_factor', 100.0),
    'PCE [%]:': ('efficiency', 1.0),
    'Solar intensity [mW/cm2]:': ('irradiance', 10.0),
}

#: Columns of the weather station -> (channel, factor).
WEATHER_COLUMNS = {
    'Solar intensity [mW/cm2]:': ('irradiance', 10.0),
    'Tempnow, C': ('ambient_temperature', 1.0),
    'Airpressure, mbar': ('air_pressure', 1.0),
    'Humidity, %': ('relative_humidity', 1.0),
    'Precipitation1h, mm': ('precipitation_last_hour', 1.0),
    'Precipitation1d, mm': ('precipitation_last_day', 1.0),
    'Windspeed, m/s': ('wind_speed', 1.0),
}


def recognize(path: str, head: str | None) -> str | None:
    if not head or not head.startswith(HEADER_START):
        return None
    first = head.splitlines()[0]
    if 'Solar intensity [mW/cm2]:' in first and 'PCE [%]:' in first:
        return 'lifetime'
    return None


def read(kind: str, content: bytes, path: str, zone=None) -> OutdoorFileData:
    zone = zone or TIME_ZONE
    table = pd.read_csv(io.StringIO(decode(content)), sep='\t')
    table.columns = [column.strip() for column in table.columns]
    times = pd.to_datetime(table['Time'].astype(str).str.strip(), format='%Y%m%d_%H%M%S')
    data = OutdoorFileData(location=LOCATION, kind=kind)
    data.environment = series_from_times(times, zone, _channels(table, WEATHER_COLUMNS))
    jv = series_from_times(times, zone, _channels(table, JV_COLUMNS))
    area = pd.to_numeric(table.get(AREA_COLUMN), errors='coerce') if AREA_COLUMN in table else None
    data.devices.append(
        DeviceData(
            sample_id=sample_id(path),
            jv_parameters=jv,
            area=float(np.nanmedian(area)) / 100 if area is not None else None,  # mm² -> cm²
        )
    )
    return data


#: `Ch04_Jun26_Mar25-PE-33G_outdoor_Lifetime_20260813_132504`: the sample after the
#: channel, one more part and `<Mon><YY>-`, up to the one word (any, or none) before
#: `_Lifetime`.
FILE_NAME = re.compile(r'^Ch\d+_[^_]+_[A-Za-z]{3}\d{2}-(?P<sample>.+?)(?:_[^_]+)?_Lifetime_\d{8}_\d{6}$')


def sample_id(path: str) -> str:
    """The sample of a lifetime file, from its name (see the module's docstring)."""
    name = os.path.basename(path)
    stem = name[: -len('.txt')] if name.lower().endswith('.txt') else name
    if '.' in stem:  # a NOMAD id given before the name, which wins
        return stem.split('.')[0]
    match = FILE_NAME.search(stem)
    if match:
        return match.group('sample')
    for marker in ('_outdoor', '_Lifetime'):
        if marker in stem:
            return stem.split(marker)[0]
    return stem


def _channels(table, columns: dict) -> dict:
    return {
        channel: pd.to_numeric(table[column], errors='coerce').to_numpy(dtype=np.float64) * factor
        for column, (channel, factor) in columns.items()
        if column in table
    }
