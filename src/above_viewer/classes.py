"""Canonical vegetation classification schema (IDs 0–15)."""

from __future__ import annotations

VEGETATION_CLASSES: list[dict[str, object]] = [
    {
        "id": 0,
        "label": "No Data",
        "short": "NoData",
        "color": "#d9e3ec",
        "rgb": [0, 0, 0],
        "desc": "Outside valid statewide mask or nodata pixel (value 0).",
    },
    {
        "id": 1,
        "label": "Evergreen Forest",
        "short": "Evergr.",
        "color": "#267300",
        "rgb": [38, 115, 0],
        "desc": (
            "Area dominated by tall woody vegetation (> 3m tall) and over 60% canopy "
            "coverage with primarily (>75%) evergreen phenological habit (canopy maintains "
            "green foliage year-round)."
        ),
    },
    {
        "id": 2,
        "label": "Deciduous Forest",
        "short": "Decid.",
        "color": "#98e600",
        "rgb": [152, 230, 0],
        "desc": (
            "Area dominated by tall woody vegetation (> 3m tall) and over 60% canopy "
            "coverage with primarily (>75%) deciduous phenological habit (annual cycle of "
            "leaf-on and leaf-off periods)."
        ),
    },
    {
        "id": 3,
        "label": "Mixed Forest",
        "short": "Mixed",
        "color": "#ffd37f",
        "rgb": [255, 211, 127],
        "desc": (
            "Area dominated by tall woody vegetation (> 3m tall) and over 60% canopy "
            "coverage with neither forest type (deciduous or evergreen) exceeding over 60% "
            "of the area."
        ),
    },
    {
        "id": 4,
        "label": "Woodland",
        "short": "Woodl.",
        "color": "#a87000",
        "rgb": [168, 112, 0],
        "desc": (
            "Area dominated by tall woody vegetation (> 3m tall) with between 30-60% "
            "canopy coverage. Frequently co-exists with peatlands and typically, but not "
            "always, evergreen in phenological habit."
        ),
    },
    {
        "id": 5,
        "label": "Low Shrub",
        "short": "LoShrb",
        "color": "#ffebaf",
        "rgb": [255, 235, 175],
        "desc": (
            "Area dominated by dense hemi-prostrate to low-erect shrubs (5-30cm in height) "
            'with >60% area coverage. Analogous to "prostrate dwarf-shrub" and primarily '
            "occurring in tundra areas."
        ),
    },
    {
        "id": 6,
        "label": "Tall Shrub",
        "short": "TaShrb",
        "color": "#ff7d00",
        "rgb": [255, 125, 0],
        "desc": (
            "Area dominated by woody vegetation between 50cm and 3m tall and shrub canopy "
            "coverage >60% coverage. Typically, but not always, deciduous phenological habit."
        ),
    },
    {
        "id": 7,
        "label": "Open Shrubs",
        "short": "OpShrb",
        "color": "#ff3d73",
        "rgb": [255, 61, 115],
        "desc": (
            "Area with woody vegetation less than 3m tall and between 30-60% canopy "
            "coverage. Shrubs typically underlain by herbaceous or barren land cover."
        ),
    },
    {
        "id": 8,
        "label": "Herbaceous",
        "short": "Herb.",
        "color": "#55ff00",
        "rgb": [85, 255, 0],
        "desc": (
            "Area dominated by herbaceous land cover greater than 60% land cover and "
            "tree/shrub cover less than 10%."
        ),
    },
    {
        "id": 9,
        "label": "Tussock Tundra",
        "short": "Tussock",
        "color": "#ffbebe",
        "rgb": [255, 190, 190],
        "desc": (
            "Tundra-specific herbaceous land dominated by Eriophorum vaginatum and other "
            "tussock-forming herbaceous species, coverage over 60%."
        ),
    },
    {
        "id": 10,
        "label": "Sparsely Vegetated",
        "short": "Sparse",
        "color": "#cccccc",
        "rgb": [204, 204, 204],
        "desc": (
            "10-30% canopy coverage, any vegetation but typically herbaceous/bryophyte, "
            "with rock underneath"
        ),
    },
    {
        "id": 11,
        "label": "Fen",
        "short": "Fen",
        "color": "#e8beff",
        "rgb": [232, 190, 255],
        "desc": "Hydrologically connected, sedge/grass dominated wetland",
    },
    {
        "id": 12,
        "label": "Bog",
        "short": "Bog",
        "color": "#bed2ff",
        "rgb": [190, 210, 255],
        "desc": "Ombrotrophic, peat and shrub dominated wetland",
    },
    {
        "id": 13,
        "label": "Shallows/littoral",
        "short": "Shal.",
        "color": "#ff73df",
        "rgb": [255, 115, 223],
        "desc": "Lakes <1m deep with some vegetation or shoreline mixed with water/land",
    },
    {
        "id": 14,
        "label": "Barren",
        "short": "Barren",
        "color": "#686868",
        "rgb": [104, 104, 104],
        "desc": "<10% vegetation, mostly rock",
    },
    {
        "id": 15,
        "label": "Water",
        "short": "Water",
        "color": "#0070ff",
        "rgb": [0, 112, 255],
        "desc": "Oceans, lakes, and rivers, either salt-water or freshwater.",
    },
]
