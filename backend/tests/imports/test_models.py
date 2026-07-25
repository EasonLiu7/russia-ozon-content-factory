from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportJob, ImportJobTransition
from tests.imports.conftest import dispatch_for


def test_terminal_import_job_cannot_return_to_queued(
    import_database: sessionmaker[Session], succeeded_job: ImportJob
) -> None:
    with pytest.raises(IntegrityError):
        with import_database.begin() as session:
            job = session.get(ImportJob, succeeded_job.id)
            assert job is not None
            job.status = ImportJobStatus.QUEUED


def test_transition_history_rejects_update(
    import_database: sessionmaker[Session], transition: ImportJobTransition
) -> None:
    with pytest.raises(IntegrityError):
        with import_database.begin() as session:
            stored = session.get(ImportJobTransition, transition.id)
            assert stored is not None
            stored.reason_code = "rewritten"


def test_outbox_generation_is_unique_per_job(
    import_database: sessionmaker[Session], import_job: ImportJob
) -> None:
    first = dispatch_for(import_job, generation=1)
    second = dispatch_for(import_job, generation=1)
    with pytest.raises(IntegrityError):
        with import_database.begin() as session:
            session.add_all([first, second])
