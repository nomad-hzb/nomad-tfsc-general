"""The outdoor stability workflow of TFSC: entries for the outdoor sites, their
monitoring files and the outdoor test of each device.

- `TFSC_General_OutdoorSite`: one entry per outdoor site, with its details, editable
  in the ELN; referenced by the other two.
- `TFSC_General_OutdoorFile`: one entry per data file of an outdoor site, with
  whatever the file holds: the site's environment, devices, or both.
- `TFSC_General_OutdoorStabilityTest`: one entry per device and site, created by the
  parser; it combines all files of its device and the site's environment in the
  upload, applies an ISOS protocol (`AppliedStandard` of nomad-pv-stability-standards)
  and draws the test.

Reading the files is the job of the location modules in `file_parser/outdoor/`.
"""

from typing import TYPE_CHECKING

import numpy as np
from baseclasses import BaseMeasurement
from baseclasses.solar_energy.mpp_tracking import StabilityFiguresOfMerit
from nomad.datamodel.data import ArchiveSection, EntryData
from nomad.datamodel.metainfo.annotations import (
    BrowserAdaptors,
    BrowserAnnotation,
    ELNAnnotation,
    ELNComponentEnum,
)
from nomad.datamodel.metainfo.basesections import CompositeSystemReference
from nomad.datamodel.metainfo.plot import PlotSection
from nomad.metainfo import Datetime, MEnum, MProxy, Quantity, SchemaPackage, Section, SubSection
from nomad_pv_stability_standards.schema_packages.standard import AppliedStandard, StabilityStandard

from nomad_tfsc_general.schema_packages.file_parser.outdoor import (
    LOCATIONS,
    default_zone,
    module_site,
    valid_zone,
)
from nomad_tfsc_general.schema_packages.file_parser.outdoor.analysis import DAILY_CHANNELS
from nomad_tfsc_general.schema_packages.file_parser.outdoor.combine import EFFICIENCY_IRRADIANCE_THRESHOLD
from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import (
    ENVIRONMENT_CHANNELS,
    JV_PARAMETER_CHANNELS,
    TRACKING_CHANNELS,
)

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

    from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import (
        OutdoorFileData,
        TimeSeries,
    )

m_package = SchemaPackage()

#: The folder of the upload where the parser writes the test entries.
TESTS_FOLDER = 'outdoor_tests'

#: The folder of the upload where a missing site entry is created.
SITES_FOLDER = 'outdoor_sites'

#: The outdoor protocols of the ISOS catalogue (nomad-pv-stability-standards), offered
#: as a site's default standard, with what each fixes (Khenkin et al. 2020, Table 1).
OUTDOOR_STANDARDS = {
    'ISOS-O-1': 'Outdoors; periodic J–V scans under a solar simulator. Load: MPP, OC or fixed voltage.',
    'ISOS-O-2': 'Outdoors; periodic J–V scans under sunlight. Load: MPP, OC or fixed voltage.',
    'ISOS-O-3': 'Outdoors; MPP tracking under sunlight and periodic J–V scans under a solar simulator.',
}


def eln(component: ELNComponentEnum) -> ELNAnnotation:
    return ELNAnnotation(component=component)


def channel(table: dict, name: str) -> Quantity:
    """The array quantity of a channel of `common.py`, in its unit."""
    unit, description = table[name]
    return Quantity(
        type=np.float64,
        shape=['*'],
        unit=None if unit == '%' else unit,
        description=description,
    )


