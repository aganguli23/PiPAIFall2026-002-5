"""Address -> lot facts, all from fast public APIs + local reference tables.

GeoSearch (address -> BBL, point)  ->  PLUTO (lot area, zoning, building)  ->  far_lookup (FAR from the
city's zoning tables)  ->  NTA 2020 (point in polygon on Socrata)  ->  BSF = lot area x max FAR."""
import math

import httpx

from . import db
from .config import SOCRATA_APP_TOKEN

GEOSEARCH = "https://geosearch.planninglabs.nyc/v2/search"
SOCRATA = "https://data.cityofnewyork.us/resource"
PLUTO_FIELDS = ("bbl,address,borough,zonedist1,zonedist2,overlay1,overlay2,spdist1,lotarea,lotfront,lotdepth,bldgarea,"
                "builtfar,numfloors,unitstotal,yearbuilt,bldgclass,landuse,ownername,latitude,longitude,mih_opt1,mih_opt2,mih_opt3")
# The lot profile (comp picker PCA) reads more PLUTO fields; fetch the union so a live subject can be profiled.
_LP_FIELDS = ("bbl,borocode,cd,ct2010,bct2020,council,schooldist,policeprct,zipcode,zonedist1,zonedist2,zonedist3,zonedist4,"
              "overlay1,overlay2,spdist1,spdist2,spdist3,ltdheight,splitzone,easements,ownertype,lotarea,lotfront,lotdepth,"
              "irrlotcode,lottype,assessland,assesstot,unitsres,histdist,landmark,residfar,commfar,facilfar,affresfar,mnffar,edesignum,"
              "firm07_flag,pfirm15_flag,mih_opt1,mih_opt2,mih_opt3,mih_opt4,transitzone,latitude,longitude,xcoord,ycoord")
PLUTO_FIELDS = ",".join(dict.fromkeys(PLUTO_FIELDS.split(",") + _LP_FIELDS.split(",")))


def _tidy(label: str | None) -> str | None:
    """'249 4 AVENUE, Brooklyn, NY, USA' -> '249 4 Avenue, Brooklyn'"""
    if not label:
        return label
    street, *rest = label.removesuffix(", NY, USA").split(", ")
    return ", ".join([street.title() if street.isupper() else street, *rest])


def _headers():
    return {"X-App-Token": SOCRATA_APP_TOKEN} if SOCRATA_APP_TOKEN else {}


def geocode(text: str) -> dict | None:
    r = httpx.get(GEOSEARCH, params={"text": text, "size": 1}, timeout=15)
    r.raise_for_status()
    feats = r.json().get("features") or []
    if not feats:
        return None
    p = feats[0]["properties"]
    lon, lat = feats[0]["geometry"]["coordinates"]
    bbl = (p.get("addendum") or {}).get("pad", {}).get("bbl")
    return {"label": _tidy(p.get("label")), "bbl": bbl, "lat": lat, "lon": lon, "borough": p.get("borough")}


def pluto(bbl: str) -> dict | None:
    hit = db.one("SELECT data FROM lots_cache WHERE bbl = %s AND fetched_at > now() - interval '30 days'", (bbl,))
    if hit and "assesstot" in hit["data"]:   # rows cached before the valuation fields were added are refetched
        return hit["data"]
    r = httpx.get(f"{SOCRATA}/64uk-42ks.json", params={"$select": PLUTO_FIELDS, "$where": f"bbl='{bbl}'"},
                  headers=_headers(), timeout=20)
    r.raise_for_status()
    rows = r.json()
    if not rows:
        return None
    data = rows[0]
    db.run("""INSERT INTO lots_cache (bbl, data) VALUES (%s, %s)
              ON CONFLICT (bbl) DO UPDATE SET data = EXCLUDED.data, fetched_at = now()""", (bbl, db.J(data)))
    return data


def warm_lots(bbls) -> int:
    """Fetch many lots in a few batched requests before any loop that calls pluto() on each (one at a time is 3 to 6 s a lot when the
    city's server is slow). Returns how many were fetched."""
    want = sorted({str(b) for b in bbls if b})
    have = {r["bbl"] for r in db.all("SELECT bbl FROM lots_cache WHERE bbl = ANY(%s) AND data ? 'assesstot' AND fetched_at > now() - interval '30 days'", (want,))}
    todo, n = [b for b in want if b not in have], 0
    for i in range(0, len(todo), 100):
        r = httpx.get(f"{SOCRATA}/64uk-42ks.json", headers=_headers(), timeout=90,
                      params={"$select": PLUTO_FIELDS, "$where": "bbl in(" + ",".join(f"'{b}'" for b in todo[i:i + 100]) + ")", "$limit": 1000})
        r.raise_for_status()
        for row in r.json():
            db.run("""INSERT INTO lots_cache (bbl, data) VALUES (%s, %s)
                      ON CONFLICT (bbl) DO UPDATE SET data = EXCLUDED.data, fetched_at = now()""", (str(row["bbl"]).split(".")[0], db.J(row)))
            n += 1
    return n


