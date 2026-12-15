"""Scoped wiki with immutable revisions, CAS, search and safe plain text rendering."""
import difflib
import hashlib
import time
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, insert, update, or_
from app.auth.access import enforce, allowed
from app.auth.security import uid, log
from app.db.schema import projects
from app.operations_schema import wiki, wiki_revisions


class Article(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(max_length=100000)
    project_id: str | None = None
    revision: int = Field(ge=0)


def router(engine, principal):
    r = APIRouter(prefix='/api/v1/wiki')
    auth = Depends(principal)

    def scope(c, user, article, write=False):
        enforce(c, user, 'project.manage' if write else 'project.read', article['project_id'])

    def article(c, ident):
        row = c.execute(select(wiki).where(wiki.c.id == ident)).mappings().first()
        if not row:
            raise HTTPException(404, 'article_not_found')
        return row

    @r.get('')
    def search(q: str = '', project_id: str | None = None, offset: int = Query(0, ge=0),
               limit: int = Query(50, ge=1, le=200), user=auth):
        with engine.connect() as c:
            enforce(c, user, 'project.read', project_id)
            query = select(wiki).where(wiki.c.project_id == project_id)
            if q:
                pattern = '%' + q[:160].replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
                query = query.where(wiki.c.title.like(pattern, escape='\\'))
            return [dict(x) for x in c.execute(query.order_by(wiki.c.updated_at.desc(), wiki.c.id).offset(offset).limit(limit)).mappings()]

    @r.post('', status_code=201)
    def create(body: Article, user=auth):
        if body.revision != 0:
            raise HTTPException(409, 'revision_conflict')
        with engine.begin() as c:
            enforce(c, user, 'project.manage', body.project_id)
            if body.project_id and not c.scalar(select(projects.c.id).where(projects.c.id == body.project_id)):
                raise HTTPException(404, 'project_not_found')
            ident = uid()
            now = int(time.time())
            c.execute(insert(wiki).values(id=ident, project_id=body.project_id, title=body.title, revision=1, updated_at=now))
            c.execute(insert(wiki_revisions).values(article_id=ident, revision=1, body=body.body,
                checksum=hashlib.sha256(body.body.encode()).hexdigest(), actor_id=user['id'], created_at=now))
            log(c, user['id'], 'wiki.create', ident)
        return {'id': ident, 'revision': 1}

    @r.get('/{ident}')
    def read(ident: str, revision: int | None = None, user=auth):
        with engine.connect() as c:
            row = article(c, ident)
            scope(c, user, row)
            content = c.execute(select(wiki_revisions).where(wiki_revisions.c.article_id == ident,
                wiki_revisions.c.revision == (revision or row['revision']))).mappings().first()
            if not content:
                raise HTTPException(404, 'revision_not_found')
            # HTML is never accepted as trusted markup by the UI. textContent rendering
            # preserves all Markdown source and blocks scripts, links and remote images.
            return {**dict(row), 'content': dict(content), 'rendering': 'plain_markdown_source'}

    @r.put('/{ident}')
    def save(ident: str, body: Article, user=auth):
        with engine.begin() as c:
            row = article(c, ident)
            scope(c, user, row, True)
            if body.project_id != row['project_id']:
                raise HTTPException(409, 'article_scope_immutable')
            now = int(time.time())
            result = c.execute(update(wiki).where(wiki.c.id == ident, wiki.c.revision == body.revision).values(
                title=body.title, revision=body.revision+1, updated_at=now))
            if result.rowcount != 1:
                raise HTTPException(409, 'revision_conflict')
            c.execute(insert(wiki_revisions).values(article_id=ident, revision=body.revision+1,
                body=body.body, checksum=hashlib.sha256(body.body.encode()).hexdigest(), actor_id=user['id'], created_at=now))
            log(c, user['id'], 'wiki.update', ident)
        return {'id': ident, 'revision': body.revision+1}

    @r.get('/{ident}/history')
    def history(ident: str, user=auth):
        with engine.connect() as c:
            scope(c, user, article(c, ident))
            return [dict(x) for x in c.execute(select(wiki_revisions.c.revision, wiki_revisions.c.actor_id,
                wiki_revisions.c.checksum, wiki_revisions.c.created_at).where(wiki_revisions.c.article_id == ident).
                order_by(wiki_revisions.c.revision.desc()).limit(200)).mappings()]

    @r.get('/{ident}/diff')
    def diff(ident: str, old: int, new: int, user=auth):
        with engine.connect() as c:
            scope(c, user, article(c, ident))
            rows = {x.revision:x.body for x in c.execute(select(wiki_revisions.c.revision, wiki_revisions.c.body).where(
                wiki_revisions.c.article_id == ident, wiki_revisions.c.revision.in_([old, new])))}
            if old not in rows or new not in rows:
                raise HTTPException(404, 'revision_not_found')
        return {'diff': '\n'.join(difflib.unified_diff(rows[old].splitlines(), rows[new].splitlines(),
                fromfile=str(old), tofile=str(new), lineterm=''))[:200000]}

    return r