class TFSC_General_OutdoorSite(EntryData):
    """
    An outdoor test site. Its files and tests reference it. Created by the outdoor
    workflow the first time files of the site are processed and no site entry of it is
    visible, with the defaults of the site's location module; edit it here. Publish it,
    or keep it in an upload shared with everyone who uploads the site's data, so that
    their uploads reference it instead of creating their own. Empty fields are filled
    from the location module's defaults on every save.
    """

    m_def = Section(
        label='Outdoor site',
        a_eln=dict(
            properties=dict(
                order=[
                    'name',
                    'location_code',
                    'latitude',
                    'longitude',
                    'altitude',
                    'tilt',
                    'azimuth',
                    'time_zone',
                    'default_standard',
                    'standard_entry',
                    'default_variant',
                    'description',
                ]
            )
        ),
    )

    name = Quantity(type=str, a_eln=eln(ELNComponentEnum.StringEditQuantity))
    location_code = Quantity(
        type=MEnum(*[module.LOCATION for module in LOCATIONS]),
        description="""
        The location module that reads the site's files; also the folder of the site's
        files in an upload.
        """,
        a_eln=eln(ELNComponentEnum.EnumEditQuantity),
    )
    latitude = Quantity(
        type=np.float64,
        unit='degree',
        description='Degrees north.',
        a_eln=eln(ELNComponentEnum.NumberEditQuantity),
    )
    longitude = Quantity(
        type=np.float64,
        unit='degree',
        description='Degrees east.',
        a_eln=eln(ELNComponentEnum.NumberEditQuantity),
    )
    altitude = Quantity(
        type=np.float64,
        unit='m',
        description='Height above sea level.',
        a_eln=eln(ELNComponentEnum.NumberEditQuantity),
    )
    tilt = Quantity(
        type=np.float64,
        unit='degree',
        description='Tilt of the devices from horizontal.',
        a_eln=eln(ELNComponentEnum.NumberEditQuantity),
    )
    azimuth = Quantity(
        type=np.float64,
        unit='degree',
        description='Direction the devices face, from north; 180° is south.',
        a_eln=eln(ELNComponentEnum.NumberEditQuantity),
    )
    default_standard = Quantity(
        type=MEnum(*OUTDOOR_STANDARDS, m_descriptions=OUTDOOR_STANDARDS),
        description="""
        The ISOS outdoor protocol the site's tests follow. A new test applies it, with
        `default_variant`. The full protocol is in the linked catalogue entry
        (`standard_entry`).
        """,
        a_eln=eln(ELNComponentEnum.EnumEditQuantity),
    )
    standard_entry = Quantity(
        type=StabilityStandard,
        description="""
        The protocol's entry in the ISOS catalogue (the published example upload "PV
        stability standards (ISOS)"), with its full conditions. Empty: filled on save
        with the catalogue entry of the `default_standard` name, where one is published,
        and then it follows that name. Linked by hand, it wins: new tests apply it, and
        where its name is ISOS-O-1, -2 or -3, `default_standard` is set to it.
        """,
        a_eln=eln(ELNComponentEnum.ReferenceEditQuantity),
    )
    standard_entry_found = Quantity(
        type=str,
        description="""
        The catalogue entry the workflow linked by the name in `default_standard`; while
        `standard_entry` holds it, the link follows that name.
        """,
    )
    default_variant = Quantity(
        type=str,
        description="""
        The choices made among the protocol's options, e.g. the load between scans for
        ISOS-O-1 and ISOS-O-2: `MPP`, `OC` or `fixed voltage`. Empty where none.
        """,
        a_eln=eln(ELNComponentEnum.StringEditQuantity),
    )
    time_zone = Quantity(
        type=str,
        description="""
        Where the site's loggers' clocks run, as an IANA name, e.g. `Europe/Berlin`,
        `Europe/Rome` or `UTC`: information about the site. The files' local times are
        read in it, so that they are stored as correct absolute times and days are the
        site's days. Plots always show the times as the files hold them, each site in
        its own local time, so a change here does not move them. Empty: the location
        module's default. After a change, reprocess the site's uploads so that the
        stored times follow it.
        """,
        a_eln=eln(ELNComponentEnum.StringEditQuantity),
    )
    description = Quantity(
        type=str,
        description='Anything else about the site: mounting, instruments, pyranometer, contacts.',
        a_eln=eln(ELNComponentEnum.RichTextEditQuantity),
    )

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """Fills empty fields from the location module where it has defaults (only
        made-up sites do), links the ISOS catalogue entry, checks the time zone and makes
        the site findable by its code (as a lab ID)."""
        from nomad.datamodel.results import ELN, Results

        from nomad_tfsc_general.schema_packages.file_parser.outdoor import location

        super().normalize(archive, logger)
        module = location(self.location_code)
        if module is None:
            return
        for key, value in site_defaults(module).items():
            quantity = self.m_def.all_quantities[key]
            if self.m_get(quantity) is None:
                self.m_set(quantity, value)
        self.link_standard(logger)
        self.time_zone = self.time_zone.strip() if self.time_zone else None
        if self.time_zone is None:
            logger.warning(
                "no time zone; enter the site's (e.g. Europe/Helsinki): its files are read as UTC",
            )
        elif valid_zone(self.time_zone) is None:
            logger.error(
                "unknown time zone; the site's files are read in the default",
                time_zone=self.time_zone,
                default=str(default_zone(module)),
            )
        if archive.metadata is not None:
            archive.metadata.entry_name = self.name or module.LOCATION
        if archive.results is None:
            archive.results = Results()
        if archive.results.eln is None:
            archive.results.eln = ELN()
        archive.results.eln.lab_ids = [module.LOCATION]

    def link_standard(self, logger: 'BoundLogger') -> None:
        """Links `standard_entry` to the catalogue entry of `default_standard` where it
        is empty, and keeps a link made that way in step with the name. A link set by
        hand wins: a different ISOS-O name replaces `default_standard`; any other name
        is kept with a warning, and tests follow the link."""
        found = self.standard_entry_found
        if self.standard_entry is not None and found and proxy_value(self.standard_entry) == found:
            if standard_name(self.standard_entry, logger) == self.default_standard:
                return
            self.standard_entry = None  # the name was changed: link that one instead
        elif self.standard_entry is not None:
            self.standard_entry_found = None  # set by hand
            name = standard_name(self.standard_entry, logger)
            if name is not None and name != self.default_standard:
                if name in OUTDOOR_STANDARDS:
                    logger.warning(
                        'the linked catalogue entry has another name: default_standard is set to it',
                        default_standard=self.default_standard,
                        standard_entry=name,
                    )
                    self.default_standard = name
                else:
                    logger.warning(
                        'the linked catalogue entry is not the default standard: new tests apply '
                        'the linked entry',
                        default_standard=self.default_standard,
                        standard_entry=name,
                    )
            return
        self.standard_entry_found = None
        if self.default_standard:
            reference = find_standard(self.default_standard, logger)
            if reference is not None:
                self.standard_entry = reference
                self.standard_entry_found = reference


class OutdoorSeries(ArchiveSection):
    """Values over time: `time` in seconds since `start_time`."""

    start_time = Quantity(type=Datetime, description='When the series starts.')
    time = Quantity(
        type=np.float64,
        shape=['*'],
        unit='s',
        description='Time since `start_time`.',
        a_display={'unit': 'hour'},
    )


