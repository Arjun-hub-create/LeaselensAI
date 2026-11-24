"""Measure the local embedding model on a few FICTIONAL passages. This is a probe, not a benchmark.

Run from the backend folder:  python -m app.cli.embed_probe
It needs Ollama running. It does not touch the database or any of your files.
"""

import math

from app.ai.embeddings import (
    DOCUMENT_PREFIX,
    EMBEDDING_DIMENSIONS,
    OllamaEmbedder,
    cosine_similarity,
)
from app.ai.ollama import OllamaError
from app.core.config import settings

PASSAGES: dict[str, str] = {
    "insurance_greenwood": (
        "INSURANCE CERTIFICATE OF COVER\n"
        "Policy number: POL-2028-0117\n"
        "Insurer: Harbour Mutual Assurance\n"
        "Insured property: Greenwood Residency, Pune\n"
        "Coverage start date: 1 September 2026\n"
        "Policy expiry date: 31 August 2027\n"
        "Coverage: Buildings and contents up to INR 7,500,000."
    ),
    "insurance_cedar": (
        "INSURANCE CERTIFICATE OF COVER\n"
        "Policy number: POL-2028-0231\n"
        "Insurer: Harbour Mutual Assurance\n"
        "Insured property: Cedar Lane Homes, Mysuru\n"
        "Coverage start date: 15 October 2026\n"
        "Policy expiry date: 14 October 2027\n"
        "Coverage: Buildings only up to INR 3,000,000."
    ),
    "lease_notice": (
        "RESIDENTIAL LEASE AGREEMENT\n"
        "Lease reference: LS-EV-2026-021\n"
        "Monthly rent: INR 38,500.00, payable on or before the 5th of each month.\n"
        "Notice period: 60 days written notice by either party.\n"
        "The tenant shall keep the flat in good condition."
    ),
    "fire_certificate": (
        "FIRE SAFETY CERTIFICATE\n"
        "Certificate reference: FS-EV-2026-0455\n"
        "Issued by: Example Fire Safety Board\n"
        "Property: Willow Court, Pune\n"
        "Date of issue: 10 March 2026\n"
        "Valid until: 9 March 2027"
    ),
    "repairs_clause": (
        "GENERAL TERMS\n"
        "The landlord shall carry out repairs to the structure of the building within a "
        "reasonable time. The tenant shall report any damage promptly and in writing."
    ),
    "garden_notes": (
        "GARDEN COMMITTEE MEETING NOTES\n"
        "Agenda: spring planting, bench repair, compost bins.\n"
        "Next meeting: first Monday of next month."
    ),
}

# The second item is the passage that answers the question, or None when no passage does.
QUERIES: list[tuple[str, str | None]] = [
    ("When does the insurance policy for Greenwood Residency expire?", "insurance_greenwood"),
    ("How much notice does a tenant have to give?", "lease_notice"),
    ("Which certificate covers fire safety, and until when is it valid?", "fire_certificate"),
    ("Who has to repair the structure of the building?", "repairs_clause"),
    ("What is the monthly parking fee?", None),
]


def main() -> None:
    keys = list(PASSAGES)
    print(f"Model: {settings.ollama_embed_model}   expected vector size: {EMBEDDING_DIMENSIONS}")
    print("The first call also loads the model, so it is slower. Please wait...\n")

    try:
        with OllamaEmbedder(
            settings.ollama_base_url, settings.ollama_embed_model, settings.ollama_timeout_seconds
        ) as embedder:
            documents = embedder.embed_documents([PASSAGES[key] for key in keys])
            query_vectors = [embedder.embed_query(question) for question, _ in QUERIES]
    except OllamaError as error:
        print(f"FAILED: {error.code}")
        print("Is Ollama running? Check the tray icon, or run: ollama ps")
        return

    first = documents.vectors[0]
    norm = math.sqrt(sum(number * number for number in first))
    characters = sum(len(DOCUMENT_PREFIX) + len(PASSAGES[key]) for key in keys)
    print(f"Vector size:       {len(first)}")
    print(f"Length of vector 1: {norm:.4f}  (about 1.0 means the vectors are already normalised)")
    print(f"Passages embedded: {len(keys)} in {documents.total_seconds:.2f} s (model load {documents.load_seconds:.2f} s)")
    if documents.prompt_tokens:
        print(
            f"Tokens:            {documents.prompt_tokens} for {characters} characters "
            f"= {characters / documents.prompt_tokens:.2f} characters per token (the chunker assumes 4)"
        )
    else:
        print("Tokens:            Ollama did not report a token count")
    print()

    answerable_hits = 0
    answerable_tops: list[float] = []
    unanswerable_tops: list[float] = []
    for (question, expected), vector in zip(QUERIES, query_vectors, strict=True):
        scored = sorted(
            (
                (cosine_similarity(vector, passage_vector), key)
                for key, passage_vector in zip(keys, documents.vectors, strict=True)
            ),
            reverse=True,
        )
        top_score, top_key = scored[0]
        if expected is None:
            unanswerable_tops.append(top_score)
            verdict = "no passage answers this: the best score is shown for calibration"
        else:
            hit = top_key == expected
            answerable_hits += hit
            answerable_tops.append(top_score)
            verdict = "RIGHT" if hit else f"WRONG (expected {expected})"
        print(question)
        print(f"  verdict: {verdict}")
        for score, key in scored[:3]:
            print(f"  {score:.3f}  {key}")
        print()

    print(f"Best match was the right passage: {answerable_hits} of {len(answerable_tops)} questions.")
    if answerable_tops:
        print(f"Best score when an answer exists:     {min(answerable_tops):.3f} to {max(answerable_tops):.3f}")
    if unanswerable_tops:
        print(f"Best score when no answer exists:     {max(unanswerable_tops):.3f}")
    print("Six passages prove nothing. Do not pick a cut-off score from this: calibrate on a labelled set.")


if __name__ == "__main__":
    main()