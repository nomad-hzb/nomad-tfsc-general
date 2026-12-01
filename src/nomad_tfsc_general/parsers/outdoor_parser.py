"""The parser of outdoor monitoring files: one `TFSC_General_OutdoorFile` per file
that a location module recognizes, and one `TFSC_General_OutdoorStabilityTest` per
device and site, created where missing and refreshed when a file adds to it."""

import json
import os
from typing import TYPE_CHECKING

from nomad.datamodel.context import ServerContext
from nomad.parsing import MatchingParser

from nomad_tfsc_general.schema_packages.file_parser.outdoor import read, recognize
from nomad_tfsc_general.schema_packages.outdoor_package import (
    TESTS_FOLDER,
    TFSC_General_OutdoorFile,
    TFSC_General_OutdoorStabilityTest,
)

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

    from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import OutdoorFileData


def test_path(code: str, sample_id: str) -> str:
    """Where the test entry of `sample_id` at the site `code` lies in the upload."""
    safe = ''.join(c if c.isalnum() or c in '-_.' else '_' for c in sample_id)
    return f'{TESTS_FOLDER}/{code}_{safe}.archive.json'


class TFSCOutdoorParser(MatchingParser):
    def is_mainfile(self, filename, mime, buffer, decoded_buffer, compression=None):
        if not super().is_mainfile(filename, mime, buffer, decoded_buffer, compression):
            return False
        return recognize(filename, decoded_buffer) is not None

    def parse(self, mainfile: str, archive: 'EntryArchive', logger: 'BoundLogger', child_archives=None):
        path = archive.metadata.mainfile if archive.metadata and archive.metadata.mainfile else None
        path = path or os.path.basename(mainfile)
        entry = TFSC_General_OutdoorFile(data_file=path, name=os.path.basename(path))
        data = None
        try:
            with open(mainfile, 'rb') as file:
                data = read(path, file.read())
        except Exception as error:
            logger.error('could not read the outdoor file', exc_info=error)
        if data is not None:
            entry.fill(data, archive, logger)
        archive.data = entry
        archive.metadata.entry_name = os.path.basename(path)
        if data is not None:
            refresh_tests(archive, path, data, logger)


def refresh_tests(archive: 'EntryArchive', path: str, data: 'OutdoorFileData', logger: 'BoundLogger'):
    """Has NOMAD process the test entries this file adds to: those of its devices,
    created where missing, and for a file with the site's environment, every test of
    the site. A test that already lists the file is left alone, so that a large
    upload does not process its tests once per file. Only during NOMAD's processing."""
    context = archive.m_context
    if not isinstance(context, ServerContext):
        return
    targets = {test_path(data.location, d.sample_id): d.sample_id for d in data.devices}
    if data.environment is not None:
        prefix = f'{data.location}_'
        try:
            for info in context.upload_files.raw_listdir(TESTS_FOLDER, files_only=True):
                name = os.path.basename(info.path)
                if name.startswith(prefix) and name.endswith('.archive.json'):
                    targets.setdefault(f'{TESTS_FOLDER}/{name}', None)
        except Exception:
            pass  # no tests yet

    for test, sample_id in targets.items():
        try:
            if not context.raw_path_exists(test):
                if sample_id is None:
                    continue
                skeleton = TFSC_General_OutdoorStabilityTest(location_code=data.location, sample_id=sample_id)
                # writing a file does not create its folder
                context.upload_files.raw_create_directory(TESTS_FOLDER)
                with context.raw_file(test, 'w') as file:
                    json.dump({'data': skeleton.m_to_dict(with_root_def=True)}, file)
            elif _lists(archive, test, path):
                continue
            # allow_modify: several files may create or refresh the same test at once
            context.process_updated_raw_file(test, allow_modify=True)
        except Exception as error:
            logger.warning('could not create or refresh an outdoor test', test=test, exc_info=error)


def _lists(archive: 'EntryArchive', test: str, path: str) -> bool:
    """Whether the processed test entry at `test` already lists the file `path`."""
    from nomad.utils import generate_entry_id

    upload_id = archive.metadata.upload_id
    try:
        processed = archive.m_context.load_archive(generate_entry_id(upload_id, test), upload_id, None)
        return path in (processed.data.files or [])
    except Exception:
        return False
