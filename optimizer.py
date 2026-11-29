
import csv
from itertools import combinations
from pathlib import Path


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data" / "everything.csv"

# Expected CSV columns:
# grade, api, sulphur_pct, cost_per_bbl, supplier


# =====================================================
# LOAD CRUDE-GRADE DATA
# =====================================================

def load_crude_data():
    """Load crude grades from the team's CSV file."""

    if not DATA_FILE.exists():
        return []

    grades = []

    try:
        with open(
            DATA_FILE,
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            reader = csv.DictReader(file)

            required = {
                "grade",
                "api",
                "sulphur_pct",
                "cost_per_bbl"
            }

            if not reader.fieldnames:
                return []

            if not required.issubset(set(reader.fieldnames)):
                return []

            for row in reader:
                try:
                    grade = {
                        "grade": row["grade"].strip(),
                        "api": float(row["api"]),
                        "sulphur_pct": float(row["sulphur_pct"]),
                        "cost_per_bbl": float(row["cost_per_bbl"]),
                        "supplier": (
                            row.get("supplier") or "Unknown"
                        ).strip()
                    }

                    if (
                        grade["grade"]
                        and grade["api"] > 0
                        and grade["sulphur_pct"] >= 0
                        and grade["cost_per_bbl"] >= 0
                    ):
                        grades.append(grade)

                except (ValueError, TypeError, AttributeError):
                    continue

    except (OSError, csv.Error):
        return []

    return grades


# =====================================================
# CHECK REFINERY LIMITS
# =====================================================

def within_limits(api, sulphur, cost, limits):
    """Check whether a crude blend satisfies refinery limits."""

    api_min = limits.get("api_min")
    api_max = limits.get("api_max")
    sulphur_max = limits.get("sulphur_max")
    cost_max = limits.get("max_cost_per_bbl")

    if api_min is not None and api < float(api_min):
        return False

    if api_max is not None and api > float(api_max):
        return False

    if sulphur_max is not None and sulphur > float(sulphur_max):
        return False

    if cost_max is not None and cost > float(cost_max):
        return False

    return True


# =====================================================
# CALCULATE BLEND PROPERTIES
# =====================================================


def calculate_blend(first, second=None, first_share=1.0):
    """Calculate weighted properties of a crude blend."""

    if second is None:
        return {
            "api": first["api"],
            "sulphur_pct": first["sulphur_pct"],
            "cost_per_bbl": first["cost_per_bbl"],
            "blend": [
                {
                    "grade": first["grade"],
                    "share": 1.0
                }
            ]
        }

    second_share = 1.0 - first_share

    # Convert API gravity into specific gravity.
    sg_first = 141.5 / (first["api"] + 131.5)
    sg_second = 141.5 / (second["api"] + 131.5)

    # Calculate blended specific gravity.
    blended_sg = (
        sg_first * first_share
        + sg_second * second_share
    )

    # Convert blended specific gravity back to API.
    blended_api = (141.5 / blended_sg) - 131.5

    # Sulphur and cost are volume-weighted.
    blended_sulphur = (
        first["sulphur_pct"] * first_share
        + second["sulphur_pct"] * second_share
    )

    blended_cost = (
        first["cost_per_bbl"] * first_share
        + second["cost_per_bbl"] * second_share
    )

    return {
        "api": blended_api,
        "sulphur_pct": blended_sulphur,
        "cost_per_bbl": blended_cost,
        "blend": [
            {
                "grade": first["grade"],
                "share": round(first_share, 2)
            },
            {
                "grade": second["grade"],
                "share": round(second_share, 2)
            }
        ]
    }

# =====================================================
# MAIN BLEND RECOMMENDATION FUNCTION
# =====================================================

def recommend_blend(disrupted_grade: str, limits: dict) -> dict:
    """
    Recommend the lowest-cost feasible replacement blend.

    Expected limits example:
    {
        "api_min": 30,
        "api_max": 40,
        "sulphur_max": 1.5,
        "max_cost_per_bbl": 100,
        "excluded_suppliers": []
    }
    """

    if not isinstance(limits, dict):
        limits = {}

    excluded = list(limits.get("excluded_suppliers", []))

    result = {
        "blend": [],
        "api": None,
        "sulphur_pct": None,
        "cost_per_bbl": None,
        "within_limits": False,
        "excluded": excluded
    }

    grades = load_crude_data()

    if not grades:
        result["message"] = (
            "Crude-grade dataset unavailable or empty. "
            "Waiting for the team's data/everything.csv."
        )
        return result

    # Remove the disrupted crude and excluded suppliers.
    disrupted = (disrupted_grade or "").strip().casefold()

    candidates = [
        grade for grade in grades
        if grade["grade"].casefold() != disrupted
        and grade["supplier"].casefold()
        not in {str(s).casefold() for s in excluded}
    ]

    if not candidates:
        result["message"] = (
            "No eligible replacement crude grades found."
        )
        return result

    best = None

    def consider(blend_result):
        nonlocal best

        if not within_limits(
            blend_result["api"],
            blend_result["sulphur_pct"],
            blend_result["cost_per_bbl"],
            limits
        ):
            return

        if (
            best is None
            or blend_result["cost_per_bbl"]
            < best["cost_per_bbl"]
        ):
            best = blend_result

    # First check individual crude grades.
    for grade in candidates:
        consider(calculate_blend(grade))

    # Then check two-grade blends.
    # Test shares in increments of 1%.
    for first, second in combinations(candidates, 2):
        for step in range(1, 100):
            first_share = step / 100

            blend_result = calculate_blend(
                first,
                second,
                first_share
            )

            consider(blend_result)

    if best is None:
        result["message"] = (
            "No single-grade or two-grade blend satisfies "
            "the refinery limits."
        )
        return result

    result.update({
        "blend": best["blend"],
        "api": round(best["api"], 2),
        "sulphur_pct": round(best["sulphur_pct"], 3),
        "cost_per_bbl": round(best["cost_per_bbl"], 2),
        "within_limits": True,
        "message": "Lowest-cost feasible blend found."
    })

    return result
