from sqlalchemy import Table, Column, String, Integer, Boolean, ForeignKey
from app.db.schema import metadata

registry=Table("ingest_sources",metadata,Column("id",String(36),primary_key=True),
               Column("project_id",String(36),ForeignKey("projects.id"),nullable=False),
               Column("revision",Integer,nullable=False),Column("enabled",Boolean,nullable=False))
