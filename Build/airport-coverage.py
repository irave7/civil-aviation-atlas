#!/usr/bin/env python3
"""Generate a reproducible civil airport and terminal coverage inventory."""

import argparse
import csv
import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

BUILD = Path(__file__).resolve().parent
ROOT = BUILD.parent
CAT = BUILD / "Catalogs"
ASSETS = ROOT / "App" / "Resources"
EXCLUDE = {"CA-1291": "YEG 重复记录", "CA-1292": "YEG 异地占位记录，机场标识与坐标无法对应"}
HUBS = [
    "ATL",
    "DXB",
    "HND",
    "DFW",
    "PVG",
    "ORD",
    "LHR",
    "IST",
    "CAN",
    "DEN",
    "DEL",
    "ICN",
    "LAX",
    "CDG",
    "PEK",
    "SIN",
    "AMS",
    "MAD",
    "SZX",
    "KUL",
]
INFERRED = {
    "BZJ": (
        "w1218823976",
        1218823977,
        "https://www.caac.gov.cn/PHONE/GLJ_PHONE/HDGLJ/HD_XWZX/202507/t20250731_228151.html",
    ),
    "HSF": ("w984792745", 984792747, "https://www.ndrc.gov.cn/xxgk/zcfb/pifu/201701/t20170112_1316249.html"),
}


def load(file):
    return json.loads((ASSETS / file).read_bytes())["airports"]


OSM_ENDPOINT = "https://maps.vk.com/osm/tools/overpass/api/interpreter"
NONPASSENGER = re.compile(
    r"\b(cargo|freight|private|executive|military|hangar|business aviation|general aviation|fbo|vip|presidential|border post|bus stop|bus terminal|closed|disused|abandoned|construction|proposed|planned|warehouse|fire station|fuel|parking|hotel|car rental|post office|logistics|postal|helipad|helicopter|heliport|railway station|terminal building site)\b|货运|貨運|货站|貨站|通用航空|公务|公務|货物|貨物|军用|軍用|机场大巴|停车|停車|酒店|机库|機庫|在建|废弃|廢棄|грузов|военн|fracht|fret\b|carga\b|hang[aá]r|aerocarga|貨物|화물|الشحن",
    re.IGNORECASE,
)
DENIED_BUILDINGS = {
    "industrial",
    "roof",
    "garage",
    "warehouse",
    "hangar",
    "parking",
    "ruins",
    "construction",
    "service",
    "military",
    "shed",
    "bunker",
    "carport",
    "no",
    "commercial_office",
    "retail",
    "house",
    "apartments",
    "hotel",
    "garages",
}


def distance(p, q):
    lat, lon = p
    return math.hypot(
        (lat - q[0]) * 111195, ((lon - q[1] + 180) % 360 - 180) * 111195 * math.cos(math.radians(lat))
    )


def outline_rings(feature):
    from shapely import LineString, Polygon, get_parts, polygonize

    def coords(geometry):
        return [(p["lon"], p["lat"]) for p in geometry if p]

    if feature["type"] == "way":
        pts = coords(feature.get("geometry", []))
        if len(pts) > 3 and pts[0] == pts[-1]:
            yield Polygon(pts)
        return
    lines = []
    for member in feature.get("members", []):
        if member["type"] == "way" and member.get("role") in ("", "outer"):
            pts = coords(member.get("geometry", []))
            if len(pts) > 1:
                lines.append(LineString(pts))
    if lines:
        yield from get_parts(polygonize(lines))


