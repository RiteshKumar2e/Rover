"""Server-only deployments: convert static sites into web services

Rover no longer hosts static sites. Every service runs as a managed server process; front-end builds
(React/Vite, ...) are served by Rover's Node.js production server, Next.js by `next start`.

Existing static-site records keep their id, repository, environment variables, domains, deployment
history and owner. Only how they are built changes:
  * services.kind 'static_site' -> 'web_service'
  * service_configurations.runtime 'static' -> 'auto', so the next deploy detects the framework again
    and suggests the server start command;
  * their static-only settings (publish directory, port 8080 and the overrides that pinned them) are
    cleared, because they described an nginx image that is no longer built.
The services need a redeploy to run as web services; nothing is started or deleted here.
On 2026-12-04 this affected 7 services, none of them live (all had status 'failed').

Downgrade is a no-op: the converted rows are not marked, and static hosting no longer exists to return to.

Revision ID: 0008
Revises: 0007
"""
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE service_configurations
        SET runtime = 'auto', publish_directory = '', port = 10000, overridden_fields = '[]'
        WHERE runtime = 'static'
           OR service_id IN (SELECT id FROM services WHERE kind = 'static_site')
    """)
    op.execute("UPDATE services SET kind = 'web_service' WHERE kind = 'static_site'")


def downgrade() -> None:
    # The converted rows are not marked, so a downgrade cannot tell them apart from real web services.
    pass
