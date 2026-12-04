"""Unit tests for policy passage extraction."""

from app.services.policy_service import extract_relevant_passage


def test_extract_relevant_passage_picks_matching_sentence() -> None:
    content = (
        "Welcome to our store policy. "
        "Items damaged in transit within 30 days are eligible for full refund. "
        "Gift cards are non-refundable under all circumstances. "
        "Please contact support with your order ID."
    )
    passage = extract_relevant_passage(content, "damaged item refund", max_chars=120)
    assert "damaged in transit" in passage
    assert len(passage) <= 123
