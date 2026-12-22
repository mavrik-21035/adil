from backend.app.nlp.ner_extractor import ner_extractor


def test_extracts_each_region_in_a_comparison():
    slots = ner_extractor.extract_entities(
        "compare salinity in the Arabian Sea and Pacific Ocean"
    )

    assert slots["regions"] == ["Arabian Sea", "Pacific Ocean"]
    assert slots["region"] == "Arabian Sea"
    assert slots["region_was_mentioned"] is True
    assert slots["region_bounds"]["Pacific Ocean"]["longitude_ranges"] == [
        [-180.0, -70.0],
        [120.0, 180.0],
        [180.0, 290.0],
    ]


def test_default_region_is_not_treated_as_user_mentioned():
    slots = ner_extractor.extract_entities("explain salinity")

    assert slots["region"] == "Arabian Sea"
    assert slots["region_was_mentioned"] is False


def test_explicit_parameter_is_detected_even_when_filters_default_to_temperature():
    slots = ner_extractor.extract_entities("Salinity in equatorial Indian Ocean")

    assert slots["parameter"] == "salinity"
    assert slots["parameter_was_mentioned"] is True