def terminal_records(feature):
    from shapely import get_parts, make_valid
    from shapely.affinity import scale

    tags = feature.get("tags", {})
    # BLL and PED explicitly identify the terminal by name despite mixed-use building tags.
    key = feature["type"][0] + str(feature["id"])
    if key == "w495297663":
        if tags.get("name") != "望安航空站":
            return
    elif (
        tags.get("aeroway") != "terminal"
        or tags.get("building") in DENIED_BUILDINGS
        and key not in ("w96215030", "w556865730")
    ):
        return
    if key == "w1482626951":
        return  # Edmonton Industrial Charter Terminal 4
    if (
        tags.get("access") in ("private", "no", "military")
        or tags.get("disused") == "yes"
        or tags.get("abandoned") == "yes"
    ):
        return
    searchable = " ".join(
        tags.get(f, "")
        for f in ["name", "name:en", "name:zh", "aeroway:terminal", "terminal", "description", "operator"]
    )
    if NONPASSENGER.search(searchable):
        return
    feature_id = feature["type"][0] + str(feature["id"])
    label = next(
        (tags[f].strip() for f in ("name:zh-Hans", "name:zh", "name", "name:en", "ref") if tags.get(f)), None
    )
    number = 0
    for outline in outline_rings(feature):
        for polygon in get_parts(make_valid(outline)):
            if polygon.geom_type != "Polygon":
                continue
            lat = polygon.centroid.y
            area = polygon.area * 111195**2 * math.cos(math.radians(lat))
            if not (90 <= area <= 1500000):
                continue
            size = scale(
                polygon, xfact=111195 * math.cos(math.radians(lat)), yfact=111195
            ).minimum_rotated_rectangle
            if min(math.dist(p, q) for p, q in zip(size.exterior.coords, list(size.exterior.coords)[1:])) < 5:
                continue
            simplified = polygon.simplify(0.0000045, preserve_topology=True)
            pts = [[round(y, 7), round(x, 7)] for x, y in list(simplified.exterior.coords)[:-1]]
            if len({tuple(pt) for pt in pts}) < 3:
                continue
            number += 1
            record = {
                "id": feature_id + ("" if number == 1 else "-" + str(number)),
                "kind": "terminal",
                "area": True,
                "points": pts,
                "provenance": "osm",
                "source": "OpenStreetMap",
                "sourceURL": "https://www.openstreetmap.org/" + feature["type"] + "/" + str(feature["id"]),
            }
            if label:
                record["name"] = label[:90]
            height = re.fullmatch(r"(\d+(?:[.]\d+)?)\s*m?", tags.get("height", "").strip())
            if height and 2 <= float(height[1]) <= 180:
                record["heightM"] = float(height[1])
            yield polygon, record


