"""Static checks on the Flyway migrations in db/migration/ (no database needed).

CI also applies them to a real PostgreSQL (see the `migrations` job in .github/workflows/ci.yml).
"""
import pathlib
import re

MIGRATIONS = pathlib.Path(__file__).resolve().parents[2] / "db" / "migration"
VERSIONED = re.compile(r"^V(\d+)__[a-z0-9_]+\.sql$")
REPEATABLE = re.compile(r"^R__[a-z0-9_]+\.sql$")

EXPECTED_TABLES = 18   # + flyway_schema_history in a real database = 19
EXPECTED_VIEWS = 4


def _strip_comments(sql):
    return re.sub(r"--[^\n]*", "", sql)


def _versioned():
    """Versioned migrations in the order Flyway applies them."""
    files = [p for p in MIGRATIONS.glob("*.sql") if VERSIONED.match(p.name)]
    return sorted(files, key=lambda p: int(VERSIONED.match(p.name).group(1)))


def _all_files():
    return sorted(MIGRATIONS.glob("*.sql"))


def test_file_names_follow_flyway_convention():
    bad = [p.name for p in _all_files() if not (VERSIONED.match(p.name) or REPEATABLE.match(p.name))]
    assert not bad, f"Rename to V<n>__<words>.sql or R__<words>.sql: {bad}"


def test_versions_are_unique_and_without_gaps():
    numbers = [int(VERSIONED.match(p.name).group(1)) for p in _versioned()]
    assert numbers == list(range(1, len(numbers) + 1)), numbers


def test_no_explicit_transactions():
    # Flyway already wraps every migration in a transaction on PostgreSQL.
    for p in _all_files():
        sql = _strip_comments(p.read_text(encoding="utf-8"))
        assert not re.search(r"^\s*(BEGIN|COMMIT|ROLLBACK)\s*;", sql, re.I | re.M), p.name


def test_views_only_in_repeatable_migration():
    for p in _versioned():
        sql = _strip_comments(p.read_text(encoding="utf-8"))
        assert not re.search(r"\bCREATE\s+(OR\s+REPLACE\s+)?VIEW\b", sql, re.I), f"{p.name}: put views in R__views.sql"


def test_foreign_keys_point_to_same_or_earlier_file():
    created = set()
    for p in _versioned():
        sql = _strip_comments(p.read_text(encoding="utf-8"))
        created |= {t.lower() for t in re.findall(r"CREATE\s+TABLE\s+(\w+)", sql, re.I)}
        for target in re.findall(r"REFERENCES\s+(\w+)", sql, re.I):
            assert target.lower() in created, f"{p.name}: FK to {target}, not created in this or an earlier file"


def test_expected_table_and_view_counts():
    tables, views = set(), set()
    for p in _all_files():
        sql = _strip_comments(p.read_text(encoding="utf-8"))
        tables |= {t.lower() for t in re.findall(r"CREATE\s+TABLE\s+(\w+)", sql, re.I)}
        views |= {v.lower() for v in re.findall(r"CREATE\s+VIEW\s+(\w+)", sql, re.I)}
    assert len(tables) == EXPECTED_TABLES, sorted(tables)
    assert len(views) == EXPECTED_VIEWS, sorted(views)


def test_views_are_dropped_before_they_are_created():
    sql = _strip_comments((MIGRATIONS / "R__views.sql").read_text(encoding="utf-8"))
    created = re.findall(r"CREATE\s+VIEW\s+(\w+)", sql, re.I)
    dropped = re.findall(r"DROP\s+VIEW\s+IF\s+EXISTS\s+(\w+)\s+CASCADE", sql, re.I)
    assert set(created) == set(dropped)
    first_create = re.search(r"CREATE\s+VIEW", sql, re.I).start()
    assert all(m.start() < first_create for m in re.finditer(r"DROP\s+VIEW", sql, re.I))
