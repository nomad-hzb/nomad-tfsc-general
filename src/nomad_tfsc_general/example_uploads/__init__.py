from nomad.config.models.plugins import ExampleUploadEntryPoint

tfsc_outdoor_sites = ExampleUploadEntryPoint(
    title='TFSC outdoor sites',
    category='Reference data',
    description="""
    One site entry (`TFSC_General_OutdoorSite`) per TFSC outdoor test site, with the
    defaults of its location module. Create this upload once, enter each site's
    coordinates, tilt, azimuth and default ISOS standard, and publish it (or share it with
    everyone who uploads outdoor data). Every upload of outdoor files then references
    these site entries instead of creating its own.
    """,
    resources=['example_uploads/outdoor_sites/*'],
)
