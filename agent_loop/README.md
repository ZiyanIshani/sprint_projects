# Mock CRM (Postgres)

A fake Salesforce-style CRM for building and evaluating agents. The data is reproducible: the same `--seed` and `--anchor` always produce the same rows.

## Quickstart

```bash
docker compose up -d                        # starts Postgres 16 and creates the tables
uv sync                                     # creates .venv with faker + psycopg
uv run ../seed.py                              # 300 accounts, seed 42, "today" = 2026-12-01
psql postgresql://crm:crm@localhost:5432/crm
```

As the agent grows, add its dependencies with `uv add langgraph ...`; they'll go into this same `pyproject.toml`.

Re-running `uv run seed.py` wipes the tables and reloads them. Options: `--accounts 1000`, `--seed 7`, `--anchor 2026-12-15`.

To start from a clean slate (for example, after editing `schema.sql`): `docker compose down -v && docker compose up -d`.

## Logins

| User       | Password   | Use it for                                                             |
| ---------- | ---------- | ---------------------------------------------------------------------- |
| `crm`      | `crm`      | Seeding and admin work                                                 |
| `agent_ro` | `agent_ro` | **The agent.** It's SELECT-only, so a bad tool call can't change data. |

## Tables

| Table           | What's in it                                                                                                                                     |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| `users`         | 38 Northwind employees: sales reps and managers (east, west, enterprise teams), support agents, and one admin. `manager_id` forms the org chart. |
| `accounts`      | Customer companies, each with a tier (enterprise / mid_market / smb), a region, and an `owner_id` (the sales rep).                               |
| `contacts`      | People at each account. One per account has `is_primary = true`.                                                                                 |
| `opportunities` | Deals, with stage, amount, probability, close date, `loss_reason` for lost deals, and `last_activity_at`.                                        |
| `cases`         | Support tickets, with status (new / working / escalated / closed), priority, product, and an owner (support agent).                              |
| `activities`    | Calls, emails, meetings, and notes, linked to an account plus an opportunity or a case.                                                          |

Realistic messiness is built in:

- About 20% of open deals are stale (no activity in 30–90 days).
- About 8% of open deals are past their close date.
- Older cases are mostly closed.
- Enterprise accounts have more contacts, bigger deals, and more cases.

`owner_id` on accounts, opportunities, and cases is what you'll build permission-aware tools on. For example: a rep on the east team shouldn't see west-team deals.

## Planted scenarios

These are fixed records with known answers, useful for quick sanity checks and your first eval cases:

- **Acme Corp** (enterprise, east)
  - 3 open cases: a _critical, escalated_ "Duplicate charges on renewal" on Billing API, 9 days old; a high-priority working case; and a new case.
  - A $480k Analytics Cloud expansion in negotiation with **no activity for 45 days** (stale).
  - A $150k Field Service deal in proposal, touched 2 days ago.
- **Globex Industries** (mid-market, west): a $96k Billing API renewal in negotiation, **closing in 10 days**.
- **Initech** (smb, east): 3 closed-lost deals, all with loss reason **price**.

## Tip for evals

Don't hard-code expected answers beyond the planted ones. Write each eval task as a question paired with the SQL that produces its ground truth, for example:

```sql
-- "Which open deals over $100k have gone stale for 30+ days?"
SELECT o.name, o.amount, o.last_activity_at
FROM opportunities o
WHERE o.stage NOT IN ('closed_won', 'closed_lost')
  AND o.amount > 100000
  AND o.last_activity_at < timestamptz '2026-12-01' - interval '30 days';
```

That way, if you change the seed or size, the expected answers regenerate automatically.
