"""Initial schema. Future changes must use new revisions."""
from alembic import op
from backend.app.database import metadata, seed

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    metadata.create_all(op.get_bind())
    seed(op.get_bind())


def downgrade():
    metadata.drop_all(op.get_bind())
