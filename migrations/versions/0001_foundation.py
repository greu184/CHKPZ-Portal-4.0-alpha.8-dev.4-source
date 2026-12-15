from alembic import op
from migrations.schema_0001 import metadata
revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None
def upgrade(): metadata.create_all(op.get_bind(), checkfirst=False)
def downgrade(): raise RuntimeError("Destructive downgrade disabled; restore verified backup.")
