// PbiProbe - measurement helper for the Power BI Desktop local Analysis Services engine.
// Commands:
//   ports                                   list running Power BI Desktop engine ports
//   info      <port>                        tables / columns / measures / relationships / roles
//   refresh   <port>                        full refresh (processes the model) and prints the duration
//   vertipaq  <port> <outDir>               dumps storage DMVs (dictionary + segment sizes) to CSV
//   bench     <port> <queryDir> <runs> <outCsv>   cold-cache (ClearCache) and warm timings for every *.dax file
//   query     <port> <daxFile|-q DAX> [--role R] [--user UPN]   runs a DAX query (optionally as an RLS role / effective user)
//   tmdl      <folder>                      offline check: deserialises a TMDL definition folder with TOM (syntax + object model)
//   measures  <port> <outCsv>               evaluates every measure once (EVALUATE ROW) and records value / error / ms
//   rules     <tmdlFolder> <outCsv>         model-quality checks modelled on Best Practice Analyzer rules (own implementation)
using System.Diagnostics;
using System.Text;
using Microsoft.AnalysisServices.AdomdClient;
using TOM = Microsoft.AnalysisServices.Tabular;

static class P
{
    static string Cs(string port, string role = null, string user = null)
    {
        var cs = $"Data Source=localhost:{port};";
        if (role != null) cs += $"Roles={role};";
        if (user != null) cs += $"EffectiveUserName={user};";
        return cs;
    }

    static int Main(string[] a)
    {
        try
        {
            switch (a[0])
            {
                case "ports": return Ports();
                case "info": return Info(a[1]);
                case "refresh": return Refresh(a[1]);
                case "vertipaq": return Vertipaq(a[1], a[2]);
                case "bench": return Bench(a[1], a[2], int.Parse(a[3]), a[4]);
                case "query": return Query(a);
                case "tmdl": return Tmdl(a[1]);
                case "measures": return Measures(a[1], a[2]);
                case "rules": return Rules(a[1], a[2]);
            }
            Console.Error.WriteLine("unknown command");
            return 2;
        }
        catch (Exception e) { Console.Error.WriteLine(e.ToString()); return 1; }
    }

    static int Ports()
    {
        var root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Packages", "Microsoft.MicrosoftPowerBIDesktop_8wekyb3d8bbwe", "LocalState", "AnalysisServicesWorkspaces");
        var alt = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Microsoft", "Power BI Desktop", "AnalysisServicesWorkspaces");
        foreach (var r in new[] { root, alt })
        {
            if (!Directory.Exists(r)) continue;
            foreach (var f in Directory.GetFiles(r, "msmdsrv.port.txt", SearchOption.AllDirectories))
            {
                var port = Encoding.Unicode.GetString(File.ReadAllBytes(f)).Trim('\0', ' ', '\r', '\n', '﻿');
                Console.WriteLine($"{port}\t{File.GetLastWriteTime(f):s}\t{f}");
            }
        }
        return 0;
    }

    static TOM.Server Connect(string port)
    {
        var s = new TOM.Server();
        s.Connect(Cs(port));
        return s;
    }

    static int Info(string port)
    {
        using var s = Connect(port);
        var db = s.Databases[0];
        var m = db.Model;
        Console.WriteLine($"database\t{db.Name}\tcompat\t{db.CompatibilityLevel}");
        foreach (var t in m.Tables)
            Console.WriteLine($"table\t{t.Name}\tcolumns\t{t.Columns.Count(c => c.Type != TOM.ColumnType.RowNumber)}\tmeasures\t{t.Measures.Count}\tcalcColumns\t{t.Columns.Count(c => c.Type == TOM.ColumnType.Calculated)}\thidden\t{t.IsHidden}\tdataCategory\t{t.DataCategory}");
        foreach (TOM.SingleColumnRelationship r in m.Relationships)
            Console.WriteLine($"relationship\t{r.FromTable.Name}[{r.FromColumn.Name}] -> {r.ToTable.Name}[{r.ToColumn.Name}]\tactive\t{r.IsActive}\tcrossFilter\t{r.CrossFilteringBehavior}");
        foreach (var r in m.Roles)
            foreach (var tp in r.TablePermissions)
                Console.WriteLine($"role\t{r.Name}\t{tp.Table.Name}\t{tp.FilterExpression.Replace("\n", " ").Replace("\r", "")}");
        Console.WriteLine($"measures_total\t{m.Tables.Sum(t => t.Measures.Count)}");
        return 0;
    }

