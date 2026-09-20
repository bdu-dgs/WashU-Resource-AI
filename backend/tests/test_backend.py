import unittest
from unittest.mock import patch

import psycopg2
from fastapi.testclient import TestClient

from app.ai import AIServiceUnavailable
from app.crud import extract_keywords, search_all_resources
from app.main import app


class FakeCursor:
    def __init__(self):
        self.queries = []
        self.table = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params):
        self.queries.append((query, params))
        self.table = next(table for table in
                          ("faculty", "additional_resources", "research_opportunities")
                          if f"FROM {table}" in query)

    def fetchall(self):
        if self.table == "faculty":
            return [{"name": "AI Lab", "expertise": None,
                     "profile_url": "https://example.edu/ai", "score": 6,
                     "search_text": "AI research"}]
        if self.table == "additional_resources":
            return [{"title": "AI Lab", "description": "Research",
                     "url": "https://example.edu/ai", "score": 5,
                     "search_text": "AI research"}]
        return [{"title": "Research role", "description": "AI projects",
                 "source_url": "https://example.edu/role", "score": 8,
                 "search_text": "AI research"}]


class FakeConnection:
    def __init__(self):
        self.cursor_instance = FakeCursor()
        self.closed = False

    def cursor(self, **_kwargs):
        return self.cursor_instance

    def close(self):
        self.closed = True


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_retrieval_ranks_and_deduplicates_with_one_connection(self):
        connection = FakeConnection()
        with patch("app.crud.get_connection", return_value=connection) as connect:
            results = search_all_resources("AI, research and AI")

        self.assertEqual(extract_keywords("AI, research and AI"), ["ai", "research"])
        self.assertEqual([item["name"] for item in results], ["Research role", "AI Lab"])
        self.assertEqual(results[1]["description"], "")
        self.assertTrue(connection.closed)
        connect.assert_called_once()
        self.assertEqual(len(connection.cursor_instance.queries), 3)
        for query, params in connection.cursor_instance.queries:
            self.assertIn("ORDER BY score DESC LIMIT %s", query)
            self.assertEqual(params[-1], 10)

    def test_connection_closes_on_query_error(self):
        connection = FakeConnection()
        with patch("app.crud.get_connection", return_value=connection), \
             patch.object(connection.cursor_instance, "execute",
                          side_effect=psycopg2.DatabaseError("query failed")):
            with self.assertRaises(psycopg2.DatabaseError):
                search_all_resources("research")
        self.assertTrue(connection.closed)

    def test_empty_retrieval_skips_database_and_ai(self):
        with patch("app.crud.get_connection", side_effect=AssertionError("DB called")), \
             patch("app.ai.get_client", side_effect=AssertionError("AI called")):
            response = self.client.post("/chat", json={
                "year": "sophomore", "major": "CS", "question": "the and my",
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["resources"], [])
        self.assertTrue(response.json()["answer"])

    def test_chat_keeps_response_shape_and_passes_retrieved_context(self):
        resource = {"name": "AI Lab", "type": "faculty", "description": "AI research",
                    "url": "https://example.edu/ai", "score": 5,
                    "why_matched": "Matched keywords: ai"}
        payload = {"year": "sophomore", "major": "CS", "question": "AI research"}
        with patch("app.main.search_all_resources", return_value=[resource]), \
             patch("app.main.generate_chat_response", return_value="Try the AI Lab.") as generate:
            response = self.client.post("/chat", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "answer": "Try the AI Lab.",
            "resources": [{key: value for key, value in resource.items() if key != "score"}],
        })
        self.assertEqual(generate.call_args.kwargs["resources"], [resource])

    def test_validation_and_service_errors(self):
        payload = {"year": "sophomore", "major": "CS", "question": "  "}
        self.assertEqual(self.client.post("/chat", json=payload).status_code, 422)
        payload["question"] = "research"
        with patch("app.main.search_all_resources",
                   side_effect=psycopg2.OperationalError("private connection details")):
            response = self.client.post("/search", json=payload)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private", response.text)
        with patch("app.main.search_all_resources", return_value=[{
            "name": "AI Lab", "type": "faculty", "description": "AI research",
            "url": "https://example.edu/ai", "score": 5,
            "why_matched": "Matched keywords: ai",
        }]), patch("app.main.generate_chat_response",
                   side_effect=AIServiceUnavailable("private API details")):
            response = self.client.post("/chat", json=payload)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private", response.text)


if __name__ == "__main__":
    unittest.main()