def harvest(rows, osmfile, versions):
    from shapely import Polygon

    data = json.loads(Path(osmfile).read_bytes())
    assert not data.get("remark"), data.get("remark")
    labels = json.loads((osmfile.parent / "dom.json").read_bytes())
    assert not labels.get("remark"), labels.get("remark")
    data["elements"].extend(e for e in labels["elements"] if e["type"] == "way" and e["id"] == 495297663)
    target = {r["id"]: r for r in rows if r["terminal_count"] == 0 and r["id"] not in EXCLUDE}
    # Include non-target airports as geographic competitors. This prevents an unlisted
    # local airport's facilities from being reassigned to a neighbouring hub.
    airports = {
        r["id"]: (r["lat"], r["lon"])
        for r in load("airport-data.json")
        if r["type"] not in ("heliport", "seaplane_base")
    }
    airports.update({r["id"]: (r["lat"], r["lon"]) for r in rows})
    for code in EXCLUDE:
        airports.pop(code, None)
    sites = defaultdict(list)
    for i, p in airports.items():
        sites[math.floor(p[0] * 4), math.floor(p[1] * 4)].append(i)
    candidates = defaultdict(list)
    for f in data["elements"]:
        bounds = f.get("bounds")
        if not bounds:
            continue
        center = ((bounds["minlat"] + bounds["maxlat"]) / 2, (bounds["minlon"] + bounds["maxlon"]) / 2)
        x, y = (math.floor(v * 4) for v in center)
        nearby = [
            (distance(center, airports[i]), i)
            for j in range(x - 1, x + 2)
            for k in range(y - 1, y + 2)
            for i in sites.get((j, k), [])
        ]
        if not nearby:
            continue
        nearby.sort()
        dist, code = nearby[0]
        if code not in target or dist > 3800 or (len(nearby) > 1 and dist > nearby[1][0] * 0.8):
            continue
        for polygon, record in terminal_records(f):
            candidates[code].append((polygon, record))
    result = {}
    for code in sorted(candidates):
        entries = sorted(candidates[code], key=lambda t: (-t[0].area, t[1]["id"]))
        existing = {f["id"] for source in versions for f in source.get(code, [])}
        accepted = []
        for polygon, item in entries:
            if item["id"] in existing:
                continue
            if any(polygon.intersection(p).area >= polygon.area * 0.65 for p, _ in accepted):
                continue
            accepted.append((polygon, item))
        if accepted:
            result[code] = [item for _, item in accepted]
    replacements = defaultdict(list)
    for code, terminals in result.items():
        polygons = [Polygon(i["points"]).buffer(0) for i in terminals]
        for original in versions[1].get(code, []):
            if original["kind"] != "building" or not original.get("area"):
                continue
            outline = Polygon(original["points"]).buffer(0)
            if outline.area > 0 and any(
                outline.intersection(p).area >= outline.area * 0.80 for p in polygons
            ):
                replacements[code].append(original["id"])
    for code, (fid, apron, url) in INFERRED.items():
        if code in result or code not in target:
            continue
        original = next(f for f in versions[1][code] if f["id"] == fid and f["kind"] == "building")
        result[code] = [
            dict(
                original,
                kind="terminal",
                name="推定航站楼（用途待核）",
                provenance="inferred",
                evidence="公开建筑轮廓与机坪相邻，结合项目资料推定用途。",
                referenceURL=url,
                apronURL="https://www.openstreetmap.org/way/" + str(apron),
            )
        ]
        replacements[code].append(fid)
    source = {
        "attribution": "© OpenStreetMap contributors",
        "attributionURL": "https://www.openstreetmap.org/copyright",
        "license": "ODbL-1.0",
        "licenseURL": "https://opendatacommons.org/licenses/odbl/1-0/",
        "snapshot": data["osm3s"]["timestamp_osm_base"],
        "stationSnapshot": labels["osm3s"]["timestamp_osm_base"],
        "endpoint": OSM_ENDPOINT,
        "processing": "选取 aeroway=terminal 的候选客运建筑与明确标注航空站名称的建筑，按邻近机场及间距匹配。简化外轮廓、忽略内孔，过滤重复及明显与客运无关的标注。inferred 仅表示推定用途。",
    }
    out = {
        "updatedAt": source["snapshot"][:10],
        "source": source,
        "replaceIDs": dict(replacements),
        "airports": result,
    }
    layer_path = CAT / "airport-terminal-supplements.json"
    temp = layer_path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    temp.replace(layer_path)
    print("new terminals", len(result), sum(map(len, result.values())))
    print("replaced", sorted(replacements))
    print("remaining", sorted(set(target) - set(result))[:156])


CAAC_HASH = "0f74dc7bbac864ddc64c6e940f5c4b0710a3d1ad61e77eb0dc0085ba61908794"
GAPS = {
    "ZAT": "搬迁后的昭阳机场有滑行道中心线，未核对到新航站楼轮廓。",
    "SZH": "公开的自动提取建筑候选与跑道重叠或用途不明，未据此认定航站楼。",
    "ZWLT": "查到机坪与滑行道，未查到明确的航站楼外轮廓。",
    "ISL": "历史航站楼已标记停用，未作现用客运建筑补入。",
    "MQF": "地图所列建筑标有停用，未作现用客运建筑补入。",
    "LBV": "仅找到屋盖标注，无法确认航站楼边界。",
}


def verify_caac(path, records):
    """Verify the identities against the frozen CAAC workbook, including the two footnotes."""
    if hashlib.sha256(path.read_bytes()).hexdigest() != CAAC_HASH:
        raise ValueError("CAAC workbook revision differs. Review the updated source before comparing.")
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as z:
        strings = [
            "".join(t.text or "" for t in r.iter(ns + "t"))
            for r in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(ns + "si")
        ]
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    cells = {}
    for cell in sheet.iter(ns + "c"):
        value = cell.findtext(ns + "v", "")
        cells[cell.get("r")] = strings[int(value)] if cell.get("t") == "s" else value
    ranked = {cells[f"B{n}"]: cells[f"A{n}"].strip() for n in range(6, 274)}
    assert ranked == {r["passenger_rank"]: r["caac_name"] for r in records if r["passenger_rank"]}
    footnotes = [r["caac_name"] for r in records if not r["passenger_rank"]]
    assert len(footnotes) == 2 and all(name in cells["A274"] for name in footnotes)
    print("CAAC source verified: 268 ranked + 2 licensed")