    static int Refresh(string port)
    {
        using var s = Connect(port);
        var m = s.Databases[0].Model;
        var sw = Stopwatch.StartNew();
        m.RequestRefresh(TOM.RefreshType.Full);
        m.SaveChanges();
        Console.WriteLine($"refresh_ms\t{sw.ElapsedMilliseconds}");
        return 0;
    }

    static void DumpDmv(AdomdConnection c, string dmv, string outFile)
    {
        using var cmd = new AdomdCommand(dmv, c);
        using var rd = cmd.ExecuteReader();
        using var w = new StreamWriter(outFile, false, new UTF8Encoding(false));
        var n = rd.FieldCount;
        w.WriteLine(string.Join(",", Enumerable.Range(0, n).Select(i => rd.GetName(i))));
        while (rd.Read())
            w.WriteLine(string.Join(",", Enumerable.Range(0, n).Select(i => "\"" + (rd.IsDBNull(i) ? "" : rd.GetValue(i).ToString().Replace("\"", "\"\"")) + "\"")));
    }

    static int Vertipaq(string port, string outDir)
    {
        Directory.CreateDirectory(outDir);
        using var c = new AdomdConnection(Cs(port));
        c.Open();
        DumpDmv(c, "SELECT * FROM $SYSTEM.DISCOVER_STORAGE_TABLE_COLUMN_SEGMENTS", Path.Combine(outDir, "segments.csv"));
        DumpDmv(c, "SELECT * FROM $SYSTEM.DISCOVER_STORAGE_TABLE_COLUMNS", Path.Combine(outDir, "columns.csv"));
        DumpDmv(c, "SELECT * FROM $SYSTEM.DISCOVER_STORAGE_TABLES", Path.Combine(outDir, "tables.csv"));
        DumpDmv(c, "SELECT * FROM $SYSTEM.TMSCHEMA_COLUMNS", Path.Combine(outDir, "tmschema_columns.csv"));
        DumpDmv(c, "SELECT * FROM $SYSTEM.TMSCHEMA_TABLES", Path.Combine(outDir, "tmschema_tables.csv"));
        DumpDmv(c, "SELECT * FROM $SYSTEM.TMSCHEMA_MEASURES", Path.Combine(outDir, "tmschema_measures.csv"));
        DumpDmv(c, "SELECT * FROM $SYSTEM.TMSCHEMA_RELATIONSHIPS", Path.Combine(outDir, "tmschema_relationships.csv"));
        Console.WriteLine($"vertipaq dmvs written to {outDir}");
        return 0;
    }

    static void ClearCache(TOM.Server s, string dbId)
    {
        s.Execute($"<ClearCache xmlns=\"http://schemas.microsoft.com/analysisservices/2003/engine\"><Object><DatabaseID>{dbId}</DatabaseID></Object></ClearCache>");
    }

    static (long ms, long rows) Run(AdomdConnection c, string dax)
    {
        var sw = Stopwatch.StartNew();
        using var cmd = new AdomdCommand(dax, c);
        long rows = 0;
        using (var rd = cmd.ExecuteReader()) { while (rd.Read()) rows++; }
        return (sw.ElapsedMilliseconds, rows);
    }

    static int Bench(string port, string queryDir, int runs, string outCsv)
    {
        using var s = Connect(port);
        var dbId = s.Databases[0].ID;
        using var c = new AdomdConnection(Cs(port));
        c.Open();
        using var w = new StreamWriter(outCsv, false, new UTF8Encoding(false));
        w.WriteLine("query,run,cache,ms,rows");
        foreach (var f in Directory.GetFiles(queryDir, "*.dax").OrderBy(x => x))
        {
            var q = File.ReadAllText(f);
            var name = Path.GetFileNameWithoutExtension(f);
            Run(c, q); // compile/metadata warm-up, not recorded
            for (int i = 1; i <= runs; i++)
            {
                ClearCache(s, dbId);
                var (ms, rows) = Run(c, q);
                w.WriteLine($"{name},{i},cold,{ms},{rows}");
                var (ms2, rows2) = Run(c, q);
                w.WriteLine($"{name},{i},warm,{ms2},{rows2}");
            }
            Console.WriteLine($"benchmarked {name}");
        }
        return 0;
    }

