
import csv
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent
SANCTIONS_FILE = BASE_DIR / "data" / "sanctions.csv"

MATCH_THRESHOLD = 88


# =====================================================
# NAME NORMALIZATION
# =====================================================

def normalize_name(name: str) -> str:
    """Normalize names before comparing them."""

    name = unicodedata.normalize("NFKD", name)
    name = name.encode("ascii", "ignore").decode("ascii")
    name = name.lower()

    name = re.sub(r"[^a-z0-9\s]", " ", name)
    name = re.sub(r"\s+", " ", name)

    return name.strip()


# =====================================================
# SIMILARITY SCORING
# =====================================================

def calculate_match_score(name1: str, name2: str) -> int:
    """Calculate similarity between two names."""

    first = normalize_name(name1)
    second = normalize_name(name2)

    if not first or not second:
        return 0

    if first == second:
        return 100

    # Normal comparison
    normal_score = SequenceMatcher(
        None, first, second
    ).ratio()

    # Compare names without depending on word order
    sorted_first = " ".join(sorted(first.split()))
    sorted_second = " ".join(sorted(second.split()))

    token_score = SequenceMatcher(
        None, sorted_first, sorted_second
    ).ratio()

    return round(max(normal_score, token_score) * 100)


# =====================================================
# LOAD SANCTIONS WATCHLIST
# =====================================================

def load_watchlist():
    """Load sanctions entries from the local CSV file."""

    if not SANCTIONS_FILE.exists():
        return None

    entries = []

    try:
        with open(
            SANCTIONS_FILE,
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            reader = csv.DictReader(file)

            if not reader.fieldnames or "name" not in reader.fieldnames:
                return None

            for row in reader:
                listed_name = (row.get("name") or "").strip()

                if listed_name:
                    entries.append({
                        "name": listed_name,
                        "source": (
                            row.get("source")
                            or "Local sanctions watchlist"
                        ).strip(),
                        "program": (
                            row.get("program") or ""
                        ).strip()
                    })

    except (OSError, csv.Error):
        return None

    return entries if entries else None


# =====================================================
# MAIN SANCTIONS SCREENING FUNCTION
# =====================================================

def screen(name: str) -> dict:
    """
    Screen a supplier against the local sanctions watchlist.

    Returns:
    {
        "name": str,
        "status": "cleared" | "flagged" | "unverified",
        "match": str | None,
        "match_score": int,
        "source": str
    }
    """

    if not isinstance(name, str) or not name.strip():
        return {
            "name": str(name),
            "status": "unverified",
            "match": None,
            "match_score": 0,
            "source": "Invalid supplier name"
        }

    supplier_name = name.strip()
    watchlist = load_watchlist()

    # Never claim a supplier is cleared without a dataset.
    if watchlist is None:
        return {
            "name": supplier_name,
            "status": "unverified",
            "match": None,
            "match_score": 0,
            "source": "Sanctions dataset unavailable"
        }

    best_match = None
    best_score = 0

    for entry in watchlist:
        score = calculate_match_score(
            supplier_name,
            entry["name"]
        )

        if score > best_score:
            best_score = score
            best_match = entry

    if best_match and best_score >= MATCH_THRESHOLD:
        return {
            "name": supplier_name,
            "status": "flagged",
            "match": best_match["name"],
            "match_score": best_score,
            "source": best_match["source"]
        }

    return {
        "name": supplier_name,
        "status": "cleared",
        "match": None,
        "match_score": best_score,
        "source": "Local sanctions watchlist"
    }