def write_csv(path, rows, fields, bom=False):
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8-sig" if bom else "utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def scope_for(a, caac):
    ident, code = a["id"], a["countryCode"]
    if ident in caac or ident in ("LSG", "ZWLT", "ZZH"):
        return "CN"
    if code in ("HK", "MO", "TW"):
        return None if ident == "RCSQ" else code
    if a["type"] == "large_airport" and code != "CN":
        return "INTL"
    return None


def is_terminal(item):
    return item.get("kind") == "terminal" and item.get("area") and len(item.get("points", [])) >= 3


def collect(airports, caac, versions):
    rows = []
    for ident, a in airports.items():
        scope = scope_for(a, caac)
        if scope is None:
            continue
        features = {i["id"] for v in versions for i in v.get(ident, []) if is_terminal(i)}
        rows.append(
            {
                "id": ident,
                "scope": scope,
                "iata": a.get("iata", ""),
                "icao": a.get("icao", ""),
                "countryCode": a["countryCode"],
                "localizedName": a.get("localizedName", ""),
                "name": a["name"],
                "lat": a["lat"],
                "lon": a["lon"],
                "terminal_count": len(features),
                "terminal_ids": "|".join(sorted(features)),
            }
        )
    return sorted(rows, key=lambda r: (r["scope"], r["id"]))


def verify_geometry(code, terminals, strips):
    """Check footprints in the local frame used by the illustration builder."""
    from shapely import Polygon, box

    for runway in strips:
        angle = math.radians(runway["heading"])

        def local(pt, runway=runway, angle=angle):
            north = (pt[0] - runway["lat"]) * 110750
            east = (pt[1] - runway["lon"]) * 111319.49 * math.cos(math.radians(runway["lat"]))
            return north * math.cos(angle) + east * math.sin(angle), east * math.cos(
                angle
            ) - north * math.sin(angle)

        half_length, half_width = runway["lengthM"] / 2, (runway.get("widthM") or 40) / 2
        strip = box(-half_length, -half_width, half_length, half_width)
        for terminal in terminals:
            shape = Polygon([local(pt) for pt in terminal["points"]]).buffer(0)
            assert not shape.is_empty, (code, terminal["id"])
            assert shape.intersection(strip).area < 2, (code, runway["id"], terminal["id"])


