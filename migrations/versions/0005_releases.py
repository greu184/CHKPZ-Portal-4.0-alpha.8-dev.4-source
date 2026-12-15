from alembic import op
from app.releases.schema import TABLES
revision="0005_releases"
down_revision="0004_storage"
branch_labels=None
depends_on=None
def upgrade():
    for table in TABLES:
        table.create(op.get_bind(),checkfirst=True)
def downgrade():
    raise RuntimeError("Restore verified backup instead of destructive downgrade")
