import { useEffect, useMemo, useRef, useState } from "react";
import type * as echarts from "echarts";
import { BarChart3, Download, LineChart, PieChart, ScatterChart, TrendingUp } from "lucide-react";
import type { ChartType, DataFrameResponse } from "../types";
import { EChartView } from "./EChartView";

const PALETTE = [
  "#4f46e5",
  "#10b981",
  "#f59e0b",
  "#ec4899",
  "#06b6d4",
  "#8b5cf6",
  "#f97316",
];

const STATE_ABBR: Record<string, string> = {
  "andhra pradesh": "AP",
  "arunachal pradesh": "AR",
  assam: "AS",
  bihar: "BR",
  chhattisgarh: "CG",
  goa: "GA",
  gujarat: "GJ",
  haryana: "HR",
  "himachal pradesh": "HP",
  jharkhand: "JH",
  karnataka: "KA",
  kerala: "KL",
  "madhya pradesh": "MP",
  maharashtra: "MH",
  manipur: "MN",
  meghalaya: "ML",
  mizoram: "MZ",
  nagaland: "NL",
  odisha: "OD",
  orissa: "OD",
  punjab: "PB",
  rajasthan: "RJ",
  sikkim: "SK",
  "tamil nadu": "TN",
  telangana: "TG",
  tripura: "TR",
  "uttar pradesh": "UP",
  uttarakhand: "UK",
  "west bengal": "WB",
  delhi: "DL",
  "new delhi": "DL",
  chandigarh: "CH",
  puducherry: "PY",
  "jammu & kashmir": "JK",
  "jammu and kashmir": "JK",
  ladakh: "LA",
};

function abbreviateGeoLabel(raw: string): string {
  const trimmed = raw.replace(/\s+apex$/i, "").trim();
  const lower = trimmed.toLowerCase();
  if (STATE_ABBR[lower]) return STATE_ABBR[lower];
  for (const [stateName, abbr] of Object.entries(STATE_ABBR)) {
    if (lower.startsWith(`${stateName} `)) {
      return `${abbr} ${trimmed.slice(stateName.length).trim()}`;
    }
  }
  return trimmed;
}

