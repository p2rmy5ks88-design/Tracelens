from pathlib import Path
from tracelens.core.evidence import intake
from tracelens.checks.base import CheckContext
from tracelens.metadata.meta import Metadata


def ctx_for(path: Path, exiftool, workdir: Path) -> CheckContext:
    return CheckContext(intake(path), Metadata(exiftool.read(path)), exiftool, workdir)


def run(check_id, path, exiftool, workdir):
    from tracelens.checks.base import run_checks
    return run_checks(ctx_for(path, exiftool, workdir), [check_id])
