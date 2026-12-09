import copy
import json
import unittest
from pathlib import Path
from urllib.parse import unquote, urlparse

from jsonschema import FormatChecker, ValidationError, validators
from referencing import Registry, Resource

from se363_contracts.semantics import article_id_for


ROOT = Path(__file__).resolve().parents[1]


def load_json(relative_path: str) -> dict:
    with (ROOT / relative_path).open(encoding="utf-8") as handle:
        return json.load(handle)


def retrieve_schema(uri: str) -> Resource:
    parsed = urlparse(uri)
    if parsed.scheme == "file":
        path = Path(unquote(parsed.path))
    elif parsed.scheme == "https" and parsed.netloc == "se363.local":
        path = ROOT / parsed.path.lstrip("/")
    else:
        raise ValueError(f"unsupported schema URI: {uri}")
    with path.open(encoding="utf-8") as handle:
        return Resource.from_contents(json.load(handle))


def validate(relative_schema_path: str, instance: dict) -> None:
    schema_path = ROOT / relative_schema_path
    schema = load_json(relative_schema_path)
    validator_class = validators.validator_for(schema)
    validator_class.check_schema(schema)
    registry = Registry(retrieve=retrieve_schema)
    validator = validator_class(
        schema,
        registry=registry,
        format_checker=FormatChecker(),
    )
    validator.validate(instance)