def nta_for_point(lat: float, lon: float) -> dict | None:
    r = httpx.get(f"{SOCRATA}/9nt8-h7nd.json",
                  params={"$select": "nta2020,ntaname,boroname", "$where": f"intersects(the_geom,'POINT({lon} {lat})')"},
                  headers=_headers(), timeout=20)
    r.raise_for_status()
    rows = r.json()
    return {"nta_code": rows[0]["nta2020"], "nta_name": rows[0]["ntaname"]} if rows else None


def far_for(zoning_code: str | None) -> dict | None:
    if not zoning_code:
        return None
    return db.one("SELECT * FROM far_lookup WHERE zoning_code = %s", (zoning_code.strip().upper(),))


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(a))


def nearest_subway_m(lat: float, lon: float) -> float | None:
    rows = db.all("""SELECT lat, lon FROM subway_stations
                     WHERE lat BETWEEN %s AND %s AND lon BETWEEN %s AND %s""",
                  (lat - 0.05, lat + 0.05, lon - 0.07, lon + 0.07))
    return round(min((haversine_m(lat, lon, r["lat"], r["lon"]) for r in rows), default=0)) or None


def nearest_ped(lat: float, lon: float) -> dict | None:
    rows = db.all("""SELECT loc_id, street, lat, lon, latest_count FROM ped_counts
                     WHERE lat BETWEEN %s AND %s AND lon BETWEEN %s AND %s""",
                  (lat - 0.03, lat + 0.03, lon - 0.04, lon + 0.04))
    if not rows:
        return None
    best = min(rows, key=lambda r: haversine_m(lat, lon, r["lat"], r["lon"]))
    return {"street": best["street"], "count": float(best["latest_count"] or 0),
            "dist_m": round(haversine_m(lat, lon, best["lat"], best["lon"]))}


BORO_NAME = {"1": "Manhattan", "2": "Bronx", "3": "Brooklyn", "4": "Queens", "5": "Staten Island"}


def geocode_bbl(bbl: str) -> dict | None:
    """A 10-digit BBL -> the same shape geocode() returns, from PLUTO's lot centroid and address."""
    lot = pluto(bbl)
    if not lot or not lot.get("latitude"):
        return None
    boro = BORO_NAME.get(bbl[0], "")
    return {"label": f"{(lot.get('address') or bbl).title()}, {boro}", "bbl": bbl, "lat": float(lot["latitude"]),
            "lon": float(lot["longitude"]), "borough": boro}


