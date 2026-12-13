"""Regression checks for the Apify files included in the deployment."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / ".actor"


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


ACTOR = read("actor.json")


def test_actor_paths_and_version():
    assert ACTOR["actorSpecification"] == 1
    assert re.fullmatch(r"[0-9]+\.[0-9]+", ACTOR["version"])
    for key in ("dockerfile", "readme", "input", "output"):
        assert (ROOT / ACTOR[key]).is_file(), key


def test_output_link_types_and_targets():
    output = read(ACTOR["output"])
    assert output["actorOutputSchemaVersion"] == 1
    links = output["properties"]
    for name, field in links.items():
        assert field.get("type") == "string", name
        assert field["title"] and field["template"], name
    assert links["images"]["template"] == "{{links.apiDefaultDatasetUrl}}/items"
    base = "{{links.apiDefaultKeyValueStoreUrl}}/records/"
    assert links["summary"]["template"] == base + "SUMMARY"
    assert links["report"]["template"] == base + "REPORT.html"


def test_input_defaults_and_ranges():
    schema = read(ACTOR["input"])
    assert schema["schemaVersion"] == 1 and schema["type"] == "object"
    types = {"array": list, "integer": int, "string": str, "boolean": bool}
    for name, field in schema["properties"].items():
        assert field["title"] and field["description"], name
        expected = types[field["type"]]
        for key in ("default", "prefill"):
            if key not in field:
                continue
            value = field[key]
            assert type(value) is expected, name
            if "enum" in field:
                assert value in field["enum"], name
            if expected is int:
                assert field.get("minimum", value) <= value <= field.get("maximum", value), name


def test_dataset_view_columns():
    dataset = read(ACTOR["storages"]["dataset"])
    assert dataset["actorSpecification"] == 1
    assert "overview" in dataset["views"]
    for view in dataset["views"].values():
        columns = view["transformation"]["fields"]
        assert columns and len(set(columns)) == len(columns)
        assert set(view["display"]["properties"]) <= set(columns)
        assert view["display"]["component"] == "table"