def enrich(rows, airports, caac, versions, check_geometry):
    layer = json.loads((CAT / "airport-terminal-supplements.json").read_bytes())
    runways = json.loads((CAT / "airport-runway-additions.json").read_bytes())["airports"]
    previous = load("airport-runway-supplements.json")
    illustrations = (
        json.loads((CAT / "airport-terminal-illustrations.json").read_bytes())["airports"]
        if check_geometry
        else {}
    )
    targets = {r["id"] for r in rows if r["id"] not in EXCLUDE}
    assert set(caac) <= targets and set(layer["airports"]) <= targets and set(runways) <= targets
    for row in rows:
        code = row["id"]
        extra = layer["airports"].get(code, [])
        base = set(row["terminal_ids"].split("|")) - {""}
        supplemental = {i["id"] for i in extra}
        assert all(is_terminal(i) and re.fullmatch(r"[a-zA-Z0-9_-]+", i["id"]) for i in extra)
        assert len(supplemental) == len(extra) and not base.intersection(supplemental)
        for replacement in layer["replaceIDs"].get(code, []):
            assert any(
                i["id"] == replacement and i["kind"] == "building" for v in versions for i in v.get(code, [])
            )
        terminals = sorted(base | supplemental)
        inferred = any(i.get("provenance") == "inferred" for i in extra)
        status = (
            "exclude"
            if code in EXCLUDE
            else "inferred"
            if inferred
            else "verified"
            if terminals
            else "missing"
        )
        evidence = (
            "existing"
            if base
            else "apron_proximity"
            if inferred
            else "station_name"
            if code == "WOT"
            else "osm_aeroway"
            if extra
            else ""
        )
        strips = runways.get(code) or airports[code].get("runways") or previous.get(code, [])
        mapped = [r for r in strips if all(r.get(k) is not None for k in ("lat", "lon", "heading"))]
        if code in targets:
            assert mapped and row["localizedName"], code
            if check_geometry:
                original = [f for v in versions for f in v.get(code, []) if is_terminal(f)]
                verify_geometry(code, original + extra + illustrations.get(code, []), mapped)
        if status == "missing":
            note = GAPS.get(code, "当前公开源未匹配到可确认的客运航站楼外轮廓。")
        elif status == "inferred":
            note = "有真实建筑轮廓，航站楼用途依据邻近机坪与项目资料推断，待核。"
        else:
            note = EXCLUDE.get(code, "")
        row.update(
            terminal_count=len(terminals),
            terminal_ids="|".join(terminals),
            exclude=int(code in EXCLUDE),
            status=status,
            exclude_reason=EXCLUDE.get(code, ""),
            base_terminal_count=len(base),
            supplemental_terminal_count=len(supplemental),
            evidence=evidence,
            caac_name=caac.get(code, {}).get("caac_name", ""),
            aci_2025_top20=int(code in HUBS),
            runway_count=len(strips),
            mapped_runway_count=len(mapped),
            unmapped_runways="|".join(r["id"] for r in strips if r not in mapped),
            note=note,
        )
    assert {r["id"] for r in rows if r["aci_2025_top20"] and r["terminal_count"]} == set(HUBS)
    if check_geometry:
        assert {r["id"] for r in rows if r["status"] == "missing"} == set(illustrations)
        print(
            "All target airports have a runway axis. No footprint overlaps the checked runway rectangles by 2 m² or more."
        )


def export(rows, out):
    out.mkdir(parents=True, exist_ok=True)
    fields = rows[0].keys()
    write_csv(out / "机场覆盖与来源.csv", rows, fields, True)
    write_csv(
        out / "待核与缺口.csv", [r for r in rows if r["status"] in ("missing", "inferred")], fields, True
    )
    write_csv(
        out / "跑道定位待核.csv",
        [r for r in rows if r["unmapped_runways"] and not r["exclude"]],
        fields,
        True,
    )
    doc = ROOT / "docs/airport-coverage.md"
    if doc.exists():
        (out / "来源与口径.md").write_bytes(doc.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--osm-json",
        type=Path,
        help="Rebuild the OSM layer from terminal.json and adjacent dom.json (Shapely 2).",
    )
    parser.add_argument("--caac-xlsx", type=Path, help="Verify the CAAC source file from 2026-02-26.")
    parser.add_argument(
        "--check-geometry",
        action="store_true",
        help="Check terminal and illustration footprints against runways (Shapely 2).",
    )
    parser.add_argument(
        "--export", type=Path, help="Write user-facing CSVs and source notes to this directory."
    )
    args = parser.parse_args()
    versions = [load(p) for p in ["airport-site-layouts.json", "airport-building-layouts.json"]]
    catalog = (
        load("airport-data.json")
        + json.loads((CAT / "airport-directory-additions.json").read_text())["airports"]
    )
    airports = {a["id"]: a for a in catalog}
    with (CAT / "caac-transport-2025.csv").open(encoding="utf-8") as f:
        records = list(csv.DictReader(f))
    caac = {a["id"]: a for a in records}
    assert len(caac) == len(records) == 270 and len(airports) == len(catalog)
    if args.caac_xlsx:
        verify_caac(args.caac_xlsx, records)
    rows = collect(airports, caac, versions)
    if args.osm_json:
        harvest(rows, args.osm_json, versions)
    enrich(rows, airports, caac, versions, args.check_geometry)
    write_csv(CAT / "airport-coverage.csv", rows, rows[0].keys())
    if args.export:
        export(rows, args.export)
    print(len(rows), Counter((r["scope"], r["status"]) for r in rows))


if __name__ == "__main__":
    main()