class OutdoorEnvironment(OutdoorSeries):
    """The weather at the site."""

    irradiance = channel(ENVIRONMENT_CHANNELS, 'irradiance')
    global_horizontal_irradiance = channel(ENVIRONMENT_CHANNELS, 'global_horizontal_irradiance')
    ambient_temperature = channel(ENVIRONMENT_CHANNELS, 'ambient_temperature')
    module_temperature = channel(ENVIRONMENT_CHANNELS, 'module_temperature')
    relative_humidity = channel(ENVIRONMENT_CHANNELS, 'relative_humidity')
    wind_speed = channel(ENVIRONMENT_CHANNELS, 'wind_speed')
    air_pressure = channel(ENVIRONMENT_CHANNELS, 'air_pressure')
    precipitation_last_hour = channel(ENVIRONMENT_CHANNELS, 'precipitation_last_hour')
    precipitation_last_day = channel(ENVIRONMENT_CHANNELS, 'precipitation_last_day')


class OutdoorTracking(OutdoorSeries):
    """A device under load: MPP tracking or a fixed load."""

    load = Quantity(type=str, description='How the load is set, e.g. `MPP`, `OC` or `fixed voltage`.')
    voltage = channel(TRACKING_CHANNELS, 'voltage')
    current = channel(TRACKING_CHANNELS, 'current')
    current_density = channel(TRACKING_CHANNELS, 'current_density')
    power = channel(TRACKING_CHANNELS, 'power')
    power_density = channel(TRACKING_CHANNELS, 'power_density')
    efficiency = channel(TRACKING_CHANNELS, 'efficiency')
    module_temperature = channel(TRACKING_CHANNELS, 'module_temperature')
    irradiance = channel(TRACKING_CHANNELS, 'irradiance')


class OutdoorJVParameters(OutdoorSeries):
    """The figures of merit of a device's periodic J–V scans."""

    scan_direction = Quantity(
        type=str, shape=['*'], description='Direction of each scan, as the file writes it.'
    )
    open_circuit_voltage = channel(JV_PARAMETER_CHANNELS, 'open_circuit_voltage')
    short_circuit_current_density = channel(JV_PARAMETER_CHANNELS, 'short_circuit_current_density')
    short_circuit_current = channel(JV_PARAMETER_CHANNELS, 'short_circuit_current')
    fill_factor = channel(JV_PARAMETER_CHANNELS, 'fill_factor')
    efficiency = channel(JV_PARAMETER_CHANNELS, 'efficiency')
    maximum_power = channel(JV_PARAMETER_CHANNELS, 'maximum_power')
    voltage_at_maximum_power_point = channel(JV_PARAMETER_CHANNELS, 'voltage_at_maximum_power_point')
    current_at_maximum_power_point = channel(JV_PARAMETER_CHANNELS, 'current_at_maximum_power_point')
    irradiance = channel(JV_PARAMETER_CHANNELS, 'irradiance')


class OutdoorDevice(ArchiveSection):
    """What is recorded of one device (sample)."""

    sample_id = Quantity(type=str, description='The sample as the file names it.')
    sample = SubSection(
        section_def=CompositeSystemReference,
        description='The sample entry with the lab ID `sample_id`, where one is found.',
    )
    tracking = SubSection(section_def=OutdoorTracking)
    jv_parameters = SubSection(section_def=OutdoorJVParameters)
    area = Quantity(
        type=np.float64,
        unit='cm^2',
        description='The area the current density and the efficiency refer to.',
    )
    channel = Quantity(
        type=str,
        description="""
        The measurement channel of the setup the device is connected to, e.g. `Ch04`,
        as the file names it. Several, comma separated, if it was moved.
        """,
    )
    logger_name = Quantity(
        type=str,
        description="""
        The device's name as the logger wrote it in the file name, e.g.
        `Jun26_Mar25-Rp-54H`; the same as `sample_id` unless the file is named by a NOMAD
        id in front.
        """,
    )


class OutdoorDaily(OutdoorSeries):
    """One value per calendar day in the site's time zone, at the day's local midnight.
    See `file_parser/outdoor/analysis.py` for the definitions."""

    insolation = channel(DAILY_CHANNELS, 'insolation')
    energy = channel(DAILY_CHANNELS, 'energy')
    median_efficiency = channel(DAILY_CHANNELS, 'median_efficiency')
    max_efficiency = channel(DAILY_CHANNELS, 'max_efficiency')
    normalized_efficiency = channel(DAILY_CHANNELS, 'normalized_efficiency')
    performance_ratio = channel(DAILY_CHANNELS, 'performance_ratio')
    mean_ambient_temperature = channel(DAILY_CHANNELS, 'mean_ambient_temperature')
    mean_module_temperature = channel(DAILY_CHANNELS, 'mean_module_temperature')


