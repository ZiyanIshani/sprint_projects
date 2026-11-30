"""Seed the mock CRM database with realistic, reproducible fake data.

Usage:
    uv run seed.py                       # defaults: 300 accounts, seed 42
    uv run seed.py --accounts 1000 --seed 7
    uv run seed.py --dsn postgresql://crm:crm@localhost:5432/crm

Same --seed + --anchor always produces the same data, so eval answers stay stable.
"""

import argparse
import random
from datetime import date, datetime, time, timedelta, timezone

import psycopg
from faker import Faker

PRODUCTS = ["Analytics Cloud", "Billing API", "Field Service", "Mobile SDK", "Data Connect"]

INDUSTRIES = [
    "Manufacturing", "Healthcare", "Retail", "Financial Services", "Logistics",
    "Energy", "Education", "Media", "Hospitality", "Construction", "Software",
]

TITLES = [
    "CTO", "VP of Engineering", "IT Director", "Head of Operations", "Procurement Manager",
    "Data Engineering Lead", "CFO", "Operations Analyst", "Product Manager", "Support Lead",
]

TIER_CONFIG = {
    # weight, employees range, revenue range, deal size range, contacts range
    "enterprise": (0.15, (2_000, 50_000), (5e8, 2e10), (80_000, 600_000), (4, 9)),
    "mid_market": (0.35, (200, 2_000), (2e7, 5e8), (20_000, 120_000), (3, 6)),
    "smb":        (0.50, (10, 200), (1e6, 2e7), (2_000, 25_000), (1, 4)),
}

OPEN_STAGES = {"prospecting": 10, "qualification": 25, "proposal": 50, "negotiation": 75}
LOSS_REASONS = ["price", "went with competitor", "no budget", "project cancelled", "missing feature"]

CASE_TEMPLATES = {
    "Analytics Cloud": [
        ("Dashboard not refreshing", "Dashboards have shown stale data since {when}. Scheduled refresh appears to be failing silently."),
        ("Report export times out", "Exporting the quarterly report to CSV times out after about 2 minutes for large date ranges."),
        ("Wrong totals in revenue chart", "Revenue totals in the summary chart don't match the underlying table. Off by roughly {pct}%."),
    ],
    "Billing API": [
        ("Webhook deliveries failing", "Invoice webhooks are returning 5xx on our side and retries stopped after {n} attempts."),
        ("Duplicate charges on renewal", "{n} customers were charged twice during the renewal run on {when}."),
        ("Rate limit errors in production", "Seeing 429s at well below our contracted limit since {when}."),
    ],
    "Field Service": [
        ("Technician schedule out of sync", "Mobile app shows different appointments than the dispatch console for {n} technicians."),
        ("Work orders stuck in pending", "New work orders created since {when} stay in Pending and never get assigned."),
    ],
    "Mobile SDK": [
        ("App crashes on login after SDK upgrade", "After upgrading the SDK, about {pct}% of Android users crash on login."),
        ("Push notifications delayed", "Push notifications arrive 10 to 30 minutes late since {when}."),
    ],
    "Data Connect": [
        ("Sync job failing for Snowflake", "Nightly sync to Snowflake has failed {n} nights in a row with an auth error."),
        ("Missing records after migration", "Roughly {n} records are missing after the connector migration on {when}."),
        ("Schema change broke pipeline", "An upstream column rename broke the pipeline; need guidance on remapping."),
    ],
}

ACTIVITY_SUBJECTS = {
    "call": ["Discovery call", "Pricing discussion", "Check-in call", "Technical deep dive", "Follow-up call"],
    "email": ["Sent proposal", "Shared case study", "Follow-up on next steps", "Sent contract redlines", "Intro email"],
    "meeting": ["On-site demo", "Executive briefing", "Quarterly business review", "Solution workshop"],
    "note": ["Champion is supportive", "Budget approval pending", "Competitor in the deal", "Legal review started"],
}

CASE_ACTIVITY_SUBJECTS = [
    "Requested logs from customer", "Reproduced issue internally", "Escalated to engineering",
    "Shared workaround", "Customer confirmed fix", "Waiting on customer response",
]


