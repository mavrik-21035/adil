from backend.app.nlg.template_nlg import template_nlg


def test_empty_result_does_not_report_zero_as_a_measurement():
    response = template_nlg.generate_response(
        "trend",
        {"parameter": "temperature", "region": "Pacific Ocean"},
        {"count": 0, "min_val": 0, "max_val": 0, "mean_val": 0},
        {},
    )

    assert response == "No temperature measurements found for Pacific Ocean."
    assert "0 °C" not in response


def test_data_summary_answers_concisely_with_the_requested_parameter():
    response = template_nlg.generate_response(
        "trend",
        {"parameter": "salinity", "region": "Equatorial Indian Ocean"},
        {"count": 28, "min_val": 34.52, "max_val": 35.41, "mean_val": 34.96},
        {},
    )

    assert response == (
        "Salinity in Equatorial Indian Ocean averages 34.96 PSU "
        "(range 34.52 to 35.41 PSU; 28 measurements)."
    )
