"""Read the committed event journal, with project scope and keyset detail lookup."""
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import MetaData, select
from app.ingest.worker import events
from app.auth.access import enforce


def router(engine, principal):
    r = APIRouter(prefix='/api/v1/events')
    table = events.to_metadata(MetaData(), schema='chkpz_ingest' if engine.dialect.name == 'mysql' else None)
    auth = Depends(principal)

    @r.get('')
    def listing(project_id: str | None = None, source: str | None = None, severity: str | None = None,
                code: str | None = None, correlation: str | None = None,
                after: float | None = None, before: float | None = None,
                limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), user=auth):
        with engine.connect() as c:
            enforce(c, user, 'project.read' if project_id else 'audit.read', project_id)
            query = select(table.c.source_id, table.c.event_id, table.c.project_id, table.c.received,
                table.c.occurred_at, table.c.severity, table.c.code, table.c.correlation_id)
            for field, value in [(table.c.project_id, project_id), (table.c.source_id, source),
                                 (table.c.severity, severity), (table.c.code, code), (table.c.correlation_id, correlation)]:
                if value is not None:
                    if len(value) > 128:
                        raise HTTPException(422, 'invalid_filter')
                    query = query.where(field == value)
            if after is not None:
                query = query.where(table.c.received >= after)
            if before is not None:
                query = query.where(table.c.received <= before)
            return [dict(x) for x in c.execute(query.order_by(table.c.received.desc(), table.c.source_id,
                table.c.event_id).limit(limit).offset(offset)).mappings()]

    @r.get('/{source}/{event}')
    def detail(source: str, event: str, user=auth):
        with engine.connect() as c:
            row = c.execute(select(table).where(table.c.source_id == source, table.c.event_id == event)).mappings().first()
            if not row:
                raise HTTPException(404, 'event_not_found')
            enforce(c, user, 'project.read', row['project_id'])
            return {**dict(row), 'payload': json.loads(row['payload'])}

    return r