    static int Query(string[] a)
    {
        string port = a[1], dax = null, role = null, user = null;
        for (int i = 2; i < a.Length; i++)
        {
            if (a[i] == "--role") role = a[++i];
            else if (a[i] == "--user") user = a[++i];
            else if (a[i] == "-q") dax = a[++i];
            else dax = File.ReadAllText(a[i]);
        }
        using var c = new AdomdConnection(Cs(port, role, user));
        c.Open();
        using var cmd = new AdomdCommand(dax, c);
        using var rd = cmd.ExecuteReader();
        Console.WriteLine(string.Join("\t", Enumerable.Range(0, rd.FieldCount).Select(rd.GetName)));
        while (rd.Read())
            Console.WriteLine(string.Join("\t", Enumerable.Range(0, rd.FieldCount).Select(i => rd.IsDBNull(i) ? "" : rd.GetValue(i).ToString())));
        return 0;
    }

    static int Tmdl(string folder)
    {
        var db = TOM.TmdlSerializer.DeserializeDatabaseFromFolder(folder);
        var m = db.Model;
        Console.WriteLine($"tmdl_ok\tdatabase\t{db.Name}\tcompat\t{db.CompatibilityLevel}\ttables\t{m.Tables.Count}\tcolumns\t{m.Tables.Sum(t => t.Columns.Count)}\tmeasures\t{m.Tables.Sum(t => t.Measures.Count)}\trelationships\t{m.Relationships.Count}\troles\t{m.Roles.Count}");
        return 0;
    }

