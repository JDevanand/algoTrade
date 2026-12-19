import { useEffect, useMemo, useRef, useState } from "react";
import { DailyPnlChart, EquityChart, HourlyTrendChart, HtfChart, PriceChart } from "./components/charts.jsx";

const SLOTS = ["--series-1", "--series-2", "--series-3", "--series-4", "--series-5", "--series-6", "--series-7", "--series-8"];
// Fixed palette order; past eight strategies the rest share a neutral gray rather than repeating hues.
const seriesVar = (i) => SLOTS[i] ?? "--muted-line";
const FILTER_SHORT = { none: "None", H: "H", HW: "H + W", HWM: "H + W + M" };

const inr = (v) => (v < 0 ? "−" : "") + "₹" + Math.abs(Math.round(v)).toLocaleString("en-IN");
const pct = (v, d = 2) => `${v > 0 ? "+" : ""}${v.toFixed(d)}%`;
const num = (v, d = 2) => (v === null || v === undefined ? "–" : v.toFixed(d));

export default function App() {
  const api = useBackend();
  const [view, setView] = useState({ kind: "loading" });
  const [sessionId, setSessionId] = useState(null);

  // Pick what to show: the chosen session, else the newest finished one, else the bundled sample.
  useEffect(() => {
    if (api.online === null) return;
    const done = api.sessions.filter((s) => s.status === "done");
    const sid = sessionId ?? (api.online && done[0] ? done[0].session_id : null);
    if (!sid) {
      if (view.kind === "sample") return;
      fetchJson("/data/results.json")
        .then((d) => setView({ kind: "sample", data: d }))
        .catch((e) => setView({ kind: "error", error: String(e) }));
      return;
    }
    const meta = api.sessions.find((s) => s.session_id === sid);
    if (view.kind === "session" && view.sid === sid) return;
    if (meta && meta.status !== "done") {
      setView({ kind: "pending", sid, meta });
      return;
    }
    if (meta) {
      fetchJson(`/api/sessions/${sid}/results`)
        .then((d) => setView({ kind: "session", sid, meta, data: d }))
        .catch((e) => setView({ kind: "error", error: String(e) }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api.online, api.sessions, sessionId]);

  return (
    <div className="layout">
      <Sidebar api={api} selected={view.sid ?? null} onSelect={setSessionId} onStarted={setSessionId} />
      <main className="app">
        {view.kind === "loading" && <div className="muted">Loading…</div>}
        {view.kind === "error" && (
          <div className="note">
            Could not load results ({view.error}). Start the backend with <code>start.bat</code>, or run{" "}
            <code>python -m backtest.run_backtests</code> from the repo root.
          </div>
        )}
        {view.kind === "pending" && <Pending meta={api.sessions.find((s) => s.session_id === view.sid) ?? view.meta} />}
        {(view.kind === "session" || view.kind === "sample") && (
          <ResultsView key={view.sid ?? "sample"} data={view.data} meta={view.meta} />
        )}
      </main>
    </div>
  );
}

async function fetchJson(url, opts) {
  const r = await fetch(url, opts);
  let body = null;
  try {
    body = await r.json();
  } catch {
    /* non-JSON */
  }
  if (!r.ok) throw new Error(body?.error || `HTTP ${r.status}`);
  return body;
}

/** Talks to the local Python server; polls sessions while any are running. */
function useBackend() {
  const [online, setOnline] = useState(null);
  const [stocks, setStocks] = useState([]);
  const [strategies, setStrategies] = useState([]);
  const [loadErrors, setLoadErrors] = useState({});
  const [sessions, setSessions] = useState([]);

  const refreshStrategies = () =>
    fetchJson("/api/strategies").then((d) => {
      setStrategies(d.strategies);
      setLoadErrors(d.load_errors || {});
    });
  const refreshSessions = () => fetchJson("/api/sessions").then(setSessions);

  useEffect(() => {
    Promise.all([fetchJson("/api/stocks").then(setStocks), refreshStrategies(), refreshSessions()])
      .then(() => setOnline(true))
      .catch(() => setOnline(false));
  }, []);

  const busy = sessions.some((s) => s.status === "queued" || s.status === "running");
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => refreshSessions().catch(() => {}), 1500);
    return () => clearInterval(t);
  }, [busy]);

  const run = async (symbol, keys) => {
    const meta = await fetchJson("/api/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol, strategies: keys }),
    });
    setSessions((ss) => [meta, ...ss]);
    return meta;
  };
  const addStock = async (ticker) => {
    const d = await fetchJson("/api/stocks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker }),
    });
    setStocks(d.stocks);
    return d;
  };
  return { online, stocks, strategies, loadErrors, sessions, run, addStock, refreshStrategies };
}

