from alembic import op
from app.operations_schema import TABLES
revision = '0007_wiki'
down_revision = '0006_security'
branch_labels = None
depends_on = None

def upgrade():
    for table in TABLES:
        table.create(op.get_bind(), checkfirst=True)

def downgrade():
    raise RuntimeError('Restore a verified backup')
