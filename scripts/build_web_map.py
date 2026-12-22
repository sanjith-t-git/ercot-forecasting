"""Build web/public/texas.json: Texas and its counties for the 3D map.

Usage: python scripts/build_web_map.py path/to/cb_2024_us_county_500k.zip
Shapes are from the U.S. Census Bureau. Needs pyshp and shapely, which nothing else here uses, so
the result is committed and this only runs again if the map changes.
"""
import json
import math
import sys
from pathlib import Path

import shapefile
from shapely.geometry import shape
from shapely.ops import unary_union

OUT = Path(__file__).resolve().parents[1] / "web" / "public" / "texas.json"
CENTER, KM_PER_UNIT = (-99.3, 31.2), 12.0  # must match `place` in web/src/scene.js


def project(lon, lat):
    k = 111.2 / KM_PER_UNIT
    return ((lon - CENTER[0]) * k * math.cos(math.radians(CENTER[1])), (lat - CENTER[1]) * k)


def rings(geometry, tolerance):
    parts = getattr(geometry, "geoms", [geometry])
    out = []
    for p in parts:
        flat = type(p)([project(*c[:2]) for c in p.exterior.coords]).simplify(tolerance)
        if flat.area > 0.05:
            out.append([[round(x, 2), round(y, 2)] for x, y in flat.exterior.coords])
    return out


counties = [shape(s.shape.__geo_interface__) for s in shapefile.Reader(sys.argv[1]).iterShapeRecords()
            if s.record["STATEFP"] == "48"]
assert len(counties) == 254
OUT.write_text(json.dumps({"state": rings(unary_union(counties), 0.06),
                           "counties": [r for c in counties for r in rings(c, 0.12)]}, separators=(",", ":")))
print(OUT, OUT.stat().st_size)