    static int Measures(string port, string outCsv)
    {
        using var s = Connect(port);
        var m = s.Databases[0].Model;
        using var c = new AdomdConnection(Cs(port));
        c.Open();
        using var w = new StreamWriter(outCsv, false, new UTF8Encoding(false));
        w.WriteLine("table,measure,folder,format,ms,value,error");
        int errors = 0;
        foreach (var t in m.Tables)
            foreach (var me in t.Measures)
            {
                var q = $"EVALUATE ROW(\"v\", [{me.Name.Replace("]", "]]")}])";
                string val = "", err = "";
                var sw = Stopwatch.StartNew();
                try
                {
                    using var cmd = new AdomdCommand(q, c);
                    using var rd = cmd.ExecuteReader();
                    if (rd.Read()) val = rd.IsDBNull(0) ? "BLANK" : Convert.ToString(rd.GetValue(0), System.Globalization.CultureInfo.InvariantCulture);
                }
                catch (Exception e) { err = e.Message.Replace("\"", "'").Replace("\r", " ").Replace("\n", " "); errors++; }
                w.WriteLine($"\"{t.Name}\",\"{me.Name}\",\"{me.DisplayFolder}\",\"{me.FormatString}\",{sw.ElapsedMilliseconds},\"{val}\",\"{err}\"");
            }
        Console.WriteLine($"measures_evaluated\terrors\t{errors}");
        return errors == 0 ? 0 : 3;
    }

    // Model-quality rule checks modelled on rules from the public Best Practice Analyzer rule set
    // (github.com/TabularEditor/BestPracticeRules).  Own implementation over the TOM object model - NOT Tabular
    // Editor's BPA engine; rule names are descriptive, not official rule IDs.
    static int Rules(string folder, string outCsv)
    {
        var db = TOM.TmdlSerializer.DeserializeDatabaseFromFolder(folder);
        var m = db.Model;
        var findings = new List<(string rule, string cat, string obj, string detail)>();
        var fkCols = new HashSet<TOM.Column>();
        // the public rule exempts columns used for sorting or in hierarchies (they must stay available to MDX clients)
        var sortTargets = new HashSet<TOM.Column>(m.Tables.SelectMany(t => t.Columns).Where(c => c.SortByColumn != null).Select(c => c.SortByColumn));
        var hierCols = new HashSet<TOM.Column>(m.Tables.SelectMany(t => t.Hierarchies).SelectMany(h => h.Levels).Select(l => l.Column));
        foreach (var r in m.Relationships.OfType<TOM.SingleColumnRelationship>())
        {
            fkCols.Add(r.FromColumn);
            if (r.CrossFilteringBehavior == TOM.CrossFilteringBehavior.BothDirections)
                findings.Add(("Avoid bi-directional relationships", "Performance",
                    $"{r.FromTable.Name}[{r.FromColumn.Name}] -> {r.ToTable.Name}[{r.ToColumn.Name}]", "CrossFilteringBehavior=BothDirections"));
        }
        foreach (var t in m.Tables)
        {
            foreach (var c in t.Columns)
            {
                if (c.Type == TOM.ColumnType.RowNumber) continue;
                string n = $"{t.Name}[{c.Name}]";
                if (c.Type == TOM.ColumnType.Calculated)
                    findings.Add(("Avoid calculated columns (compute upstream)", "Performance", n,
                        ((TOM.CalculatedColumn)c).Expression.Replace("\r", " ").Replace("\n", " ").Trim()));
                if (c.DataType == TOM.DataType.Double)
                    findings.Add(("Avoid floating-point data types", "Performance", n, "DataType=Double"));
                if ((c.IsHidden || t.IsHidden) && c.IsAvailableInMDX &&
                    !sortTargets.Contains(c) && !hierCols.Contains(c) && c.SortByColumn == null)
                    findings.Add(("Set IsAvailableInMdx to false on hidden columns", "Performance", n, "hidden but available in MDX"));
                if (fkCols.Contains(c) && !c.IsHidden)
                    findings.Add(("Hide foreign keys", "Formatting", n, "relationship 'from' column is visible"));
                bool numeric = c.DataType == TOM.DataType.Int64 || c.DataType == TOM.DataType.Double || c.DataType == TOM.DataType.Decimal;
                if (numeric && !c.IsHidden && c.SummarizeBy != TOM.AggregateFunction.None)
                    findings.Add(("Do not summarize numeric columns", "Formatting", n, $"SummarizeBy={c.SummarizeBy}"));
            }
            foreach (var me in t.Measures)
            {
                string n = $"[{me.Name}]";
                if (string.IsNullOrWhiteSpace(me.FormatString) && string.IsNullOrWhiteSpace(me.FormatStringDefinition?.Expression))
                    findings.Add(("Provide a format string for measures", "Formatting", n, "no format string"));
                if (string.IsNullOrWhiteSpace(me.Description))
                    findings.Add(("Objects should have descriptions", "Maintenance", n, "measure without description"));
                if (string.IsNullOrWhiteSpace(me.DisplayFolder))
                    findings.Add(("Organise measures in display folders", "Maintenance", n, "no display folder"));
                var code = System.Text.RegularExpressions.Regex.Replace(me.Expression, "//[^\n]*|/\\*.*?\\*/|\"[^\"]*\"", " ",
                    System.Text.RegularExpressions.RegexOptions.Singleline);
                if (code.Contains('/'))
                    findings.Add(("Use the DIVIDE function for division", "DAX", n, "'/' operator in expression"));
            }
        }
        var dateTables = m.Tables.Where(t => t.DataCategory == "Time" && t.Columns.Any(c => c.IsKey)).ToList();
        if (dateTables.Count == 0)
            findings.Add(("Mark a date table", "Model", "model", "no table with DataCategory=Time and a key column"));
        using (var w = new StreamWriter(outCsv, false, new UTF8Encoding(false)))
        {
            w.WriteLine("rule,category,object,detail");
            foreach (var f in findings)
                w.WriteLine($"\"{f.rule}\",\"{f.cat}\",\"{f.obj.Replace("\"", "'")}\",\"{f.detail.Replace("\"", "'")}\"");
        }
        Console.WriteLine($"rules_checked\tfolder\t{folder}\tfindings\t{findings.Count}");
        foreach (var g in findings.GroupBy(f => f.rule).OrderByDescending(g => g.Count()))
            Console.WriteLine($"rule\t{g.Key}\t{g.Count()}");
        return 0;
    }
}
