"""One place to open a PostgreSQL connection."""
import pandas as pd

from egx_mi.config import pg_dsn


def connect():
    import psycopg
    return psycopg.connect(pg_dsn())


def read_sql(query: str, params=None) -> pd.DataFrame:
    """Run a SELECT and get a DataFrame back."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(query, params)
        cols = [c.name for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)
