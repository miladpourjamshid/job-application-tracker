import os
import shutil
import sqlite3
import subprocess


def _run_alembic(*arguments: str, database_url: str) -> subprocess.CompletedProcess[str]:
    executable = shutil.which("alembic")
    assert executable is not None, "Alembic CLI is not installed"
    return subprocess.run(
        [executable, *arguments],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "DATABASE_URL": database_url},
    )


def test_migrations_upgrade_and_downgrade_cleanly(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'migration.db'}"

    upgrade = _run_alembic("upgrade", "head", database_url=database_url)
    assert upgrade.returncode == 0, upgrade.stderr

    downgrade = _run_alembic("downgrade", "base", database_url=database_url)
    assert downgrade.returncode == 0, downgrade.stderr

    re_upgrade = _run_alembic("upgrade", "head", database_url=database_url)
    assert re_upgrade.returncode == 0, re_upgrade.stderr


def test_company_ownership_migration_splits_shared_companies(tmp_path):
    database_path = tmp_path / "ownership.db"
    database_url = f"sqlite:///{database_path}"
    before = _run_alembic("upgrade", "20261227_06", database_url=database_url)
    assert before.returncode == 0, before.stderr

    connection = sqlite3.connect(database_path)
    connection.executescript(
        """
        INSERT INTO users (id, email, password_hash)
            VALUES (10, 'a@example.com', 'x'), (11, 'b@example.com', 'x');
        INSERT INTO companies (id, name) VALUES (1, 'Shared'), (2, 'Unused');
        INSERT INTO contacts (id, company_id, name) VALUES (1, 1, 'Recruiter');
        INSERT INTO job_applications
            (id, user_id, company_id, company, role, status, applied_date)
            VALUES (1, 10, 1, 'Shared', 'Dev', 'APPLIED', '2026-01-01'),
                   (2, 11, 1, 'Shared', 'Dev', 'APPLIED', '2026-01-01');
        INSERT INTO interviews
            (id, application_id, contact_id, interview_type, status, scheduled_at)
            VALUES (1, 1, 1, 'phone', 'scheduled', '2026-02-01'),
                   (2, 2, 1, 'phone', 'scheduled', '2026-02-01');
        """
    )
    connection.close()

    after = _run_alembic("upgrade", "head", database_url=database_url)
    assert after.returncode == 0, after.stderr

    connection = sqlite3.connect(database_path)
    owners = connection.execute(
        """
        SELECT a.user_id, c.user_id, contact_company.user_id, contacts.name
        FROM job_applications a
        JOIN companies c ON c.id = a.company_id
        JOIN interviews i ON i.application_id = a.id
        JOIN contacts ON contacts.id = i.contact_id
        JOIN companies contact_company ON contact_company.id = contacts.company_id
        ORDER BY a.id
        """
    ).fetchall()
    unused_owner = connection.execute(
        """
        SELECT users.email FROM companies
        JOIN users ON users.id = companies.user_id WHERE companies.name = 'Unused'
        """
    ).fetchone()
    connection.close()
    assert owners == [(10, 10, 10, "Recruiter"), (11, 11, 11, "Recruiter")]
    assert unused_owner == ("legacy@local.invalid",)

    downgrade = _run_alembic("downgrade", "20261227_06", database_url=database_url)
    assert downgrade.returncode == 0, downgrade.stderr
    connection = sqlite3.connect(database_path)
    names = connection.execute("SELECT name FROM companies ORDER BY name").fetchall()
    connection.close()
    assert names == [("Shared",), ("Unused",)]
