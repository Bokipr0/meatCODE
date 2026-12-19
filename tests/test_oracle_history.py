import hashlib
import unittest

from server import oracle_history


TOKEN = "61722db4-7c6f-45ad-ae72-35281776c5f3"


class OracleHistoryValidationTests(unittest.TestCase):
    def test_browser_token_is_one_way_and_stable(self):
        reference = oracle_history._client_ref(TOKEN)
        self.assertEqual(len(reference), 64)
        self.assertNotIn(TOKEN, reference)
        self.assertEqual(reference, hashlib.sha256(("meatcode-product-history-v1:" + TOKEN).encode()).hexdigest())

    def test_conversation_keeps_full_product_fields(self):
        value = oracle_history._conversation({
            "id": "oq-fixture-1", "q": "A complete question", "title": "Fixture",
            "pinned": True, "archived": False,
            "turns": [{"id": "ot-fixture-1", "index": 1, "q": "A complete question",
                       "a": "A complete answer", "source_ids": [78, 78, 318], "status": "complete"}],
        })
        self.assertEqual(value["turns"][0]["source_ids"], [78, 318])
        self.assertEqual(value["turns"][0]["a"], "A complete answer")

    def test_invalid_browser_or_turn_identity_is_rejected(self):
        with self.assertRaises(oracle_history.InputError):
            oracle_history._client_ref("not-a-token")
        with self.assertRaises(oracle_history.InputError):
            oracle_history._conversation({"id": "bad id", "q": "q", "pinned": False, "turns": []})


if __name__ == "__main__":
    unittest.main()
