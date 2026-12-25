const $ = (id) => document.getElementById(id);
const repo = "https://alitrack.github.io/stocks-parquet-demo/";
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
const number = (x) => x.toLocaleString("en-US");
const size = (x) =>
  x >= 1048576
    ? (x / 1048576).toFixed(2) + " MiB"
    : (x / 1024).toFixed(1) + " KiB";
function highlight(el, s) {
  el.innerHTML = s
    .split(/('[^']*'|\b\w+\b)/g)
    .map((w) => {
      const tag =
        /^(SELECT|AS|GROUP|BY|LIMIT|HAVING|ON|AND|ORDER|WHERE|WITH|FROM|JOIN|INNER|DESC|ASC|OVER|PARTITION|LEFT|UNION|ALL|FILTER|CREATE|VIEW|OR|REPLACE|DATE|BETWEEN|import|print)$/i.test(
          w,
        )
          ? "b"
          : /^['0-9]/.test(w)
            ? "i"
            : /^(count|year|max|min|avg|round|sum|read_parquet|lag|date_trunc|date_part|quantile_cont|cast)$/i.test(
                  w,
                )
              ? "em"
              : "";
      return tag ? `<${tag}>${esc(w)}</${tag}>` : esc(w);
    })
    .join("");
}
function theme(dark) {
  document.body.classList.toggle("dark", dark);
  $("theme").textContent = dark ? "light" : "dark";
}
try {
  theme(localStorage.stocksTheme === "dark");
} catch {}
$("theme").onclick = () => {
  theme(!document.body.classList.contains("dark"));
  try {
    localStorage.stocksTheme = document.body.classList.contains("dark")
      ? "dark"
      : "light";
  } catch {}
};
async function copy(btn, text) {
  const old = btn.textContent;
  try {
    await navigator.clipboard.writeText(text);
    btn.textContent = "copied";
  } catch {
    btn.textContent = "请手动复制";
  }
  setTimeout(() => (btn.textContent = old), 1700);
}
const sql = `SELECT date, price FROM read_parquet('${repo}data/daily_I.parquet')\nWHERE symbol = 'IBM' ORDER BY date LIMIT 10;`;
function snippet(py) {
  highlight(
    $("snippet"),
    py ? `import duckdb\nprint(duckdb.sql("""${sql}""").fetchall())` : sql,
  );
  for (const id of ["cli", "python"])
    $(id).setAttribute("aria-pressed", String((id === "python") === py));
}
$("cli").onclick = () => snippet(false);
$("python").onclick = () => snippet(true);
snippet(false);
$("copy").onclick = () => copy($("copy"), $("snippet").textContent);
const statusEl = $("engineStatus"),
  SMALL = ["stocks_symbols", "stocks_listings", "stocks_intraday_symbols"];
const loaded = { daily: new Set(), intraday: new Set() };
let db, conn, ready, STATS;
try {
  const response = await fetch("stats.json", { cache: "no-cache" });
  if (!response.ok) throw Error(response.status);
  STATS = await response.json();
  if (STATS.parquet_version !== 2) throw Error("版本不一致，请刷新页面");
} catch (e) {
  $("summary").textContent = "目录加载失败 · " + e.message;
  throw e;
}
const files = STATS.files;
async function boot() {
  const duckdb = await import("./vendor/duckdb-wasm.esm.js");
  const t0 = performance.now();
  const worker = await duckdb.createWorker(
    new URL("./vendor/duckdb-browser-eh.worker.js", location.href).href,
  );
  statusEl.textContent = "实例化引擎…";
  db = new duckdb.AsyncDuckDB(new duckdb.ConsoleLogger(), worker);
  await db.instantiate(new URL("./vendor/duckdb-eh.wasm", location.href).href);
  await db.open({ allowUnsignedExtensions: true });
  conn = await db.connect();

  // parquet extension: self-hosted, same-origin
  try {
    const repo = new URL("extensions", location.href).href;
    await conn.query(`SET custom_extension_repository='${repo}'`);
    await conn.query(`SET autoinstall_extension_repository=true`);
    await conn.query("FORCE INSTALL parquet");
    await conn.query("LOAD parquet");
  } catch (e) {
    console.warn("parquet ext install failed", e);
    statusEl.textContent = "parquet 扩展加载失败：" + e;
    throw e;
  }

  for (const s of SMALL) {
    await db.registerFileBuffer(
      s + ".parquet",
      await fetchBuf("data/" + s + ".parquet"),
    );
    await conn.query(
      `CREATE VIEW ${s} AS SELECT * FROM read_parquet('${s}.parquet')`,
    );
  }
  const bootMs = Math.round(performance.now() - t0);
  statusEl.textContent = `已就绪 · ${bootMs} ms 启动 · 已缓存`;
  updateMeta();
}
async function start() {
  if (!ready) {
    statusEl.textContent = "正在加载 DuckDB…";
    ready = boot().catch((e) => {
      ready = null;
      statusEl.textContent = "引擎加载失败，点击运行重试";
      throw e;
    });
  }
  await ready;
}
async function fetchBuf(p) {
  const r = await fetch(p);
  if (!r.ok) throw new Error(`fetch ${p} -> HTTP ${r.status}`);
  return new Uint8Array(await r.arrayBuffer());
}
// ---------- file resolution ----------
function chunkOf(ch) {
  return ch <= "G" ? "A_to_G" : ch <= "P" ? "H_to_P" : "Q_to_Z";
}

function filesFor(card, params) {
  const dailyAll = Object.keys(STATS.files)
    .filter((k) => k.startsWith("daily_"))
    .sort();
  const intraAll = Object.keys(STATS.files)
    .filter((k) => k.startsWith("intraday_"))
    .sort();
  switch (card.files) {
    case "none":
      return [];
    case "daily_all":
      return dailyAll;
    case "intraday_all":
      return intraAll;
    case "both_all":
      return dailyAll.concat(intraAll);
    case "daily_sym": {
      const s = (params.symbol || "").toUpperCase();
      return s ? ["daily_" + s[0]] : [];
    }
    case "intraday_symdate": {
      const s = (params.symbol || "").toUpperCase();
      const d = params.date || "";
      if (!s || !/^\d{4}-\d{2}-\d{2}$/.test(d)) return [];
      return ["intraday_" + d.slice(0, 4) + "_" + chunkOf(s[0])];
    }
  }
  return [];
}

function estimateFor(card, params) {
  const raw = filesFor(card, params);
  const names = raw.filter((n) => STATS.files[n]);
  const missing = raw.filter((n) => !STATS.files[n]);
  if (missing.length) {
    return {
      text: `⚠ 无对应数据文件：${missing.join(", ")}（该 symbol/年份组合可能无数据）`,
      names: [],
      need: [],
      bytes: 0,
      missing,
    };
  }
  if (!names.length)
    return {
      text: "仅用启动时加载的小表",
      names,
      need: [],
      bytes: 0,
      missing: [],
    };
  let bytes = 0,
    rows = 0,
    rgs = 0,
    hit = 0;
  for (const n of names) {
    const m = STATS.files[n];
    bytes += m.bytes;
    rows += m.rows;
    rgs += m.row_groups.length;
    for (const g of m.row_groups) {
      hit += g.rows;
    } // full-file rows by default
  }
  let extra = "";
  if (
    (card.files === "daily_sym" || card.files === "intraday_symdate") &&
    names.length === 1
  ) {
    const s = (params.symbol || "").toUpperCase();
    const m = STATS.files[names[0]];
    const hitRgs = m.row_groups.filter((g) => s >= g.sym_min && s <= g.sym_max);
    if (hitRgs.length) {
      extra = `；候选行组：${s} 落在 ${hitRgs.length}/${m.row_groups.length} 个行组（约 ${hitRgs.reduce((a, g) => a + g.rows, 0).toLocaleString()} 行命中区间）`;
    }
  }
  const mb = (bytes / 1e6).toFixed(1);
  const need = names.filter(
    (n) => !loaded[n.startsWith("daily_") ? "daily" : "intraday"].has(n),
  );
  return {
    text:
      `涉及 ${names.length} 个文件 / ${mb} MB / 覆盖 ${rows.toLocaleString()} 行（${rgs} 行组）` +
      (need.length
        ? `，其中 ${need.length} 个待下载`
        : "，全部已在内存（零网络）") +
      extra,
    names,
    need,
    bytes,
    missing: [],
  };
}

// ---------- fetch + view rebuild ----------
async function ensureFiles(names, onProgress) {
  const want = names.filter(
    (n) => !loaded[n.startsWith("daily_") ? "daily" : "intraday"].has(n),
  );
  // Phase 1: fetch ALL missing buffers first — all-or-nothing. A fetch failure
  // throws before anything is registered, so `loaded` and the views never hold
  // a half-loaded file set (duckdb-wasm 1.32.0 has no unregisterFileBuffer).
  const bufs = [];
  for (let i = 0; i < want.length; i++) {
    const n = want[i];
    onProgress && onProgress(i + 1, want.length, n);
    let buf;
    try {
      buf = await fetchBuf("data/" + n + ".parquet");
    } catch (e) {
      throw new Error(
        `数据文件不存在或下载失败: ${n}.parquet → ${e.message}（该 symbol/年份组合可能无数据）`,
      );
    }
    bufs.push([n, buf]);
  }
  // Phase 2: register + mark loaded

  for (const [n, buf] of bufs) {
    const t = n.startsWith("daily_") ? "daily" : "intraday";
    await db.registerFileBuffer(n + ".parquet", buf);
    loaded[t].add(n);
  }
  const daily = names.filter((x) => x.startsWith("daily_"));
  if (daily.length) await rebuildView("stocks_daily", daily);
  const intra = names.filter((x) => x.startsWith("intraday_"));
  if (intra.length) await rebuildView("stocks_intraday", intra);
  updateMeta();
}

async function rebuildView(view, names) {
  if (!names.length) return;
  const list = names.map((n) => `'${n}.parquet'`).join(", ");
  await conn.query(
    `CREATE OR REPLACE VIEW ${view} AS SELECT * FROM read_parquet([${list}])`,
  );
}

function updateMeta() {
  let bytes = 0,
    n = 0;
  for (const t of ["daily", "intraday"]) {
    for (const k of loaded[t]) {
      bytes += STATS.files[k].bytes;
      n++;
    }
  }
  for (const s of SMALL) {
    bytes += STATS.files[s].bytes;
    n++;
  }
  document.getElementById("mCached").textContent =
    (bytes / 1e6).toFixed(1) + " MB / " + n + " 文件";
}

const tableNames = [
  "stocks_daily",
  "stocks_intraday",
  "stocks_intraday_symbols",
  "stocks_listings",
  "stocks_symbols",
];
const tables = tableNames.map((name, i) => {
  const keys = Object.keys(files)
    .filter((k) =>
      i === 0
        ? k.startsWith("daily_")
        : i === 1
          ? k.startsWith("intraday_")
          : k === name,
    )
    .sort();
  const sum = (k) => keys.reduce((n, key) => n + files[key][k], 0);
  return {
    name,
    keys,
    rows: sum("rows"),
    bytes: sum("bytes"),
    raw: sum("raw"),
    parts: keys.length,
  };
});
const sum = (k) => tables.reduce((n, t) => n + t[k], 0);
$("summary").textContent =
  `5 tables · ${number(sum("rows"))} rows · ${size(sum("bytes"))} compressed · ${sum("parts")} files · Parquet V2 / Zstd 9`;
const labels = {
  rows: "ROWS",
  bytes: "SIZE",
  raw: "UNCOMPRESSED",
  parts: "FILES",
};
let order = "",
  dir = -1,
  queue = Promise.resolve();
const refresh = [];
function task(btn, el, fn) {
  btn.disabled = true;
  el.textContent = "等待执行…";
  queue = queue.then(async () => {
    try {
      el.textContent = "正在启动…";
      await start();
      await fn();
    } catch (e) {
      el.textContent = "执行失败 · " + e.message + " · 请重试";
    } finally {
      btn.disabled = false;
      refresh.forEach((f) => f());
    }
  });
}
function catalog() {
  const list = order
    ? [...tables].sort((a, b) => dir * (a[order] - b[order]))
    : tables;
  $("catalog").innerHTML = `<table><thead><tr><th>TABLE</th>${Object.entries(
    labels,
  )
    .map(
      ([k, l]) =>
        `<th><button data-sort="${k}">${l} ${order === k && dir === 1 ? "▲" : "▼"}</button></th>`,
    )
    .join("")}</tr></thead><tbody>${list
    .map(
      (t) =>
        `<tr><td><div class="line"><code>${t.name}</code><span class="right"><button data-view="${t.name}">view</button> <button data-download="${t.name}">download</button></span></div></td>${Object.keys(
          labels,
        )
          .map(
            (k) =>
              `<td data-k="${labels[k]}" style="--w:${(100 * t[k]) / Math.max(...tables.map((v) => v[k]))}%">${k === "rows" || k === "parts" ? number(t[k]) : size(t[k])}</td>`,
          )
          .join("")}</tr>`,
    )
    .join("")}</tbody></table>`;
}
catalog();
const panel = $("panel");
$("catalog").onclick = (e) => {
  const { sort, view, download } = e.target.dataset;
  if (sort) {
    dir = order === sort ? -dir : -1;
    order = sort;
    catalog();
    return;
  }
  const t = tables.find((t) => t.name === (view || download));
  if (!t) return;
  panel.hidden = false;
  panel.innerHTML = `<div class="line"><b>${t.name}</b><button class="right">关闭 ×</button></div>`;
  panel.querySelector("button").onclick = () => (panel.hidden = true);
  if (download) {
    panel.insertAdjacentHTML(
      "beforeend",
      `<p>选择分片 · ${t.parts} 个 Parquet 文件</p><div class="links">${t.keys.map((k) => `<a href="${files[k].path}" download>${k} ↓ ${size(files[k].bytes)}</a>`).join("")}</div>`,
    );
  } else {
    panel.insertAdjacentHTML(
      "beforeend",
      `<label>样本分片 <select>${t.keys.map((k) => `<option>${k}</option>`).join("")}</select></label> <button class="preview">查看前 20 行</button><div class="result"></div>`,
    );
    const sel = panel.querySelector("select"),
      btn = panel.querySelector(".preview"),
      res = panel.querySelector(".result");
    btn.onclick = () => {
      const k = sel.value;
      sel.disabled = true;
      task(btn, res, async () => {
        try {
          if (!SMALL.includes(k)) await ensureFiles([k]);
          const table = await conn.query(
            `SELECT * FROM read_parquet('${k}.parquet') LIMIT 20`,
          );
          result(res, k, table, "分片样本");
        } finally {
          sel.disabled = false;
        }
      });
      queue.finally(() => (sel.disabled = false));
    };
    sel.onchange = () => btn.click();
    btn.click();
  }
  panel.scrollIntoView({ block: "nearest" });
};
const descriptions = [
  "日线 · 每只股票每天的价格、成交量和开低高价",
  "日内报价 · 时间、价格、累计成交量与买卖报价",
  "按年记录的股票代码和报价次数",
  "股票代码、公司名与挂牌市场",
  "日线股票代码与公司名",
];
$("schema").innerHTML = tables
  .map(
    (t, i) =>
      `<details><summary>${t.name} · ${descriptions[i]}</summary><pre>${files[t.keys[0]].columns.map(([n, type]) => n.padEnd(24) + type).join("\n")}</pre></details>`,
  )
  .join("");
function result(el, id, table, info) {
  const cols = table.schema.fields,
    vecs = cols.map((f, i) => table.getChildAt(i));
  const data = Array.from({ length: table.numRows }, (_, i) =>
    cols.map((f, j) => {
      const v = vecs[j].get(i);
      if (v == null) return "";
      if (/Timestamp|Date/.test(String(f.type)))
        return new Date(Number(v))
          .toISOString()
          .slice(0, /Timestamp/.test(String(f.type)) ? 19 : 10)
          .replace("T", " ");
      return String(v);
    }),
  );
  const heads = cols.map((f) => f.name);
  el.innerHTML = `<div class="line rt">${esc(info)} · 返回 ${number(data.length)} 行 ${data.length > 100 ? " · 预览前 100 行" : ""}<button class="right">CSV ↓</button></div>`;
  el.querySelector("button").onclick = () => {
    const csv = [heads, ...data]
      .map((row) =>
        row.map((x) => '"' + x.replaceAll('"', '""') + '"').join(","),
      )
      .join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }),
    );
    a.download = id + ".csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  };
  if (data.length > 1 && ["q01", "q07", "a2", "q06"].includes(id)) {
    const j = id === "a2" ? 2 : 1,
      ys = data.map((r) => Number(r[j])),
      hi = Math.max(...ys),
      lo = Math.min(0, ...ys),
      x = (i) => 60 + (880 * i) / (ys.length - 1),
      y = (v) => 175 - (150 * (v - lo)) / (hi - lo || 1);
    el.insertAdjacentHTML(
      "beforeend",
      `<svg class="plot" role="img" aria-label="${heads[j]}" viewBox="0 0 1000 215"><path d="M60 24V175H940" stroke="currentColor" fill="none"/><polyline points="${ys.map((v, i) => x(i) + "," + y(v)).join(" ")}" stroke="var(--link)" fill="none" stroke-width="2"/><g fill="currentColor"><text x="62" y="16">${heads[j]} · max ${hi}</text><text x="60" y="200">${esc(data[0][0])}</text><text text-anchor="end" x="940" y="200">${esc(data.at(-1)[0])}</text></g></svg>`,
    );
  }
  el.insertAdjacentHTML(
    "beforeend",
    `<div class="scroll"><table><thead><tr>${heads.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${data
      .slice(0, 100)
      .map((r) => `<tr>${r.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`)
      .join("")}</tbody></table></div>`,
  );
}
const times = [
  [3.0, 11.0],
  [28.8, 79.0],
  [7.9, 22.0],
  [2.9, 13.0],
  [1.1, 13.0],
  [1.7, 10.0],
  [33.1, 34.0],
  [1.3, 12.0],
  [19.9, 52.0],
  [11.2, 29.0],
  [27.8, 65.0],
  [11.8, 44.0],
  [20.8, 33.0],
  [36.7, 2579.0],
];
highlight(
  $("alt"),
  "SELECT i.symbol,round(i.ap,3) AS avg_quote,round(d.ap,3) AS avg_daily,i.n*d.n AS quotes\nFROM (SELECT symbol,avg(price) ap,count(*) n FROM stocks_intraday GROUP BY symbol) i\nINNER JOIN (SELECT symbol,avg(price) ap,count(*) n FROM stocks_daily GROUP BY symbol) d ON i.symbol=d.symbol\nORDER BY quotes DESC LIMIT 20",
);
const questions = [
  [
    "当年买一股 IBM 要多少钱？",
    "1970 年 1 月 2 日的记录是 364.75 美元。按周一分组，第一行会落到 1969 年 12 月 29 日。试试把 IBM 换成 INTC。",
  ],
  [
    "哪些股票留下了五千条以上的日线？",
    "按记录数排列，附上当时的公司名。第一条记录只能说明数据从哪天开始覆盖。",
  ],
  [
    "1987 年 10 月 19 日，哪些股票跌得最狠？",
    "逐只比较黑色星期一与上一个有记录交易日的收盘价，过滤前收盘价不超过 1 美元的股票。",
  ],
  [
    "各个挂牌市场组合有多少只股票？",
    "把同一代码的挂牌市场排成一组，再数每种组合有多少只股票。",
  ],
  [
    "一天之内，成交量怎样变化？",
    "用前后两次累计成交量的差估算区间成交量。第一条缺少前值。可选 2008–2011 年。",
  ],
  [
    "一年收到的报价有多少？",
    "看均值与中位数的距离，再数一年不足 100 条报价的公司。",
  ],
  [
    "一天里，哪个小时报价最密集？",
    "按源文件时间分小时计数，一条报价不一定对应一笔成交。",
  ],
  [
    "原始目录和文件里的报价数相符吗？",
    "比较年度清单承诺的报价数与实际日内行数，并查看两种行情的日期范围。",
  ],
  [
    "哪些股票的日线最完整？",
    "按日线条数取前 100 名，一起看均价、最高价和累计成交量。",
  ],
  [
    "各年的日线记录数和均价如何变化？",
    "按记录等权计算。股票构成与拆股都会影响均价。",
  ],
  ["哪些代码的日内报价最多？", "按报价条数取前 100 名，比较均价和最高报价。"],
  [
    "高于一美分的报价有多少？",
    "同时展示原始 volume 字段的和。累计值直接相加会重复计算，不能当成总成交量。",
  ],
  ["买卖报价之间相差多少？", "只对买价、卖价均为正的记录计算平均价差。"],
  [
    "同一代码的日线和日内报价能配成多少对？",
    "关联压力测试。仅按代码连接，忽略日期，取配对最多的 20 个代码。建议用桌面浏览器运行。",
  ],
];
for (const [i, q] of window.QUERIES.entries()) {
  const el = document.createElement("section");
  el.id = q.id;
  const [title, note] = questions[i];
  el.innerHTML = `<div class="band"><div class="line"><b>${title}</b> <a href="#${q.id}">#${i + 1}</a><span class="right"><button class="copy">copy</button> <button class="run">run</button></span></div><div class="note">${note}</div><div class="line params">${Object.entries(
    q.params,
  )
    .map(
      ([k, p]) =>
        `<label>${k} <input name="${k}" value="${p.default}" spellcheck="false"></label>`,
    )
    .join(
      "",
    )}<span class="est"></span></div></div><pre></pre><div class="result" role="status"></div>`;
  $("cards").append(el);
  const inputs = [...el.querySelectorAll("input")],
    btn = el.querySelector(".run"),
    box = el.querySelector(".result"),
    copyBtn = el.querySelector(".copy");
  function update() {
    let query = q.sql,
      valid = true,
      original = true;
    const params = {};
    for (const inp of inputs) {
      const k = inp.name,
        v = inp.value.trim().toUpperCase(),
        spec = q.params[k];
      params[k] = v;
      const ok = new RegExp("^(?:" + spec.pattern + ")$").test(v);
      valid &&= ok;
      original &&= spec.default === v;
      inp.classList.toggle("bad", !ok);
      query = query.replaceAll(
        `@@${k}@@`,
        () => `'${v.replaceAll("'", "''")}'`,
      );
    }
    const est = estimateFor(q, params);
    const needed = est.need.reduce((n, k) => n + files[k].bytes, 0);
    el.querySelector(".est").textContent = valid
      ? est.text
      : "请检查代码或日期格式";
    highlight(el.querySelector("pre"), query + ";");
    copyBtn.onclick = () => copy(copyBtn, query + ";");
    return { est, query, valid, original, needed };
  }
  inputs.forEach(
    (inp) =>
      (inp.oninput = () => {
        box.replaceChildren();
        update();
      }),
  );
  refresh.push(update);
  update();
  btn.onclick = () => {
    const { est, query, valid, original, needed } = update();
    if (!valid || est.missing.length) {
      box.textContent = "请检查输入和可用分片";
      return;
    }
    if (
      est.bytes > 300e6 &&
      !confirm(
        `涉及 ${size(est.bytes)} 数据，需再加载 ${size(needed)}，运行时还需要额外内存。继续？`,
      )
    )
      return;
    inputs.forEach((i) => (i.disabled = true));
    task(btn, box, async () => {
      const t = performance.now();
      await ensureFiles(
        est.names,
        (i, n) => (box.textContent = `加载分片 ${i}/${n} …`),
      );
      const start = performance.now();
      const table = await conn.query(query);
      const end = performance.now();
      const check = original
        ? table.numRows === q.expectRows
          ? "行数与基准一致"
          : `行数不符，预期 ${q.expectRows}`
        : "自选参数";
      result(
        box,
        q.id,
        table,
        `${check} · 文件与视图 ${(start - t).toFixed(1)} ms · SQL ${(end - start).toFixed(1)} ms`,
      );
    });
    queue.finally(() => inputs.forEach((i) => (i.disabled = false)));
  };
  $("timings").insertAdjacentHTML(
    "beforeend",
    `<tr><td><a href="#${q.id}">${q.id} · ${title}</a></td><td>${times[i][0]} ms</td><td>${number(times[i][1])} ms</td></tr>`,
  );
}
if (location.hash) $(location.hash.slice(1))?.scrollIntoView();
