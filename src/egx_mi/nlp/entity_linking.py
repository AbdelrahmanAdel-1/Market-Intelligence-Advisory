"""
Step 1 of the NLP layer: which companies is an article about?

Baseline: exact match of tickers and company names from `company_aliases`.
Writes to `article_companies` with match_method='alias_exact'.
Improve later with NER / an LLM (match_method='ner' / 'llm') and compare precision.

    python -m egx_mi.nlp.entity_linking
"""
import re

from egx_mi.db import connect, read_sql

# Arabic text normalisation: unify alef/yaa/taa-marbuta forms and remove diacritics
_AR = [(re.compile("[إأآا]"), "ا"), (re.compile("ى"), "ي"), (re.compile("ة"), "ه"),
       (re.compile("[ً-ْـ]"), "")]


def normalize(text: str) -> str:
    for pat, rep in _AR:
        text = pat.sub(rep, text)
    return re.sub(r"\s+", " ", text).strip().lower()


def load_aliases():
    df = read_sql("""SELECT company_id, alias_type, alias FROM company_aliases
                     WHERE alias_type IN ('ticker','name_ar','name_en','news_alias')""")
    df["norm"] = df["alias"].map(normalize)
    # tickers must match as whole words; very short names cause false matches
    return df[(df.alias_type == "ticker") | (df.norm.str.len() >= 6)]


def link_new_articles(batch: int = 500) -> int:
    aliases = load_aliases()
    articles = read_sql("""SELECT a.article_id, a.title, coalesce(a.body,'') AS body
                           FROM news_articles a
                           WHERE NOT EXISTS (SELECT 1 FROM article_companies c WHERE c.article_id = a.article_id)
                           LIMIT %s""", (batch,))
    links = []
    for art in articles.itertuples():
        text = normalize(f"{art.title} {art.body}")
        for al in aliases.itertuples():
            pattern = rf"\b{re.escape(al.norm)}\b" if al.alias_type == "ticker" else re.escape(al.norm)
            if re.search(pattern, text):
                links.append((art.article_id, al.company_id))
    links = sorted(set(links))
    with connect() as conn, conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO article_companies (article_id, company_id, match_method, confidence)
               VALUES (%s, %s, 'alias_exact', 1.0) ON CONFLICT DO NOTHING""", links)
        conn.commit()
    return len(links)


if __name__ == "__main__":
    print(f"linked {link_new_articles()} (article, company) pairs")
