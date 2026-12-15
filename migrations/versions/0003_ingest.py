from alembic import op
from app.ingest.registry import registry

revision="0003_ingest"
down_revision="0002_catalog"
branch_labels=None
depends_on=None

def upgrade():
    registry.create(op.get_bind(),checkfirst=True)

def downgrade():
    raise RuntimeError("Restore verified backup instead of destructive downgrade")