function formatLabel(col: string): string {
  return col
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

interface GraphStudioProps {
  data: DataFrameResponse;
  title?: string;
  height?: number;
  compact?: boolean;
}

export function GraphStudio({ data, title, height = 340, compact = false }: GraphStudioProps) {
  const numericCols = useMemo(
    () => data.columns.filter((c) => data.column_types[c] === "number"),
    [data]
  );
  const categoryCols = useMemo(
    () => data.columns.filter((c) => data.column_types[c] !== "number"),
    [data]
  );

  const defaultX = useMemo(() => {
    if (data.suggested_chart?.x_key && data.columns.includes(data.suggested_chart.x_key)) {
      return data.suggested_chart.x_key;
    }
    return categoryCols[0] ?? data.columns[0] ?? "";
  }, [data, categoryCols]);

  const defaultYs = useMemo(() => {
    if (data.suggested_chart?.y_keys?.length) {
      const valid = data.suggested_chart.y_keys.filter((y) => numericCols.includes(y));
      if (valid.length > 0) return valid;
    }
    return numericCols.length > 0 ? [numericCols[0]] : [];
  }, [data, numericCols]);

  const [chartType, setChartType] = useState<ChartType>(data.suggested_chart?.chart_type ?? "bar");
  const [xKey, setXKey] = useState<string>(defaultX);
  const [yKeys, setYKeys] = useState<string[]>(defaultYs);
  const [groupBy, setGroupBy] = useState<string>(data.suggested_chart?.group_by ?? "");
  const [aggMode, setAggMode] = useState<"sum" | "avg">("sum");
  const chartInstanceRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    setChartType(data.suggested_chart?.chart_type ?? "bar");
    setXKey(defaultX);
    setYKeys(defaultYs);
    setGroupBy(data.suggested_chart?.group_by ?? "");
  }, [data, defaultX, defaultYs]);

  const toggleYKey = (col: string) => {
    setYKeys((prev) => {
      if (prev.includes(col)) {
        return prev.length > 1 ? prev.filter((item) => item !== col) : prev;
      }
      return [...prev, col];
    });
  };

  const option = useMemo<echarts.EChartsCoreOption>(() => {
    if (!data.rows.length || !xKey || !yKeys.length) {
      return {
        title: {
          text: "No plottable numeric series in current dataframe",
          left: "center",
          top: "center",
          textStyle: { color: "#64748b", fontSize: 13, fontWeight: 500 },
        },
      };
    }

    const activeTitle = title || data.suggested_chart?.title || `${yKeys.map(formatLabel).join(" & ")} by ${formatLabel(xKey)}`;

    if (chartType === "pie") {
      const targetY = yKeys[0];
      const aggMap = new Map<string, { sum: number; count: number }>();
      for (const row of data.rows) {
        const label = String(row[xKey] ?? "Unknown");
        const val = Number(row[targetY] ?? 0);
        if (Number.isNaN(val)) continue;
        const curr = aggMap.get(label) ?? { sum: 0, count: 0 };
        curr.sum += val;
        curr.count += 1;
        aggMap.set(label, curr);
      }
      const TOP_LABELED_SLICES = 6;
      const pieData = Array.from(aggMap.entries())
        .map(([name, stats]) => ({
          name,
          value: aggMode === "avg" ? Number((stats.sum / stats.count).toFixed(2)) : Number(stats.sum.toFixed(2)),
        }))
        .sort((a, b) => b.value - a.value)
        .map((item, idx) => ({
          ...item,
          label: { show: idx < TOP_LABELED_SLICES },
          labelLine: { show: idx < TOP_LABELED_SLICES },
        }));

      const isGeoAxis = xKey.includes("apex") || xKey.includes("state");

      return {
        color: PALETTE,
        tooltip: {
          trigger: "item",
          confine: true,
          formatter: "{a}<br/>{b}: {c} ({d}%)",
        },
        legend: {
          show: false,
        },
        title: [
          {
            text: activeTitle,
            left: 0,
            top: 0,
            textStyle: { fontSize: 14, fontWeight: 600, color: "#0f172a" },
          },
          {
            text: isGeoAxis ? "Registration %" : formatLabel(targetY),
            left: "center",
            bottom: 2,
            textStyle: { fontSize: 12, fontWeight: 500, color: "#64748b" },
          },
        ],
        series: [
          {
            name: formatLabel(targetY),
            type: "pie",
            radius: ["38%", "64%"],
            center: ["50%", "50%"],
            avoidLabelOverlap: true,
            labelLayout: { hideOverlap: true },
            itemStyle: { borderRadius: 6, borderColor: "#ffffff", borderWidth: 2 },
            label: {
              show: true,
              formatter: (p: { name: string; percent: number }) =>
                `${isGeoAxis ? abbreviateGeoLabel(p.name) : p.name} ${Math.round(p.percent)}%`,
              color: "#334155",
              fontSize: 10,
            },
            labelLine: {
              show: true,
              length: 8,
              length2: 6,
            },
            data: pieData,
          },
        ],
      };
    }

    if (chartType === "scatter") {
      const xIsNumeric = data.column_types[xKey] === "number";
      const yKey = yKeys[0];
      const scatterPoints = data.rows.map((r, idx) => [
        xIsNumeric ? Number(r[xKey] ?? 0) : idx,
        Number(r[yKey] ?? 0),
        String(r[xKey] ?? ""),
      ]);
      return {
        color: PALETTE,
        tooltip: {
          trigger: "item",
          formatter: (params: { data: [number, number, string] }) =>
            `${params.data[2]}<br/>${formatLabel(xKey)}: ${params.data[0]}<br/>${formatLabel(yKey)}: ${params.data[1]}`,
        },
        grid: { left: 48, right: 20, top: 48, bottom: 36, containLabel: true },
        title: {
          text: activeTitle,
          left: 0,
          textStyle: { fontSize: 14, fontWeight: 600, color: "#0f172a" },
        },
        xAxis: {
          type: xIsNumeric ? "value" : "category",
          name: formatLabel(xKey),
          axisLabel: { color: "#64748b", fontSize: 11 },
          splitLine: { lineStyle: { color: "#f1f5f9" } },
        },
        yAxis: {
          type: "value",
          name: formatLabel(yKey),
          axisLabel: { color: "#64748b", fontSize: 11 },
          splitLine: { lineStyle: { color: "#f1f5f9" } },
        },
        series: [
          {
            name: formatLabel(yKey),
            type: "scatter",
            symbolSize: 11,
            data: scatterPoints,
          },
        ],
      };
    }

    // Group-by mode (only when a valid groupBy column is chosen and isn't the xKey)
    if (groupBy && groupBy !== xKey && data.columns.includes(groupBy)) {
      const targetY = yKeys[0];
      const xLabels = Array.from(new Set(data.rows.map((r) => String(r[xKey] ?? "Unknown"))));
      const groups = Array.from(new Set(data.rows.map((r) => String(r[groupBy] ?? "Other"))));

      const series = groups.map((grp) => {
        const values = xLabels.map((xVal) => {
          const matching = data.rows.filter(
            (r) => String(r[xKey] ?? "Unknown") === xVal && String(r[groupBy] ?? "Other") === grp
          );
          if (!matching.length) return 0;
          const total = matching.reduce((acc, r) => acc + (Number(r[targetY] ?? 0) || 0), 0);
          return aggMode === "avg" ? Number((total / matching.length).toFixed(2)) : Number(total.toFixed(2));
        });
        return {
          name: grp,
          type: chartType === "area" ? "line" : chartType,
          smooth: chartType === "line" || chartType === "area",
          areaStyle: chartType === "area" ? { opacity: 0.16 } : undefined,
          barMaxWidth: 34,
          itemStyle: chartType === "bar" ? { borderRadius: [4, 4, 0, 0] } : undefined,
          data: values,
        };
      });

      return {
        color: PALETTE,
        tooltip: { trigger: "axis", confine: true },
        legend: { bottom: 0, type: "scroll", textStyle: { color: "#475569", fontSize: 12 } },
        grid: { left: 16, right: 16, top: 48, bottom: 42, containLabel: true },
        title: {
          text: activeTitle,
          left: 0,
          textStyle: { fontSize: 14, fontWeight: 600, color: "#0f172a" },
        },
        xAxis: {
          type: "category",
          data: xLabels,
          axisLabel: { color: "#64748b", fontSize: 11, rotate: xLabels.length > 8 ? 25 : 0 },
          axisLine: { lineStyle: { color: "#e2e8f0" } },
        },
        yAxis: {
          type: "value",
          axisLabel: { color: "#64748b", fontSize: 11 },
          splitLine: { lineStyle: { color: "#f1f5f9" } },
        },
        series,
      };
    }

    // Standard multi-series bar / line / area aggregated by xKey
    const xBuckets = new Map<string, Record<string, { sum: number; count: number }>>();
    for (const row of data.rows) {
      const xVal = String(row[xKey] ?? "Unknown");
      if (!xBuckets.has(xVal)) xBuckets.set(xVal, {});
      const entry = xBuckets.get(xVal)!;
      for (const yk of yKeys) {
        const val = Number(row[yk]);
        if (row[yk] === null || row[yk] === undefined || Number.isNaN(val)) continue;
        if (!entry[yk]) entry[yk] = { sum: 0, count: 0 };
        entry[yk].sum += val;
        entry[yk].count += 1;
      }
    }

    const xLabels = Array.from(xBuckets.keys()).slice(0, 30);
    const series = yKeys.map((yk) => ({
      name: formatLabel(yk),
      type: chartType === "area" ? "line" : chartType,
      smooth: chartType === "line" || chartType === "area",
      areaStyle: chartType === "area" ? { opacity: 0.18 } : undefined,
      barMaxWidth: 36,
      itemStyle: chartType === "bar" ? { borderRadius: [5, 5, 0, 0] } : undefined,
      data: xLabels.map((lbl) => {
        const stat = xBuckets.get(lbl)?.[yk];
        if (!stat) return 0;
        return aggMode === "avg"
          ? Number((stat.sum / stat.count).toFixed(2))
          : Number(stat.sum.toFixed(2));
      }),
    }));

    return {
      color: PALETTE,
      tooltip: { trigger: "axis", confine: true },
      legend: { bottom: 0, type: "scroll", textStyle: { color: "#475569", fontSize: 12 } },
      grid: { left: 16, right: 16, top: 48, bottom: 42, containLabel: true },
      title: {
        text: activeTitle,
        left: 0,
        textStyle: { fontSize: 14, fontWeight: 600, color: "#0f172a" },
      },
      xAxis: {
        type: "category",
        data: xLabels,
        axisLabel: {
          color: "#64748b",
          fontSize: 11,
          rotate: xLabels.length > 7 ? 24 : 0,
          width: 110,
          overflow: "truncate",
          formatter: (val: string) =>
            xKey.includes("apex") || xKey.includes("state") ? abbreviateGeoLabel(val) : val,
        },
        axisLine: { lineStyle: { color: "#e2e8f0" } },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#64748b", fontSize: 11 },
        splitLine: { lineStyle: { color: "#f1f5f9" } },
      },
      series,
    };
  }, [data, xKey, yKeys, chartType, groupBy, aggMode, title]);

  const handleDownloadPng = () => {
    const chart = chartInstanceRef.current;
    if (!chart) return;
    const url = chart.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: "#ffffff" });
    const a = document.createElement("a");
    a.href = url;
    a.download = `chart-${xKey || "export"}.png`;
    a.click();
  };

  const chartButtons: { id: ChartType; label: string; icon: typeof BarChart3 }[] = [
    { id: "bar", label: "Bar", icon: BarChart3 },
    { id: "line", label: "Line", icon: LineChart },
    { id: "area", label: "Area", icon: TrendingUp },
    { id: "pie", label: "Donut", icon: PieChart },
    { id: "scatter", label: "Scatter", icon: ScatterChart },
  ];

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {chartButtons.map((btn) => {
            const Icon = btn.icon;
            const active = chartType === btn.id;
            return (
              <button
                key={btn.id}
                type="button"
                onClick={() => setChartType(btn.id)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                  active
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {btn.label}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          onClick={handleDownloadPng}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
        >
          <Download className="h-3.5 w-3.5" />
          Export PNG
        </button>
      </div>

      {!compact && (
        <div className="mb-4 grid grid-cols-1 gap-3 rounded-lg bg-slate-50 p-3 sm:grid-cols-4">
          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              X-Axis
            </label>
            <select
              value={xKey}
              onChange={(e) => setXKey(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
            >
              {data.columns.map((col) => (
                <option key={col} value={col}>
                  {formatLabel(col)}
                </option>
              ))}
            </select>
          </div>

          <div className="sm:col-span-2">
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Y-Axis Metrics
            </label>
            <div className="flex flex-wrap gap-1.5">
              {numericCols.length === 0 ? (
                <span className="text-xs text-slate-400">No numeric columns</span>
              ) : (
                numericCols.map((col) => {
                  const selected = yKeys.includes(col);
                  return (
                    <button
                      key={col}
                      type="button"
                      onClick={() => toggleYKey(col)}
                      className={`rounded-md px-2 py-1 text-xs font-medium transition ${
                        selected
                          ? "bg-indigo-100 text-indigo-800 ring-1 ring-indigo-300"
                          : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-100"
                      }`}
                    >
                      {formatLabel(col)}
                    </button>
                  );
                })
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Group By
              </label>
              <select
                value={groupBy}
                onChange={(e) => setGroupBy(e.target.value)}
                className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
              >
                <option value="">None</option>
                {categoryCols
                  .filter((c) => c !== xKey)
                  .map((col) => (
                    <option key={col} value={col}>
                      {formatLabel(col)}
                    </option>
                  ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Aggregate
              </label>
              <select
                value={aggMode}
                onChange={(e) => setAggMode(e.target.value as "sum" | "avg")}
                className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
              >
                <option value="sum">Sum</option>
                <option value="avg">Average</option>
              </select>
            </div>
          </div>
        </div>
      )}

      <EChartView
        option={option}
        height={height}
        chartRefOut={(inst) => {
          chartInstanceRef.current = inst;
        }}
      />
    </div>
  );
}