// Older results files predate bar_minutes and were always 1-minute data.
const barMinutes = (data) => data.bar_minutes ?? 1;

/** "2026-12-19T14:11:54+05:30" -> "19 Dec 2026, 14:11:54 IST" (shown in IST whatever the PC's zone). */
function fmtIst(iso) {
  if (!iso) return "";
  const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2}:\d{2})/);
  if (!m) return iso;
  const mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][+m[2] - 1];
  return `${+m[3]} ${mon} ${m[1]}, ${m[4]} IST`;
}

function Sidebar({ api, selected, onSelect, onStarted }) {
  const [symbol, setSymbol] = useState(null);
  const [picked, setPicked] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [ticker, setTicker] = useState("");
  const [fetching, setFetching] = useState(false);

  useEffect(() => {
    if (!symbol && api.stocks.length) setSymbol(api.stocks[0].symbol);
  }, [api.stocks, symbol]);
  useEffect(() => {
    if (picked === null && api.strategies.length) setPicked(new Set(api.strategies.map((s) => s.key)));
  }, [api.strategies, picked]);

  if (api.online === null) return <aside className="sidebar muted">Connecting…</aside>;
  if (!api.online)
    return (
      <aside className="sidebar">
        <h3>Run a backtest</h3>
        <p className="small muted">
          The backtest server isn't running, so this shows the bundled sample results. To run backtests from here,
          start the app with <code>start.bat</code> (Windows) or <code>python -m backtest.server</code>.
        </p>
      </aside>
    );

  const sel = picked ?? new Set();
  const toggle = (k) => {
    const n = new Set(sel);
    n.has(k) ? n.delete(k) : n.add(k);
    setPicked(n);
  };
  const start = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const keys = api.strategies.map((s) => s.key).filter((k) => sel.has(k));
      const meta = await api.run(symbol, keys);
      onStarted(meta.session_id);
    } catch (e) {
      setMsg({ error: true, text: e.message });
    } finally {
      setBusy(false);
    }
  };
  const add = async (e) => {
    e.preventDefault();
    if (!ticker.trim()) return;
    setFetching(true);
    setMsg({ text: `Downloading ${ticker.trim().toUpperCase()} from Yahoo Finance…` });
    try {
      const d = await api.addStock(ticker);
      setMsg({ text: d.log.join("\n") });
      setSymbol(ticker.trim().toUpperCase().split(".")[0]);
      setTicker("");
    } catch (err) {
      setMsg({ error: true, text: err.message });
    } finally {
      setFetching(false);
    }
  };

  return (
    <aside className="sidebar">
      <section>
        <h3>Stocks</h3>
        <div className="picklist" role="radiogroup" aria-label="Stock">
          {api.stocks.map((s) => (
            <label key={s.symbol} className={`pick ${symbol === s.symbol ? "on" : ""}`}>
              <input type="radio" name="stock" checked={symbol === s.symbol} onChange={() => setSymbol(s.symbol)} />
              <span>
                <strong>{s.symbol}</strong>
                <span className="small muted block">
                  {s.bar_minutes}-min bars · {s.start} to {s.end}
                </span>
              </span>
            </label>
          ))}
          {api.stocks.length === 0 && <p className="small muted">No stock data yet. Add one below.</p>}
        </div>
        <form className="addstock" onSubmit={add}>
          <input
            value={ticker}
            onChange={(e) => setTicker(e.target.value)}
            placeholder="Add NSE stock, e.g. HDFCBANK"
            aria-label="Add a stock by ticker"
            disabled={fetching}
          />
          <button type="submit" disabled={fetching || !ticker.trim()}>
            {fetching ? "…" : "Add"}
          </button>
        </form>
      </section>

      <section>
        <div className="row-between">
          <h3>Strategies</h3>
          <button className="linkbtn" onClick={() => setPicked(sel.size === api.strategies.length ? new Set() : new Set(api.strategies.map((s) => s.key)))}>
            {sel.size === api.strategies.length ? "Clear" : "Select all"}
          </button>
        </div>
        <div className="picklist">
          {api.strategies.map((s) => (
            <label key={s.key} className={`pick ${sel.has(s.key) ? "on" : ""}`} title={s.summary}>
              <input type="checkbox" checked={sel.has(s.key)} onChange={() => toggle(s.key)} />
              <span>
                {s.name}
                <span className="small muted block mono">{s.key}</span>
              </span>
            </label>
          ))}
        </div>
        {Object.entries(api.loadErrors).map(([f, err]) => (
          <p key={f} className="small error">
            {f} failed to load: {err}
          </p>
        ))}
        <button className="linkbtn small" onClick={() => api.refreshStrategies()}>
          Reload strategy list
        </button>
      </section>

      <button className="runbtn" disabled={busy || !symbol || sel.size === 0} onClick={start}>
        {busy ? "Starting…" : `Run backtest on ${symbol ?? "…"}`}
      </button>
      {msg && <p className={`small ${msg.error ? "error" : "muted"} pre`}>{msg.text}</p>}

      <section>
        <h3>Sessions</h3>
        <div className="sessions">
          {api.sessions.length === 0 && <p className="small muted">No runs yet.</p>}
          {api.sessions.map((s) => (
            <button
              key={s.session_id}
              className={`session ${selected === s.session_id ? "on" : ""}`}
              onClick={() => onSelect(s.session_id)}
            >
              <span className="row-between">
                <span className="mono small">{s.session_id}</span>
                <span className={`status ${s.status}`}>{s.status}</span>
              </span>
              <span className="small muted block">{fmtIst(s.created_at)}</span>
              <span className="small block">
                {s.symbol} · {s.strategies.length} {s.strategies.length === 1 ? "strategy" : "strategies"}
              </span>
            </button>
          ))}
        </div>
      </section>
    </aside>
  );
}

