import config


class VectorStoreRetriever:
    """向量检索器 —— 将用户问题向量化并在 Chroma 中做相似度搜索。"""

    def __init__(self, collection, embedding_function):
        self.collection = collection
        self.ef = embedding_function

    def retrieve(self, query: str, top_k: int | None = None) -> list[dict]:
        if top_k is None:
            top_k = config.RETRIEVAL_K
        query_embedding = self.ef([query])
        results = self.collection.query(
            query_embeddings=query_embedding,
            n_results=top_k,
        )
        docs = []
        for i in range(len(results["documents"][0])):
            docs.append({
                "content": results["documents"][0][i],
                "metadata": results["metadatas"][0][i],
                "distance": results["distances"][0][i],
            })
        return docs