class OutdoorSummary(ArchiveSection):
    """The test in a few numbers, searchable: the dashboard's overview reads these."""

    location_code = Quantity(type=str, description='The site, by its location code.')
    site_name = Quantity(type=str, description='The name of the site.')
    sample_id = Quantity(type=str, description='The device.')
    channel = Quantity(type=str, description='The measurement channel of the setup, e.g. `Ch04`.')
    logger_name = Quantity(type=str, description="The device's name as the logger wrote it.")
    area = Quantity(
        type=np.float64,
        unit='cm^2',
        description='The area the current density and the efficiency refer to.',
    )
    time_zone = Quantity(type=str, description='The time zone of the site, for days and plots.')
    start = Quantity(type=Datetime, description='The first device data.')
    last_data = Quantity(type=Datetime, description='The last device data.')
    days_outdoors = Quantity(type=np.float64, description='From start to last data, in days.')
    efficiency_source = Quantity(type=str, description='`tracking` or `J–V scans`.')
    energy_method = Quantity(type=str, description='How the energy was found.')
    reference_efficiency = Quantity(
        type=np.float64, description='The efficiency normalized to, in %: given or the first day.'
    )
    latest_efficiency = Quantity(type=np.float64, description='Median efficiency of the last day, in %.')
    latest_normalized_efficiency = Quantity(
        type=np.float64, description='Normalized efficiency of the last day with one.'
    )
    t95 = Quantity(
        type=np.float64,
        unit='s',
        description='From the first data to noon of the first day whose normalized efficiency, '
        'as a median over that day and the 2 days before, is below 0.95; it may recover later.',
        a_display={'unit': 'hour'},
    )
    t80 = Quantity(
        type=np.float64,
        unit='s',
        description='From the first data to noon of the first day whose normalized efficiency, '
        'as a median over that day and the 2 days before, is below 0.80; it may recover later.',
        a_display={'unit': 'hour'},
    )
    total_insolation = Quantity(type=np.float64, unit='kWh/m^2', description='Irradiation over the test.')
    total_energy = Quantity(
        type=np.float64, unit='Wh', description='Energy delivered over the test; may be an estimate.'
    )


# Filling the sections from the readers' data.


def series_section(section_def, series: 'TimeSeries | None', logger: 'BoundLogger'):
    """A section of `section_def` with the values of `series`, or `None`."""
    if series is None:
        return None
    section = section_def()
    section.start_time = series.start
    section.time = series.time
    for name, values in [*series.channels.items(), *series.labels.items()]:
        if name in section_def.m_def.all_quantities:
            section.m_set(section_def.m_def.all_quantities[name], values)
        else:
            logger.warning('channel without quantity', channel=name, section=section_def.__name__)
    return section


def series_of(section) -> 'TimeSeries | None':
    """The `TimeSeries` of a filled series section, for plotting."""
    from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import TimeSeries

    if section is None or section.time is None or section.start_time is None:
        return None
    channels, labels = {}, {}
    for name, quantity in section.m_def.all_quantities.items():
        if name in ('time', 'start_time', 'load') or quantity.shape != ['*']:
            continue
        value = section.m_get(quantity)
        if value is None:
            continue
        values = list(value)
        if values and isinstance(values[0], str):
            labels[name] = values
        else:
            channels[name] = np.asarray(getattr(value, 'magnitude', value), dtype=np.float64)
    time = np.asarray(section.time.to('s').magnitude, dtype=np.float64)
    return TimeSeries(start=section.start_time, time=time, channels=channels, labels=labels)


def split_standard(written: str) -> tuple[str, str | None]:
    """`ISOS-O-2 (MPP)` as `('ISOS-O-2', 'MPP')`: the protocol and the choices made in
    parentheses (as nomad-ready-pv writes applied standards); `ISOS-O-3` as
    `('ISOS-O-3', None)`."""
    name, _, variant = written.partition('(')
    return name.strip(), variant.rstrip(') ').strip() or None


def site_defaults(module) -> dict:
    """The defaults of a site entry from its location module; none for real sites,
    whose information is entered in the site entry."""
    defaults = module_site(module)
    if getattr(module, 'TIME_ZONE', None):
        defaults['time_zone'] = str(module.TIME_ZONE)
    if getattr(module, 'DEFAULT_STANDARD', None):
        defaults['default_standard'], variant = split_standard(module.DEFAULT_STANDARD)
        if variant:
            defaults['default_variant'] = variant
    return defaults


def site_path(code: str) -> str:
    """Where a site entry is created in an upload."""
    return f'{SITES_FOLDER}/{code}.archive.json'


def site_name(site, module) -> str:
    """The site's name: its entry's, else the module's default, else the location code."""
    return site_value(site, 'name') or module_site(module).get('name') or module.LOCATION


# Finding entries by NOMAD's search


def _hits(archive: 'EntryArchive | None', query: dict, owner: str, logger, what: str) -> list[dict]:
    """The entries the search finds for `query`, as the uploader of `archive` (without
    `archive`: as nobody, i.e. what everyone can see); none, with a warning, where the
    search fails, e.g. outside NOMAD's processing."""
    from nomad.search import MetadataPagination, search

    try:
        user_id = archive.metadata.main_author.user_id if archive is not None else None
        result = search(
            owner=owner, user_id=user_id, query=query, pagination=MetadataPagination(page_size=20)
        )
    except Exception as error:
        if logger is not None:
            logger.warning(f'could not search the {what}', query=str(query), exc_info=error)
        return []
    return result.data


def _oldest_published_first(hits: list[dict]) -> list[dict]:
    """Published entries first, each group oldest first, so that the choice stays the
    same as more entries appear."""
    return sorted(
        hits,
        key=lambda hit: (
            not hit.get('published'),
            str(hit.get('publish_time') or hit.get('upload_create_time')),
        ),
    )


def _reference(hit: dict) -> str:
    return f'../uploads/{hit["upload_id"]}/archive/{hit["entry_id"]}#data'


def find_site(archive: 'EntryArchive', code: str, logger: 'BoundLogger') -> str | None:
    """A reference to a site entry of `code` the uploader can see: published ones
    first, then the oldest; `None` where there is none or search fails."""
    query = {'entry_type': 'TFSC_General_OutdoorSite', 'results.eln.lab_ids': code}
    hits = _oldest_published_first(_hits(archive, query, 'visible', logger, 'outdoor site'))
    if len(hits) > 1:
        logger.info('several site entries of this code; the first is taken', site=code)
    return _reference(hits[0]) if hits else None


