import re
CITATION_PATTERN = re.compile(
    r"\[\s*(?:chunk_)?(\d{4,})\s*\]"
    r"|"
    r"\u3010\s*(?:chunk_)?(\d{4,})\s*\u3011",
    re.IGNORECASE
)
def normalize_citations(answer, sources):
    if not isinstance(answer, str):
        raise TypeError("Answer must be a string")
    valid_ids = {
        source["chunk_id"]
        for source in sources
    }
    cited_ids = []
    invalid_ids = []
    def replace_citation(match):
        number = match.group(1) or match.group(2)
        chunk_id = f"chunk_{number}"
        if chunk_id not in valid_ids:
            if chunk_id not in invalid_ids:
                invalid_ids.append(chunk_id)
            return "[unverified citation]"
        if chunk_id not in cited_ids:
            cited_ids.append(chunk_id)
        return f"[{chunk_id}]"
    normalized_answer = CITATION_PATTERN.sub(
        replace_citation,
        answer
    )
    annotated_sources = [
        {
            **source,
            "cited": source["chunk_id"] in cited_ids
        }
        for source in sources
    ]
    return {
        "answer": normalized_answer,
        "sources": annotated_sources,
        "citations": {
            "cited_chunk_ids": cited_ids,
            "invalid_chunk_ids": invalid_ids,
            "cited_count": len(cited_ids),
            "retrieved_count": len(sources)
        }
    }
