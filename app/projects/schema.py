from sqlalchemy import Table, Column, String, JSON, BigInteger, UniqueConstraint
from app.db.schema import metadata, fk
bindings=Table("catalog_bindings",metadata,fk("project_id","projects",primary_key=True),Column("compose_name",String(64),unique=True,nullable=False),Column("state",String(32),nullable=False),Column("command_id",String(36),unique=True,nullable=False))
requests=Table("catalog_requests",metadata,Column("id",String(36),primary_key=True),Column("actor",String(36),nullable=False),Column("scope",String(36),nullable=False),Column("idem",String(128),nullable=False),Column("body",JSON,nullable=False),Column("state",String(32),nullable=False),Column("result",JSON),UniqueConstraint("actor","scope","idem"))
projections=Table("catalog_projections",metadata,fk("project_id","projects",primary_key=True),Column("agent_id",String(36)),Column("seq",BigInteger),Column("data",JSON))
