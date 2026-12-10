"""Generate the Power BI semantic model as TMDL (PBIP SemanticModel folder) from the Gold Parquet schemas.

    python powerbi/tools/build_semantic_model.py --profile baseline  --out powerbi/OlistAnalytics_Baseline
    python powerbi/tools/build_semantic_model.py --profile optimized --out powerbi/OlistAnalytics
    python powerbi/tools/build_semantic_model.py --profile optimized --mode directlake --out fabric/semantic_model

Import mode reads data/gold/powerbi/*.parquet (local Power BI Desktop).  Direct Lake mode binds the same
tables in the Fabric lakehouse via its SQL endpoint (placeholders filled by fabric/deploy/deploy_fabric.py).
"""
from __future__ import annotations

import argparse
import shutil
import sys
import uuid
from pathlib import Path

import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import model_spec as S  # noqa: E402

GOLD_PBI = ROOT / "data" / "gold" / "powerbi"
TABLES = ["dim_date", "dim_customer", "dim_seller", "dim_product", "fact_orders", "fact_order_items",
          "security_user_region"]
NS = uuid.UUID("6f1c2d3e-0000-4000-8000-0011223344aa")
T = "\t"


def tag(*parts) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def q(name: str) -> str:
    """Quote a TMDL object name when needed."""
    return name if name.replace("_", "").isalnum() and not name[0].isdigit() else "'" + name.replace("'", "''") + "'"


def arrow_to_tmdl(t) -> str:
    import pyarrow as pa
    if pa.types.is_boolean(t):
        return "boolean"
    if pa.types.is_integer(t):
        return "int64"
    if pa.types.is_floating(t):
        return "double"
    if pa.types.is_timestamp(t) or pa.types.is_date(t):
        return "dateTime"
    return "string"


def m_type(dt: str) -> str:
    return {"int64": "Int64.Type", "double": "type number", "decimal": "Currency.Type", "boolean": "type logical",
            "dateTime": "type datetime", "string": "type text"}[dt]


def table_columns(table: str, profile: str) -> list[tuple[str, str]]:
    schema = pq.read_schema(GOLD_PBI / f"{table}.parquet")
    cols = [(f.name, arrow_to_tmdl(f.type)) for f in schema]
    if profile == "optimized":
        keep = S.OPTIMIZED_KEEP[table]
        cols = [(n, ("decimal" if n in S.MONEY_COLUMNS or n in S.ROUND_1DP else t)) for n, t in cols if n in keep]
        missing = set(keep) - {c for c, _ in cols}
        assert not missing, f"{table}: columns missing from Gold: {missing}"
    return cols


def partition_m(table: str, cols, profile: str) -> list[str]:
    lines = ["let", f'    Source = Parquet.Document(File.Contents(GoldFolder & "{table}.parquet"))']
    last = "Source"
    if profile == "optimized":
        names = ", ".join(f'"{c}"' for c, _ in cols)
        lines[-1] += ","
        lines.append(f"    Selected = Table.SelectColumns(Source, {{{names}}})")
        last = "Selected"
        rnd = [c for c, _ in cols if c in S.ROUND_1DP]
        if rnd:
            lines[-1] += ","
            tf = ", ".join(f'{{"{c}", each if _ = null then null else Number.Round(_, 1), type number}}' for c in rnd)
            lines.append(f"    Rounded = Table.TransformColumns({last}, {{{tf}}})")
            last = "Rounded"
        typed = ", ".join(f'{{"{c}", {m_type(t)}}}' for c, t in cols if t == "decimal")
        if typed:
            lines[-1] += ","
            lines.append(f"    Typed = Table.TransformColumnTypes({last}, {{{typed}}})")
            last = "Typed"
    lines += ["in", f"    {last}"]
    return lines


def fmt_for(table: str, col: str, dt: str) -> str | None:
    if col in S.MONEY_COLUMNS:
        return S.M2
    if dt == "dateTime":
        return "Short Date" if table == "dim_date" else "General Date"
    if dt == "int64" and not col.endswith("_key"):
        return "0"
    if dt in ("double", "decimal"):
        return "#,0.0"
    return None


