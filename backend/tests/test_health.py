import json
import unittest

from backend.functions.health.app import handler


class HealthHandlerTest(unittest.TestCase):
    def test_health_is_ok(self) -> None:
        response = handler({}, None)
        body = json.loads(response["body"])

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["service"], "trustgraph-api")


if __name__ == "__main__":
    unittest.main()
