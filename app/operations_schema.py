"""Operational UI storage, separate from the authoritative host command journal."""
from sqlalchemy import Table, Column, String, Integer, BigInteger, Text, JSON, UniqueConstraint
from app.db.schema import metadata, idcol

wiki = Table('wiki_articles', metadata, idcol(), Column('project_id', String(36)),
    Column('title', String(160), nullable=False), Column('revision', Integer, nullable=False),
    Column('updated_at', BigInteger, nullable=False))
wiki_revisions = Table('wiki_revisions', metadata, Column('article_id', String(36), primary_key=True),
    Column('revision', Integer, primary_key=True), Column('body', Text, nullable=False),
    Column('checksum', String(64), nullable=False), Column('actor_id', String(36), nullable=False),
    Column('created_at', BigInteger, nullable=False))
TABLES = (wiki, wiki_revisions)