function Pending({ meta }) {
  if (!meta) return null;
  return (
    <div className="card">
      <h2>
        Session <span className="mono">{meta.session_id}</span>
      </h2>
      <p className="muted">
        {fmtIst(meta.created_at)} · {meta.symbol} · {meta.strategy_names.join(", ")}
      </p>
      {meta.status === "failed" ? (
        <p className="error">This run failed: {meta.error}</p>
      ) : (
        <p>{meta.status === "queued" ? "Waiting to start…" : "Running the backtest… this takes a few seconds per strategy."}</p>
      )}
    </div>
  );
}

function ResultsView({ data, meta }) {
  const [tab, setTab] = useState("overview");
  const [tf, setTf] = useState(data.primary_timeframe);
  const [mode, setMode] = useState(data.primary_mode);

  const tabs = [
    { key: "overview", label: "Overview" },
    { key: "trend", label: "Trend (H / W / M)" },
    ...data.strategies.map((s) => ({ key: s.key, label: s.name })),
  ];
  const strategy = data.strategies.find((s) => s.key === tab);

  return (
    <>
      <header className="header">
        <div>
          <h1>
            {data.symbol} · {data.exchange} scalping backtests
          </h1>
          <div className="muted small">
            {data.period.start} to {data.period.end} · {data.period.trading_days} trading days ·{" "}
            {data.period.bars.toLocaleString()} {barMinutes(data)}-minute bars · capital {inr(data.config.capital)} · risk{" "}
            {(data.config.risk_per_trade * 100).toFixed(1)}% per trade · NSE intraday charges + slippage included
          </div>
        </div>
        <div className="small session-tag">
          {meta ? (
            <>
              <div>
                Session <span className="mono">{meta.session_id}</span>
              </div>
              <div className="muted">{fmtIst(meta.created_at)}</div>
            </>
          ) : (
            <div className="muted">Bundled sample results</div>
          )}
        </div>
      </header>

      <nav className="tabs" role="tablist">
        {tabs.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab === t.key}
            className={`tab ${tab === t.key ? "active" : ""}`}
            onClick={() => setTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {tab !== "trend" && (
        <div className="controls">
          <div className="control">
            <span className="muted small">Entry chart</span>
            <Seg options={data.timeframes.map((t) => [t, `${t} min`])} value={tf} onChange={setTf} />
          </div>
          <div className="control">
            <span className="muted small">Trend filter</span>
            <Seg
              options={Object.keys(data.filter_modes).map((m) => [m, FILTER_SHORT[m]])}
              value={mode}
              onChange={setMode}
            />
          </div>
          <span className="muted small">{data.filter_modes[mode]}: a trade is taken only when these timeframes agree with its direction.</span>
        </div>
      )}

      {tab === "overview" && <Overview data={data} tf={tf} mode={mode} onOpen={setTab} />}
      {tab === "trend" && <Trend data={data} />}
      {strategy && <StrategyTab data={data} s={strategy} tf={tf} mode={mode} setMode={setMode} />}
    </>
  );
}

function Seg({ options, value, onChange }) {
  return (
    <div className="seg">
      {options.map(([k, label]) => (
        <button key={k} className={k === value ? "on" : ""} onClick={() => onChange(k)}>
          {label}
        </button>
      ))}
    </div>
  );
}

function Overview({ data, tf, mode, onOpen }) {
  const rows = data.strategies.map((s, i) => ({ s, i, run: s.runs[tf][mode], m: s.runs[tf][mode].metrics }));
  const best = [...rows].sort((a, b) => b.m.net_pnl - a.m.net_pnl)[0];
  const series = useMemo(
    () => rows.map((r) => ({ name: r.s.name, colorVar: seriesVar(r.i), data: r.run.equity })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [data, tf, mode]
  );
  const anyProfitable = rows.some((r) => r.m.net_pnl > 0);

  return (
    <>
      <div className="note">
        <strong>Read this first.</strong> {data.period.trading_days} trading days of {barMinutes(data)}-minute data is a small sample, so
        treat these numbers as a sanity check of the rules, not proof of an edge. Over the same window, buy-and-hold
        returned <strong>{pct(data.benchmark.buy_hold_return_pct)}</strong>.{" "}
        {anyProfitable
          ? `With these settings, ${best.s.name} did best.`
          : "With these settings no strategy made money after charges; the best result was " +
            `${best.s.name} (${inr(best.m.net_pnl)}).`}
      </div>

      <div className="card">
        <h2>Strategy comparison · {tf}-min entries · {data.filter_modes[mode]}</h2>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Strategy</th>
                <th>Trades</th>
                <th>Win rate</th>
                <th>Net P&amp;L</th>
                <th>Return</th>
                <th>Profit factor</th>
                <th>Avg R / trade</th>
                <th>Max drawdown</th>
                <th>Charges paid</th>
                <th>Avg hold</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ s, i, m }) => (
                <tr key={s.key} className={`clickable ${s.key === best.s.key ? "verdict-best" : ""}`} onClick={() => onOpen(s.key)}>
                  <td>
                    <i className="swatch" style={{ background: `var(${seriesVar(i)})` }} />
                    {s.name}
                  </td>
                  <td>{m.trades}</td>
                  <td>{m.trades ? `${m.win_rate}%` : "–"}</td>
                  <td>{inr(m.net_pnl)}</td>
                  <td>{pct(m.return_pct)}</td>
                  <td>{num(m.profit_factor)}</td>
                  <td>{num(m.expectancy_r)}</td>
                  <td>{m.max_drawdown_pct.toFixed(2)}%</td>
                  <td>{inr(m.total_costs)}</td>
                  <td>{m.trades ? `${m.avg_hold_min} min` : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted small" style={{ marginTop: 8 }}>
          Click a row to open that strategy's tab. Avg R is the average result in units of the risk taken per trade.
        </p>
      </div>

      <div className="card">
        <h2>Equity curves</h2>
        <EquityChart series={series} />
      </div>

      <div className="card">
        <h2>Does the trend filter help? Net P&amp;L by filter ({tf}-min entries)</h2>
        <table>
          <thead>
            <tr>
              <th>Strategy</th>
              {Object.keys(data.filter_modes).map((k) => (
                <th key={k}>{data.filter_modes[k]}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.strategies.map((s) => (
              <tr key={s.key}>
                <td>{s.name}</td>
                {Object.keys(data.filter_modes).map((k) => {
                  const m = s.runs[tf][k].metrics;
                  return (
                    <td key={k}>
                      {inr(m.net_pnl)} <span className="muted small">({m.trades} tr, {num(m.expectancy_r)}R)</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h2>Net P&amp;L by entry chart ({data.filter_modes[mode]})</h2>
        <table>
          <thead>
            <tr>
              <th>Strategy</th>
              {data.timeframes.map((t) => (
                <th key={t}>{t}-min</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.strategies.map((s) => (
              <tr key={s.key}>
                <td>{s.name}</td>
                {data.timeframes.map((t) => {
                  const m = s.runs[t][mode].metrics;
                  return (
                    <td key={t}>
                      {inr(m.net_pnl)} <span className="muted small">({m.trades} tr)</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <Assumptions data={data} />
    </>
  );
}

function Assumptions({ data }) {
  const c = data.config;
  return (
    <div className="card">
      <h2>How the backtest works</h2>
      <ul className="rules">
        <li>Signals are read on a bar's close and filled at the next bar's open, plus {(c.slippage_pct_per_side * 100).toFixed(3)}% slippage per side.</li>
        <li>Stops and targets are checked on every later bar's high and low; if both are hit in the same bar, the stop is assumed to fill first.</li>
        <li>One position at a time, at most {c.max_trades_per_day} trades a day, no entries after {c.last_entry}, everything squared off by {c.square_off} (intraday MIS).</li>
        <li>Each trade risks {(c.risk_per_trade * 100).toFixed(1)}% of equity on its stop, capped at {c.max_leverage}x intraday leverage.</li>
        <li>Charges: brokerage 0.03% capped at ₹{c.brokerage_cap} per order, STT 0.025% on sells, exchange fees, SEBI fee, stamp duty 0.003% on buys, and 18% GST.</li>
        <li>Hourly, weekly and monthly trends come from the 2-year hourly file. Weekly and monthly states only change after the week or month closes, so there is no look-ahead.</li>
      </ul>
    </div>
  );
}

function Trend({ data }) {
  const t = data.trend;
  return (
    <>
      <div className="note">
        The trend filter only allows longs when the chosen timeframes are UP and shorts when they are DOWN.{" "}
        {trendNote(t.days)}
      </div>
      <div className="card">
        <h2>Hourly trend (intraday filter)</h2>
        <p className="muted small">{t.rules.hourly}</p>
        <HourlyTrendChart rows={t.hourly} />
      </div>
      <div className="grid2">
        <div className="card">
          <h2>Weekly trend</h2>
          <p className="muted small">{t.rules.weekly}</p>
          <HtfChart rows={t.weekly} emaLabel="EMA 10" />
        </div>
        <div className="card">
          <h2>Monthly trend</h2>
          <p className="muted small">{t.rules.monthly}</p>
          <HtfChart rows={t.monthly} emaLabel="EMA 6" />
        </div>
      </div>
      <div className="card">
        <h2>Trend state each trading day</h2>
        <p className="muted small">{t.rules.timing}</p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Open</th>
                <th>Close</th>
                <th>Day change</th>
                <th>Hourly UP (share of day)</th>
                <th>Hourly DOWN (share of day)</th>
                <th className="left">Weekly</th>
                <th className="left">Monthly</th>
              </tr>
            </thead>
            <tbody>
              {t.days.map((d) => (
                <tr key={d.date}>
                  <td>{d.date}</td>
                  <td>{d.open.toFixed(2)}</td>
                  <td>{d.close.toFixed(2)}</td>
                  <td>{pct((d.close / d.open - 1) * 100)}</td>
                  <td>{d.hourly_up_pct}%</td>
                  <td>{d.hourly_down_pct}%</td>
                  <td className="left"><State v={d.weekly} /></td>
                  <td className="left"><State v={d.monthly} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

function trendNote(days) {
  const all = (k, v) => days.every((d) => d[k] === v);
  if (all("weekly", "UP") && all("monthly", "UP"))
    return "During this window the weekly and monthly trends were UP every day, so the H + W and H + W + M filters only allow long trades.";
  if (all("weekly", "DOWN") && all("monthly", "DOWN"))
    return "During this window the weekly and monthly trends were DOWN every day, so the H + W and H + W + M filters only allow short trades.";
  return "The weekly and monthly trends changed during this window; see the daily table below.";
}

const State = ({ v }) => <span className={`badge ${v.toLowerCase()}`}>{v}</span>;

function StrategyTab({ data, s, tf, mode, setMode }) {
  const run = s.runs[tf][mode];
  const m = run.metrics;
  const idx = data.strategies.indexOf(s);
  const [focus, setFocus] = useState(null);
  const chartCard = useRef(null);
  useEffect(() => setFocus(null), [s.key, tf, mode]);
  useEffect(() => {
    if (focus) chartCard.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [focus]);
  const candles = data.candles[tf];
  const equity = useMemo(
    () => [{ name: s.name, colorVar: seriesVar(idx), data: run.equity }],
    [s, idx, run]
  );
  const raw = s.runs[tf].raw_setups;

  return (
    <>
      <div className="card">
        <h2>{s.name}</h2>
        <p>{s.summary}</p>
        <ul className="rules">
          {s.rules.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
        <p className="muted small" style={{ marginTop: 8 }}>
          On {tf}-min bars the rules produced {raw.long} long and {raw.short} short setups before the trend filter;{" "}
          {m.trades} became trades with the {data.filter_modes[mode].toLowerCase()} filter.
        </p>
      </div>

      <div className="kpis">
        <Kpi label="Net P&L" value={inr(m.net_pnl)} sub={pct(m.return_pct) + " on capital"} />
        <Kpi label="Trades" value={m.trades} sub={`${m.longs} long · ${m.shorts} short`} />
        <Kpi label="Win rate" value={m.trades ? `${m.win_rate}%` : "–"} sub={`max ${m.max_consec_losses} losses in a row`} />
        <Kpi label="Profit factor" value={num(m.profit_factor)} sub={`avg ${num(m.expectancy_r)}R per trade`} />
        <Kpi label="Max drawdown" value={`${m.max_drawdown_pct.toFixed(2)}%`} sub={`Sharpe ${num(m.sharpe)} (annualised)`} />
        <Kpi label="Avg win" value={inr(m.avg_win)} sub={`avg loss ${inr(m.avg_loss)}`} />
        <Kpi label="Charges paid" value={inr(m.total_costs)} sub={`${m.trades ? inr(m.total_costs / m.trades) : "–"} per trade`} />
      </div>

      <div className="card" ref={chartCard}>
        <h2>Price chart with trades · {tf}-min</h2>
        <PriceChart candles={candles} trades={run.trades} focus={focus} />
        {focus && (
          <button className="tab" style={{ paddingLeft: 0 }} onClick={() => setFocus(null)}>
            ← Show whole period
          </button>
        )}
      </div>

      <div className="grid2">
        <div className="card">
          <h2>Equity curve</h2>
          <EquityChart series={equity} height={240} />
        </div>
        <div className="card">
          <h2>Daily P&amp;L</h2>
          <DailyPnlChart daily={run.daily} height={240} />
        </div>
      </div>

      <div className="card">
        <h2>Same strategy under each trend filter ({tf}-min)</h2>
        <table>
          <thead>
            <tr>
              <th>Trend filter</th>
              <th>Trades</th>
              <th>Win rate</th>
              <th>Net P&amp;L</th>
              <th>Profit factor</th>
              <th>Avg R</th>
              <th>Max drawdown</th>
            </tr>
          </thead>
          <tbody>
            {Object.keys(data.filter_modes).map((k) => {
              const x = s.runs[tf][k].metrics;
              return (
                <tr key={k} className={`clickable ${k === mode ? "selected" : ""}`} onClick={() => setMode(k)}>
                  <td>{data.filter_modes[k]}</td>
                  <td>{x.trades}</td>
                  <td>{x.trades ? `${x.win_rate}%` : "–"}</td>
                  <td>{inr(x.net_pnl)}</td>
                  <td>{num(x.profit_factor)}</td>
                  <td>{num(x.expectancy_r)}</td>
                  <td>{x.max_drawdown_pct.toFixed(2)}%</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h2>Trades ({run.trades.length})</h2>
        {run.trades.length === 0 ? (
          <p className="muted">No trades with these settings.</p>
        ) : (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th className="left">Side</th>
                  <th>Entry time</th>
                  <th>Entry</th>
                  <th>Stop</th>
                  <th>Target</th>
                  <th>Exit time</th>
                  <th>Exit</th>
                  <th className="left">Exit reason</th>
                  <th>Qty</th>
                  <th>P&amp;L</th>
                  <th>R</th>
                  <th className="left">Trend H / W / M</th>
                </tr>
              </thead>
              <tbody>
                {run.trades.map((t, i) => (
                  <tr
                    key={i}
                    className={`clickable ${focus === t ? "selected" : ""}`}
                    onClick={() => setFocus(t)}
                    title="Show this trade on the chart"
                  >
                    <td>{i + 1}</td>
                    <td className="left">{t.side}</td>
                    <td>{t.entry_time}</td>
                    <td>{t.entry_price.toFixed(2)}</td>
                    <td>{t.stop.toFixed(2)}</td>
                    <td>{t.target.toFixed(2)}</td>
                    <td>{t.exit_time.slice(11)}</td>
                    <td>{t.exit_price.toFixed(2)}</td>
                    <td className="left">{t.exit_reason}</td>
                    <td>{t.qty.toLocaleString("en-IN")}</td>
                    <td>
                      <span className={`badge ${t.pnl >= 0 ? "win" : "loss"}`}>{inr(t.pnl)}</span>
                    </td>
                    <td>{t.r.toFixed(2)}</td>
                    <td className="left">{["h", "w", "m"].map((k) => arrow(t.trend[k])).join(" ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <div className="card">
        <h3>Parameters</h3>
        <p className="muted small">
          {Object.entries(s.params)
            .map(([k, v]) => `${k} = ${v}`)
            .join(" · ")}
        </p>
      </div>
    </>
  );
}

const arrow = (v) => (v > 0 ? "▲" : v < 0 ? "▼" : "●");

function Kpi({ label, value, sub }) {
  return (
    <div className="kpi">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  );
}