def site_reference(archive: 'EntryArchive', code: str, logger: 'BoundLogger') -> str | None:
    """A reference to the site entry of `code`: the one in this upload, else one the
    uploader can see (`find_site`), else a new one created in this upload with the
    location module's defaults (only during NOMAD's processing). `None` if none is
    found and none can be created."""
    import json

    from nomad.datamodel.context import ServerContext
    from nomad.utils import generate_entry_id

    from nomad_tfsc_general.schema_packages.file_parser.outdoor import location

    module = location(code)
    context = archive.m_context
    upload_id = archive.metadata.upload_id if archive.metadata else None
    if module is None:
        return None
    path = site_path(code)
    own = f'../uploads/{upload_id}/archive/{generate_entry_id(upload_id, path)}#data'
    try:
        exists = bool(upload_id) and context.raw_path_exists(path)
    except Exception:
        exists = False
    if exists:
        return own
    found = find_site(archive, code, logger)
    if found is not None or not isinstance(context, ServerContext):
        return found
    if not module_site(module):
        # A real site: its entry is made in the ELN, not here.
        logger.warning(
            'no site entry of this location: create a TFSC_General_OutdoorSite with this '
            'location code in the ELN, then reprocess',
            site=code,
        )
        return None
    try:
        site = TFSC_General_OutdoorSite(location_code=code, **site_defaults(module))
        context.upload_files.raw_create_directory(SITES_FOLDER)  # writing does not create it
        with context.raw_file(path, 'w') as file:
            json.dump({'data': site.m_to_dict(with_root_def=True)}, file)
        # allow_modify: several files may create it at once, with the same content
        context.process_updated_raw_file(path, allow_modify=True)
    except Exception as error:
        logger.warning('could not create the outdoor site', site=code, exc_info=error)
        return None
    return own


def site_zone(site, module, logger: 'BoundLogger | None' = None):
    """The time zone to read a site's files in: the site entry's, else the location
    module's default, else UTC (with a warning where the entry gives none that is valid)."""
    name = site_value(site, 'time_zone')
    zone = valid_zone(name)
    if zone is None and logger is not None:
        logger.warning(
            'no valid time zone in the site entry; files are read in the default',
            time_zone=name,
            default=str(default_zone(module)),
        )
    return zone or default_zone(module)


def site_value(site, name: str):
    """The value `name` of a referenced site entry, or `None` where it cannot be read."""
    try:
        return getattr(site, name, None) if site is not None else None
    except Exception:
        return None


def sample_reference(
    archive: 'EntryArchive', sample_id: str, logger: 'BoundLogger'
) -> CompositeSystemReference | None:
    """A reference to the sample entry with the lab ID `sample_id`, preferring one in
    this upload; `None` with a warning where none is found or search fails."""
    query = {'results.eln.lab_ids': sample_id}
    hits = _hits(archive, query, 'all', logger, 'sample')
    hits = sorted(hits, key=lambda hit: hit['upload_id'] != archive.metadata.upload_id)
    if not hits:
        logger.warning('no sample with this lab ID', sample_id=sample_id)
        return None
    return CompositeSystemReference(lab_id=sample_id, name=sample_id, reference=_reference(hits[0]))


def find_standard(name: str, logger: 'BoundLogger | None' = None) -> str | None:
    """A reference to the standard `name` (e.g. `ISOS-O-3`) in a catalogue every user
    can see (nomad-pv-stability-standards' example upload), the one published first;
    `None` where there is none. After `find_standard` of nomad-ready-pv."""
    query = {'entry_type': 'StabilityStandard', 'entry_name': name}
    hits = _oldest_published_first(_hits(None, query, 'visible', logger, 'standard'))
    return _reference(hits[0]) if hits else None


def proxy_value(reference) -> str | None:
    """A reference as it is stored, e.g. `../uploads/<upload>/archive/<entry>#data`;
    `None` for a section that is not a proxy."""
    return getattr(reference, 'm_proxy_value', None) if isinstance(reference, MProxy) else None


def _resolved(reference, logger: 'BoundLogger | None'):
    """The section a reference points to, or `None` where it cannot be read."""
    if not isinstance(reference, MProxy):
        return reference
    try:
        return reference.m_proxy_resolve()
    except Exception as error:
        if logger is not None:
            logger.warning('could not read the linked ISOS catalogue entry', exc_info=error)
        return None


def standard_name(reference, logger: 'BoundLogger | None') -> str | None:
    """The name of a referenced catalogue entry, e.g. `ISOS-O-3`; `None` where it
    cannot be read."""
    return site_value(_resolved(reference, logger), 'name')


def standard_link(reference, logger: 'BoundLogger | None') -> str | None:
    """A referenced catalogue entry as a reference that holds from any upload."""
    value = proxy_value(reference)
    if value and value.startswith('../uploads/'):
        return value
    section = _resolved(reference, logger)
    metadata = getattr(section.m_root(), 'metadata', None) if section is not None else None
    if metadata is not None and metadata.upload_id and metadata.entry_id:
        return f'../uploads/{metadata.upload_id}/archive/{metadata.entry_id}#data'
    return value


