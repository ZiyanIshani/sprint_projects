-- Mock CRM schema, loosely modeled on Salesforce standard objects.
-- Users own records (owner_id), which gives you something to build
-- permission-aware tools on later.

DROP TABLE IF EXISTS activities, cases, opportunities, contacts, accounts, users CASCADE;

CREATE TABLE users (
    id          SERIAL PRIMARY KEY,
    full_name   TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE,
    role        TEXT NOT NULL CHECK (role IN ('sales_rep', 'sales_manager', 'support_agent', 'support_manager', 'admin')),
    team        TEXT NOT NULL CHECK (team IN ('east', 'west', 'enterprise', 'support', 'ops')),
    manager_id  INT REFERENCES users(id),
    created_at  TIMESTAMPTZ NOT NULL
);

CREATE TABLE accounts (
    id              SERIAL PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    industry        TEXT NOT NULL,
    tier            TEXT NOT NULL CHECK (tier IN ('enterprise', 'mid_market', 'smb')),
    region          TEXT NOT NULL CHECK (region IN ('east', 'west')),
    annual_revenue  NUMERIC(14, 2),
    employee_count  INT,
    website         TEXT,
    billing_city    TEXT,
    billing_state   TEXT,
    owner_id        INT NOT NULL REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL
);

CREATE TABLE contacts (
    id          SERIAL PRIMARY KEY,
    account_id  INT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    first_name  TEXT NOT NULL,
    last_name   TEXT NOT NULL,
    title       TEXT,
    email       TEXT NOT NULL,
    phone       TEXT,
    is_primary  BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL
);

CREATE TABLE opportunities (
    id                SERIAL PRIMARY KEY,
    account_id        INT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    owner_id          INT NOT NULL REFERENCES users(id),
    name              TEXT NOT NULL,
    product           TEXT NOT NULL,
    stage             TEXT NOT NULL CHECK (stage IN ('prospecting', 'qualification', 'proposal', 'negotiation', 'closed_won', 'closed_lost')),
    amount            NUMERIC(12, 2) NOT NULL,
    probability       INT NOT NULL CHECK (probability BETWEEN 0 AND 100),
    close_date        DATE NOT NULL,
    loss_reason       TEXT,
    created_at        TIMESTAMPTZ NOT NULL,
    last_activity_at  TIMESTAMPTZ
);

CREATE TABLE cases (
    id           SERIAL PRIMARY KEY,
    account_id   INT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    contact_id   INT REFERENCES contacts(id),
    owner_id     INT NOT NULL REFERENCES users(id),
    subject      TEXT NOT NULL,
    description  TEXT NOT NULL,
    product      TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('new', 'working', 'escalated', 'closed')),
    priority     TEXT NOT NULL CHECK (priority IN ('low', 'medium', 'high', 'critical')),
    origin       TEXT NOT NULL CHECK (origin IN ('email', 'phone', 'web', 'chat')),
    created_at   TIMESTAMPTZ NOT NULL,
    closed_at    TIMESTAMPTZ,
    CHECK ((status = 'closed') = (closed_at IS NOT NULL))
);

CREATE TABLE activities (
    id              SERIAL PRIMARY KEY,
    type            TEXT NOT NULL CHECK (type IN ('call', 'email', 'meeting', 'note')),
    subject         TEXT NOT NULL,
    body            TEXT,
    account_id      INT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    contact_id      INT REFERENCES contacts(id),
    opportunity_id  INT REFERENCES opportunities(id) ON DELETE CASCADE,
    case_id         INT REFERENCES cases(id) ON DELETE CASCADE,
    owner_id        INT NOT NULL REFERENCES users(id),
    occurred_at     TIMESTAMPTZ NOT NULL
);

CREATE INDEX ON accounts (owner_id);
CREATE INDEX ON contacts (account_id);
CREATE INDEX ON opportunities (account_id);
CREATE INDEX ON opportunities (owner_id, stage);
CREATE INDEX ON cases (account_id);
CREATE INDEX ON cases (owner_id, status);
CREATE INDEX ON activities (account_id, occurred_at);
CREATE INDEX ON activities (opportunity_id);
CREATE INDEX ON activities (case_id);

-- Read-only login for the agent, so a bad tool call can't change data.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agent_ro') THEN
        CREATE ROLE agent_ro LOGIN PASSWORD 'agent_ro';
    END IF;
END $$;
GRANT CONNECT ON DATABASE crm TO agent_ro;
GRANT USAGE ON SCHEMA public TO agent_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO agent_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO agent_ro;