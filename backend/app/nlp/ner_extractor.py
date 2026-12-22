import re
from typing import Dict, Any, Optional
from datetime import datetime

# Parameter aliases map
PARAM_ALIASES = {
    "temperature": ["temp", "temperature", "sst", "warmth", "heat", "thermal"],
    "salinity": ["salinity", "sal", "salt", "psu", "haline"],
    "pressure": ["pressure", "depth", "dbar"],
    "dissolved_oxygen": ["oxygen", "do", "dissolved oxygen", "o2"],
    "chlorophyll": ["chlorophyll", "chla", "chlorophyll-a", "bgc"]
}

REGION_BOUNDS = {
    "arabian sea": {"min_lat": 8.0, "max_lat": 25.0, "min_lon": 50.0, "max_lon": 77.0},
    "bay of bengal": {"min_lat": 5.0, "max_lat": 22.0, "min_lon": 80.0, "max_lon": 98.0},
    "laccadive sea": {"min_lat": 7.0, "max_lat": 14.0, "min_lon": 71.0, "max_lon": 78.0},
    "equatorial indian ocean": {"min_lat": -5.0, "max_lat": 5.0, "min_lon": 60.0, "max_lon": 95.0},
    "indian ocean": {"min_lat": -10.0, "max_lat": 30.0, "min_lon": 45.0, "max_lon": 105.0},
    "pacific ocean": {
        "min_lat": -60.0,
        "max_lat": 65.0,
        "longitude_ranges": [[-180.0, -70.0], [120.0, 180.0], [180.0, 290.0]],
    },
}

class EntityExtractor:
    def extract_entities(self, query: str) -> Dict[str, Any]:
        query_lower = query.lower()

        # 1. Parameter extraction
        parameter_matches = []
        for param, aliases in PARAM_ALIASES.items():
            for alias in aliases:
                for match in re.finditer(rf"(?<!\w){re.escape(alias)}(?!\w)", query_lower):
                    parameter_matches.append((match.start(), -(match.end() - match.start()), param))
        parameter_matches.sort()
        parameter_was_mentioned = bool(parameter_matches)
        extracted_param = parameter_matches[0][2] if parameter_was_mentioned else "temperature"

        # 2. Region extraction. Keep every explicitly mentioned region for comparisons.
        matches = []
        for region in REGION_BOUNDS:
            for match in re.finditer(rf"(?<!\w){re.escape(region)}(?!\w)", query_lower):
                matches.append((match.start(), match.end(), region))
        matches.sort(key=lambda item: (item[0], -(item[1] - item[0])))

        regions = []
        occupied = []
        for start, end, region in matches:
            if any(start < other_end and end > other_start for other_start, other_end in occupied):
                continue
            regions.append(region)
            occupied.append((start, end))

        if not regions:
            regions = ["arabian sea"]

        extracted_region = regions[0].title()
        bounds = REGION_BOUNDS[regions[0]]

        # 3. Time extraction
        year_match = re.search(r'\b(202[0-4]|201[0-9])\b', query_lower)
        start_date = None
        end_date = None

        if year_match:
            year = int(year_match.group(1))
            if "monsoon" in query_lower:
                start_date = f"{year}-06-01"
                end_date = f"{year}-09-30"
            elif "winter" in query_lower:
                start_date = f"{year}-12-01"
                end_date = f"{year+1}-02-28"
            elif "summer" in query_lower:
                start_date = f"{year}-03-01"
                end_date = f"{year}-05-31"
            else:
                start_date = f"{year}-01-01"
                end_date = f"{year}-12-31"
        else:
            # Default to recent 2023-2024 range
            start_date = "2023-01-01"
            end_date = "2024-12-31"

        # 4. Depth extraction
        depth_match = re.search(r'(?:depth|surface|deep|\b(\d+)\s*m\b)', query_lower)
        max_depth = 1000.0
        min_depth = 0.0
        if "surface" in query_lower:
            max_depth = 50.0
        elif "deep" in query_lower:
            min_depth = 200.0
        elif depth_match and depth_match.group(1):
            max_depth = float(depth_match.group(1))

        return {
            "parameter": extracted_param,
            "parameter_was_mentioned": parameter_was_mentioned,
            "region": extracted_region,
            "bounds": bounds,
            "regions": [region.title() for region in regions],
            "region_bounds": {region.title(): REGION_BOUNDS[region] for region in regions},
            "region_was_mentioned": bool(matches),
            "start_date": start_date,
            "end_date": end_date,
            "min_depth": min_depth,
            "max_depth": max_depth
        }

ner_extractor = EntityExtractor()
