import unittest
from backend.ChatBot.citation_utils import normalize_citations
class CitationUtilsTestCase(unittest.TestCase):
    def setUp(self):
        self.sources = [
            {"chunk_id": "chunk_0001", "content": "Source one"},
            {"chunk_id": "chunk_0002", "content": "Source two"},
            {"chunk_id": "chunk_0114", "content": "Source three"},
            {"chunk_id": "chunk_0089", "content": "Additional source"}
        ]
    def test_standard_citation(self):
        result = normalize_citations(
            "Answer [chunk_0001].",
            self.sources
        )
        self.assertEqual(
            result["answer"],
            "Answer [chunk_0001]."
        )
        self.assertEqual(result["citations"]["cited_count"], 1)
    def test_short_citation(self):
        result = normalize_citations(
            "Answer [0001].",
            self.sources
        )
        self.assertEqual(
            result["answer"],
            "Answer [chunk_0001]."
        )
    def test_uppercase_citation(self):
        result = normalize_citations(
            "Answer [CHUNK_0002].",
            self.sources
        )
        self.assertIn("[chunk_0002]", result["answer"])
    def test_unicode_citation(self):
        result = normalize_citations(
            "Answer \u3010chunk_0114\u3011.",
            self.sources
        )
        self.assertIn("[chunk_0114]", result["answer"])
    def test_duplicate_citations(self):
        result = normalize_citations(
            "[0001] [chunk_0001] [0001]",
            self.sources
        )
        self.assertEqual(
            result["citations"]["cited_chunk_ids"],
            ["chunk_0001"]
        )
        self.assertEqual(result["citations"]["cited_count"], 1)
    def test_invalid_citation(self):
        result = normalize_citations(
            "Answer [chunk_9999].",
            self.sources
        )
        self.assertIn("[unverified citation]", result["answer"])
        self.assertEqual(
            result["citations"]["invalid_chunk_ids"],
            ["chunk_9999"]
        )
        self.assertEqual(result["citations"]["cited_count"], 0)
    def test_source_classification(self):
        result = normalize_citations(
            "[0001] [0002] [0114]",
            self.sources
        )
        self.assertEqual(
            [source["cited"] for source in result["sources"]],
            [True, True, True, False]
        )
        self.assertEqual(result["citations"]["cited_count"], 3)
        self.assertEqual(result["citations"]["retrieved_count"], 4)
    def test_answer_without_citations(self):
        answer = "Information is unavailable in the knowledge base."
        result = normalize_citations(answer, self.sources)
        self.assertEqual(result["answer"], answer)
        self.assertEqual(result["citations"]["cited_count"], 0)
        self.assertFalse(
            any(source["cited"] for source in result["sources"])
        )
    def test_empty_sources(self):
        result = normalize_citations(
            "Answer [chunk_0001].",
            []
        )
        self.assertEqual(result["citations"]["retrieved_count"], 0)
        self.assertIn("[unverified citation]", result["answer"])
    def test_original_sources_not_modified(self):
        normalize_citations("[0001]", self.sources)
        for source in self.sources:
            self.assertNotIn("cited", source)
    def test_invalid_answer_type(self):
        with self.assertRaises(TypeError):
            normalize_citations(None, self.sources)
if __name__ == "__main__":
    unittest.main()
