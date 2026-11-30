from sqlalchemy import select

from app.db.models import ApprovalRequest


def get_approval(db, project_id, session_id):
    return db.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.project_id == project_id, ApprovalRequest.session_id == session_id
        )
    )


def insert_approval(db, **values):
    row = ApprovalRequest(**values)
    db.add(row)
    db.flush()
    return row
