"""Tries the location modules on files, without NOMAD:

    python -m nomad_tfsc_general.schema_packages.file_parser.outdoor <files>

For each file: which location and kind recognize it, and what is read from it.
"""

import sys

from nomad_tfsc_general.schema_packages.file_parser.outdoor import read, recognize
from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import read_head


def describe(series, indent='    ') -> str:
    if series is None:
        return f'{indent}-'
    return (
        f'{indent}{len(series.time)} points, {series.start.isoformat()} to '
        f'{series.end.isoformat()}\n{indent}channels: {", ".join(series.channels)}'
        + (f'\n{indent}labels: {", ".join(series.labels)}' if series.labels else '')
    )


def main(paths: list[str]) -> None:
    for path in paths:
        found = recognize(path, read_head(path))
        if found is None:
            print(f'{path}: no location recognizes it')
            continue
        module, kind = found
        print(f'{path}: {module.LOCATION} / {kind}')
        with open(path, 'rb') as file:
            data = read(path, file.read())
        if data.environment is not None:
            print('  environment:\n' + describe(data.environment))
        for device in data.devices:
            print(f'  device {device.sample_id} (load: {device.load or "-"})')
            print('   tracking:\n' + describe(device.tracking, '      '))
            print('   jv parameters:\n' + describe(device.jv_parameters, '      '))


if __name__ == '__main__':
    main(sys.argv[1:])
