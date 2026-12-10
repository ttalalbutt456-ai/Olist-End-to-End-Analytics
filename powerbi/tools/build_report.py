"""Generate the 3-page Power BI report in PBIR format (PBIP Report folder) bound to the semantic model.

Pages: 1 Executive Summary, 2 Drilldown, 3 Diagnostics.  Every visual is bound to model fields/measures;
nothing is hard-coded except the page titles and the explanatory note on page 1.

    python powerbi/tools/build_report.py --out powerbi/OlistAnalytics --model OlistAnalytics
"""
from __future__ import annotations

import argparse
import json
import shutil
import uuid
from pathlib import Path

VC = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json"
PAGE = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.0.0/schema.json"
PAGES = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json"
REPORT = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/3.0.0/schema.json"
VERSION = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json"
BASE_THEME = "Fluent2-CY26SU11"
NS = uuid.UUID("0b5b1a2c-1111-4222-8333-444455556666")
INK, INK2 = "#191919", "#666666"
W, H = 1280, 720


def vid(*parts) -> str:
    return uuid.uuid5(NS, "/".join(parts)).hex[:20]


def lit(v) -> dict:
    if isinstance(v, bool):
        s = "true" if v else "false"
    elif isinstance(v, (int, float)):
        s = f"{v}D"
    else:
        s = "'" + str(v).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": s}}}


def color(hexv: str) -> dict:
    return {"solid": {"color": lit(hexv)}}


def measure(name: str) -> dict:
    return {"Measure": {"Expression": {"SourceRef": {"Entity": "_Measures"}}, "Property": name}}


