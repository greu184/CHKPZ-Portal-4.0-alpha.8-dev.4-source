"""Additive storage metadata; no live project state changes."""
from sqlalchemy import Table, Column, String, Integer, BigInteger, Boolean, JSON, UniqueConstraint, Text
from app.db.schema import metadata, idcol, fk

schemas = Table("project_setting_schemas", metadata, idcol(), fk("project_id","projects",nullable=False),
                Column("rev",Integer,nullable=False),Column("schema_json",JSON,nullable=False),
                Column("checksum",String(64),nullable=False),Column("created_by",String(36),nullable=False),
                UniqueConstraint("project_id","rev"))
configs = Table("project_configs",metadata,idcol(),fk("project_id","projects",nullable=False),
                Column("rev",Integer,nullable=False),Column("schema_rev",Integer,nullable=False),
                Column("values_json",JSON,nullable=False),Column("checksum",String(64),nullable=False),
                Column("created_by",String(36),nullable=False),UniqueConstraint("project_id","rev"))
heads = Table("project_config_heads",metadata,fk("project_id","projects",primary_key=True),
              Column("schema_rev",Integer,nullable=False),Column("desired_rev",Integer,nullable=False),
              Column("installed_rev",Integer),Column("revision",Integer,nullable=False))
secret_records = Table("project_secrets",metadata,idcol(),fk("project_id","projects",nullable=False),
                       Column("key",String(64),nullable=False),UniqueConstraint("project_id","key"))
secret_versions = Table("secret_versions",metadata,idcol(),fk("secret_id","project_secrets",nullable=False),
                        Column("version",Integer,nullable=False),Column("ciphertext",Text,nullable=False),
                        Column("nonce",String(32),nullable=False),Column("key_version",Integer,nullable=False),
                        Column("revoked_at",BigInteger),Column("created_at",BigInteger,nullable=False),
                        UniqueConstraint("secret_id","version"))
secret_pins = Table("secret_version_pins",metadata,fk("secret_version_id","secret_versions",primary_key=True),
                    Column("installation_id",String(36),primary_key=True))
profiles = Table("db_profiles",metadata,idcol(),Column("name",String(80),unique=True,nullable=False),
                 Column("host",String(253),nullable=False),Column("port",Integer,nullable=False),
                 Column("tls_mode",String(24),nullable=False),Column("ca_ref",String(64)),
                 Column("provisioning_policy",String(24),nullable=False),Column("revision",Integer,nullable=False),
                 Column("default_profile",Boolean,nullable=False))
bindings = Table("project_db_bindings",metadata,idcol(),fk("project_id","projects",nullable=False),
                 fk("profile_id","db_profiles",nullable=False),Column("rev",Integer,nullable=False),
                 Column("schema_name",String(64),nullable=False),Column("logical_key",String(64),nullable=False),
                 Column("status",String(32),nullable=False),UniqueConstraint("project_id","logical_key","rev"))
reservations = Table("project_db_reservations",metadata,
                     fk("profile_id","db_profiles",primary_key=True),Column("schema_name",String(64),primary_key=True),
                     fk("project_id","projects",nullable=False))
paths = Table("project_paths",metadata,idcol(),fk("project_id","projects",nullable=False),
              Column("mount_key",String(64),nullable=False),Column("container_path",String(256),nullable=False),
              Column("ownership_class",String(32),nullable=False),Column("quota_bytes",BigInteger,nullable=False),
              Column("status",String(32),nullable=False),UniqueConstraint("project_id","mount_key"))
backups = Table("project_backups",metadata,idcol(),fk("project_id","projects",nullable=False),
                Column("state",String(32),nullable=False),Column("manifest_json",JSON),Column("size_bytes",BigInteger),
                Column("checksum",String(64)),Column("created_at",BigInteger,nullable=False))
TABLES=(schemas,configs,heads,secret_records,secret_versions,secret_pins,profiles,bindings,reservations,paths,backups)
