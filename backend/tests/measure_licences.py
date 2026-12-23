"""Run python -m tests.measure_licences with a PostgreSQL role able to create databases."""

from contextlib import contextmanager
from statistics import median
from time import perf_counter

from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.db.session import session
from app.main import app
from app.seed import seed
from tests.conftest import disposable
from tests.test_licences import AN, AS, DAY, ORG, STAFF, A, login, sid


def measure() -> None:
    with contextmanager(disposable)() as engine:
        with Session(engine) as db, TestClient(app) as http:
            seed(db, reference=DAY)
            db.execute(
                text("UPDATE subscriptions SET quantity=1100 WHERE id=:sid"),
                dict(sid=sid()),
            )
            db.execute(
                text("""INSERT INTO employees(organization_id,name,reference,work_email,job_title,status,start_date)
        SELECT :org, 'Test '||i,'BENCH-'||i,'bench'||i||'@example.com','Tester','ACTIVE','2025-01-01'
        FROM generate_series(1,1000) i"""),
                dict(org=ORG),
            )
            db.execute(
                text("""INSERT INTO assignments(organization_id,employee_id,subscription_id,assigned_on,source)
        SELECT :org,id,:sid,'2026-12-01','SYNTHETIC' FROM employees WHERE organization_id=:org AND reference LIKE 'BENCH-%'"""),
                dict(org=ORG, sid=sid()),
            )
            db.execute(
                text("""INSERT INTO usage_observations(organization_id,assignment_id,source,observed_on,coverage_start,coverage_end)
        SELECT :org,id,'SYNTHETIC','2027-01-01','2026-12-01','2027-01-01' FROM assignments WHERE organization_id=:org AND assigned_on='2026-12-01'"""),
                dict(org=ORG),
            )
            db.commit()
            db.execute(
                text(
                    "ANALYZE employees, assignments, usage_observations, subscriptions"
                )
            )
            app.dependency_overrides[session] = lambda: db
            try:
                login(db, http)
                counter: list[int] = []

                def count(*args: object) -> None:
                    counter.append(1)

                event.listen(engine, "before_cursor_execute", count)
                for path in [STAFF, AN, A]:
                    url = path + AS + "&limit=25"
                    warm = http.get(url)
                    assert warm.status_code == 200
                    if path == AN:
                        assert warm.json()["totals"]["assigned"] == 1057
                    timings = []
                    for _ in range(10):
                        counter.clear()
                        start = perf_counter()
                        assert http.get(url).status_code == 200
                        timings.append((perf_counter() - start) * 1000)
                    print(
                        path,
                        "SQL count",
                        len(counter),
                        "median ms",
                        round(median(timings), 2),
                        "max ms",
                        round(max(timings), 2),
                    )
            finally:
                app.dependency_overrides.clear()


if __name__ == "__main__":
    measure()
