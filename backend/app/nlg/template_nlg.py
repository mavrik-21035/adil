from typing import Dict, Any, List, Optional

class TemplateNLG:
    def generate_response(
        self,
        intent: str,
        slots: Dict[str, Any],
        summary_stats: Dict[str, Any],
        citations: Dict[str, Any],
        forecast_data: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Structurally enforced Jinja2/f-string template NLG. Zero-hallucination by construction.
        """
        param = slots.get("parameter", "temperature").capitalize()
        region = slots.get("region", "Indian Ocean")
        min_val = summary_stats.get("min_val", "N/A")
        max_val = summary_stats.get("max_val", "N/A")
        mean_val = summary_stats.get("mean_val", "N/A")
        count = summary_stats.get("count", 0)
        units = {
            "temperature": "°C",
            "salinity": "PSU",
            "dissolved_oxygen": "µmol/kg",
            "chlorophyll": "mg/m³",
            "pressure": "dbar",
        }
        unit = units.get(param.lower(), "")

        if count == 0:
            return f"No {param.lower()} measurements found for {region}."

        if intent == "forecast":
            forecast_series = forecast_data.get("forecast_series", []) if forecast_data else []
            if not forecast_series:
                return f"No {param.lower()} forecast is available for {region}."
            return (
                f"{param} forecast for {region}: {forecast_series[0]} to "
                f"{forecast_series[-1]} {unit} over {len(forecast_series)} forecast steps."
            )
        elif intent == "comparison":
            return (
                f"{param} in {region}: average {mean_val} {unit} "
                f"(range {min_val} to {max_val} {unit}; {count} measurements)."
            )
        else:
            return (
                f"{param} in {region} averages {mean_val} {unit} "
                f"(range {min_val} to {max_val} {unit}; {count} measurements)."
            )

template_nlg = TemplateNLG()
