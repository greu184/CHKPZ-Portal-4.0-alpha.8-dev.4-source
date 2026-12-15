from alembic import op
from app.auth.schema import TABLES
revision = '0006_security'
down_revision = '0005_releases'
branch_labels = None
depends_on = None

def upgrade():
    for table in TABLES:
        table.create(op.get_bind(), checkfirst=True)

def downgrade():
    raise RuntimeError('Restore a verified backup; authentication state must not be discarded')
