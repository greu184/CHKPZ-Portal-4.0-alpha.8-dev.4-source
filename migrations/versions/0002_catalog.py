from alembic import op
from app.projects.schema import bindings, requests, projections
revision="0002_catalog"
down_revision="0001_foundation"
branch_labels=None
depends_on=None
def upgrade():
    for table in (bindings,requests,projections): table.create(op.get_bind(),checkfirst=True)
def downgrade(): raise RuntimeError("Restore verified backup instead of destructive downgrade")