def applied_standard(name: str, variant: str | None, logger: 'BoundLogger') -> AppliedStandard:
    """The standard `name` with the choices `variant` as an applied standard
    referencing the catalogue's entry of that name; the name alone where the catalogue
    is not found."""
    reference = find_standard(name, logger)
    if reference is None:
        logger.warning('no visible ISOS catalogue entry of this name', standard=name)
    return AppliedStandard(name=name, variant=variant, standard=reference)


def site_standard(site, module, logger: 'BoundLogger') -> AppliedStandard | None:
    """The standard a new test of the site applies: the site's linked catalogue entry,
    else the site's `default_standard` (looked up by name), else the location module's
    default; with the site's `default_variant`. `None` where there is none."""
    name, variant = site_value(site, 'default_standard'), site_value(site, 'default_variant')
    if not name and getattr(module, 'DEFAULT_STANDARD', None):
        name, variant = split_standard(module.DEFAULT_STANDARD)
    entry = site_value(site, 'standard_entry')
    link = standard_link(entry, logger) if entry is not None else None
    if link is not None:
        return AppliedStandard(name=standard_name(entry, logger) or name, variant=variant, standard=link)
    return applied_standard(name, variant, logger) if name else None


def relink_standard(applied: AppliedStandard, site, logger: 'BoundLogger') -> None:
    """Fills the missing catalogue link of an applied standard that has a name: the
    site's linked entry where it has this name, else the catalogue's entry of the name.
    Changes nothing else."""
    if applied.standard is not None or not applied.name:
        return
    entry = site_value(site, 'standard_entry')
    if entry is not None and standard_name(entry, logger) == applied.name:
        applied.standard = standard_link(entry, logger)
    else:
        applied.standard = find_standard(applied.name, logger)
    if applied.standard is not None:
        logger.info('linked the applied standard to the ISOS catalogue', standard=applied.name)


class TFSC_General_OutdoorFile(BaseMeasurement, PlotSection, EntryData):
    """
    One data file of an outdoor site: the site's environment, devices, or both, as
    the site's location module reads it. Made by the outdoor parser for every file a
    location module recognizes, or by hand from a data file.
    """

    m_def = Section(
        label='Outdoor monitoring file',
        a_eln=dict(
            hide=['lab_id', 'users', 'steps', 'instruments', 'results', 'atmosphere', 'method'],
            properties=dict(order=['name', 'data_file', 'file_kind', 'datetime', 'end_time']),
        ),
    )

    data_file = Quantity(
        type=str,
        description='The data file, its path in the upload.',
        a_eln=eln(ELNComponentEnum.FileEditQuantity),
        a_browser=BrowserAnnotation(adaptor=BrowserAdaptors.RawFileAdaptor),
    )
    file_kind = Quantity(type=str, description='The kind of file within its site, e.g. `weather`.')
    end_time = Quantity(type=Datetime, description='The last time in the file.')
    location_code = Quantity(type=str, description='The location module that read the file.')
    site = Quantity(
        type=TFSC_General_OutdoorSite,
        description='The site of the file; found or created by its location code where empty.',
        a_eln=eln(ELNComponentEnum.ReferenceEditQuantity),
    )
    time_zone = Quantity(
        type=str,
        description="The time zone the file's local times were read in: the site entry's.",
    )
    environment = SubSection(section_def=OutdoorEnvironment)
    devices = SubSection(section_def=OutdoorDevice, repeats=True)

    def load(self, archive: 'EntryArchive', logger: 'BoundLogger', content: bytes | None = None):
        """Reads `data_file` in the time zone of its site entry (found or created first)
        and takes everything from it; returns what was read, or `None` where no location
        recognizes the file."""
        from nomad_tfsc_general.schema_packages.file_parser.outdoor import read, recognize

        if content is None:
            with archive.m_context.raw_file(self.data_file, 'rb') as file:
                content = file.read()
        found = recognize(self.data_file, content[:12000].decode('utf-8', errors='replace'))
        if found is None:
            logger.warning('no outdoor location recognizes the file', file=self.data_file)
            return None
        module = found[0]
        if self.site is None:
            self.site = site_reference(archive, module.LOCATION, logger)
        zone = site_zone(self.site, module, logger)
        data = read(self.data_file, content, zone)
        self.fill(data, archive, logger)
        self.time_zone = str(zone)
        return data

    def fill(self, data: 'OutdoorFileData', archive: 'EntryArchive', logger: 'BoundLogger'):
        """Takes everything from `data`, as a location module read it."""
        from nomad_tfsc_general.schema_packages.file_parser.outdoor import location

        module = location(data.location)
        self.location_code = module.LOCATION
        self.location = site_name(self.site, module)
        self.file_kind = data.kind
        self.method = 'Outdoor monitoring'
        self.datetime, self.end_time = data.period()
        self.environment = series_section(OutdoorEnvironment, data.environment, logger)
        devices, samples = [], []
        for device in data.devices:
            section = OutdoorDevice(
                sample_id=device.sample_id,
                area=device.area,
                channel=device.channel,
                logger_name=device.logger_name,
            )
            section.tracking = series_section(OutdoorTracking, device.tracking, logger)
            if section.tracking is not None:
                section.tracking.load = device.load
            section.jv_parameters = series_section(OutdoorJVParameters, device.jv_parameters, logger)
            reference = sample_reference(archive, device.sample_id, logger)
            if reference is not None:
                section.sample = reference
                samples.append(reference.m_copy())
            devices.append(section)
        self.devices = devices
        self.samples = samples

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        from nomad_tfsc_general.schema_packages.outdoor_plots import file_figures

        if self.data_file and self.environment is None and not self.devices:
            try:
                self.load(archive, logger)
            except Exception as error:
                logger.error('could not read the outdoor file', file=self.data_file, exc_info=error)
        if self.data_file and not self.name:
            self.name = self.data_file.rsplit('/', 1)[-1]
        if self.site is None and self.location_code:
            self.site = site_reference(archive, self.location_code, logger)
        super().normalize(archive, logger)
        self.figures = file_figures(self)