def build_table(table: str, profile: str, mode: str) -> str:
    opt = profile == "optimized"
    cols = table_columns(table, profile)
    used_for_sort = {S.SORT_BY[k] for k in S.SORT_BY if k[0] == table}
    hier_cols = {"customer_region", "customer_state", "customer_city", "year", "quarter_label", "month_name"} if opt else set()
    out = [f"/// {S.TABLE_DESCRIPTIONS[table]}"] if opt and table in S.TABLE_DESCRIPTIONS else []
    out += [f"table {q(table)}", f"{T}lineageTag: {tag(table)}"]
    if table == "dim_date" and opt:
        out.append(f"{T}dataCategory: Time")
    if table == "security_user_region" and opt:
        out.append(f"{T}isHidden")
    out.append("")
    for col, dt in cols:
        is_fk = col.endswith("_key") and not (table in S.KEY_COLUMNS and S.KEY_COLUMNS[table] == col)
        is_fact = table.startswith("fact_")
        if opt and (table, col) in S.COLUMN_DESCRIPTIONS:
            out.append(f"{T}/// {S.COLUMN_DESCRIPTIONS[(table, col)]}")
        out.append(f"{T}column {q(col)}")
        out.append(f"{T}{T}dataType: {dt}")
        if opt and col in S.DATA_CATEGORIES:
            out.append(f"{T}{T}dataCategory: {S.DATA_CATEGORIES[col]}")
        f = fmt_for(table, col, dt)
        if f:
            out.append(f"{T}{T}formatString: {f}")
        if opt and table in S.KEY_COLUMNS and S.KEY_COLUMNS[table] == col and table != "dim_date":
            out.append(f"{T}{T}isKey")
        if opt and table == "dim_date" and col == "date":
            out.append(f"{T}{T}isKey")
        hidden = opt and (is_fk or col.endswith("_key") or col in used_for_sort or
                          (is_fact and col not in {"order_status", "payment_type_main", "delivery_bucket"}) or
                          table == "security_user_region")
        if hidden:
            out.append(f"{T}{T}isHidden")
            if col not in used_for_sort and col not in hier_cols and (table, col) not in S.SORT_BY:
                out.append(f"{T}{T}isAvailableInMdx: false")
        out.append(f"{T}{T}lineageTag: {tag(table, col)}")
        numeric = dt in ("int64", "double", "decimal")
        out.append(f"{T}{T}summarizeBy: {'none' if (opt or not numeric or col.endswith('_key')) else 'sum'}")
        out.append(f"{T}{T}sourceColumn: {col}")
        sb = S.SORT_BY.get((table, col))
        if sb and opt:
            out.append(f"{T}{T}sortByColumn: {sb}")
        out.append("")
        out.append(f"{T}{T}annotation SummarizationSetBy = {'User' if opt else 'Automatic'}")
        out.append("")
    if not opt:
        for name, expr, dt in S.BASELINE_CALC_COLUMNS.get(table, []):
            out += [f"{T}column {q(name)} = {expr}", f"{T}{T}dataType: {dt}", f"{T}{T}lineageTag: {tag(table, name)}",
                    f"{T}{T}summarizeBy: none", "", f"{T}{T}annotation SummarizationSetBy = Automatic", ""]
    if opt and table == "dim_customer":
        out += [f"{T}hierarchy Geography", f"{T}{T}lineageTag: {tag(table, 'h_geo')}", ""]
        for lvl, c in [("Region", "customer_region"), ("State", "customer_state"), ("City", "customer_city")]:
            out += [f"{T}{T}level {lvl}", f"{T}{T}{T}lineageTag: {tag(table, 'h_geo', lvl)}", f"{T}{T}{T}column: {c}", ""]
    if opt and table == "dim_date":
        out += [f"{T}hierarchy Calendar", f"{T}{T}lineageTag: {tag(table, 'h_cal')}", ""]
        for lvl, c in [("Year", "year"), ("Quarter", "quarter_label"), ("Month", "month_name")]:
            out += [f"{T}{T}level {lvl}", f"{T}{T}{T}lineageTag: {tag(table, 'h_cal', lvl)}", f"{T}{T}{T}column: {c}", ""]
    # partition
    if mode == "directlake":
        out += [f"{T}partition {q(table)} = entity", f"{T}{T}mode: directLake", f"{T}{T}source",
                f"{T}{T}{T}entityName: {table}", f"{T}{T}{T}schemaName: dbo", f"{T}{T}{T}expressionSource: DatabaseQuery", ""]
    else:
        out += [f"{T}partition {q(table)} = m", f"{T}{T}mode: import", f"{T}{T}source ="]
        out += [f"{T}{T}{T}{T}{line}" for line in partition_m(table, cols, profile)]
        out.append("")
    out += [f"{T}annotation PBI_ResultType = Table", ""]
    return "\n".join(out)


