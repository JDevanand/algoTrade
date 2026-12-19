import { useEffect, useRef, useState } from "react";
import {
  createChart,
  createSeriesMarkers,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
} from "lightweight-charts";

export function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// Re-render charts when the OS switches light/dark.
export function useColorScheme() {
  const [dark, setDark] = useState(() => window.matchMedia("(prefers-color-scheme: dark)").matches);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const fn = (e) => setDark(e.matches);
    mq.addEventListener("change", fn);
    return () => mq.removeEventListener("change", fn);
  }, []);
  return dark;
}

const fmtTime = (t) => {
  const d = new Date(t * 1000);
  return d.toISOString().slice(0, 16).replace("T", " ");
};

function baseOptions(height) {
  return {
    height,
    autoSize: true,
    layout: {
      background: { color: cssVar("--surface-1") },
      textColor: cssVar("--text-secondary"),
      fontFamily: "Inter, system-ui, sans-serif",
      fontSize: 11,
      attributionLogo: false,
    },
    grid: { vertLines: { visible: false }, horzLines: { color: cssVar("--grid") } },
    rightPriceScale: { borderVisible: false },
    timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false },
    crosshair: { mode: 0 },
    localization: { timeFormatter: fmtTime },
  };
}

function useChart(height, build, deps) {
  const ref = useRef(null);
  const dark = useColorScheme();
  useEffect(() => {
    const el = ref.current;
    el.style.height = `${height}px`;
    const chart = createChart(el, baseOptions(height));
    const cleanup = build(chart);
    return () => {
      if (cleanup) cleanup();
      chart.remove();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, dark, height]);
  return ref;
}

const inr = (v) => "₹" + Math.round(v).toLocaleString("en-IN");

/** Several equity curves on one axis, with a crosshair readout. */
export function EquityChart({ series, height = 280, valueLabel = inr }) {
  const [readout, setReadout] = useState("");
  const ref = useChart(
    height,
    (chart) => {
      chart.applyOptions({ localization: { timeFormatter: fmtTime, priceFormatter: (v) => inr(v) } });
      const handles = series.map((s) => {
        const line = chart.addSeries(LineSeries, {
          color: cssVar(s.colorVar),
          lineWidth: 2,
          priceLineVisible: false,
          lastValueVisible: series.length === 1,
          crosshairMarkerRadius: 4,
        });
        line.setData(s.data);
        return { s, line };
      });
      if (series.length) {
        const base = series[0].data[0]?.value;
        if (base) {
          handles[0].line.createPriceLine({
            price: base,
            color: cssVar("--muted-line"),
            lineWidth: 1,
            lineStyle: 2,
            axisLabelVisible: false,
            title: "start",
          });
        }
      }
      chart.timeScale().fitContent();
      const onMove = (p) => {
        if (!p.time) return setReadout("");
        const parts = handles
          .map(({ s, line }) => {
            const d = p.seriesData.get(line);
            return d ? `${s.name}: ${valueLabel(d.value)}` : null;
          })
          .filter(Boolean);
        setReadout(`${fmtTime(p.time)}  ·  ${parts.join("  ·  ")}`);
      };
      chart.subscribeCrosshairMove(onMove);
      return () => chart.unsubscribeCrosshairMove(onMove);
    },
    [series]
  );
  return (
    <div>
      {series.length > 1 && (
        <div className="legend">
          {series.map((s) => (
            <span key={s.name}>
              <i className="swatch" style={{ background: `var(${s.colorVar})` }} />
              {s.name}
            </span>
          ))}
        </div>
      )}
      <div className="readout">{readout || "Hover the chart for values"}</div>
      <div ref={ref} className="chart" />
    </div>
  );
}

/** Daily P&L bars: blue for gains, red for losses, from a zero baseline. */
export function DailyPnlChart({ daily, height = 200 }) {
  const [readout, setReadout] = useState("");
  const ref = useChart(
    height,
    (chart) => {
      const pos = cssVar("--pos");
      const neg = cssVar("--neg");
      const s = chart.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false });
      s.setData(
        daily.map((d) => ({
          time: d.date,
          value: d.pnl,
          color: d.pnl > 0 ? pos : d.pnl < 0 ? neg : cssVar("--neutral"),
        }))
      );
      chart.applyOptions({ timeScale: { timeVisible: false }, localization: { priceFormatter: (v) => inr(v) } });
      chart.timeScale().fitContent();
      const onMove = (p) => {
        const d = p.time && p.seriesData.get(s);
        setReadout(d ? `${typeof p.time === "string" ? p.time : ""} ${inr(d.value)}` : "");
      };
      chart.subscribeCrosshairMove(onMove);
      return () => chart.unsubscribeCrosshairMove(onMove);
    },
    [daily]
  );
  return (
    <div>
      <div className="readout">{readout || "Hover a bar for that day's P&L"}</div>
      <div ref={ref} className="chart" />
    </div>
  );
}

