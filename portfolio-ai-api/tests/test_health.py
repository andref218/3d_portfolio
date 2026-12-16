import unittest

import httpx

from main import app


class HealthEndpointTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.previous_ready = getattr(app.state, "ready", None)

    def tearDown(self):
        if self.previous_ready is None:
            try:
                del app.state.ready
            except AttributeError:
                pass
        else:
            app.state.ready = self.previous_ready

    async def test_returns_service_unavailable_before_initialization(self):
        app.state.ready = False

        response = await self._get_health()

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "AI assistant is not ready."})

    async def test_returns_ok_after_initialization(self):
        app.state.ready = True

        response = await self._get_health()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "ready": True})

    async def _get_health(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            return await client.get("/health")


if __name__ == "__main__":
    unittest.main()