def resolve_subject(address: str, extra_lots: list[str] | None = None, bbl: str | None = None) -> dict:
    """Everything the valuation engines need about the seller's site (by address, or by BBL when `bbl` is given)."""
    g = geocode_bbl(bbl) if bbl else geocode(address)
    if not g or not g.get("bbl"):
        return {"ok": False, "error": f"Could not find a tax lot for '{bbl or address}'"}
    lot = pluto(g["bbl"]) or {}
    far = far_for(lot.get("zonedist1"))
    lotarea = float(lot.get("lotarea") or 0)
    rows = [lot]
    lots = [{"bbl": g["bbl"], "lotarea": lotarea, "zonedist1": lot.get("zonedist1"), "far": far, "lotfront": lot.get("lotfront")}]
    for extra in extra_lots or []:
        eg = geocode(extra) if not str(extra).isdigit() else {"bbl": str(extra)}
        if eg and eg.get("bbl"):
            el = pluto(eg["bbl"]) or {}
            rows.append(el)
            lots.append({"bbl": eg["bbl"], "lotarea": float(el.get("lotarea") or 0), "zonedist1": el.get("zonedist1"),
                         "far": far_for(el.get("zonedist1")), "lotfront": el.get("lotfront")})
    bsf = sum(l["lotarea"] * float((l["far"] or {}).get("max_far_narrow") or 0) for l in lots)
    bsf_qah = sum(l["lotarea"] * float((l["far"] or {}).get("max_far_qah_narrow") or (l["far"] or {}).get("max_far_narrow") or 0)
                  for l in lots)
    nta = lot.get("_nta")                              # a lot never changes neighborhood: looked up once, then kept with the lot
    if not nta:
        nta = nta_for_point(g["lat"], g["lon"]) or {}
        if nta:
            db.run("UPDATE lots_cache SET data = data || %s WHERE bbl = %s RETURNING bbl", (db.J({"_nta": nta}), g["bbl"]))
    from .engines import land
    facts = land.lot_facts([r for r in rows if r], bsf, bsf_qah)
    mih = any(str(lot.get(k, "")).lower() == "true" for k in ("mih_opt1", "mih_opt2", "mih_opt3"))
    return {
        "pluto": lot or None, "facts": facts,
        "ok": True, "label": g["label"], "bbl": g["bbl"], "lat": g["lat"], "lon": g["lon"],
        "borough": g.get("borough"), "nta_code": nta.get("nta_code"), "nta_name": nta.get("nta_name"),
        "lotarea": sum(l["lotarea"] for l in lots), "lotfront": sum(float(l.get("lotfront") or 0) for l in lots) or None, "lots": [{k: v for k, v in l.items() if k != "far"} for l in lots],
        "zonedist1": lot.get("zonedist1"), "overlay1": lot.get("overlay1"), "spdist1": lot.get("spdist1"),
        "bldgarea": float(lot.get("bldgarea") or 0), "builtfar": float(lot.get("builtfar") or 0),
        "bldgclass": lot.get("bldgclass"), "yearbuilt": lot.get("yearbuilt"),
        "max_far": float((far or {}).get("max_far_narrow") or 0), "max_far_use": (far or {}).get("max_far_use"),
        "qah_far": float((far or {}).get("qah_far_narrow") or 0) or None,
        "wide_narrow_differs": (far or {}).get("wide_narrow_differs") == "Y",
        "far_resolved": bool(far and far.get("max_far_narrow")),
        "bsf": round(bsf), "bsf_qah": round(bsf_qah), "mih": "Y" if mih else "N",
        "subway_dist_m": nearest_subway_m(g["lat"], g["lon"]), "ped": nearest_ped(g["lat"], g["lon"]),
    }


def neighbor_lots(bbl: str) -> dict:
    """Tax lots on the same block as `bbl`, nearest first, flagging the ones that share a side lot line.

    PLUTO has lot centroids and frontage/depth but no polygons, so "adjacent" is estimated: two lots on the same block whose
    centroids are no farther apart than ~1.25x their average frontage sit side by side. The seller confirms the list."""
    bbl = str(bbl).split(".")[0]
    if len(bbl) != 10 or not bbl.isdigit():
        return {"ok": False, "error": "need the subject lot's 10-digit BBL (run lookup_property first)"}
    boro, block = int(bbl[0]), int(bbl[1:6])
    r = httpx.get(f"{SOCRATA}/64uk-42ks.json", headers=_headers(), timeout=20, params={
        "$select": "bbl,address,lotarea,lotfront,lotdepth,zonedist1,landuse,latitude,longitude",
        "$where": f"borocode={boro} AND block={block}", "$limit": 500})
    r.raise_for_status()
    rows = [dict(x, bbl=str(x["bbl"]).split(".")[0]) for x in r.json() if x.get("latitude") and x.get("longitude")]
    me = next((x for x in rows if x["bbl"] == bbl), None)
    if not me:
        return {"ok": False, "error": f"lot {bbl} not found in PLUTO"}
    ft = 3.28084
    out = []
    for x in rows:
        if x["bbl"] == bbl:
            continue
        dist = haversine_m(float(me["latitude"]), float(me["longitude"]), float(x["latitude"]), float(x["longitude"])) * ft
        side = (float(me.get("lotfront") or 0) + float(x.get("lotfront") or 0)) / 2
        out.append({"bbl": x["bbl"], "address": (x.get("address") or "").title(), "lot_area_sf": round(float(x.get("lotarea") or 0)),
                    "zoning": x.get("zonedist1"), "distance_ft": round(dist), "adjacent": bool(side) and dist <= 1.25 * side})
    out.sort(key=lambda o: (not o["adjacent"], o["distance_ft"]))
    return {"ok": True, "block_lots": len(rows), "adjacent": [o for o in out if o["adjacent"]],
            "rest_of_block": [o for o in out if not o["adjacent"]][:8]}