def build_measures_table(profile: str, mode: str) -> str:
    opt = profile == "optimized"
    out = [f"/// {S.TABLE_DESCRIPTIONS['_Measures']}"] if opt else []
    out += ["table _Measures", f"{T}lineageTag: {tag('_Measures')}", ""]
    for name, folder, fmt, desc, dax_opt, dax_base in S.MEASURES + (S.OPTIMIZED_ONLY_MEASURES if opt else []):
        if opt:
            fmt = S.OPT_FORMATS.get(fmt, fmt)
        dax = dax_opt if (opt or dax_base is None) else dax_base
        if opt:
            out.append(f"{T}/// {desc}")
        if "\n" in dax:
            out.append(f"{T}measure {q(name)} =")
            out += [f"{T}{T}{T}{line}" for line in dax.split("\n")]
        else:
            out.append(f"{T}measure {q(name)} = {dax}")
        if opt or name not in S.BASELINE_NO_FORMAT:
            out.append(f"{T}{T}formatString: {fmt}")
        if opt:
            out.append(f"{T}{T}displayFolder: {folder}")
        out.append(f"{T}{T}lineageTag: {tag('_Measures', name)}")
        out.append("")
    out += [f"{T}column Anchor", f"{T}{T}dataType: string", f"{T}{T}isHidden"]
    if opt:
        out.append(f"{T}{T}isAvailableInMdx: false")
    out += [f"{T}{T}lineageTag: {tag('_Measures', 'Anchor')}",
            f"{T}{T}summarizeBy: none", f"{T}{T}sourceColumn: Anchor", "",
            f"{T}{T}annotation SummarizationSetBy = Automatic", ""]
    if mode == "directlake":
        # Direct Lake models cannot host M partitions; the measure table is a calculated table.
        out += [f"{T}partition _Measures = calculated", f"{T}{T}mode: import",
                f"{T}{T}source = DATATABLE(\"Anchor\", STRING, {{{{\"\"}}}})", ""]
    else:
        out += [f"{T}partition _Measures = m", f"{T}{T}mode: import", f"{T}{T}source =",
                f"{T}{T}{T}{T}let", f'{T}{T}{T}{T}    Source = #table(type table [Anchor = text], {{}})',
                f"{T}{T}{T}{T}in", f"{T}{T}{T}{T}    Source", ""]
    out += [f"{T}annotation PBI_ResultType = Table", ""]
    return "\n".join(out)


def build_relationships(profile: str) -> str:
    out = []
    for ft, fc, tt, tc, active, xf in S.RELATIONSHIPS:
        out.append(f"relationship {tag('rel', ft, fc, tt, tc)}")
        if not active:
            out.append(f"{T}isActive: false")
        if profile == "baseline" and xf == "both":
            out.append(f"{T}crossFilteringBehavior: bothDirections")
        out += [f"{T}fromColumn: {ft}.{fc}", f"{T}toColumn: {tt}.{tc}", ""]
    return "\n".join(out)


