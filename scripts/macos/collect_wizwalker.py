"""Collect the installed wizwalker namespace without importing its runtime."""
from pathlib import Path


def collect_wizwalker(search_paths):
    modules = set()
    data = {}
    binaries = {}
    for entry in search_paths:
        package = Path(entry) / 'wizwalker'
        if not package.is_dir():
            continue
        for source in sorted(package.rglob('*', recurse_symlinks=True)):
            relative = source.relative_to(package)
            if not source.is_file() or '__pycache__' in relative.parts:
                continue
            target = Path('wizwalker') / relative
            if source.suffix == '.py':
                parts = target.with_suffix('').parts
                if parts[-1] == '__init__':
                    parts = parts[:-1]
                if all(part.isidentifier() for part in parts):
                    modules.add('.'.join(parts))
                # Extensions extend __path__ from physical package directories.
                if relative.parts[0] == 'extensions':
                    data.setdefault(target, (str(source), str(target.parent)))
            elif source.suffix in ('.so', '.dylib', '.dll', '.pyd'):
                binaries.setdefault(target, (str(source), str(target.parent)))
            elif source.suffix != '.pyc':
                data.setdefault(target, (str(source), str(target.parent)))
    if 'wizwalker' not in modules:
        raise RuntimeError('Installed wizwalker package not found on the build Python path')
    return sorted(modules), list(data.values()), list(binaries.values())