/** Candles + VWAP with trade entry/exit markers; focus zooms to one trade. */
export function PriceChart({ candles, trades, focus, height = 420 }) {
  const [readout, setReadout] = useState("");
  const chartRef = useRef(null);
  const ref = useChart(
    height,
    (chart) => {
      chartRef.current = chart;
      const cs = chart.addSeries(CandlestickSeries, {
        upColor: cssVar("--up"),
        downColor: cssVar("--down"),
        wickUpColor: cssVar("--up"),
        wickDownColor: cssVar("--down"),
        borderVisible: false,
        priceLineVisible: false,
      });
      cs.setData(candles.map((c) => ({ time: c[0], open: c[1], high: c[2], low: c[3], close: c[4] })));
      const vw = chart.addSeries(LineSeries, {
        color: cssVar("--series-4"),
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      // Break the VWAP line between sessions.
      const vwData = [];
      let prevDay = null;
      for (const c of candles) {
        const day = Math.floor(c[0] / 86400);
        // A whitespace point on each session's first bar breaks the line.
        vwData.push(prevDay !== null && day !== prevDay ? { time: c[0] } : { time: c[0], value: c[6] });
        prevDay = day;
      }
      vw.setData(vwData);

      const markers = [];
      for (const t of trades) {
        const long = t.side === "LONG";
        markers.push({
          time: snap(candles, t.entry_ts),
          position: long ? "belowBar" : "aboveBar",
          shape: long ? "arrowUp" : "arrowDown",
          color: cssVar(long ? "--series-1" : "--series-2"),
          text: long ? "L" : "S",
          size: 1,
        });
        markers.push({
          time: snap(candles, t.exit_ts),
          position: long ? "aboveBar" : "belowBar",
          shape: "circle",
          color: t.pnl >= 0 ? cssVar("--up") : cssVar("--down"),
          text: `${t.r > 0 ? "+" : ""}${t.r.toFixed(1)}R`,
          size: 1,
        });
      }
      markers.sort((a, b) => a.time - b.time);
      createSeriesMarkers(cs, markers);
      chart.timeScale().fitContent();
      const onMove = (p) => {
        const d = p.time && p.seriesData.get(cs);
        const v = p.time && p.seriesData.get(vw);
        setReadout(
          d
            ? `${fmtTime(p.time)}  O ${d.open}  H ${d.high}  L ${d.low}  C ${d.close}${v?.value ? `  ·  VWAP ${v.value}` : ""}`
            : ""
        );
      };
      chart.subscribeCrosshairMove(onMove);
      return () => {
        chart.unsubscribeCrosshairMove(onMove);
        chartRef.current = null;
      };
    },
    [candles, trades]
  );

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    if (focus) {
      const pad = 60 * 45;
      chart.timeScale().setVisibleRange({ from: focus.entry_ts - pad, to: focus.exit_ts + pad });
    } else {
      chart.timeScale().fitContent();
    }
  }, [focus, candles, trades]);

  return (
    <div>
      <div className="legend">
        <span><i className="swatch" style={{ background: "var(--series-4)" }} />VWAP</span>
        <span><span style={{ color: "var(--series-1)", marginRight: 4 }}>▲</span>Long entry</span>
        <span><span style={{ color: "var(--series-2)", marginRight: 4 }}>▼</span>Short entry</span>
        <span><span style={{ color: "var(--up)", marginRight: 4 }}>●</span>Winning exit</span>
        <span><span style={{ color: "var(--down)", marginRight: 4 }}>●</span>Losing exit</span>
      </div>
      <div className="readout">{readout || "Scroll to zoom, drag to pan. Click a trade below to jump to it."}</div>
      <div ref={ref} className="chart" />
    </div>
  );
}

