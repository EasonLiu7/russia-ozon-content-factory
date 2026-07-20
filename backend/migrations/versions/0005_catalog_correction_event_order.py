"""建立纠正事件总序与撤销数据库门禁。"""

from collections.abc import Sequence

from alembic import op


revision: str = "0005_catalog_correction_event_order"
down_revision: str | None = "0004_catalog_snapshot_sku"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                  FROM catalog_corrections AS revoke
             LEFT JOIN catalog_corrections AS target
                    ON target.account_id = revoke.account_id
                   AND target.source_product_id = revoke.source_product_id
                   AND target.snapshot_id = revoke.snapshot_id
                   AND target.id = revoke.supersedes_id
                 WHERE revoke.decision_type = 'CORRECTION_REVOKE'
                   AND (target.id IS NULL
                        OR target.decision_type = 'CORRECTION_REVOKE'
                        OR EXISTS (
                            SELECT 1
                              FROM catalog_corrections AS duplicate
                             WHERE duplicate.account_id = revoke.account_id
                               AND duplicate.source_product_id = revoke.source_product_id
                               AND duplicate.snapshot_id = revoke.snapshot_id
                               AND duplicate.supersedes_id = revoke.supersedes_id
                               AND duplicate.id <> revoke.id
                        ))
            ) THEN
                RAISE EXCEPTION USING MESSAGE = 'CATALOG_CORRECTION_LEGACY_INVALID';
            END IF;
        END;
        $$
        """
    )
    op.execute("CREATE SEQUENCE catalog_corrections_event_order_seq AS bigint")
    op.execute("ALTER TABLE catalog_corrections ADD COLUMN event_order bigint")
    op.execute(
        """
        WITH ordered AS (
            SELECT id, row_number() OVER (ORDER BY created_at, id) AS event_order
              FROM catalog_corrections
        )
        UPDATE catalog_corrections AS correction
           SET event_order = ordered.event_order
          FROM ordered
         WHERE correction.id = ordered.id
        """
    )
    op.execute(
        """
        SELECT setval(
            'catalog_corrections_event_order_seq',
            COALESCE((SELECT max(event_order) FROM catalog_corrections), 0) + 1,
            false
        )
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                  FROM catalog_corrections AS revoke
                  JOIN catalog_corrections AS target
                    ON target.account_id = revoke.account_id
                   AND target.source_product_id = revoke.source_product_id
                   AND target.snapshot_id = revoke.snapshot_id
                   AND target.id = revoke.supersedes_id
                 WHERE revoke.decision_type = 'CORRECTION_REVOKE'
                   AND target.event_order >= revoke.event_order
            ) THEN
                RAISE EXCEPTION USING MESSAGE = 'CATALOG_CORRECTION_LEGACY_INVALID';
            END IF;
        END;
        $$
        """
    )
    op.execute(
        "ALTER TABLE catalog_corrections ALTER COLUMN event_order SET NOT NULL"
    )
    op.execute(
        "ALTER TABLE catalog_corrections ALTER COLUMN event_order "
        "SET DEFAULT nextval('catalog_corrections_event_order_seq'::regclass)"
    )
    op.execute(
        "ALTER SEQUENCE catalog_corrections_event_order_seq "
        "OWNED BY catalog_corrections.event_order"
    )
    op.create_unique_constraint(
        "uq_catalog_corrections_event_order",
        "catalog_corrections",
        ["event_order"],
    )
    op.create_unique_constraint(
        "uq_catalog_corrections_scope_supersedes",
        "catalog_corrections",
        ["account_id", "source_product_id", "snapshot_id", "supersedes_id"],
    )
    op.execute(
        """
        CREATE FUNCTION catalog_guard_correction_supersede()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            target catalog_corrections%ROWTYPE;
        BEGIN
            IF NEW.decision_type IS DISTINCT FROM 'CORRECTION_REVOKE' THEN
                RETURN NEW;
            END IF;

            SELECT correction.*
              INTO target
              FROM catalog_corrections AS correction
             WHERE correction.account_id = NEW.account_id
               AND correction.source_product_id = NEW.source_product_id
               AND correction.snapshot_id = NEW.snapshot_id
               AND correction.id = NEW.supersedes_id;

            IF NOT FOUND
               OR target.decision_type = 'CORRECTION_REVOKE'
               OR target.event_order >= NEW.event_order
               OR EXISTS (
                    SELECT 1
                      FROM catalog_corrections AS prior
                     WHERE prior.account_id = NEW.account_id
                       AND prior.source_product_id = NEW.source_product_id
                       AND prior.snapshot_id = NEW.snapshot_id
                       AND prior.supersedes_id = NEW.supersedes_id
               )
            THEN
                RAISE EXCEPTION USING MESSAGE = 'CATALOG_CORRECTION_SUPERSEDE_INVALID';
            END IF;

            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """CREATE TRIGGER trg_catalog_corrections_supersede_guard
        BEFORE INSERT ON catalog_corrections
        FOR EACH ROW EXECUTE FUNCTION catalog_guard_correction_supersede()"""
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER trg_catalog_corrections_supersede_guard ON catalog_corrections"
    )
    op.execute("DROP FUNCTION catalog_guard_correction_supersede()")
    op.drop_constraint(
        "uq_catalog_corrections_scope_supersedes",
        "catalog_corrections",
        type_="unique",
    )
    op.drop_constraint(
        "uq_catalog_corrections_event_order",
        "catalog_corrections",
        type_="unique",
    )
    op.execute("ALTER SEQUENCE catalog_corrections_event_order_seq OWNED BY NONE")
    op.execute(
        "ALTER TABLE catalog_corrections ALTER COLUMN event_order DROP DEFAULT"
    )
    op.execute("ALTER TABLE catalog_corrections DROP COLUMN event_order")
    op.execute("DROP SEQUENCE catalog_corrections_event_order_seq")
