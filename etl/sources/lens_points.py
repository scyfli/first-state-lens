"""Keyless weekly Delaware map puller (Python 3.12).

Sources: https://data.delaware.gov/resource/384s-wygj.json (food) and
https://data.delaware.gov/resource/iuzd-3dbt.json (child care), both Public
Domain; https://data.delaware.gov/api/views/iuzd-3dbt.json supplies its stamp.
Schools: https://nces.ed.gov/opengis/rest/services/K12_School_Locations/
EDGE_GEOCODE_PUBLICSCH_2425/MapServer/0/query (NCES public domain federal data).
Food text and links come from inspections/data; lawmakers from the local registry.

Run weekly: python -m etl.sources.lens_points --out lens/data
Writes only points.json: sources and as_of stamps are embedded, so there is no
separate manifest.json. An unchanged refresh preserves the existing bytes.
Neutrality: alphabetical records in the state's own words; nothing is counted,
ranked or graded for display. Counts printed to the console are integrity checks.
Privacy: mobile food units and addressless units are never placed; only licensed
child care centers are included, never family homes. Contact details are neither
requested nor published; a final gate checks every string except source URLs.
No raw downloads are saved. County land rings constrain all three point layers.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sys
import time
from typing import TypeAlias
from urllib.parse import urlsplit

import requests

from etl.lib.atomic_io import atomic_write_text

JSON: TypeAlias = dict[str, "JSON"] | list["JSON"] | str | int | float | bool | None
Row: TypeAlias = list[JSON]
Point: TypeAlias = tuple[float, float]
ROOT = Path(__file__).resolve().parents[2]
USER_AGENT = "civic-data-etl/1.0"
FOOD_URL = "https://data.delaware.gov/resource/384s-wygj.json"
CHILDCARE_URL = "https://data.delaware.gov/resource/iuzd-3dbt.json"
CHILDCARE_META_URL = "https://data.delaware.gov/api/views/iuzd-3dbt.json"
SCHOOLS_URL = (
    "https://nces.ed.gov/opengis/rest/services/K12_School_Locations/"
    "EDGE_GEOCODE_PUBLICSCH_2425/MapServer/0/query"
)
# Pages a reader can open; the API addresses above are for this puller only.
CHILDCARE_PAGE = "https://data.delaware.gov/d/iuzd-3dbt"
SCHOOLS_PAGE = "https://nces.ed.gov/programs/edge/Geographic/SchoolLocations"
FOOD_FIELDS = "restname,restaddress,restcity,geocoded_column"
CHILDCARE_FIELDS = (
    "resource_id,resource_name,resource_type,site_street_address,site_city,"
    "capacity,age_range,geocoded_location"
)
CENTER_TYPE = "Licensed Child Care Center"
LIMIT = 50_000
MIN_FOOD = 3000
MIN_CHILDCARE = 500
MIN_SCHOOLS = 200
LAYERS = ("food", "childcare", "schools")
DE_BBOX = (-75.80, 38.44, -75.04, 39.85)
# Documented acronyms, suffixes, and compass directions present in this feed.
UPPER_WORDS = frozenset(
    "YMCA YWCA LLC II III IV CDC CCLC DTCC EEC ELC IRSD JCC NCC TLC UD ABC "
    "JDBB LACC BHE BSL UWDE USA NE NW SE SW".split()
)
SMALL_WORDS = frozenset("of and the for in at by on to".split())
CONTACT = re.compile(
    r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+"
    r"|(?<!\d)(?:\+?1[ .-]*)?(?:\([2-9]\d{2}\)|[2-9]\d{2})"
    r"[ .-]*[2-9]\d{2}[ .-]*\d{4}(?!\d)"
)
# Our own page links end in a 10-character hex id, which is sometimes all digits
# and would read as a phone number. Only this exact form skips the contact gate.
PAGE_PATH = re.compile(r"/inspections/(?:[a-z0-9-]+/)+#e-([0-9a-f]{10})")
_last_state_call: float | None = None


class LensError(ValueError):
    """An actionable, contact-free error safe to print to stderr."""


def object_value(value: JSON, context: str) -> dict[str, JSON]:
    if not isinstance(value, dict):
        raise LensError(f"{context}: expected an object")
    return value


def list_value(value: JSON, context: str) -> list[JSON]:
    if not isinstance(value, list):
        raise LensError(f"{context}: expected a list")
    return value


def text_value(value: JSON, context: str, *, optional: bool = False) -> str:
    if value is None and optional:
        return ""
    if not isinstance(value, str) or (not optional and not value.strip()):
        raise LensError(f"{context}: expected nonempty text")
    return value


def collapsed(text: str) -> str:
    return " ".join(text.split())


def readable_case(text: str) -> str:
    """Collapse spaces; preserve mixed case and documented feed abbreviations."""
    text = collapsed(text)
    if any(char.islower() for char in text):
        return text

    def replace(match: re.Match[str]) -> str:
        word = match.group()
        prefix = text[:match.start()].rstrip()
        initial = not prefix or prefix[-1] in "(/-"
        if word in UPPER_WORDS or re.fullmatch(r"(?:[A-Z]\.){2,}", word):
            return word
        if re.fullmatch(r"\d+(?:ST|ND|RD|TH)", word):
            return word.lower()
        if word.lower() in SMALL_WORDS and not initial:
            return word.lower()
        return word.capitalize()

    return re.sub(r"(?:[A-Z]\.){2,}|[A-Z0-9]+(?:['’][A-Z]+)*", replace, text)


def get_json(url: str, params: dict[str, str | int]) -> JSON:
    """Fetch without persisting raw data; pace every state request, including retries."""
    global _last_state_call
    for attempt in range(4):
        if urlsplit(url).hostname == "data.delaware.gov":
            now = time.monotonic()
            if _last_state_call is not None:
                time.sleep(max(0.0, 2.0 - (now - _last_state_call)))
            _last_state_call = time.monotonic()
        try:
            response = requests.get(
                url, params=params, headers={"User-Agent": USER_AGENT}, timeout=(10, 120)
            )
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 3:
                raise LensError(f"request failed after 4 tries: {url}") from None
        except requests.RequestException:
            raise LensError(f"request failed: {url}") from None
        else:
            if response.status_code == 429 or 500 <= response.status_code <= 599:
                if attempt == 3:
                    raise LensError(f"HTTP {response.status_code} after 4 tries: {url}")
            elif not 200 <= response.status_code <= 299:
                raise LensError(f"HTTP {response.status_code}: {url}")
            else:
                try:
                    return response.json()
                except ValueError:
                    raise LensError(f"invalid JSON: {url}") from None
        time.sleep(2 ** attempt)
    raise AssertionError("unreachable retry state")


def load_json(path: Path, context: str) -> JSON:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LensError(f"{context}: missing input file") from None
    except (OSError, UnicodeError, ValueError):
        raise LensError(f"{context}: cannot read valid JSON") from None


@dataclass(frozen=True)
class Ring:
    points: tuple[Point, ...]
    bbox: tuple[float, float, float, float]


def coordinate(lon: JSON, lat: JSON) -> Point | None:
    try:
        if isinstance(lon, bool) or isinstance(lat, bool):
            return None
        x, y = float(lon), float(lat)
        if math.isfinite(x) and math.isfinite(y):
            return round(x, 5), round(y, 5)
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def load_rings(path: Path) -> tuple[Ring, ...]:
    base = object_value(load_json(path, "lens-base.json"), "lens-base.json")
    counties = list_value(base.get("co"), "county boundaries")
    names: list[str] = []
    rings: list[Ring] = []
    for value in counties:
        county = object_value(value, "county boundary")
        names.append(text_value(county.get("n"), "county name"))
        parts = list_value(county.get("r"), "county rings")
        if not parts:
            raise LensError("county boundary: no rings")
        for part in parts:
            points: list[Point] = []
            for pair in list_value(part, "county ring"):
                xy = list_value(pair, "county vertex")
                point = coordinate(*xy) if len(xy) == 2 else None
                if point is None:
                    raise LensError("county boundary: invalid vertex")
                points.append(point)
            if len(set(points)) < 3:
                raise LensError("county boundary: ring needs three distinct vertices")
            xs, ys = zip(*points)
            rings.append(Ring(tuple(points), (min(xs), min(ys), max(xs), max(ys))))
    if sorted(names) != ["Kent County", "New Castle County", "Sussex County"]:
        raise LensError("county boundaries: require exactly the three Delaware counties")
    return tuple(rings)


def in_bbox(point: Point, bbox: tuple[float, float, float, float]) -> bool:
    x, y = point
    return bbox[0] <= x <= bbox[2] and bbox[1] <= y <= bbox[3]


def inside_delaware(point: Point, rings: tuple[Ring, ...]) -> bool:
    if not all(math.isfinite(v) for v in point) or not in_bbox(point, DE_BBOX):
        return False
    x, y = point
    for ring in rings:
        if not in_bbox(point, ring.bbox):
            continue
        inside = False
        x1, y1 = ring.points[-1]
        for x2, y2 in ring.points:
            cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
            if abs(cross) <= 1e-12 and min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2):
                return True  # A point on a county boundary belongs to Delaware.
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
            x1, y1 = x2, y2
        if inside:
            return True
    return False


def load_food(root: Path) -> tuple[dict[str, JSON], list[dict[str, JSON]], dict[str, str]]:
    data = root / "inspections/data"
    manifest = object_value(load_json(data / "manifest.json", "food manifest"), "food manifest")
    counts = object_value(manifest.get("row_counts"), "food manifest counts")
    expected = counts.get("establishments")
    if type(expected) is not int or expected < 0:
        raise LensError("food manifest: invalid establishment count")
    records: list[dict[str, JSON]] = []
    for path in sorted((data / "towns").glob("*.json")):
        town = object_value(load_json(path, "food town file"), "food town file")
        records.extend(object_value(row, "food establishment") for row in list_value(town.get("establishments"), "food establishments"))
    if len(records) != expected:
        raise LensError(f"food manifest count mismatch: expected {expected}, read {len(records)}")
    paths: dict[str, str] = {}
    for value in list_value(load_json(data / "search-index.json", "food search index"), "food search index"):
        row = list_value(value, "food search row")
        if len(row) != 5:
            raise LensError("food search row: expected five fields")
        path = text_value(row[3], "food search path")
        match = PAGE_PATH.fullmatch(path)
        if not match:
            raise LensError("food search path: unexpected form")
        ident = match[1]
        if ident in paths and paths[ident] != path:
            raise LensError("food search index: conflicting paths")
        paths[ident] = path
    source = object_value(manifest.get("source"), "food source")
    return ({"name": text_value(source.get("name"), "food source name"),
             "url": text_value(source.get("url"), "food source URL"),
             "as_of": text_value(manifest.get("source_updated"), "food source date")}, records, paths)


def load_lawmakers(path: Path) -> tuple[dict[str, JSON], dict[str, JSON]]:
    registry = object_value(load_json(path, "office registry"), "office registry")
    chambers: dict[str, dict[int, JSON]] = {"senate": {}, "house": {}}
    for value in list_value(registry.get("offices"), "registry offices"):
        office = object_value(value, "registry office")
        ident = text_value(office.get("id"), "office id")
        match = re.fullmatch(r"state-(senate|house)-(\d+)", ident)
        if not match:
            if ident.startswith(("state-senate-", "state-house-")):
                raise LensError("registry: invalid district id")
            continue
        chamber, district = match[1], int(match[2])
        if district in chambers[chamber]:
            raise LensError("registry: duplicate district")
        holder = object_value(office.get("holder"), "district holder")
        chambers[chamber][district] = [text_value(holder.get("name"), "holder name"), text_value(holder.get("party"), "holder party")]
    for chamber, count in (("senate", 21), ("house", 41)):
        if set(chambers[chamber]) != set(range(1, count + 1)):
            raise LensError(f"registry: require exactly {count} {chamber} districts")
    return tuple({str(n): rows[n] for n in sorted(rows)} for rows in chambers.values())


def socrata_rows(value: JSON, layer: str) -> list[dict[str, JSON]]:
    rows = list_value(value, f"{layer} Socrata response")
    if len(rows) >= LIMIT:
        raise LensError(f"{layer}: reached Socrata row limit")
    return [object_value(row, f"{layer} row") for row in rows]


def food_key(name: JSON, address: JSON, city: JSON) -> tuple[str, str, str]:
    return tuple(collapsed(text_value(v, "food join text", optional=True)).casefold() for v in (name, address, city))


def sort_value(value: JSON) -> tuple:
    """Total ordering of nullable row fields, preserving numeric ordering."""
    if value is None:
        return (0,)
    if isinstance(value, (int, float)):
        return (1, value)
    if isinstance(value, str):
        return (2, value)
    if isinstance(value, list):
        return (3, tuple(sort_value(item) for item in value))
    raise LensError("point row: unexpected field type")


def row_key(row: Row) -> tuple:
    return (text_value(row[0], "point name").casefold(), row[1], row[2],
            tuple(sort_value(v) for v in row[3:]), row[0])


def build_food(records: list[dict[str, JSON]], raw: JSON, paths: dict[str, str], rings: tuple[Ring, ...]) -> tuple[list[Row], list[str], dict[str, int]]:
    locations: dict[tuple[str, str, str], set[Point]] = {}
    for row in socrata_rows(raw, "food"):
        key = food_key(row.get("restname"), row.get("restaddress"), row.get("restcity"))
        geo = row.get("geocoded_column")
        point = coordinate(geo.get("longitude"), geo.get("latitude")) if isinstance(geo, dict) else None
        if point is not None:
            locations.setdefault(key, set()).add(point)
    rows: list[Row] = []
    reasons = {"mobile withheld": 0, "no match or coordinate": 0, "outside Delaware": 0}
    descriptions: set[str] = set()
    for record in records:
        if not isinstance(record.get("mobile"), bool):
            raise LensError("food: missing or invalid mobile flag")
        if record["mobile"]:
            reasons["mobile withheld"] += 1
            continue
        address = text_value(record.get("address"), "food address", optional=True)
        if not address.strip():
            reasons["no match or coordinate"] += 1
            continue
        name = text_value(record.get("name"), "food name")
        city = text_value(record.get("city"), "food town")
        points = locations.get(food_key(name, address, city), set())
        if len(points) != 1:
            reasons["no match or coordinate"] += 1
            continue
        point = next(iter(points))
        if not inside_delaware(point, rings):
            reasons["outside Delaware"] += 1
            continue
        inspections = [object_value(v, "food inspection") for v in list_value(record.get("inspections"), "food inspections")]
        dates = [text_value(v.get("date"), "inspection date") for v in inspections]
        latest = max(dates, default=None)
        used: set[str] = set()
        for inspection, date in zip(inspections, dates):
            if date == latest:
                for value in list_value(inspection.get("violations"), "food violations"):
                    violation = object_value(value, "food violation")
                    desc = text_value(violation.get("description"), "violation description", optional=True)
                    used.add(desc or "No description listed")
        descriptions.update(used)
        ident = text_value(record.get("id"), "food id")
        rows.append([name, address, city, *point, latest, sorted(used), paths.get(ident)])
    descs = sorted(descriptions)
    indexes = {desc: index for index, desc in enumerate(descs)}
    for row in rows:
        row[6] = sorted(indexes[desc] for desc in row[6])
    return sorted(rows, key=row_key), descs, reasons


def build_childcare(raw: JSON, metadata: JSON, rings: tuple[Ring, ...]) -> tuple[list[Row], str, int, int]:
    meta = object_value(metadata, "childcare metadata")
    if meta.get("id") != "iuzd-3dbt":
        raise LensError("childcare metadata: dataset id mismatch")
    stamp = meta.get("rowsUpdatedAt")
    if type(stamp) not in (int, float):
        raise LensError("childcare metadata: invalid rowsUpdatedAt")
    try:
        as_of = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
    except (ValueError, OverflowError, OSError):
        raise LensError("childcare metadata: invalid rowsUpdatedAt") from None
    rows: list[Row] = []
    unplaced = rejected = 0
    for record in socrata_rows(raw, "childcare"):
        if record.get("resource_type") != CENTER_TYPE:
            rejected += 1
            continue
        geo = record.get("geocoded_location")
        xy = geo.get("coordinates") if isinstance(geo, dict) and geo.get("type") == "Point" else None
        point = coordinate(*xy) if isinstance(xy, list) and len(xy) == 2 else None
        if point is None or not inside_delaware(point, rings):
            unplaced += 1
            continue
        capacity = record.get("capacity")
        capacity = int(capacity) if isinstance(capacity, str) and re.fullmatch(r"[0-9]+", capacity) else None
        rows.append([
            readable_case(text_value(record.get("resource_name"), "childcare name")),
            readable_case(text_value(record.get("site_street_address"), "childcare address", optional=True)),
            readable_case(text_value(record.get("site_city"), "childcare town", optional=True)),
            *point, capacity,
            readable_case(text_value(record.get("age_range"), "childcare age range", optional=True)).removesuffix("."),
        ])
    return sorted(rows, key=row_key), as_of, unplaced, rejected


def build_schools(raw: JSON, rings: tuple[Ring, ...]) -> tuple[list[Row], str, int]:
    data = object_value(raw, "schools response")
    if "error" in data:
        raise LensError("schools: ArcGIS error response")
    if data.get("exceededTransferLimit"):
        raise LensError("schools: ArcGIS exceededTransferLimit")
    years: set[str] = set()
    rows: list[Row] = []
    unplaced = 0
    for feature in list_value(data.get("features"), "school features"):
        record = object_value(object_value(feature, "school feature").get("attributes"), "school attributes")
        if record.get("STATE") != "DE":
            continue
        years.add(text_value(record.get("SCHOOLYEAR"), "school SCHOOLYEAR"))
        point = coordinate(record.get("LON"), record.get("LAT"))
        if point is None or not inside_delaware(point, rings):
            unplaced += 1
            continue
        rows.append([collapsed(text_value(record.get(key), f"school {key}", optional=key != "NAME")) for key in ("NAME", "STREET", "CITY")] + list(point))
    if len(years) != 1:
        raise LensError("schools: require a single nonmissing SCHOOLYEAR")
    return sorted(rows, key=row_key), next(iter(years)), unplaced


def load_existing(path: Path) -> dict[str, JSON] | None:
    if not path.exists():
        return None
    old = object_value(load_json(path, "existing points.json; refuse to overwrite"), "existing points.json")
    for layer in LAYERS:
        list_value(old.get(layer), f"existing points.json {layer}; refuse to overwrite")
    return old


def check_counts(payload: dict[str, JSON], old: dict[str, JSON] | None, *, min_food: int = MIN_FOOD, min_childcare: int = MIN_CHILDCARE, min_schools: int = MIN_SCHOOLS) -> None:
    for layer, minimum in zip(LAYERS, (min_food, min_childcare, min_schools)):
        count = len(list_value(payload.get(layer), layer))
        if count < minimum:
            raise LensError(f"{layer}: {count} placed points below minimum {minimum}")
        if old is not None and count * 5 < len(list_value(old.get(layer), f"existing {layer}")) * 4:
            raise LensError(f"{layer}: below 80% of existing count; delete the old file on purpose if the drop is real")


def check_privacy(payload: dict[str, JSON]) -> None:
    counts: dict[str, int] = {}

    def visit(value: JSON, path: tuple[str, ...]) -> None:
        if len(path) == 3 and path[0] == "sources" and path[1] in LAYERS and path[2] == "url":
            return
        if isinstance(value, str):
            if CONTACT.search(value) and not PAGE_PATH.fullmatch(value):
                layer = path[1] if path[0] == "sources" and len(path) > 1 else path[0]
                layer = "food" if layer == "desc" else layer
                counts[layer] = counts.get(layer, 0) + 1
        elif isinstance(value, list):
            for item in value:
                visit(item, path)
        elif isinstance(value, dict):
            for key, item in value.items():
                visit(key, path)
                visit(item, (*path, key))

    for key, value in payload.items():
        visit(key, (key,))
        visit(value, (key,))
    if counts:
        raise LensError("contact-detail gate: " + ", ".join(f"{layer}={counts[layer]}" for layer in sorted(counts)))


def main(argv: list[str] | None = None, *, min_food: int = MIN_FOOD, min_childcare: int = MIN_CHILDCARE, min_schools: int = MIN_SCHOOLS) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("lens/data"))
    args = parser.parse_args(argv)
    target = args.out / "points.json"
    try:
        old = load_existing(target)
        rings = load_rings(ROOT / "assets/lens-base.json")
        food_source, records, paths = load_food(ROOT)
        senate, house = load_lawmakers(ROOT / "offices/data/registry.json")
        food_raw = get_json(FOOD_URL, {"$select": FOOD_FIELDS, "$group": FOOD_FIELDS,
                                    "$order": "restname,restaddress,restcity", "$limit": LIMIT})
        childcare_raw = get_json(CHILDCARE_URL, {"$where": f"resource_type='{CENTER_TYPE}'",
                                               "$select": CHILDCARE_FIELDS, "$order": "resource_id", "$limit": LIMIT})
        childcare_meta = get_json(CHILDCARE_META_URL, {})
        schools_raw = get_json(SCHOOLS_URL, {"where": "STATE='DE'", "outFields": "NAME,STREET,CITY,STATE,LAT,LON,SCHOOLYEAR",
                                           "returnGeometry": "false", "orderByFields": "NAME", "f": "json"})
        food, descriptions, reasons = build_food(records, food_raw, paths, rings)
        childcare, child_as_of, child_unplaced, rejected = build_childcare(childcare_raw, childcare_meta, rings)
        schools, school_as_of, school_unplaced = build_schools(schools_raw, rings)
        payload: dict[str, JSON] = {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "sources": {"food": food_source,
                        "childcare": {"name": "Licensed Child Care Providers and Facilities", "url": CHILDCARE_PAGE, "as_of": child_as_of},
                        "schools": {"name": "NCES Public School Locations", "url": SCHOOLS_PAGE, "as_of": school_as_of}},
            "desc": descriptions, "food": food, "childcare": childcare, "schools": schools,
            "senate": senate, "house": house,
            "unplaced": {"food": sum(reasons.values()), "childcare": child_unplaced, "schools": school_unplaced},
        }
        check_counts(payload, old, min_food=min_food, min_childcare=min_childcare, min_schools=min_schools)
        check_privacy(payload)
        unchanged = old is not None and {k: v for k, v in old.items() if k != "generated_at"} == {k: v for k, v in payload.items() if k != "generated_at"}
        if unchanged:
            size = target.stat().st_size
        else:
            output = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
            atomic_write_text(target, output)
            size = len(output.encode("utf-8"))
        print(f"{'no change' if unchanged else 'wrote points.json'}; placed food={len(food)}, childcare={len(childcare)}, schools={len(schools)}; "
              f"unplaced food={sum(reasons.values())}, childcare={child_unplaced}, schools={school_unplaced}; "
              + "; ".join(f"{reason}={count}" for reason, count in reasons.items())
              + f"; child care homes/noncenters rejected={rejected}; bytes={size}")
        return 0
    except LensError as exc:
        print(f"lens_points: {exc}", file=sys.stderr)
    except (OSError, UnicodeError):
        print("lens_points: file I/O failed; output was not replaced", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