class Gen:
    def __init__(self, seed: int, anchor: date):
        self.r = random.Random(seed)
        self.fake = Faker()
        self.fake.seed_instance(seed)
        self.anchor = datetime.combine(anchor, time(17, 0), tzinfo=timezone.utc)
        self.users, self.accounts, self.contacts = [], [], []
        self.opps, self.cases, self.activities = [], [], []

    # ---------- helpers ----------
    def days_ago(self, lo: int, hi: int) -> datetime:
        d = self.anchor - timedelta(days=self.r.randint(lo, hi), minutes=self.r.randint(0, 600))
        return d.replace(second=0, microsecond=0)

    def between(self, start: datetime, end: datetime) -> datetime:
        if end <= start:
            return start
        secs = int((end - start).total_seconds())
        return (start + timedelta(seconds=self.r.randint(0, secs))).replace(second=0, microsecond=0)

    # ---------- users ----------
    def add_user(self, role, team, manager_id=None):
        uid = len(self.users) + 1
        first, last = self.fake.first_name(), self.fake.last_name()
        self.users.append(dict(
            id=uid, full_name=f"{first} {last}",
            email=f"{first}.{last}{uid}@northwind.example".lower(),
            role=role, team=team, manager_id=manager_id,
            created_at=self.days_ago(400, 1500),
        ))
        return uid

    def make_users(self):
        admin = self.add_user("admin", "ops")
        self.reps = {}
        for team, n in [("east", 8), ("west", 8), ("enterprise", 5)]:
            mgr = self.add_user("sales_manager", team, admin)
            self.reps[team] = [self.add_user("sales_rep", team, mgr) for _ in range(n)]
        smgr = self.add_user("support_manager", "support", admin)
        self.support = [self.add_user("support_agent", "support", smgr) for _ in range(12)]

    # ---------- accounts & contacts ----------
    def add_account(self, name, tier, region=None, industry=None):
        _, emp, rev, _, _ = TIER_CONFIG[tier]
        region = region or self.r.choice(["east", "west"])
        owner_pool = self.reps["enterprise"] if tier == "enterprise" else self.reps[region]
        aid = len(self.accounts) + 1
        slug = "".join(c for c in name.lower() if c.isalnum())[:20]
        self.accounts.append(dict(
            id=aid, name=name, industry=industry or self.r.choice(INDUSTRIES), tier=tier, region=region,
            annual_revenue=round(self.r.uniform(*rev), -3), employee_count=self.r.randint(*emp),
            website=f"https://www.{slug}.example", billing_city=self.fake.city(),
            billing_state=self.fake.state_abbr(), owner_id=self.r.choice(owner_pool),
            created_at=self.days_ago(200, 1100),
        ))
        self.make_contacts(self.accounts[-1])
        return self.accounts[-1]

    def make_contacts(self, acct):
        lo, hi = TIER_CONFIG[acct["tier"]][4]
        domain = acct["website"].removeprefix("https://www.")
        for i in range(self.r.randint(lo, hi)):
            first, last = self.fake.first_name(), self.fake.last_name()
            self.contacts.append(dict(
                id=len(self.contacts) + 1, account_id=acct["id"], first_name=first, last_name=last,
                title=self.r.choice(TITLES), email=f"{first}.{last}@{domain}".lower(),
                phone=self.fake.numerify("###-###-####"), is_primary=(i == 0),
                created_at=self.between(acct["created_at"], self.anchor),
            ))

    def contacts_for(self, account_id):
        return [c for c in self.contacts if c["account_id"] == account_id]

    # ---------- activities ----------
    def add_activity(self, acct, when, owner_id, opp_id=None, case_id=None, type_=None, subject=None):
        type_ = type_ or self.r.choice(list(ACTIVITY_SUBJECTS))
        contacts = self.contacts_for(acct["id"])
        subject = subject or self.r.choice(ACTIVITY_SUBJECTS[type_])
        self.activities.append(dict(
            id=len(self.activities) + 1, type=type_, subject=subject,
            body=self.fake.sentence(nb_words=14), account_id=acct["id"],
            contact_id=self.r.choice(contacts)["id"] if contacts else None,
            opportunity_id=opp_id, case_id=case_id, owner_id=owner_id, occurred_at=when,
        ))

    # ---------- opportunities ----------
    def add_opp(self, acct, stage, amount=None, close_date=None, created_at=None,
                last_activity_days_ago=None, product=None, kind=None, loss_reason=None):
        product = product or self.r.choice(PRODUCTS)
        kind = kind or self.r.choice(["New Business", "Expansion", "Renewal"])
        amount = amount or round(self.r.uniform(*TIER_CONFIG[acct["tier"]][3]), -2)
        created_at = created_at or self.between(acct["created_at"], self.anchor - timedelta(days=20))
        is_open = stage in OPEN_STAGES
        if close_date is None:
            if is_open:
                # ~8% of open deals are overdue (close date already passed)
                offset = self.r.randint(-30, -1) if self.r.random() < 0.08 else self.r.randint(5, 150)
                close_date = (self.anchor + timedelta(days=offset)).date()
            else:
                close_date = self.between(created_at + timedelta(days=14), self.anchor).date()
        probability = OPEN_STAGES.get(stage, 100 if stage == "closed_won" else 0)
        if stage == "closed_lost" and loss_reason is None:
            loss_reason = self.r.choice(LOSS_REASONS)

        oid = len(self.opps) + 1
        opp = dict(
            id=oid, account_id=acct["id"], owner_id=acct["owner_id"],
            name=f"{acct['name']} - {product} {kind}", product=product, stage=stage,
            amount=amount, probability=probability, close_date=close_date, loss_reason=loss_reason,
            created_at=created_at, last_activity_at=None,
        )
        self.opps.append(opp)

        # Activity timeline. Open deals: ~20% go stale (no touch in 30-90 days).
        if is_open:
            if last_activity_days_ago is None and self.r.random() < 0.20:
                last_activity_days_ago = self.r.randint(30, 90)
            end = self.anchor - timedelta(days=last_activity_days_ago or self.r.randint(0, 10))
        else:
            end = datetime.combine(close_date, time(16, 0), tzinfo=timezone.utc)
        end = max(end, created_at)
        n = self.r.randint(2, 7)
        times = sorted(self.between(created_at, end) for _ in range(n - 1)) + [end]
        for t in times:
            self.add_activity(acct, t, acct["owner_id"], opp_id=oid)
        opp["last_activity_at"] = times[-1]
        return opp

    def make_opps(self, acct):
        for _ in range(self.r.choices([0, 1, 2, 3, 4, 5], [10, 25, 25, 20, 12, 8])[0]):
            stage = self.r.choices(
                ["prospecting", "qualification", "proposal", "negotiation", "closed_won", "closed_lost"],
                [12, 14, 12, 8, 30, 24],
            )[0]
            self.add_opp(acct, stage)

    # ---------- cases ----------
    def add_case(self, acct, status=None, priority=None, created_days_ago=None, product=None, template=None):
        product = product or self.r.choice(PRODUCTS)
        subj, desc = template or self.r.choice(CASE_TEMPLATES[product])
        created_at = self.days_ago(created_days_ago, created_days_ago) if created_days_ago is not None \
            else self.days_ago(0, 365)
        age = (self.anchor - created_at).days
        if status is None:
            p_closed = 0.1 if age < 7 else 0.55 if age < 30 else 0.92
            status = "closed" if self.r.random() < p_closed else self.r.choices(
                ["new", "working", "escalated"], [3, 6, 1])[0]
        priority = priority or self.r.choices(["low", "medium", "high", "critical"], [30, 40, 22, 8])[0]
        closed_at = self.between(created_at + timedelta(hours=2), min(created_at + timedelta(days=21), self.anchor)) \
            if status == "closed" else None
        contacts = self.contacts_for(acct["id"])
        cid = len(self.cases) + 1
        when = (created_at - timedelta(days=self.r.randint(0, 3))).strftime("%b %d")
        case = dict(
            id=cid, account_id=acct["id"],
            contact_id=self.r.choice(contacts)["id"] if contacts else None,
            owner_id=self.r.choice(self.support), subject=subj,
            description=desc.format(when=when, n=self.r.randint(2, 40), pct=self.r.randint(3, 25)),
            product=product, status=status, priority=priority,
            origin=self.r.choice(["email", "phone", "web", "chat"]),
            created_at=created_at, closed_at=closed_at,
        )
        self.cases.append(case)
        end = closed_at or self.anchor
        for t in sorted(self.between(created_at, end) for _ in range(self.r.randint(1, 4))):
            self.add_activity(acct, t, case["owner_id"], case_id=cid,
                              type_=self.r.choice(["email", "note", "call"]),
                              subject=self.r.choice(CASE_ACTIVITY_SUBJECTS))
        return case

    def make_cases(self, acct):
        lam = {"enterprise": 6, "mid_market": 3, "smb": 1.2}[acct["tier"]]
        n = min(int(self.r.expovariate(1 / lam)), 20)
        for _ in range(n):
            self.add_case(acct)

    # ---------- planted scenarios (documented in README, handy for evals) ----------
    def make_planted(self):
        acme = self.add_account("Acme Corp", "enterprise", region="east", industry="Manufacturing")
        self.add_case(acme, status="escalated", priority="critical", created_days_ago=9, product="Billing API",
                      template=CASE_TEMPLATES["Billing API"][1])
        self.add_case(acme, status="working", priority="high", created_days_ago=4, product="Analytics Cloud")
        self.add_case(acme, status="new", priority="medium", created_days_ago=1, product="Data Connect")
        self.add_opp(acme, "negotiation", amount=480_000, product="Analytics Cloud", kind="Expansion",
                     last_activity_days_ago=45)
        self.add_opp(acme, "proposal", amount=150_000, product="Field Service", kind="New Business",
                     last_activity_days_ago=2)

        globex = self.add_account("Globex Industries", "mid_market", region="west", industry="Logistics")
        self.add_opp(globex, "negotiation", amount=96_000, product="Billing API", kind="Renewal",
                     close_date=(self.anchor + timedelta(days=10)).date(), last_activity_days_ago=3)

        initech = self.add_account("Initech", "smb", region="east", industry="Software")
        for product in ["Mobile SDK", "Data Connect", "Analytics Cloud"]:
            self.add_opp(initech, "closed_lost", product=product, kind="New Business", loss_reason="price")

    def build(self, n_accounts: int):
        self.make_users()
        self.make_planted()
        used = {a["name"] for a in self.accounts}
        for _ in range(n_accounts - len(self.accounts)):
            name = self.fake.company()
            while name in used:
                name = self.fake.company()
            used.add(name)
            tier = self.r.choices(list(TIER_CONFIG), [c[0] for c in TIER_CONFIG.values()])[0]
            acct = self.add_account(name, tier)
            self.make_opps(acct)
            self.make_cases(acct)


