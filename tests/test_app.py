import unittest

from fastapi.testclient import TestClient

from app import app


class MockServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_health_endpoint(self) -> None:
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_list_resources(self) -> None:
        response = self.client.get("/mock")
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertIn("resources", payload)
        self.assertGreaterEqual(len(payload["resources"]), 3)

    def test_filter_and_paginate_users(self) -> None:
        response = self.client.get("/mock/users", params={"role": "admin", "limit": 1})
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["items"][0]["name"], "Sara")

    def test_ndjson_resource(self) -> None:
        response = self.client.get("/mock/products", params={"category": "hardware"})
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["format"], "ndjson")
        self.assertEqual(payload["count"], 2)


if __name__ == "__main__":
    unittest.main()
