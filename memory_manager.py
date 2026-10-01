import uuid

import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

from config import config

# Aynı bilginin ikinci kez kaydedilmesini önlemek için benzerlik sınırı (kosinüs uzaklığı).
_DUPLICATE_DISTANCE = 0.08


class MemoryManager:
    def __init__(self):
        self.client = chromadb.PersistentClient(path=str(config.CHROMA_DB_DIR))
        # Çok dilli model: Türkçe cümleleri anlamlarına göre eşleştirir. CPU'da çalışır, VRAM harcamaz.
        self.embedding_fn = SentenceTransformerEmbeddingFunction(
            model_name=config.EMBEDDING_MODEL_ID, device="cpu", normalize_embeddings=True
        )
        self.collection = self.client.get_or_create_collection(
            name=config.MEMORY_COLLECTION,
            embedding_function=self.embedding_fn,
            configuration={"hnsw": {"space": "cosine"}},
        )
        self._migrate_legacy()
        print(f"Hafıza hazır ({self.collection.count()} kayıt).")

    def _migrate_legacy(self):
        """Eski sürümün İngilizce gömmeli koleksiyonundaki kayıtları yeni koleksiyona taşır."""
        names = [c if isinstance(c, str) else c.name for c in self.client.list_collections()]
        if config.LEGACY_MEMORY_COLLECTION not in names:
            return
        old = self.client.get_collection(config.LEGACY_MEMORY_COLLECTION)
        data = old.get(include=["documents"])
        pairs = [(i, d) for i, d in zip(data["ids"], data["documents"]) if d]
        if pairs:
            existing = set(self.collection.get(ids=[i for i, _ in pairs])["ids"])
            new = [(i, d) for i, d in pairs if i not in existing]
            if new:
                self.collection.add(ids=[i for i, _ in new], documents=[d for _, d in new])
        self.client.delete_collection(config.LEGACY_MEMORY_COLLECTION)
        print(f"Eski hafızadan {len(pairs)} kayıt yeni koleksiyona taşındı.")

    def add(self, text: str) -> tuple[str, bool]:
        """Bilgiyi kaydeder. (kayıt_id, yeni_mi) döndürür; aynı bilgi zaten varsa tekrar eklemez."""
        text = text.strip()
        if self.collection.count():
            res = self.collection.query(query_texts=[text], n_results=1, include=["distances"])
            if res["distances"][0] and res["distances"][0][0] <= _DUPLICATE_DISTANCE:
                return res["ids"][0][0], False
        memory_id = f"mem_{uuid.uuid4().hex[:8]}"
        self.collection.add(ids=[memory_id], documents=[text])
        return memory_id, True

    def search(self, query: str, limit: int | None = None) -> list[str]:
        """Hafıza kayıtlarını soruya en alakalı olan başta olacak şekilde döndürür.

        Kişisel hafıza küçük olduğu için kayıtların tamamı (en fazla `limit` tanesi) isteme
        eklenir; hangisinin işe yaradığına dil modeli karar verir. Sabit bir benzerlik eşiği
        kullanılmaz: ölçümlerde ilgili ve ilgisiz soruların uzaklıkları iç içe geçiyordu.
        """
        count = self.collection.count()
        if not count:
            return []
        n = min(limit or config.MEMORY_PROMPT_LIMIT, count)
        res = self.collection.query(query_texts=[query or " "], n_results=n, include=["documents"])
        return res["documents"][0]

    def find_closest(self, text: str) -> tuple[str, str, float] | None:
        """(kayıt_id, bilgi, kosinüs uzaklığı) olarak en yakın kaydı döndürür."""
        if not self.collection.count():
            return None
        res = self.collection.query(query_texts=[text], n_results=1, include=["documents", "distances"])
        return res["ids"][0][0], res["documents"][0][0], res["distances"][0][0]

    def list_all(self) -> list[tuple[str, str]]:
        data = self.collection.get(include=["documents"])
        return list(zip(data["ids"], data["documents"]))

    def delete(self, memory_id: str) -> bool:
        if not self.collection.get(ids=[memory_id])["ids"]:
            return False
        self.collection.delete(ids=[memory_id])
        return True
