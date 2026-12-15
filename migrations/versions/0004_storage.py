from alembic import op
from app.storage.schema import TABLES, profiles
from sqlalchemy import select, insert
from app.auth.security import uid
revision="0004_storage"
down_revision="0003_ingest"
branch_labels=None
depends_on=None
def upgrade():
    for table in TABLES:
        table.create(op.get_bind(),checkfirst=True)
    conn=op.get_bind()
    if not conn.scalar(select(profiles.c.id).where(profiles.c.default_profile.is_(True))):
        conn.execute(insert(profiles).values(id=uid(),name="Portal MariaDB",host="db",port=3306,tls_mode="internal",provisioning_policy="manual",revision=1,default_profile=True))
def downgrade():
    raise RuntimeError("Restore verified backup instead of destructive downgrade")