// Markers must sit on an existing bar time; use the bar that contains ts.
function snap(candles, ts) {
  let lo = 0;
  let hi = candles.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (candles[mid][0] <= ts) lo = mid;
    else hi = mid - 1;
  }
  return candles[lo][0];
}

/** Hourly close with EMA20/EMA50 — the intraday trend filter. */
export function HourlyTrendChart({ rows, height = 300 }) {
  const [readout, setReadout] = useState("");
  const ref = useChart(
    height,
    (chart) => {
      const mk = (key, colorVar, width) => {
        const s = chart.addSeries(LineSeries, {
          color: cssVar(colorVar),
          lineWidth: width,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        s.setData(rows.map((r) => ({ time: r.time, value: r[key] })));
        return s;
      };
      const close = mk("close", "--text-primary", 2);
      const e20 = mk("ema20", "--series-1", 2);
      const e50 = mk("ema50", "--series-2", 2);
      chart.timeScale().fitContent();
      const onMove = (p) => {
        if (!p.time) return setReadout("");
        const r = rows.find((x) => x.time === p.time);
        setReadout(
          `${fmtTime(p.time)}  Close ${p.seriesData.get(close)?.value}  EMA20 ${p.seriesData.get(e20)?.value}  EMA50 ${p.seriesData.get(e50)?.value}${r ? `  ·  ${r.state}` : ""}`
        );
      };
      chart.subscribeCrosshairMove(onMove);
      return () => chart.unsubscribeCrosshairMove(onMove);
    },
    [rows]
  );
  return (
    <div>
      <div className="legend">
        <span><i className="swatch" style={{ background: "var(--text-primary)" }} />Hourly close</span>
        <span><i className="swatch" style={{ background: "var(--series-1)" }} />EMA 20</span>
        <span><i className="swatch" style={{ background: "var(--series-2)" }} />EMA 50</span>
      </div>
      <div className="readout">{readout || "Hover for values"}</div>
      <div ref={ref} className="chart" />
    </div>
  );
}

/** Weekly or monthly close vs its EMA (daily-resolution time axis). */
export function HtfChart({ rows, emaLabel, height = 240 }) {
  const [readout, setReadout] = useState("");
  const ref = useChart(
    height,
    (chart) => {
      chart.applyOptions({ timeScale: { timeVisible: false }, localization: { timeFormatter: undefined } });
      const close = chart.addSeries(LineSeries, { color: cssVar("--text-primary"), lineWidth: 2, priceLineVisible: false });
      const ema = chart.addSeries(LineSeries, { color: cssVar("--series-1"), lineWidth: 2, priceLineVisible: false, lastValueVisible: false });
      close.setData(rows.map((r) => ({ time: r.date, value: r.close })));
      ema.setData(rows.map((r) => ({ time: r.date, value: r.ema })));
      chart.timeScale().fitContent();
      const onMove = (p) => {
        if (!p.time) return setReadout("");
        const r = rows.find((x) => x.date === p.time);
        setReadout(r ? `${r.date}  Close ${r.close}  ${emaLabel} ${r.ema}  ·  ${r.state}` : "");
      };
      chart.subscribeCrosshairMove(onMove);
      return () => chart.unsubscribeCrosshairMove(onMove);
    },
    [rows]
  );
  return (
    <div>
      <div className="legend">
        <span><i className="swatch" style={{ background: "var(--text-primary)" }} />Close</span>
        <span><i className="swatch" style={{ background: "var(--series-1)" }} />{emaLabel}</span>
      </div>
      <div className="readout">{readout || "Hover for values"}</div>
      <div ref={ref} className="chart" />
    </div>
  );
}