class SchemaContractTests(unittest.TestCase):
    VALID_CASES = (
        ("contracts/medallion/bronze.news_articles.schema.json", "tests/fixtures/bronze_historical.json"),
        ("contracts/medallion/bronze.news_articles.schema.json", "tests/fixtures/bronze_live_revision.json"),
        ("contracts/medallion/silver.articles.schema.json", "tests/fixtures/silver_historical.json"),
        ("contracts/medallion/silver.articles.schema.json", "tests/fixtures/silver_live_revision.json"),
        ("contracts/medallion/gold.article_analysis.schema.json", "tests/fixtures/article_analysis_predicted.json"),
        ("contracts/medallion/gold.article_analysis.schema.json", "tests/fixtures/article_analysis_abstained.json"),
        ("contracts/medallion/gold.event_membership.schema.json", "tests/fixtures/event_memberships.json"),
        ("contracts/medallion/gold.business_events.schema.json", "tests/fixtures/business_event_v2.json"),
        ("contracts/medallion/gold.event_state_history.schema.json", "tests/fixtures/event_state_history_v2.json"),
        ("contracts/medallion/gold.event_evidence.schema.json", "tests/fixtures/event_evidence.json"),
        ("contracts/kafka/news.raw.schema.json", "tests/fixtures/news_raw_message.json"),
        ("contracts/kafka/news.clean.schema.json", "tests/fixtures/news_clean_message.json"),
        ("contracts/kafka/event.updates.schema.json", "tests/fixtures/event_update_message_v2.json"),
        ("contracts/nlp/event_type_input.schema.json", "tests/fixtures/event_type_input.json"),
        ("contracts/nlp/event_type_output.schema.json", "tests/fixtures/event_type_output.json"),
        ("contracts/nlp/target_impact_input.schema.json", "tests/fixtures/target_impact_input.json"),
        ("contracts/nlp/target_impact_output.schema.json", "tests/fixtures/target_impact_abstained.json"),
        ("contracts/nlp/analysis_handoff.schema.json", "tests/fixtures/analysis_handoff.json"),
        ("contracts/annotation.schema.json", "tests/fixtures/annotation_sample.json"),
    )

    def test_all_synthetic_fixtures_validate(self) -> None:
        for schema_path, fixture_path in self.VALID_CASES:
            with self.subTest(schema=schema_path, fixture=fixture_path):
                validate(schema_path, load_json(fixture_path))

    def test_historical_and_live_records_share_the_silver_contract(self) -> None:
        schema_path = "contracts/medallion/silver.articles.schema.json"
        validate(schema_path, load_json("tests/fixtures/silver_historical.json"))
        validate(schema_path, load_json("tests/fixtures/silver_live_revision.json"))

    def test_news_raw_key_is_the_stable_article_identity(self) -> None:
        message = load_json("tests/fixtures/news_raw_message.json")
        value = message["value"]

        self.assertEqual(
            article_id_for(value["source"], value["original_url"]), message["key"]
        )
        self.assertNotEqual(value["ingestion_id"], message["key"])
        self.assertNotEqual(value["source_item_id"], message["key"])

    def test_news_clean_only_carries_inference_eligible_revisions(self) -> None:
        payload = copy.deepcopy(load_json("tests/fixtures/news_clean_message.json"))
        payload["value"]["processing_status"] = "DUPLICATE"
        with self.assertRaises(ValidationError):
            validate("contracts/kafka/news.clean.schema.json", payload)

    def test_kafka_payload_schema_version_inventory_matches_executable_contracts(self) -> None:
        raw = load_json("tests/fixtures/news_raw_message.json")
        clean = load_json("tests/fixtures/news_clean_message.json")

        self.assertEqual("1.0.0", raw["value"]["schema_version"])
        self.assertNotIn("schema_version", clean["value"])
        self.assertEqual(14, len(clean["value"]))

        clean["value"]["schema_version"] = "1.0.0"
        with self.assertRaises(ValidationError):
            validate("contracts/kafka/news.clean.schema.json", clean)

    def test_article_analysis_rejects_aspect(self) -> None:
        payload = load_json("tests/fixtures/article_analysis_predicted.json")
        payload["aspect"] = "finance"
        with self.assertRaises(ValidationError):
            validate("contracts/medallion/gold.article_analysis.schema.json", payload)

    def test_needs_review_cannot_be_encoded_as_neutral(self) -> None:
        payload = load_json("tests/fixtures/article_analysis_abstained.json")
        payload["impact"] = "neutral"
        with self.assertRaises(ValidationError):
            validate("contracts/medallion/gold.article_analysis.schema.json", payload)

    def test_predicted_impact_requires_label_and_score(self) -> None:
        payload = copy.deepcopy(load_json("tests/fixtures/article_analysis_predicted.json"))
        payload["impact"] = None
        with self.assertRaises(ValidationError):
            validate("contracts/medallion/gold.article_analysis.schema.json", payload)

    def test_annotation_references_silver_instead_of_copying_full_text(self) -> None:
        payload = load_json("tests/fixtures/annotation_sample.json")
        payload["clean_content"] = "licensed article text must not be copied here"
        with self.assertRaises(ValidationError):
            validate("contracts/annotation.schema.json", payload)

    def test_annotation_keeps_event_type_at_article_grain_and_impacts_by_target(self) -> None:
        payload = load_json("tests/fixtures/annotation_sample.json")
        self.assertNotIn("target_company_id", payload)
        self.assertNotIn("impact", payload)
        self.assertEqual(2, len(payload["target_impacts"]))
        validate("contracts/annotation.schema.json", payload)

    def test_event_type_handoff_does_not_require_a_resolved_target(self) -> None:
        payload = load_json("tests/fixtures/analysis_handoff.json")
        payload["target_impacts"] = []
        validate("contracts/nlp/analysis_handoff.schema.json", payload)

    def test_handoff_preserves_impact_abstention(self) -> None:
        payload = copy.deepcopy(load_json("tests/fixtures/analysis_handoff.json"))
        payload["target_impacts"][0]["prediction_status"] = "NEEDS_REVIEW"
        payload["target_impacts"][0]["impact"] = "neutral"
        with self.assertRaises(ValidationError):
            validate("contracts/nlp/analysis_handoff.schema.json", payload)

    def test_event_time_range_stays_null_when_publication_times_are_unknown(self) -> None:
        payload = copy.deepcopy(load_json("tests/fixtures/business_event_v2.json"))
        payload["first_seen"] = None
        payload["last_seen"] = None
        validate("contracts/medallion/gold.business_events.schema.json", payload)

        payload["last_seen"] = "2026-12-05T02:00:00Z"
        with self.assertRaises(ValidationError):
            validate("contracts/medallion/gold.business_events.schema.json", payload)

    def test_contract_inventory_has_exactly_five_gold_tables_and_three_topics(self) -> None:
        gold = sorted((ROOT / "contracts/medallion").glob("gold.*.schema.json"))
        topics = sorted((ROOT / "contracts/kafka").glob("*.schema.json"))
        self.assertEqual(5, len(gold))
        self.assertEqual(3, len(topics))


if __name__ == "__main__":
    unittest.main()
