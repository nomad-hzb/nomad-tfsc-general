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

File names (user, 2026-12-03): `[<NOMAD id>.]Ch<NN>_<sample>[_<word>]_Lifetime_<YYYYMMDD>_<HHMMSS>.txt`.
`Ch<NN>` is the setup's measurement channel the device is connected to (stored as the
device's `channel`). The sample is taken in this order:

1. `<NOMAD id>.<rest>`: the NOMAD id before the first dot, as for the other TFSC files.
   It names the sample entry where the logger's name is older than the lab's naming,
   e.g. `PERS_VTT_250_J_1_C-1.Ch04_Jun26_Mar25-Rp-54H_outdoor_Lifetime_…` ->
   `PERS_VTT_250_J_1_C-1`.
2. Everything between the channel and the logger's word before `_Lifetime` (`outdoor`,
   `test3`: letters and digits only, no `-`; it may be missing). The user puts the
   mounting date in front of the module's name, so that a module mounted again is a new
   test, e.g. `Ch04_Jun26_Mar25-Rp-54H_outdoor_Lifetime_20260813_132504.txt` ->
   `Jun26_Mar25-Rp-54H`. Without the logger's word, a last `_` part without `-` would be
   taken for that word.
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

# No site information here (user, 2026-12-03): the site's name, coordinates, time zone
# and ISOS standard live in its site entry (`TFSC_General_OutdoorSite`), created in the
# ELN with the location code LOCATION_2. Without one, files are read as UTC.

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
    zone = zone or ZoneInfo('UTC')  # the site entry's zone is passed in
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
            channel=channel(path),
            logger_name=logger_name(path),
            jv_parameters=jv,
            area=float(np.nanmedian(area)) / 100 if area is not None else None,  # mm² -> cm²
        )
    )
    return data


#: `Ch04_Jun26_Mar25-PE-33G_outdoor_Lifetime_20260813_132504`: the channel, then the
#: sample up to the logger's word (letters and digits, may be missing) before `_Lifetime`.
FILE_NAME = re.compile(r'^(?P<channel>Ch\d+)_(?P<sample>.+?)(?:_[A-Za-z0-9]+)?_Lifetime_\d{8}_\d{6}$')
#: The channel at the start of the logger's name.
CHANNEL = re.compile(r'^(?P<channel>Ch\d+)_')


def _stem(path: str) -> str:
    name = os.path.basename(path)
    return name[: -len('.txt')] if name.lower().endswith('.txt') else name


def _logger_part(path: str) -> str:
    """The name the logger wrote: the file name without a NOMAD id in front."""
    return _stem(path).split('.')[-1]


def channel(path: str) -> str | None:
    """The measurement channel of a lifetime file, e.g. `Ch04`, from its name."""
    match = CHANNEL.search(_logger_part(path))
    return match.group('channel') if match else None


def logger_name(path: str) -> str | None:
    """The module's name in the logger's part of the file name, e.g.
    `Jun26_Mar25-Rp-54H`, also when a NOMAD id is put in front; `None` for other names."""
    match = FILE_NAME.search(_logger_part(path))
    return match.group('sample') if match else None


def sample_id(path: str) -> str:
    """The sample of a lifetime file, from its name (see the module's docstring)."""
    stem = _stem(path)
    if '.' in stem:  # a NOMAD id given before the name, which wins
        return stem.split('.')[0]
    name = logger_name(path)
    if name:
        return name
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