def build_roles(profile: str) -> dict[str, str]:
    roles = {}
    opt = profile == "optimized"     # optimized: fully qualified column references (BPA)
    region_col = "dim_customer[customer_region]" if opt else "[customer_region]"
    upn_col = "security_user_region[user_principal_name]" if opt else "[user_principal_name]"
    for r in S.REGIONS:
        name = f"Region - {r}"
        roles[name] = "\n".join([f"role {q(name)}", f"{T}modelPermission: read", "",
                                 f"{T}tablePermission dim_customer = {region_col} = \"{r}\"", "",
                                 f"{T}tablePermission security_user_region = FALSE()", "",
                                 f"{T}annotation PBI_Id = {tag('role', r).replace('-', '')}", ""])
    dyn = [f"role {q(S.DYNAMIC_ROLE)}", f"{T}modelPermission: read", "", f"{T}tablePermission dim_customer ="]
    dyn += [f"{T}{T}{T}{line}" for line in S.DYNAMIC_FILTER.split("\n")]
    dyn += ["", f"{T}tablePermission security_user_region = {upn_col} = USERPRINCIPALNAME()", "",
            f"{T}annotation PBI_Id = {tag('role', 'dynamic').replace('-', '')}", ""]
    roles[S.DYNAMIC_ROLE] = "\n".join(dyn)
    return roles


def build(profile: str, mode: str, out_dir: Path, name: str, gold_folder: str) -> Path:
    sm = out_dir / f"{name}.SemanticModel"
    if sm.exists():
        shutil.rmtree(sm)
    d = sm / "definition"
    (d / "tables").mkdir(parents=True)
    (d / "roles").mkdir()
    (sm / "definition.pbism").write_text('{\n  "version": "4.2",\n  "settings": {}\n}\n', encoding="utf-8")
    (d / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1604\n\n", encoding="utf-8")
    opt = profile == "optimized"
    model = ["model Model", f"{T}culture: en-US", f"{T}defaultPowerBIDataSourceVersion: powerBI_V3"]
    if opt:
        model.append(f"{T}discourageImplicitMeasures")
    model += [f"{T}sourceQueryCulture: en-US", f"{T}dataAccessOptions", f"{T}{T}legacyRedirects",
              f"{T}{T}returnErrorValuesAsNull", "",
              f"annotation __PBI_TimeIntelligenceEnabled = {0 if opt else 1}", "",
              f"annotation PBI_ProTooling = [\"TMDL-Generator\"]", ""]
    for t in ["_Measures"] + TABLES:
        model.append(f"ref table {q(t)}")
    model.append("")
    for r in list(build_roles(profile)):
        model.append(f"ref role {q(r)}")
    model.append("")
    if mode == "directlake":
        model.append("ref expression DatabaseQuery")
    else:
        model.append("ref expression GoldFolder")
    (d / "model.tmdl").write_text("\n".join(model) + "\n", encoding="utf-8")
    if mode == "directlake":
        expr = ["expression DatabaseQuery =", f"{T}{T}let",
                f'{T}{T}    database = Sql.Database("{{{{SQL_ENDPOINT}}}}", "{{{{SQL_ENDPOINT_ID}}}}")',
                f"{T}{T}in", f"{T}{T}    database", f"{T}lineageTag: {tag('expr', 'DatabaseQuery')}", "",
                f"{T}annotation PBI_IncludeFutureArtifacts = False", ""]
    else:
        expr = [f'expression GoldFolder = "{gold_folder}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]',
                f"{T}lineageTag: {tag('expr', 'GoldFolder')}", "", f"{T}annotation PBI_ResultType = Text", ""]
    (d / "expressions.tmdl").write_text("\n".join(expr) + "\n", encoding="utf-8")
    (d / "relationships.tmdl").write_text(build_relationships(profile), encoding="utf-8")
    (d / "tables" / "_Measures.tmdl").write_text(build_measures_table(profile, mode), encoding="utf-8")
    for t in TABLES:
        (d / "tables" / f"{t}.tmdl").write_text(build_table(t, profile, mode), encoding="utf-8")
    for rname, body in build_roles(profile).items():
        (d / "roles" / f"{rname}.tmdl").write_text(body, encoding="utf-8")
    return sm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=["baseline", "optimized"], required=True)
    ap.add_argument("--mode", choices=["import", "directlake"], default="import")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--name", default="OlistAnalytics")
    ap.add_argument("--gold-folder", default=str(GOLD_PBI) + "\\")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    p = build(a.profile, a.mode, a.out, a.name, a.gold_folder)
    print("written", p)


if __name__ == "__main__":
    main()
