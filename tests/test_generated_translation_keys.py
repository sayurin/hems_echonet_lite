"""Tests for generated translation key checks."""

from pathlib import Path

from pyhems import REGISTRY

from scripts.check_generated_translation_keys import compare_key_sets
from scripts.generate_ja import generate_ja


def test_compare_key_sets_ignores_common() -> None:
    """The common section may differ between generated files."""
    documents = {
        Path("strings.json"): {
            "common": {"one": "one"},
            "config": {"step": {}},
            "entity": {"sensor": {"sensor_key": {}}},
        },
        Path("en.json"): {
            "common": {"two": "two"},
            "config": {"step": {}},
            "entity": {"sensor": {"sensor_key": {}}},
        },
        Path("ja.json"): {
            "config": {"step": {}},
            "entity": {"sensor": {"sensor_key": {}}},
        },
    }

    assert compare_key_sets(documents) == []


def test_compare_key_sets_checks_entity_keys() -> None:
    """Entity keys below each platform must be present in every file."""
    documents = {
        Path("strings.json"): {
            "config": {"step": {}},
            "entity": {"sensor": {"missing_key": {}, "present_key": {}}},
        },
        Path("en.json"): {
            "config": {"step": {}},
            "entity": {"sensor": {"present_key": {}}},
        },
        Path("ja.json"): {
            "config": {"step": {}},
            "entity": {"sensor": {"present_key": {}}},
        },
    }

    assert compare_key_sets(documents) == [
        "en.json: entity.sensor: missing=['missing_key']",
        "ja.json: entity.sensor: missing=['missing_key']",
    ]


def test_japanese_lock_translations_follow_catalog_platform() -> None:
    """Lock EPC names appear under lock, rather than their inferred switch."""
    entities = generate_ja(REGISTRY)["entity"]
    for class_code, epc in [
        (0x0260, 0xE5),
        (0x0261, 0xE5),
        (0x0263, 0xE5),
        (0x0264, 0xE5),
        (0x0265, 0xE5),
        (0x026F, 0xE1),
    ]:
        key = f"class_{class_code:04x}_epc_{epc:02x}"
        assert key in entities["lock"]
        assert key not in entities["switch"]
    assert entities["lock"]["main_lock"]["name"] == "主錠"
    assert entities["lock"]["class_026f_epc_e1"]["name"] == "副錠"
