from unittest import TestCase

from fastapi.testclient import TestClient

from api.main import app


class HealthEndpointTest(TestCase):
    def test_health_endpoint_returns_public_success_response(self):
        """
        feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
        task_id: TASK-001
        acceptance: AC-001
        verifies: FastAPI handles GET /api/health with a successful response.
        """
        client = TestClient(app)

        response = client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
