from sqlalchemy import Table,Column,String,Integer,BigInteger,JSON,Text,UniqueConstraint
from app.db.schema import metadata,idcol,fk

imports=Table("source_imports",metadata,idcol(),fk("project_id","projects",nullable=False),
              Column("file_sha256",String(64),nullable=False),Column("file_size",BigInteger,nullable=False),
              Column("kind",String(10),nullable=False),Column("state",String(32),nullable=False),
              Column("manifest_json",JSON,nullable=False),Column("files_json",JSON,nullable=False),
              Column("blobs_json",JSON,nullable=False),Column("context_digest",String(64),nullable=False),
              Column("uploaded_by",String(36),nullable=False),Column("created_at",BigInteger,nullable=False))
releases=Table("release_plans",metadata,idcol(),fk("project_id","projects",nullable=False),
               fk("import_id","source_imports",nullable=False),Column("version",String(64),nullable=False),
               Column("context_digest",String(64),nullable=False),Column("state",String(32),nullable=False),
               Column("reason",String(128),nullable=False),Column("notes",Text,nullable=False),
               Column("commit_sha",String(64)),Column("image_digest",String(80)),Column("created_by",String(36),nullable=False),
               Column("created_at",BigInteger,nullable=False),UniqueConstraint("project_id","version"))
reservations=Table("release_port_reservations",metadata,Column("port",Integer,primary_key=True),
                   Column("protocol",String(3),primary_key=True),fk("project_id","projects",nullable=False))
TABLES=(imports,releases,reservations)
