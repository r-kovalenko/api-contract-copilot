from sqlalchemy import select

from app.db.models import MigrationTask


def get_task(db, project_id, session_id, principal):
    return db.scalar(
        select(MigrationTask).where(
            MigrationTask.project_id == project_id,
            MigrationTask.session_id == session_id,
            MigrationTask.principal == principal,
        )
    )


def insert_task(db, **values):
    row = MigrationTask(**values)
    db.add(row)
    db.flush()
    return row