def column(table: str, col: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": col}}


def proj(field: dict, display: str | None = None, active: bool | None = None) -> dict:
    if "Measure" in field:
        ref = f"_Measures.{field['Measure']['Property']}"
        native = field["Measure"]["Property"]
    else:
        ent = field["Column"]["Expression"]["SourceRef"]["Entity"]
        ref = f"{ent}.{field['Column']['Property']}"
        native = field["Column"]["Property"]
    p = {"field": field, "queryRef": ref, "nativeQueryRef": native}
    if display:
        p["displayName"] = display
    if active is not None:
        p["active"] = active
    return p


def container(page: str, key: str, x, y, w, h, visual: dict, title: str | None = None, z: int = 0) -> dict:
    v = dict(visual)
    vco = v.setdefault("visualContainerObjects", {})
    if title:
        vco["title"] = [{"properties": {"show": lit(True), "text": lit(title), "fontColor": color(INK),
                                        "fontSize": lit(11), "bold": lit(True)}}]
    vco.setdefault("border", [{"properties": {"show": lit(True), "color": color("#E7E7E7"), "radius": lit(6)}}])
    vco.setdefault("background", [{"properties": {"show": lit(True), "color": color("#FFFFFF")}}])
    return {"$schema": VC, "name": vid(page, key),
            "position": {"x": x, "y": y, "z": z, "width": w, "height": h, "tabOrder": z},
            "visual": v}


def card(m: str, label: str) -> dict:
    return {"visualType": "card",
            "query": {"queryState": {"Values": {"projections": [proj(measure(m), display=label)]}}},
            "objects": {"labels": [{"properties": {"fontSize": lit(22), "color": color(INK)}}],
                        "categoryLabels": [{"properties": {"show": lit(True), "fontSize": lit(10), "color": color(INK2)}}]},
            "drillFilterOtherVisuals": True}


def chart(vtype: str, category: list[dict], values: list[dict], sort: dict | None = None, desc: bool = True,
          legend: bool = False, series: dict | None = None) -> dict:
    qs = {"Category": {"projections": [proj(c, active=(i == 0) if len(category) > 1 else None)
                                       for i, c in enumerate(category)]},
          "Y": {"projections": [proj(v) for v in values]}}
    if series:
        qs["Series"] = {"projections": [proj(series)]}
    q = {"queryState": qs}
    if sort:
        q["sortDefinition"] = {"sort": [{"field": sort, "direction": "Descending" if desc else "Ascending"}],
                               "isDefaultSort": False}
    obj = {"legend": [{"properties": {"show": lit(legend)}}],
           "labels": [{"properties": {"show": lit(vtype not in ("lineChart",)), "fontSize": lit(9)}}]}
    return {"visualType": vtype, "query": q, "objects": obj, "drillFilterOtherVisuals": True}


def table(fields: list[dict], sort: dict | None = None, desc: bool = True, vtype: str = "tableEx") -> dict:
    q = {"queryState": {"Values": {"projections": [proj(f) for f in fields]}}}
    if sort:
        q["sortDefinition"] = {"sort": [{"field": sort, "direction": "Descending" if desc else "Ascending"}],
                               "isDefaultSort": False}
    return {"visualType": vtype, "query": q, "drillFilterOtherVisuals": True}


def matrix(rows: list[dict], values: list[dict]) -> dict:
    return {"visualType": "pivotTable",
            "query": {"queryState": {"Rows": {"projections": [proj(r, active=(i == 0)) for i, r in enumerate(rows)]},
                                     "Values": {"projections": [proj(v) for v in values]}}},
            "objects": {"subTotals": [{"properties": {"rowSubtotals": lit(True)}}]},
            "drillFilterOtherVisuals": True}


def scatter(details: dict, x: str, y: str, size: str | None = None) -> dict:
    qs = {"Category": {"projections": [proj(details)]}, "X": {"projections": [proj(measure(x))]},
          "Y": {"projections": [proj(measure(y))]}}
    if size:
        qs["Size"] = {"projections": [proj(measure(size))]}
    return {"visualType": "scatterChart", "query": {"queryState": qs}, "drillFilterOtherVisuals": True}


def slicer(field: dict, dropdown: bool = True) -> dict:
    return {"visualType": "slicer",
            "query": {"queryState": {"Values": {"projections": [proj(field, active=True)]}}},
            "objects": {"data": [{"properties": {"mode": lit("Dropdown" if dropdown else "Basic")}}],
                        "header": [{"properties": {"show": lit(True), "fontColor": color(INK2)}}]},
            "drillFilterOtherVisuals": True}


def textbox(paragraphs: list[tuple[str, dict]]) -> dict:
    paras = [{"textRuns": [{"value": t, "textStyle": style}]} for t, style in paragraphs]
    return {"visualType": "textbox", "objects": {"general": [{"properties": {"paragraphs": paras}}]},
            "visualContainerObjects": {"border": [{"properties": {"show": lit(False)}}],
                                       "background": [{"properties": {"show": lit(False)}}]},
            "drillFilterOtherVisuals": True}


def header(page: str, title: str, subtitle: str) -> dict:
    return container(page, "header", 16, 8, 900, 58, textbox([
        (title, {"fontWeight": "bold", "fontSize": "20pt", "color": INK}),
        (subtitle, {"fontSize": "10pt", "color": INK2})]))


# --------------------------------------------------------------------------------- pages
def page_executive() -> tuple[dict, list]:
    pg = "executive_summary"
    v = [header(pg, "Executive Summary", "Olist marketplace performance - revenue, customers, delivery and satisfaction "
                                         "(revenue = price + freight on non-canceled orders)")]
    v.append(container(pg, "sl_year", 940, 12, 160, 56, slicer(column("dim_date", "year")), z=1))
    v.append(container(pg, "sl_region", 1104, 12, 160, 56, slicer(column("dim_customer", "customer_region")), z=2))
    cards = [("Total Revenue", "Total revenue"), ("Total Orders", "Orders"), ("Total Customers", "Customers"),
             ("Average Order Value", "Avg order value"), ("Average Review Score", "Avg review (1-5)"),
             ("On-Time Delivery Rate", "On-time delivery"), ("Revenue YoY %", "Revenue YoY")]
    cw = (W - 32 - 6 * 8) / 7
    for i, (m, lab) in enumerate(cards):
        v.append(container(pg, f"card_{i}", int(16 + i * (cw + 8)), 78, int(cw), 92, card(m, lab), z=10 + i))
    v.append(container(pg, "rev_trend", 16, 182, 780, 260,
                       chart("lineChart", [column("dim_date", "year_month")], [measure("Total Revenue")]),
                       "Total revenue by month", z=20))
    v.append(container(pg, "rev_region", 808, 182, 456, 260,
                       chart("clusteredBarChart", [column("dim_customer", "customer_region")], [measure("Total Revenue")],
                             sort=measure("Total Revenue")), "Total revenue by customer region", z=21))
    v.append(container(pg, "late_trend", 16, 454, 520, 254,
                       chart("lineChart", [column("dim_date", "year_month")], [measure("Late Delivery Rate")]),
                       "Late-delivery rate by month", z=22))
    v.append(container(pg, "review_late", 548, 454, 340, 254,
                       chart("clusteredColumnChart", [column("fact_orders", "delivery_bucket")], [measure("Average Review Score")],
                             sort=column("fact_orders", "delivery_bucket"), desc=False),
                       "Avg review by delivery outcome", z=23))
    v.append(container(pg, "cat_top", 900, 454, 364, 254,
                       chart("clusteredBarChart", [column("dim_product", "product_category")], [measure("Total Revenue")],
                             sort=measure("Total Revenue")), "Top categories by revenue", z=24))
    return {"$schema": PAGE, "name": pg, "displayName": "Executive Summary", "displayOption": "FitToPage",
            "height": H, "width": W}, v


def page_drilldown() -> tuple[dict, list]:
    pg = "drilldown"
    v = [header(pg, "Drilldown", "Explore by geography, category, seller, payment and time - "
                                 "use the slicers, click any bar to cross-filter, use drill on the matrix and date chart")]
    sl = [("sl_year", column("dim_date", "year")), ("sl_region", column("dim_customer", "customer_region")),
          ("sl_state", column("dim_customer", "customer_state")), ("sl_cat", column("dim_product", "product_category"))]
    for i, (k, f) in enumerate(sl):
        v.append(container(pg, k, 16 + i * 316, 72, 308, 56, slicer(f), z=1 + i))
    v.append(container(pg, "geo_matrix", 16, 140, 620, 300,
                       matrix([column("dim_customer", "customer_region"), column("dim_customer", "customer_state"),
                               column("dim_customer", "customer_city")],
                              [measure("Total Revenue"), measure("Total Orders"), measure("Average Order Value"),
                               measure("Late Delivery Rate"), measure("Average Review Score")]),
                       "Region > State > City (expand rows to drill down)", z=10))
    v.append(container(pg, "date_drill", 648, 140, 616, 300,
                       chart("clusteredColumnChart", [column("dim_date", "year"), column("dim_date", "quarter_label"),
                                                       column("dim_date", "month_name")], [measure("Total Revenue")]),
                       "Revenue by Year > Quarter > Month (drill enabled)", z=11))
    v.append(container(pg, "cat_bar", 16, 452, 410, 256,
                       chart("clusteredBarChart", [column("dim_product", "product_category")], [measure("Total Revenue")],
                             sort=measure("Total Revenue")), "Revenue by product category", z=12))
    v.append(container(pg, "seller_tbl", 438, 452, 500, 256,
                       table([column("dim_seller", "seller_id"), column("dim_seller", "seller_state"),
                              measure("Total Revenue"), measure("Total Orders"), measure("Seller Late Rate"),
                              measure("Seller Avg Review")], sort=measure("Total Revenue")),
                       "Seller performance (sorted by revenue)", z=13))
    v.append(container(pg, "pay_seg", 950, 452, 314, 256,
                       chart("clusteredBarChart", [column("fact_orders", "payment_type_main")], [measure("Total Orders")],
                             sort=measure("Total Orders")), "Customer segment: payment method", z=14))
    return {"$schema": PAGE, "name": pg, "displayName": "Drilldown", "displayOption": "FitToPage",
            "height": H, "width": W}, v


def page_diagnostics() -> tuple[dict, list]:
    pg = "diagnostics"
    v = [header(pg, "Diagnostics", "Where delivery and satisfaction break down - late deliveries, low reviews, "
                                   "under-performing sellers and data-quality indicators")]
    v.append(container(pg, "sl_year", 940, 12, 160, 56, slicer(column("dim_date", "year")), z=1))
    v.append(container(pg, "sl_region", 1104, 12, 160, 56, slicer(column("dim_customer", "customer_region")), z=2))
    cards = [("Late Delivery Rate", "Late-delivery rate"), ("Avg Days Late", "Avg days late (late orders)"),
             ("Review Gap (On Time - Late)", "Review points lost when late"),
             ("Negative Review Rate - Late", "1-2 star share, late"),
             ("Negative Review Rate - On Time", "1-2 star share, on time"), ("Cancellation Rate", "Cancellation rate")]
    cw = (W - 32 - 5 * 8) / 6
    for i, (m, lab) in enumerate(cards):
        v.append(container(pg, f"card_{i}", int(16 + i * (cw + 8)), 78, int(cw), 84, card(m, lab), z=10 + i))
    v.append(container(pg, "bucket_neg", 16, 174, 420, 262,
                       chart("clusteredColumnChart", [column("fact_orders", "delivery_bucket")], [measure("Negative Review Rate")],
                             sort=column("fact_orders", "delivery_bucket"), desc=False),
                       "1-2 star review rate by delivery outcome", z=20))
    v.append(container(pg, "state_late", 448, 174, 400, 262,
                       chart("clusteredBarChart", [column("dim_customer", "customer_state")], [measure("Late Delivery Rate")],
                             sort=measure("Late Delivery Rate")), "Late-delivery rate by customer state", z=21))
    v.append(container(pg, "promise", 860, 174, 404, 262,
                       chart("clusteredColumnChart", [column("dim_customer", "customer_region")],
                             [measure("Avg Delivery Days"), measure("Avg Promised Days")], legend=True),
                       "Actual vs promised delivery days by region", z=22))
    v.append(container(pg, "seller_scatter", 16, 448, 520, 260,
                       scatter(column("dim_seller", "seller_id"), "Seller Late Rate (30+ orders)",
                               "Seller Avg Review (30+ orders)", "Seller Delivered Orders"),
                       "Sellers with 30+ delivered orders: late rate vs average review", z=30))
    v.append(container(pg, "seller_worst", 548, 448, 440, 260,
                       table([column("dim_seller", "seller_id"), column("dim_seller", "seller_state"),
                              measure("Seller Delivered Orders"), measure("Seller Late Rate (30+ orders)"),
                              measure("Seller Avg Review (30+ orders)")], sort=measure("Seller Late Rate (30+ orders)")),
                       "Under-performing sellers (30+ orders, highest late rate first)", z=31))
    v.append(container(pg, "dq_table", 1000, 448, 264, 260,
                       {"visualType": "multiRowCard",
                        "query": {"queryState": {"Values": {"projections": [
                            proj(measure("Orders with Date Issues")), proj(measure("Delivered Status Without Date")),
                            proj(measure("Orders Without Review")), proj(measure("Items Without Category"))]}}},
                        "drillFilterOtherVisuals": True}, "Data-quality indicators", z=32))
    return {"$schema": PAGE, "name": pg, "displayName": "Diagnostics", "displayOption": "FitToPage",
            "height": H, "width": W}, v


THEME = {
    "name": "Olist Analytics",
    "dataColors": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
    "background": "#FFFFFF", "foreground": "#191919", "tableAccent": "#257de0",
    "good": "#0aac23", "neutral": "#fbb315", "bad": "#dc3c3d",
    "textClasses": {"title": {"fontFace": "Segoe UI Semibold", "color": "#191919"},
                    "label": {"fontFace": "Segoe UI", "color": "#666666"}},
    "visualStyles": {"page": {"*": {"background": [{"color": {"solid": {"color": "#F7F8FA"}}, "transparency": 0}]}}},
}


def build(out: Path, name: str, model_folder: str, theme_src: Path | None) -> Path:
    rep = out / f"{name}.Report"
    if rep.exists():
        shutil.rmtree(rep)
    d = rep / "definition"
    (d / "pages").mkdir(parents=True)
    (rep / "definition.pbir").write_text(json.dumps({"version": "4.0", "datasetReference": {
        "byPath": {"path": f"../{model_folder}.SemanticModel"}}}, indent=2), encoding="utf-8")
    (d / "version.json").write_text(json.dumps({"$schema": VERSION, "version": "2.0.0"}, indent=2), encoding="utf-8")
    report = {"$schema": REPORT,
              "themeCollection": {"customTheme": {"name": "OlistTheme.json",
                                                  "reportVersionAtImport": {"visual": "2.4.0", "page": "2.0.0", "report": "3.0.0"},
                                                  "type": "RegisteredResources"}},
              "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources",
                                    "items": [{"name": "OlistTheme.json", "path": "OlistTheme.json", "type": "CustomTheme"}]}],
              "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                           "allowChangeFilterTypes": True, "useEnhancedTooltips": True}}
    if theme_src and theme_src.exists():
        report["themeCollection"]["baseTheme"] = {"name": BASE_THEME,
                                                  "reportVersionAtImport": {"visual": "2.4.0", "page": "2.0.0", "report": "3.0.0"},
                                                  "type": "SharedResources"}
        report["resourcePackages"].insert(0, {"name": "SharedResources", "type": "SharedResources",
                                              "items": [{"name": BASE_THEME, "path": f"BaseThemes/{BASE_THEME}.json",
                                                         "type": "BaseTheme"}]})
        bt = rep / "StaticResources" / "SharedResources" / "BaseThemes"
        bt.mkdir(parents=True)
        shutil.copy(theme_src, bt / f"{BASE_THEME}.json")
    rr = rep / "StaticResources" / "RegisteredResources"
    rr.mkdir(parents=True, exist_ok=True)
    (rr / "OlistTheme.json").write_text(json.dumps(THEME, indent=2), encoding="utf-8")
    (d / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    pages = [page_executive(), page_drilldown(), page_diagnostics()]
    (d / "pages" / "pages.json").write_text(json.dumps({"$schema": PAGES, "pageOrder": [p["name"] for p, _ in pages],
                                                        "activePageName": pages[0][0]["name"]}, indent=2), encoding="utf-8")
    for p, visuals in pages:
        pd_ = d / "pages" / p["name"]
        (pd_ / "visuals").mkdir(parents=True)
        (pd_ / "page.json").write_text(json.dumps(p, indent=2), encoding="utf-8")
        for v in visuals:
            vd = pd_ / "visuals" / v["name"]
            vd.mkdir()
            (vd / "visual.json").write_text(json.dumps(v, indent=2), encoding="utf-8")
    (out / f"{name}.pbip").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": f"{name}.Report"}}],
        "settings": {"enableAutoRecovery": True}}, indent=2), encoding="utf-8")
    gi = out / ".gitignore"
    gi.write_text("**/.pbi/localSettings.json\n**/.pbi/cache.abf\n", encoding="utf-8")
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--name", default="OlistAnalytics")
    ap.add_argument("--model", default="OlistAnalytics")
    ap.add_argument("--base-theme", type=Path, default=None)
    a = ap.parse_args()
    print("written", build(a.out, a.name, a.model, a.base_theme))


if __name__ == "__main__":
    main()
