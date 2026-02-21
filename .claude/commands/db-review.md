# /db-review — Database Schema Review

Delegate to the `database-reviewer` agent.

## Instructions

1. Read CLAUDE.md for project context
2. Find all SQL files: `migrations/*.sql`
3. Review each file using the full checklist from the database-reviewer agent
4. Also check for cross-file consistency:
   - Foreign keys reference tables that actually exist in prior migrations
   - Table names in embeddings.source_table CHECK (if exists) include all relevant tables
   - updated_at triggers are defined before being referenced
5. Output the full review with classifications (🔴 🟡 🟢)
6. End with summary table and recommended fix order

## Usage

```
/db-review                    # Review all migrations
/db-review migrations/003*    # Review specific migration
```
