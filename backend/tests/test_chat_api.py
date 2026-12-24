import unittest
from unittest.mock import patch
from backend.server import app
RAG_FUNCTION = "backend.ChatBot.rag_service.answer_question"
class ChatAPITestCase(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
    @patch(RAG_FUNCTION)
    def test_invalid_questions(self, mock_rag):
        test_cases = [
            {},
            {"question": None},
            {"question": ""},
            {"question": "   "},
            {"question": 123},
            {"question": ["test"]},
            {"question": "a" * 2001},
            ["test"]
        ]
        for payload in test_cases:
            with self.subTest(payload=payload):
                response = self.client.post(
                    "/api/chat",
                    json=payload
                )
                self.assertEqual(response.status_code, 400)
                data = response.get_json()
                self.assertFalse(data["success"])
                self.assertIn("error", data)
        mock_rag.assert_not_called()
    @patch(RAG_FUNCTION)
    def test_malformed_json(self, mock_rag):
        response = self.client.post(
            "/api/chat",
            data="{invalid json",
            content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.get_json()["success"])
        mock_rag.assert_not_called()
    @patch(RAG_FUNCTION)
    def test_successful_response(self, mock_rag):
        question = "What is Amazon Pay Later?"
        mock_rag.return_value = {
            "question": question,
            "answer": "Amazon Pay Later provides credit. [chunk_0001]",
            "sources": [
                {
                    "rank": 1,
                    "chunk_id": "chunk_0001",
                    "source": "Data.txt",
                    "start_index": 0,
                    "distance": 0.15,
                    "content": "Amazon Pay Later provides credit."
                }
            ],
            "configuration": {
                "top_k": 4,
                "retrieval_strategy": "duplicate_aware"
            }
        }
        response = self.client.post(
            "/api/chat",
            json={"question": question}
        )
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["question"], question)
        self.assertIn("[chunk_0001]", data["answer"])
        self.assertEqual(len(data["sources"]), 1)
        mock_rag.assert_called_once_with(
            question,
            k=4,
            deduplicate=True
        )
    @patch(RAG_FUNCTION)
    def test_question_whitespace_removed(self, mock_rag):
        mock_rag.return_value = {
            "question": "Hello",
            "answer": "Test response",
            "sources": [],
            "configuration": {}
        }
        response = self.client.post(
            "/api/chat",
            json={"question": "   Hello   "}
        )
        self.assertEqual(response.status_code, 200)
        mock_rag.assert_called_once_with(
            "Hello",
            k=4,
            deduplicate=True
        )
    @patch(RAG_FUNCTION)
    def test_service_failure(self, mock_rag):
        mock_rag.side_effect = RuntimeError(
            "Simulated external API failure"
        )
        with self.assertLogs(app.logger, level="ERROR"):
            response = self.client.post(
                "/api/chat",
                json={"question": "Test question"}
            )
        self.assertEqual(response.status_code, 500)
        data = response.get_json()
        self.assertFalse(data["success"])
        self.assertEqual(
            data["error"],
            "Unable to generate an answer. Please try again later."
        )
        self.assertNotIn(
            "Simulated external API failure",
            str(data)
        )
    def test_get_method_not_allowed(self):
        response = self.client.get("/api/chat")
        self.assertEqual(response.status_code, 405)
if __name__ == "__main__":
    unittest.main()
