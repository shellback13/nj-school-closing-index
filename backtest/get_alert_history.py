#!/usr/bin/env python3
"""Saves every past alert banner from districts whose websites run on Apptegy, which keeps
an alert history. Output: backtest/alert_history.json  {district id: [{published, content, status}]}"""
import concurrent.futures
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import check_closings as cc

def one(d):
    try:
        _, page = cc.fetch(d["url"])
    except Exception as e:
        return d, None, str(e)
    m = cc.APPTEGY.search(page)
    if not m:
        return d, None, None
    org = m.group(1)
    out, page_no = [], 1
    while page_no < 30:
        _, raw = cc.fetch(f"https://thrillshare-cmsv2.services.thrillshare.com/api/v4/o/{org}/cms/alert_banners?page={page_no}&per_page=100")
        j = json.loads(raw)
        items = j.get("alert_banners", [])
        out += [{"published": b.get("published_at"), "status": b.get("status"), "title": b.get("title"),
                 "content": b.get("content")} for b in items]
        meta = j.get("meta", {})
        if not items or page_no >= (meta.get("total_pages") or 1):
            break
        page_no += 1
    return d, {"org": org, "banners": out}, None

districts = [d for d in json.loads((ROOT / "districts.json").read_text()) if d.get("url")]
hist = {}
with concurrent.futures.ThreadPoolExecutor(12) as pool:
    for d, h, err in pool.map(one, districts):
        if h:
            hist[d["id"]] = h
            print(f"{d['name'][:45]:45} {len(h['banners']):4} banners")
(ROOT / "backtest" / "alert_history.json").write_text(json.dumps(hist, indent=0))
print(len(hist), "districts,", sum(len(h["banners"]) for h in hist.values()), "banners")