class TFSC_General_OutdoorStabilityTest(PlotSection, EntryData):
    """
    The outdoor test of one device at one site: all files of the upload with the
    device's data, and the site's environment over the same period, combined in time
    order, with the ISOS protocol it follows. The parser creates one per device and
    site; the combined data are derived again on every processing, so files added
    later are included. Edit the applied standard and the notes.
    """

    m_def = Section(
        label='Outdoor stability test',
        a_eln=dict(
            properties=dict(
                order=[
                    'name',
                    'location_code',
                    'sample_id',
                    'efficiency_irradiance_threshold',
                    'reference_efficiency',
                    'description',
                ]
            ),
        ),
    )

    name = Quantity(type=str, a_eln=eln(ELNComponentEnum.StringEditQuantity))
    location_code = Quantity(
        type=MEnum(*[module.LOCATION for module in LOCATIONS]),
        description='The site, by the code of its location module.',
        a_eln=eln(ELNComponentEnum.EnumEditQuantity),
    )
    sample_id = Quantity(
        type=str,
        description='The device, as the files name it.',
        a_eln=eln(ELNComponentEnum.StringEditQuantity),
    )
    efficiency_irradiance_threshold = Quantity(
        type=np.float64,
        unit='W/m^2',
        default=EFFICIENCY_IRRADIANCE_THRESHOLD,
        description='No efficiency is derived below this irradiance.',
        a_eln=eln(ELNComponentEnum.NumberEditQuantity),
    )
    reference_efficiency = Quantity(
        type=np.float64,
        description="""
        The efficiency, in %, that the normalized efficiency and T95/T80 refer to. Empty:
        the median efficiency of the first day with enough data.
        """,
        a_eln=eln(ELNComponentEnum.NumberEditQuantity),
    )
    description = Quantity(type=str, a_eln=eln(ELNComponentEnum.RichTextEditQuantity))
    datetime = Quantity(type=Datetime, description='The start of the device data.')
    end_time = Quantity(type=Datetime, description='The end of the device data.')
    duration = Quantity(
        type=np.float64,
        unit='s',
        description='From the start to the end of the device data.',
        a_display={'unit': 'hour'},
    )
    files = Quantity(
        type=str,
        shape=['*'],
        description='The files of the upload whose data are combined here.',
        a_browser=BrowserAnnotation(adaptor=BrowserAdaptors.RawFileAdaptor),
    )
    file_entries = Quantity(
        type=TFSC_General_OutdoorFile,
        shape=['*'],
        description='The entries of these files.',
    )
    overlapping_points = Quantity(
        type=int,
        description="""
        Device points held by more than one of the files, e.g. when a weekly file repeats
        rows of the one before. Each is kept once, from the file whose data end latest.
        """,
    )
    site = Quantity(
        type=TFSC_General_OutdoorSite,
        description='The site; found or created by the location code where empty.',
        a_eln=eln(ELNComponentEnum.ReferenceEditQuantity),
    )
    time_zone = Quantity(
        type=str,
        description="The time zone the files were read in and the days follow: the site entry's.",
    )
    sample = SubSection(section_def=CompositeSystemReference)
    applied_standard = SubSection(
        section_def=AppliedStandard,
        description="""
        The ISOS protocol the test follows, with the choices made. Set from the site
        entry where empty (its linked catalogue entry, else its default standard); edits
        stay. A missing link to the catalogue entry is looked up again on each
        processing, by the name.
        """,
    )
    environment = SubSection(section_def=OutdoorEnvironment)
    device = SubSection(section_def=OutdoorDevice)
    daily = SubSection(section_def=OutdoorDaily)
    summary = SubSection(section_def=OutdoorSummary)
    figures_of_merit = SubSection(
        section_def=StabilityFiguresOfMerit,
        description='T95 and T80 as in `summary`, for tools that read the baseclasses section.',
    )

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        from nomad_tfsc_general.schema_packages.file_parser.outdoor import location
        from nomad_tfsc_general.schema_packages.outdoor_plots import test_figures

        super().normalize(archive, logger)
        module = location(self.location_code)
        if module is None or not self.sample_id:
            return
        if self.site is None:
            self.site = site_reference(archive, module.LOCATION, logger)
        if not self.name:
            self.name = f'{self.sample_id} outdoors at {site_name(self.site, module)}'
        if archive.metadata is not None:
            archive.metadata.entry_name = self.name

        zone = site_zone(self.site, module, logger)
        self.time_zone = str(zone)
        found = upload_outdoor_files(archive, module.LOCATION, logger, zone)
        if found is not None:
            self.combine(found, archive, logger)

        if self.applied_standard is None:
            self.applied_standard = site_standard(self.site, module, logger)
        elif self.applied_standard.standard is None:
            relink_standard(self.applied_standard, self.site, logger)
        if self.applied_standard is not None:
            # added or changed after NOMAD normalized the sub-sections
            self.applied_standard.normalize(archive, logger)
        self._methods(archive)
        self.figures = test_figures(self)

    def _methods(self, archive: 'EntryArchive') -> None:
        """Makes the test findable in NOMAD's search: by its method, as
        nomad-pv-stability-standards does for its standards (`outdoor stability test`
        and the ISOS protocol applied), and by the logger's name of its device."""
        from nomad.datamodel.results import ELN, Results

        if archive.results is None:
            archive.results = Results()
        if archive.results.eln is None:
            archive.results.eln = ELN()
        standard = self.applied_standard.name if self.applied_standard is not None else None
        archive.results.eln.methods = [m for m in ('outdoor stability test', standard) if m]
        # the logger's names of the device, where the files are named by a NOMAD id
        logger_names = (self.summary.logger_name or '') if self.summary is not None else ''
        names = [n.strip() for n in logger_names.split(',') if n.strip() and n.strip() != self.sample_id]
        if names:
            archive.results.eln.names = sorted({*(archive.results.eln.names or []), *names})

    def combine(self, found: dict, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """Derives the combined data from `found`, the data of each outdoor file of
        the site in the upload by its path."""
        from nomad.utils import generate_entry_id

        from nomad_tfsc_general.schema_packages.file_parser.outdoor.combine import combine

        threshold = (
            self.efficiency_irradiance_threshold.to('W/m^2').magnitude
            if self.efficiency_irradiance_threshold is not None
            else EFFICIENCY_IRRADIANCE_THRESHOLD
        )
        own = {
            path: data
            for path, data in found.items()
            if any(d.sample_id == self.sample_id for d in data.devices)
        }
        test = combine(list(found.values()), self.sample_id, threshold)
        device_series = [s for s in (test.tracking, test.jv_parameters) if s is not None]
        start = min((s.start for s in device_series), default=None)
        end = max((s.end for s in device_series), default=None)

        def overlaps(data) -> bool:
            """Whether the file's environment covers part of the device's period."""
            if data.environment is None:
                return False
            if start is None:
                return True
            return data.environment.start <= end and data.environment.end >= start

        used = sorted(path for path, data in found.items() if path in own or overlaps(data))
        self.files = used
        upload_id = archive.metadata.upload_id if archive.metadata else None
        self.file_entries = (
            [f'../uploads/{upload_id}/archive/{generate_entry_id(upload_id, p)}#data' for p in used]
            if upload_id
            else None
        )
        self.environment = series_section(OutdoorEnvironment, test.environment, logger)
        self.device = OutdoorDevice(
            sample_id=self.sample_id, area=test.area, channel=test.channel, logger_name=test.logger_name
        )
        self.device.tracking = series_section(OutdoorTracking, test.tracking, logger)
        if self.device.tracking is not None:
            self.device.tracking.load = test.load
        self.device.jv_parameters = series_section(OutdoorJVParameters, test.jv_parameters, logger)
        self.overlapping_points = test.overlapping_points
        if test.overlapping_points:
            logger.info(
                'files overlap; each point kept once, from the file whose data end latest',
                overlapping_points=test.overlapping_points,
            )
        if start is not None:
            self.datetime, self.end_time = start, end
            self.duration = (end - start).total_seconds()
        if self.sample is None:
            self.sample = sample_reference(archive, self.sample_id, logger)
        self.analyse(test, logger)

    def analyse(self, test, logger: 'BoundLogger') -> None:
        """Derives the daily values, the normalized degradation, T95/T80 and the
        summary from the combined data `test`."""
        from nomad_tfsc_general.schema_packages.file_parser.outdoor import location
        from nomad_tfsc_general.schema_packages.file_parser.outdoor.analysis import analyse

        module = location(self.location_code)
        result = analyse(test, valid_zone(self.time_zone) or default_zone(module), self.reference_efficiency)
        self.daily = series_section(OutdoorDaily, result.daily, logger)
        values = {k: v for k, v in result.summary.items() if v is not None}
        self.summary = OutdoorSummary(
            location_code=module.LOCATION,
            site_name=site_name(self.site, module),
            sample_id=self.sample_id,
            channel=test.channel,
            logger_name=test.logger_name,
            area=test.area,
            time_zone=self.time_zone,
            **values,
        )
        self.figures_of_merit = (
            StabilityFiguresOfMerit(T95=result.lifetimes.get('T95'), T80=result.lifetimes.get('T80'))
            if result.lifetimes
            else None
        )


def upload_outdoor_files(
    archive: 'EntryArchive', code: str, logger: 'BoundLogger', zone=None
) -> dict[str, 'OutdoorFileData'] | None:
    """The data of every file of the upload that the location `code` recognizes, by
    path, with local times read in `zone`; `None` outside NOMAD's processing, where the
    upload's files are not known.
    A file that cannot be read is left out with a warning."""
    from nomad_tfsc_general.schema_packages.file_parser.outdoor import read, recognize

    upload_files = getattr(archive.m_context, 'upload_files', None)
    if upload_files is None:
        return None
    found = {}
    for info in upload_files.raw_listdir(recursive=True, files_only=True):
        path = info.path
        if path.endswith(('.archive.json', '.archive.yaml')):
            continue
        try:
            with upload_files.raw_file(path, 'rb') as file:
                head = file.read(12000).decode('utf-8', errors='replace')
            match = recognize(path, head)
            if match is None or match[0].LOCATION != code:
                continue
            with upload_files.raw_file(path, 'rb') as file:
                data = read(path, file.read(), zone)
        except Exception as error:
            logger.warning('could not read an outdoor file', file=path, exc_info=error)
            continue
        if data is not None:
            found[path] = data
    return found


m_package.__init_metainfo__()
