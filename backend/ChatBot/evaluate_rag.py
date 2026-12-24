import json
import time
from pathlib import Path

from backend.ChatBot.rag_service import (
    build_vector_store,
    get_llm,
    PROMPT
)


BASE_DIR = Path(__file__).resolve().parent

QUESTION = (
    "What cashback percentage does an Amazon Pay "
    "ICICI credit card offer to Prime and non-Prime members?"
)


def normalize_content(content):
    return " ".join(content.lower().split())


def run_experiment(question, deduplicate=False, k=4):
    start = time.perf_counter()

    vector_store = build_vector_store()

    fetch_k = k * 3 if deduplicate else k

    candidates = vector_store.similarity_search_with_score(
        question,
        k=fetch_k
    )

    sources = []
    seen = set()

    for document, score in candidates:
        normalized = normalize_content(
            document.page_content
        )

        if deduplicate and normalized in seen:
            continue

        seen.add(normalized)

        sources.append({
            "rank": len(sources) + 1,
            "chunk_id": document.metadata["chunk_id"],
            "source": document.metadata["source"],
            "distance": float(score),
            "content": document.page_content
        })

        if len(sources) == k:
            break

    context = "\n\n".join(
        f"[{source['chunk_id']}]\n{source['content']}"
        for source in sources
    )

    messages = PROMPT.format_messages(
        context=context,
        question=question
    )

    answer = get_llm().invoke(messages).content

    unique_count = len({
        normalize_content(source["content"])
        for source in sources
    })

    return {
        "strategy": (
            "duplicate_aware" if deduplicate else "baseline"
        ),
        "question": question,
        "answer": answer,
        "sources": sources,
        "metrics": {
            "retrieved_chunks": len(sources),
            "unique_chunks": unique_count,
            "duplicate_rate_percent": round(
                (1 - unique_count / len(sources)) * 100, 2
            ) if sources else 0,
            "execution_time_seconds": round(
                time.perf_counter() - start, 2
            )
        }
    }


def main():
    # Warm the cached index before timing either strategy.
    build_vector_store()

    results = []

    for deduplicate in [False, True]:
        result = run_experiment(
            QUESTION,
            deduplicate=deduplicate
        )

        results.append(result)

        print("\n" + "=" * 80)
        print("STRATEGY:", result["strategy"])
        print("\nQUESTION:", result["question"])
        print("\nANSWER:", result["answer"])

        print("\nMETRICS:")
        print(json.dumps(result["metrics"], indent=2))

        print("\nRETRIEVED SOURCES:")

        for source in result["sources"]:
            print("\nRank:", source["rank"])
            print("Chunk ID:", source["chunk_id"])
            print("Distance:", round(source["distance"], 4))
            print("Content:", source["content"])

    output_path = BASE_DIR / "experiment_results.json"

    output_path.write_text(
        json.dumps(results, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print("\nExperiment results saved:", output_path.name)


if __name__ == "__main__":
    main()