TABLES = ["users", "accounts", "contacts", "opportunities", "cases", "activities"]


def load(conn, g: Gen):
    data = dict(users=g.users, accounts=g.accounts, contacts=g.contacts,
                opportunities=g.opps, cases=g.cases, activities=g.activities)
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE")
        for table in TABLES:
            rows = data[table]
            cols = list(rows[0])
            with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as copy:
                for row in rows:
                    copy.write_row([row[c] for c in cols])
            # keep SERIAL sequences in sync with the explicit ids we inserted
            cur.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT MAX(id) FROM {table}))")
    conn.commit()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dsn", default="postgresql://crm:crm@localhost:5432/crm")
    p.add_argument("--accounts", type=int, default=300)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--anchor", type=date.fromisoformat, default=date(2026, 12, 1),
                   help="the 'today' the data is generated relative to (default 2026-12-01)")
    args = p.parse_args()

    g = Gen(args.seed, args.anchor)
    g.build(args.accounts)
    with psycopg.connect(args.dsn) as conn:
        load(conn, g)
    print(f"Seeded {len(g.users)} users, {len(g.accounts)} accounts, {len(g.contacts)} contacts, "
          f"{len(g.opps)} opportunities, {len(g.cases)} cases, {len(g.activities)} activities "
          f"(seed={args.seed}, anchor={args.anchor})")


if __name__ == "__main__":
    main()