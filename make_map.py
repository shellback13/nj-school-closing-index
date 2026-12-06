#!/usr/bin/env python3
"""Builds map.json: the real town boundaries the site's map draws, tagged with their area.

  python3 make_map.py      # needs Node (runs mapshaper through npx); run again after editing zones.json

Source: U.S. Census Bureau cartographic boundary file of New Jersey county subdivisions
(cb_2023_34_cousub_500k, clipped to the shoreline). Every town must be listed in exactly one
area in zones.json; the script stops if one is missing.
Writes {"towns", "areas", "counties"} as GeoJSON; areas and counties are the towns merged.
"""
import io
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
URL = "https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_34_cousub_500k.zip"
MAPSHAPER = ["npx", "--yes", "mapshaper@0.6"]
# Census names that the area lists in zones.json spell differently
SPECIAL = {"Bordentown city": "Bordentown City", "Bordentown township": "Bordentown Twp",
    "Burlington city": "Burlington City", "Burlington township": "Burlington Twp",
    "Pemberton borough": "Pemberton Borough", "Pemberton township": "Pemberton Twp",
    "Berlin borough": "Berlin Borough", "Berlin township": "Berlin Twp",
    "Gloucester township": "Gloucester Twp", "Gloucester City city": "Gloucester City",
    "Haddon township": "Haddon Twp", "Egg Harbor township": "Egg Harbor Twp",
    "Egg Harbor City city": "Egg Harbor City", "Hamilton township": "Hamilton Twp (Mays Landing)",
    "Ocean township": "Ocean Twp (Waretown)", "Washington township": "Washington Twp (Green Bank)",
    "Long Beach township": "Long Beach Twp", "Evesham township": "Evesham (Marlton)",
    "Atlantic City city": "Atlantic City", "Margate City city": "Margate City",
    "Ventnor City city": "Ventnor City", "Corbin City city": "Corbin City", "Camden city": "Camden",
    "Woodland township": "Woodland (Chatsworth)", "Mansfield township": "Mansfield (Columbus)",
    "Springfield township": "Springfield (Jobstown)"}


def label(census_name):
    return SPECIAL.get(census_name) or re.sub(r" (city|township|borough|town)$", "", census_name)


def ms(*args):
    subprocess.run(MAPSHAPER + list(args), check=True, capture_output=True)


def main():
    cfg = json.loads((HERE / "zones.json").read_text())
    counties = [c[2:] for c in cfg["counties"]]
    area_of = {(z["county"][2:], t): z["id"] for z in cfg["zones"] for t in z["towns"].split(", ")}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with urllib.request.urlopen(URL, timeout=120) as r:
            zipfile.ZipFile(io.BytesIO(r.read())).extractall(tmp)
        shp = next(tmp.glob("*.shp"))
        keep = json.dumps(counties)
        ms("-i", str(shp), "-filter", f"{keep}.includes(COUNTYFP) && ALAND > 0",
           "-filter-fields", "GEOID,COUNTYFP,NAMELSAD", "-o", "format=geojson", str(tmp / "raw.json"))
        raw = json.loads((tmp / "raw.json").read_text())
        missing = []
        for f in raw["features"]:
            p = f["properties"]
            p["label"] = label(p.pop("NAMELSAD"))
            p["zone"] = area_of.get((p["COUNTYFP"], p["label"]))
            if not p["zone"]:
                missing.append(f'{p["label"]} ({cfg["counties"]["34" + p["COUNTYFP"]]})')
        if missing:
            sys.exit("Towns in no area in zones.json: " + ", ".join(missing))
        (tmp / "named.json").write_text(json.dumps(raw))
        ms("-i", str(tmp / "named.json"), "-simplify", "12%", "weighted", "keep-shapes",
           "-o", "format=geojson", "precision=0.00001", str(tmp / "towns.json"))
        ms("-i", str(tmp / "towns.json"), "-dissolve", "zone", "-o", "format=geojson", "precision=0.00001", str(tmp / "areas.json"))
        ms("-i", str(tmp / "towns.json"), "-dissolve", "COUNTYFP", "-o", "format=geojson", "precision=0.00001", str(tmp / "counties.json"))
        out = {k: json.loads((tmp / f"{k}.json").read_text()) for k in ("towns", "areas", "counties")}
    (HERE / "map.json").write_text(json.dumps(out, separators=(",", ":")))
    print(f'map.json: {len(out["towns"]["features"])} towns, {len(out["areas"]["features"])} areas,',
          (HERE / "map.json").stat().st_size, "bytes")


if __name__ == "__main__":
    main()
