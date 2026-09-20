"""Keyword retrieval for the three resource tables."""

import re
from contextlib import closing

import psycopg2.extras

from app.db import get_connection


TOP_K = 10
MAX_KEYWORDS = 24
STOP_WORDS = {
    "i", "want", "to", "find", "and", "the", "a", "an",
    "for", "of", "in", "on", "with", "is", "are", "my",
}

# All identifiers below are fixed in code; only keyword values are SQL parameters.
TABLES = (
    ("faculty", "faculty", "name", "expertise", "profile_url",
     (("name", 3), ("department", 2), ("research_keywords", 2),
      ("expertise", 1), ("search_text", 2))),
    ("additional_resources", "additional_resource", "title", "description", "url",
     (("title", 3), ("category", 2), ("subcategory", 2),
      ("description", 1), ("search_text", 2))),
    ("research_opportunities", "research_opportunity", "title", "description", "source_url",
     (("title", 3), ("faculty", 2), ("skills", 2),
      ("description", 1), ("search_text", 2))),
)


def extract_keywords(question: str):
    words = re.findall(r"\w+", question.lower())
    return list(dict.fromkeys(
        word for word in words if word not in STOP_WORDS and len(word) > 1
    ))[:MAX_KEYWORDS]


def _search_table(cursor, table, resource_type, name_col, desc_col, url_col,
                  fields, keywords):
    score_terms = []
    params = []
    for keyword in keywords:
        for column, weight in fields:
            score_terms.append(
                f"CASE WHEN strpos(lower(coalesce({column}::text, '')), %s) > 0 "
                f"THEN {weight} ELSE 0 END"
            )
            params.append(keyword)

    columns = ", ".join(dict.fromkeys(
        [name_col, desc_col, url_col, *(column for column, _ in fields)]
    ))
    score_sql = " + ".join(score_terms)
    cursor.execute(
        f"SELECT * FROM (SELECT {columns}, ({score_sql}) AS score "
        f"FROM {table}) AS ranked WHERE score > 0 "
        "ORDER BY score DESC LIMIT %s",
        [*params, TOP_K],
    )

    results = []
    for row in cursor.fetchall():
        matched = sorted({keyword for keyword in keywords
                          if any(keyword in str(row.get(column) or "").lower()
                                 for column, _ in fields)})
        results.append({
            "name": row.get(name_col) or "",
            "type": resource_type,
            "description": row.get(desc_col) or "",
            "url": row.get(url_col) or "",
            "score": row["score"],
            "why_matched": f"Matched keywords: {', '.join(matched)}",
        })
    return results


def search_all_resources(question: str):
    keywords = extract_keywords(question)
    if not keywords:
        return []

    with closing(get_connection()) as connection:
        with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            results = []
            for spec in TABLES:
                results.extend(_search_table(cursor, *spec, keywords))

    results.sort(key=lambda resource: resource["score"], reverse=True)
    unique = []
    seen_urls = set()
    for resource in results:
        url = resource["url"].strip()
        if url and url in seen_urls:
            continue
        if url:
            seen_urls.add(url)
        unique.append(resource)
        if len(unique) == TOP_K:
            break
    return unique
