import json

from cmam_dhrs.modules.locations.schemas import LocationCreate, LocationPatch


def test_unicode_location_input_and_json_preserve_names():
    name = "\u00c9ka O'Neil-\u014c\u1e63un"
    created = LocationCreate.model_validate_json(
        json.dumps({"type": "state", "name": "  " + name + "  "})
    )
    assert created.name == name
    assert json.loads(created.model_dump_json())["name"] == name
    patched = LocationPatch.model_validate_json(json.dumps({"name": name.lower(), "code": " abc "}))
    assert patched.name == name.lower()
    assert json.loads(patched.model_dump_json())["name"] == name.lower()
    assert patched.code == "ABC"
