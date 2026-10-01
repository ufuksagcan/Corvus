"""Hafıza testleri: gerçek çok dilli gömme modeliyle çalışır (model indirilmemişse atlanır)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import config  # noqa: E402


def _embedding_model_cached() -> bool:
    try:
        from huggingface_hub import try_to_load_from_cache
        return isinstance(try_to_load_from_cache(config.EMBEDDING_MODEL_ID, "model.safetensors"), str)
    except Exception:
        return False


@unittest.skipUnless(_embedding_model_cached(), "gömme modeli henüz indirilmedi")
class MemoryTests(unittest.TestCase):
    def setUp(self):
        import chromadb
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(config, "CHROMA_DB_DIR", Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        # Eski sürümün koleksiyonunu taklit et: varsayılan (İngilizce) gömmeli "user_memory".
        legacy = chromadb.PersistentClient(path=self.tmp.name).get_or_create_collection("user_memory")
        legacy.add(ids=["habit_1"], documents=["Kullanıcı her zaman karanlık tema (dark mode) tercih eder."])

        from memory_manager import MemoryManager
        self.memory = MemoryManager()
        for fact in ["Kullanıcı vejetaryen; et ve tavuk yemiyor.", "Kullanıcının doğum günü 12 Mart.",
                     "Kullanıcı Python ve Flutter ile kod yazıyor.", "Kullanıcı İstanbul Kadıköy'de yaşıyor."]:
            self.memory.add(fact)

    def test_legacy_records_migrated_once(self):
        ids = [i for i, _ in self.memory.list_all()]
        self.assertIn("habit_1", ids)
        names = [c if isinstance(c, str) else c.name for c in self.memory.client.list_collections()]
        self.assertNotIn("user_memory", names)

    def test_turkish_semantic_ranking(self):
        cases = {
            "Et yer miyim?": "vejetaryen",
            "Doğum günüm ne zaman?": "doğum günü",
            "Hangi programlama dillerini biliyorum?": "Python",
            "Nerede oturuyorum?": "Kadıköy",
            "Arayüz rengi olarak neyi seviyorum?": "karanlık tema",
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                top2 = self.memory.search(query, limit=2)
                self.assertTrue(any(expected in doc for doc in top2), f"{query!r} -> {top2}")

    def test_small_memory_is_included_entirely(self):
        self.assertEqual(len(self.memory.search("Kuantum bilgisayarlar nasıl çalışır?")), 5)
        self.assertEqual(len(self.memory.search("Merhaba", limit=2)), 2)

    def test_duplicate_not_added_twice(self):
        before = len(self.memory.list_all())
        _, is_new = self.memory.add("Kullanıcı vejetaryen; et ve tavuk yemiyor.")
        self.assertFalse(is_new)
        self.assertEqual(len(self.memory.list_all()), before)

    def test_delete(self):
        memory_id, _ = self.memory.add("Kullanıcı sabahları koşuya çıkar.")
        self.assertTrue(self.memory.delete(memory_id))
        self.assertFalse(self.memory.delete(memory_id))


if __name__ == "__main__":
    unittest.main()
