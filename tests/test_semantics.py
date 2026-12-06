import unittest

from se363_contracts.semantics import (
    EventVersionGap,
    apply_event_update,
    article_id_for,
    assign_article_versions,
    canonicalize_url,
    content_hash_for,
    count_logical_articles,
    validate_embedding,
)


class IdentityAndRevisionTests(unittest.TestCase):
    def test_canonical_url_drops_tracking_but_preserves_business_query(self) -> None:
        source_url = (
            "HTTPS://Example.Invalid:443/business/source-001/"
            "?utm_source=rss&b=2&a=1#section"
        )
        self.assertEqual(
            "https://example.invalid/business/source-001?a=1&b=2",
            canonicalize_url(source_url),
        )

    def test_article_identity_is_sha256_of_source_and_canonical_url(self) -> None:
        self.assertEqual(
            "e9298a57df72cbc71eb2866801a4e37bfdc0de7507e4d64625175b3243fcb851",
            article_id_for(" Synthetic ", "https://example.invalid/business/source-001"),
        )

    def test_content_hash_uses_normalized_title_and_content(self) -> None:
        self.assertEqual(
            "f5a194418cd72119ab94c4248da9f930fea885fdbc04b12bd04531262cb7bf9e",
            content_hash_for(
                "  Doanh nghiệp A \r\n",
                "Dòng một.  \r\n\r\n\r\nDòng   hai.",
            ),
        )

    def test_duplicate_observations_share_version_and_real_change_increments(self) -> None:
        base = {
            "source": "synthetic",
            "original_url": "https://example.invalid/business/source-001",
            "title": "Doanh nghiệp A",
        }
        observations = [
            {**base, "ingestion_id": "obs-1", "collected_at": "2026-12-05T01:00:00Z", "clean_content": "Nội dung v1"},
            {**base, "ingestion_id": "obs-1", "collected_at": "2026-12-05T01:00:00Z", "clean_content": "Nội dung v1"},
            {**base, "ingestion_id": "obs-2", "collected_at": "2026-12-05T02:00:00Z", "clean_content": "Nội dung v1"},
            {**base, "ingestion_id": "obs-3", "collected_at": "2026-12-05T03:00:00Z", "clean_content": "Nội dung v2"},
        ]

        assigned = assign_article_versions(observations)

        self.assertEqual(3, len(assigned))
        self.assertEqual([1, 1, 2], [row["article_version"] for row in assigned])
        self.assertEqual(1, len({row["article_id"] for row in assigned}))
        self.assertEqual(["NEW", "DUPLICATE", "REVISED"], [row["disposition"] for row in assigned])


class MembershipAndReplayTests(unittest.TestCase):
    def test_multiple_revisions_count_as_one_logical_article(self) -> None:
        memberships = [
            {"event_id": "event-1", "article_id": "article-a", "article_version": 1},
            {"event_id": "event-1", "article_id": "article-a", "article_version": 2},
            {"event_id": "event-1", "article_id": "article-b", "article_version": 1},
            {"event_id": "event-2", "article_id": "article-c", "article_version": 1},
        ]
        self.assertEqual(2, count_logical_articles(memberships, "event-1"))

    def test_replay_and_stale_update_do_not_overwrite_current_state(self) -> None:
        v1 = self._update("update-1", 1, "NEW")
        applied = apply_event_update(None, frozenset(), v1)
        replayed = apply_event_update(applied.state, applied.seen_update_ids, v1)
        stale = apply_event_update(
            replayed.state,
            replayed.seen_update_ids,
            self._update("update-stale", 1, "CLOSED"),
        )

        self.assertEqual("APPLIED", applied.disposition)
        self.assertEqual("REPLAY_IGNORED", replayed.disposition)
        self.assertEqual("STALE_IGNORED", stale.disposition)
        self.assertEqual("NEW", stale.state["lifecycle_status"])
        self.assertEqual(1, stale.state["event_version"])

    def test_next_version_applies_and_gap_is_rejected(self) -> None:
        applied_v1 = apply_event_update(None, frozenset(), self._update("update-1", 1, "NEW"))
        applied_v2 = apply_event_update(
            applied_v1.state,
            applied_v1.seen_update_ids,
            self._update("update-2", 2, "DEVELOPING"),
        )

        self.assertEqual("APPLIED", applied_v2.disposition)
        self.assertEqual(2, applied_v2.state["event_version"])
        with self.assertRaises(EventVersionGap):
            apply_event_update(
                applied_v2.state,
                applied_v2.seen_update_ids,
                self._update("update-4", 4, "CONFIRMED"),
            )

    @staticmethod
    def _update(update_id: str, version: int, status: str) -> dict:
        return {
            "update_id": update_id,
            "event_id": "event-1",
            "event_version": version,
            "state_snapshot": {
                "event_id": "event-1",
                "event_version": version,
                "lifecycle_status": status,
            },
        }


class NlpHandoffTests(unittest.TestCase):
    def test_embedding_dimension_must_match_vector_length(self) -> None:
        validate_embedding({"model_version": "embedding-v1", "dimension": 3, "vector": [0.1, 0.2, 0.3]})
        with self.assertRaises(ValueError):
            validate_embedding({"model_version": "embedding-v1", "dimension": 2, "vector": [0.1, 0.2, 0.3]})


if __name__ == "__main__":
    unittest.main()
