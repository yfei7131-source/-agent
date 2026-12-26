import { useState as state, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  CircuitBoard,
  PanelRight,
  Menu,
  Plus,
  FileUp,
  Search,
  Settings2,
  ArrowUp,
  Square,
  MessageCircle,
  Paperclip,
  Download,
  Files,
  SunMoon,
  ChevronRight,
  Database,
  History,
  X,
} from "lucide-react";
import "./style.css";
import { Models } from "./Models";
import { Studio15 } from "./Studio15";
import { R6 } from "./R6";
type Obj = Record<string, any>;
const rules: Record<string, string> = {
  width: "铜线宽",
  spacing: "异网间距",
  edge: "板边距离",
  drill: "钻孔孔径",
  ring: "孔环",
  mask: "阻焊桥",
  assembly: "装配间距",
  fid: "基准点净空",
  shift: "开口偏移",
  bridge: "开口间桥",
  areaRatio: "开口面积比",
  aspect: "宽厚比",
  volume: "理论体积",
  coverage: "覆盖率",
  extra: "多开",
  missing: "漏开",
};
const versions = ["A 基准", "B 缺陷", "C 整改", "D 再回归"];
function show(v: any): string {
  return typeof v === "number"
    ? String(+v.toFixed(6))
    : v == null
      ? "待核"
      : typeof v === "object"
        ? JSON.stringify(v, null, 2)
        : String(v);
}
async function api(path: string, data?: any, method?: string) {
  const r = await fetch("/api/" + path, {
    method: method ?? (data ? "POST" : "GET"),
    headers: {
      "X-MFG": "local",
      ...(data instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
    },
    body: data instanceof FormData ? data : JSON.stringify(data),
  });
  if (!r.ok)
    throw Error(
      String(
        (await r.json().catch(() => ({}))).detail ?? "请求失败 " + r.status,
      ),
    );
  return r.json();
}
function Board({ r, focus }: { r: Obj; focus: Obj }) {
  const [side, sideTo] = state("全部");
  const [layer, setLayer] = state("原生");
  if (!r.bounds) return <p>无可定位几何</p>;
  const [x, y, u, v] = r.bounds;
  const xy = focus?.xy;
  const objs = (Object.values(r.objects) as Obj[]).filter(
    (o) =>
      (side === "全部" || (o.side ?? o.id[0]) === side || o.side === "*") &&
      (layer === "原生" ? o.side : o.id.slice(1).startsWith(layer)),
  );
  return (
    <div className="plot">
      <div className="row justify-between">
        <div className="row">
          {["全部", "F", "B"].map((s, i) => (
            <button
              key={s}
              className={side === s ? "active" : ""}
              onClick={() => sideTo(s)}
            >
              {["双面", "正面", "背面"][i]}
            </button>
          ))}
        </div>
        <select
          aria-label="图层"
          value={layer}
          onChange={(e) => setLayer(e.target.value)}
        >
          {["原生", "Cu", "Mask", "Paste", "Foil"].map((k) => (
            <option key={k}>{k}</option>
          ))}
        </select>
      </div>
      <svg
        role="img"
        aria-label="板图"
        viewBox={[x - 3, y - 2, u - x + 6, v - y + 4].join(" ")}
      >
        <rect
          x={x}
          y={y}
          width={u - x}
          height={v - y}
          fill="#233232"
          stroke="#81938e"
          strokeWidth=".14"
        />
        {objs.map((o) => {
          const [a, b] = o.xy;
          const color =
            o.side === "B" || (!o.side && o.id[0] === "B")
              ? "#91b7e0"
              : "#ecc38d";
          return (
            <g key={o.id}>
              <title>{o.id + " · " + o.xy.map(show).join(", ")}</title>
              {o.end ? (
                <line
                  x1={a}
                  y1={b}
                  x2={o.end[0]}
                  y2={o.end[1]}
                  stroke={color}
                  strokeLinecap="round"
                  strokeWidth={o.w}
                />
              ) : o.shape === "circle" ? (
                <>
                  <circle cx={a} cy={b} r={o.w / 2} fill={color} />
                  {o.hole && (
                    <circle cx={a} cy={b} r={o.hole / 2} fill="#233232" />
                  )}
                </>
              ) : (
                <rect
                  x={a - o.w / 2}
                  y={b - o.h / 2}
                  width={o.w}
                  height={o.h}
                  stroke={color}
                  strokeWidth=".06"
                  fill={o.side && !o.ref ? "none" : color}
                />
              )}
              {o.side && !o.ref && !o.end && (
                <text
                  x={a}
                  y={b - 1.45}
                  textAnchor="middle"
                  fill="white"
                  fontSize=".95"
                >
                  {o.id}
                </text>
              )}
            </g>
          );
        })}
        {xy && (
          <g
            data-testid="marker"
            transform={"translate(" + xy.join(" ") + ")"}
            stroke="#ff7655"
            fill="none"
            strokeWidth=".16"
          >
            <circle r="1.5" />
            <path d="M-2.2 0H-.6 M.6 0H2.2 M0 -2.2V-.6 M0 .6V2.2" />
          </g>
        )}
      </svg>
      <div className="row justify-between">
        <span>
          ● F　<span className="text-blue-300">● B</span>
        </span>
        <span>
          {xy ? "X " + show(xy[0]) + "　Y " + show(xy[1]) : "板坐标"} mm
        </span>
      </div>
    </div>
  );
}
function Workbench({
  p,
  projects,
  config,
}: {
  p: string;
  projects: Obj[];
  config: Obj;
}) {
  const [data, set] = state<Obj>({ chats: [], reviews: [], docs: [] });
  const [tab, tabTo] = state(
      location.hash === "#agent"
        ? "自主工程"
        : location.hash === "#assistant"
          ? "原板复验"
          : "板级评审",
    ),
    [right, rightTo] = state(innerWidth > 1060),
    [left, leftTo] = state(false),
    [r, result] = state<Obj>(),
    [rid, setRid] = state(""),
    [filter, filterTo] = state(""),
    [selected, select] = state(""),
    [q, setQ] = state(""),
    [error, fail] = state(""),
    [busy, working] = state(""),
    [detail, inspect] = state<Obj>(),
    [search, find] = state(""),
    [hits, found] = state<Obj[]>([]),
    [chat, chatTo] = state(localStorage["c" + p] || ""),
    [text, write] = state(""),
    [live, stream] = state(""),
    [tools, log] = state<Obj[]>([]),
    [all, toggle] = state(false),
    [encoding, encode] = state("utf-8-sig"),
    [unit, units] = state("mm"),
    [mapping, mapTo] = state("");
  const board = useRef<HTMLInputElement>(null),
    doc = useRef<HTMLInputElement>(null),
    abort = useRef<AbortController | null>(null);
  const get = (path: string, d?: any, m?: string) => api(p + "/" + path, d, m);
  const current = data.chats.find((c: Obj) => c.id === chat);
  const focus = r?.rows.find((row: Obj) => row.id === selected);
  function view(row: Obj) {
    select(row.id);
    inspect(row);
    if (innerWidth > 1060) rightTo(true);
  }
  async function task(label: string, fn: () => Promise<any>) {
    if (busy) return;
    fail("");
    working(label);
    try {
      await fn();
    } catch (e: any) {
      if (e.name !== "AbortError") fail(e.message);
    } finally {
      working("");
    }
  }
  async function open(id: string, navigate = true) {
    const x = await get("review/" + id);
    result(x);
    setRid(id);
    localStorage["r" + p] = id;
    filterTo("");
    toggle(false);
    view(x.rows.find((row: Obj) => row.status === "FAIL") ?? x.rows[0]);
    if (navigate) {
      tabTo("板级评审");
      leftTo(false);
    }
  }
  async function refresh(id?: string) {
    const d = await get("state");
    set(d);
    if (id) await open(id);
    else if (!r && d.reviews.length)
      await open(
        d.reviews.find((v: Obj) => v.id === localStorage["r" + p])?.id ??
          d.reviews[0].id,
        false,
      );
  }
  useEffect(() => {
    task("读取项目", () => refresh());
    return () => abort.current?.abort();
  }, []);
  function go(t: string) {
    history.replaceState(
      null,
      "",
      t === "自主工程" ? "#agent" : t === "原板复验" ? "#assistant" : "#board",
    );
    tabTo(t);
    leftTo(false);
  }
  function setChat(id: string) {
    chatTo(id);
    localStorage["c" + p] = id;
    go("对话");
    log([]);
    stream("");
  }
  async function newChat() {
    const c = await get("chat", {});
    await refresh();
    setChat(c.id);
    return c.id;
  }
  function upload(list: FileList | null, isBoard: boolean) {
    if (!list?.length) return;
    const form = new FormData();
    for (const f of list) form.append(isBoard ? "files" : "file", f);
    if (!isBoard) {
      form.append("encoding", encoding);
      form.append("unit", unit);
      form.append("mapping", mapping || "{}");
    }
    task("解析与校验中", async () => {
      const d = await get(isBoard ? "board" : "docs", form);
      await refresh(isBoard ? d.id : undefined);
      if (!isBoard) {
        go("知识库");
        inspect(await get("docs/" + d.id));
        rightTo(true);
      }
    });
  }
  async function send() {
    if (!text.trim()) return;
    const id = chat || (await newChat());
    const plan = await get("scope/" + id, { text });
    if (!plan.ready)
      throw Error("未配置模型地址、模型或密钥。板级工具与知识库可离线使用。");
    if (
      !confirm(
        "发送至 " +
          plan.endpoint +
          " / " +
          plan.model +
          "\n" +
          plan.scope +
          "\n" +
          show(plan.messages),
      )
    )
      return;
    const ctr = new AbortController();
    abort.current = ctr;
    const res = await fetch("/api/" + p + "/ask/" + id, {
      method: "POST",
      signal: ctr.signal,
      headers: { "Content-Type": "application/json", "X-MFG": "local" },
      body: JSON.stringify({ text, token: plan.token }),
    });
    if (!res.ok) throw Error("请求被拒绝，请刷新后重试");
    const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
    let buf = "";
    log([]);
    stream("");
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      const lines = (buf + value).split("\n");
      buf = lines.pop()!;
      for (const line of lines) {
        const d = JSON.parse(line);
        if (d.kind === "text") stream((s) => s + d.text);
        else if (d.kind === "error") throw Error(d.text);
        else if (d.kind === "consent") {
          const allow = confirm(
            "再次发送至 " +
              d.endpoint +
              " / " +
              d.model +
              "\n" +
              d.scope +
              "\n" +
              show(d.messages),
          );
          await get("approve/" + id, { nonce: d.nonce, allow });
        } else log((t) => [...t, d]);
      }
    }
    await refresh();
    write("");
    stream("");
  }
  const rows =
    r?.rows.filter(
      (x: Obj) =>
        (all || filter || !["PASS", "N/A"].includes(x.status)) &&
        (x.id + " " + (rules[x.rule] || ""))
          .toLowerCase()
          .includes(filter.toLowerCase()),
    ) || [];
  const dark = () => {
    document.body.classList.toggle("dark");
    localStorage.dark = document.body.classList.contains("dark") ? "1" : "0";
  };
  const texts = [
    "自主工程",
    "板级评审",
    "原板复验",
    "NPI 试产",
    "知识库",
    "对话",
  ];
  return (
    <div className="layout">
      {(left || right) && (
        <div
          className={"veil " + (left ? "open" : "")}
          onClick={() => {
            leftTo(false);
            rightTo(false);
          }}
        />
      )}
      <aside className={left ? "left open" : "left"}>
        <div className="brand">
          <CircuitBoard size={22} /> Ω 制造工作台 <small>0.2</small>
        </div>
        <div className="row">
          <select
            aria-label="当前项目"
            className="flex-1 min-w-0"
            value={p}
            disabled={!!busy}
            onChange={(e) => {
              localStorage.project = e.target.value;
              location.reload();
            }}
          >
            {projects.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
          <button
            title="新建项目"
            onClick={() =>
              task("新建", async () => {
                const name = prompt("项目名称");
                if (name) {
                  localStorage.project = (await api("projects", { name })).id;
                  location.reload();
                }
              })
            }
          >
            <Plus />
          </button>
        </div>
        <button className="outlineBtn" onClick={() => go("自主工程")}>
          <MessageCircle />
          工程助手
        </button>
        <button className="primary" onClick={() => task("新建", newChat)}>
          <MessageCircle />
          新建对话
        </button>
        <div className="row">
          <Search />
          <input
            aria-label="搜索历史"
            placeholder="搜索历史"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        <small>
          <History /> 评审版本
        </small>
        <div className="scroll">
          {data.reviews
            .filter((d: Obj) => d.meta.join(" ").includes(q))
            .map((d: Obj, i: number) => (
              <button
                key={d.id}
                className={rid === d.id ? "active" : ""}
                onClick={() => task("读取", () => open(d.id))}
              >
                {d.meta.join(" · ")} {i === 0 ? " · 最新" : ""}
              </button>
            ))}
        </div>
        <small>对话记录</small>
        <div className="scroll flex-1">
          {data.chats
            .filter((c: Obj) => JSON.stringify(c.messages).includes(q))
            .map((c: Obj) => (
              <button
                key={c.id}
                disabled={!!busy}
                className={chat === c.id ? "active" : ""}
                onClick={() => setChat(c.id)}
              >
                {c.messages[0]?.content || "新对话"}
              </button>
            ))}
        </div>
        <a href="/deepseek">
          <MessageCircle />
          DeepSeek
        </a>
        <a href="/legacy" target="_blank">
          <History />
          离线停机分析
        </a>
        <button onClick={() => go("设置")}>
          <Settings2 />
          设置
        </button>
      </aside>
      <main>
        <header>
          <button
            className="menu"
            aria-label="菜单"
            onClick={() => {
              rightTo(false);
              leftTo(true);
            }}
          >
            <Menu />
          </button>
          {texts.map((t) => (
            <button
              key={t}
              onClick={() => go(t)}
              className={tab === t ? "chosen" : ""}
            >
              {t}
            </button>
          ))}
          {tab === "自主工程" ? (
            <button
              className="ml-auto"
              onClick={() => go("原板复验")}
              aria-label="查看完整评审"
            >
              <PanelRight />
            </button>
          ) : (
            <button
              className="ml-auto"
              aria-label="证据栏"
              onClick={() => rightTo(!right)}
            >
              <PanelRight />
            </button>
          )}
        </header>
        {busy && <div className="status">{busy}…</div>}
        {error && (
          <div role="alert" className="warn" onClick={() => fail("")}>
            {error}
          </div>
        )}
        <article>
          {tab === "自主工程" && <Studio15 p={p} go={go} />}
          {tab === "原板复验" && <R6 p={p} key={p} />}
          {tab === "板级评审" && (
            <>
              <div className="row flex-wrap justify-between">
                <h1>{r ? r.meta.join(" / ") : "单板工艺评审"}</h1>
                <button
                  className="primary"
                  onClick={() => board.current?.click()}
                >
                  <FileUp />
                  导入工程
                </button>
              </div>
              <p>
                选择 project.json
                和同版源文件。下方为合成双面板，按版本顺序复验。
              </p>
              <div className="row flex-wrap">
                {versions.map((v) => (
                  <button
                    className="outlineBtn"
                    key={v}
                    disabled={!!busy}
                    onClick={() =>
                      task("正在复算 " + v, async () =>
                        refresh((await get("demo/" + v[0], {})).id),
                      )
                    }
                  >
                    {v}
                  </button>
                ))}
              </div>
              {!r ? (
                <section>
                  <h2>从基准版开始</h2>
                  <p>01　核对层功能、坐标和物料</p>
                  <p>02　定位 DFM 与钢网问题</p>
                  <p>03　下载 NPI 资料，导入修订版复验</p>
                </section>
              ) : (
                <>
                  <div className="row wrapping">
                    <h2>
                      {r.coverage.parsed}/{r.coverage.expected} 份资料　
                      {
                        r.rows.filter((x: Obj) => x.status === "FAIL").length
                      }{" "}
                      项异常
                    </h2>
                    <span className="badge">DEMO · 禁止放行</span>
                  </div>
                  <Board r={r} focus={focus} />
                  <p>
                    F {r.mode.F}　B {r.mode.B}　·　仅文件评审
                  </p>
                  <div className="row">
                    <Search />
                    <input
                      placeholder="按规则或位号定位"
                      value={filter}
                      onChange={(e) => filterTo(e.target.value)}
                    />
                    <button onClick={() => toggle(!all)}>
                      {all ? "仅异常" : "全部检查"}
                    </button>
                  </div>
                  {focus && (
                    <button
                      className="detail"
                      onClick={() => {
                        inspect(focus);
                        rightTo(true);
                      }}
                    >
                      {focus.id}　{show(focus.value)} {focus.unit}　{focus.op}{" "}
                      {focus.limit}
                      <ChevronRight />
                    </button>
                  )}
                  {rows.length === 0 && (
                    <p>此筛选下无异常记录。仍需人工复核齐套性与试产证据。</p>
                  )}
                  {rows.map((x: Obj, i: number) => (
                    <button
                      key={x.id + i}
                      className={"issue " + (x.id === selected ? "active" : "")}
                      onClick={() => view(x)}
                    >
                      <b className={x.status === "FAIL" ? "red" : ""}>
                        {x.status}
                      </b>
                      <span>
                        {rules[x.rule] || x.rule} · {x.object}
                      </span>
                      <span>
                        {show(x.value)} {x.unit}
                      </span>
                    </button>
                  ))}
                </>
              )}
            </>
          )}
          {tab === "NPI 试产" && (
            <>
              <h1>NPI 试产资料</h1>
              {!r ? (
                <p>请先导入单板。</p>
              ) : (
                <>
                  <div className="warn">{r.notice} · BLOCKED</div>
                  <p>{r.gaps.join(" / ")}</p>
                  <div className="row flex-wrap">
                    {["xlsx", "docx", "csv", "md"].map((k) => (
                      <a
                        className="outlineBtn"
                        key={k}
                        download
                        href={"/api/" + p + "/export/" + rid + "/" + k}
                      >
                        <Download />
                        {k.toUpperCase()}
                      </a>
                    ))}
                  </div>
                  {Object.entries(r.tables).map(
                    ([name, items]: [string, any]) => (
                      <details key={name} open={name === "问题追踪"}>
                        <summary>
                          {name} · {items.length}
                        </summary>
                        {items.map((x: Obj, i: number) => (
                          <button
                            className="item"
                            key={i}
                            onClick={() => {
                              inspect(x);
                              rightTo(true);
                            }}
                          >
                            {x.ID ||
                              x.id ||
                              x.工序 ||
                              x.资料 ||
                              x.阶段 ||
                              x.规则 ||
                              x.文件 ||
                              x.说明}
                            　{x.状态 || x.status || x.建议 || x.特性}
                          </button>
                        ))}
                      </details>
                    ),
                  )}
                </>
              )}
            </>
          )}
          {tab === "知识库" && (
            <>
              <h1>项目知识库</h1>
              <p>本地关键词检索。表格可在上传前映射数值列，保留原值。</p>
              <div className="row flex-wrap">
                <select
                  aria-label="编码"
                  value={encoding}
                  onChange={(e) => encode(e.target.value)}
                >
                  <option>utf-8-sig</option>
                  <option>gb18030</option>
                </select>
                <select
                  aria-label="单位"
                  value={unit}
                  onChange={(e) => units(e.target.value)}
                >
                  {["mm", "in", "mil"].map((u) => (
                    <option key={u}>{u}</option>
                  ))}
                </select>
                <input
                  className="flex-1"
                  value={mapping}
                  onChange={(e) => mapTo(e.target.value)}
                  placeholder={'可选映射 {"x":"横坐标"}'}
                />
                <button
                  className="primary"
                  onClick={() => doc.current?.click()}
                >
                  <Plus />
                  导入
                </button>
              </div>
              {data.docs.map((d: Obj) => (
                <div key={d.id} className="row">
                  <button
                    className="item"
                    onClick={() =>
                      task("读取", async () => {
                        inspect(await get("docs/" + d.id));
                        rightTo(true);
                      })
                    }
                  >
                    {d.name}　有效 {d.valid} · 异常 {d.excluded} {d.warning}
                  </button>
                  <button
                    onClick={() =>
                      task("删除", async () => {
                        if (confirm("删除项目知识 " + d.name + "？")) {
                          await get("docs/" + d.id, {}, "DELETE");
                          inspect(undefined);
                          found([]);
                          await refresh();
                        }
                      })
                    }
                  >
                    删除
                  </button>
                </div>
              ))}
              <form
                className="row mt-5"
                onSubmit={(e) => {
                  e.preventDefault();
                  task("检索", async () => {
                    const h = await get("search", { term: search });
                    found(h);
                    if (!h.length) fail("未找到可引用的证据");
                  });
                }}
              >
                <input
                  required
                  placeholder="检索证据"
                  value={search}
                  onChange={(e) => find(e.target.value)}
                />
                <button>
                  <Search />
                  检索
                </button>
              </form>
              {hits.map((x, i) => (
                <section key={i}>
                  <b>
                    {x.source} · {x.location}
                  </b>
                  <pre>{x.text}</pre>
                </section>
              ))}
            </>
          )}
          {tab === "设置" && (
            <>
              <h1>本机设置</h1>
              <button className="outlineBtn" onClick={dark}>
                <SunMoon />
                切换深浅色
              </button>
              <Models />
              <p>工程复验以上一次导入为前版。请为不同板号或变体分别建项目。</p>
            </>
          )}
          {tab === "对话" && (
            <>
              <h1>工程对话</h1>
              <p>
                模型回复仅供参考，实测值请查板级评审。工具读取当前项目最新导入版，结果仅在本机展示。
              </p>
              {current?.messages.map((m: Obj, i: number) => (
                <section key={i} className={m.role}>
                  <Markdown
                    skipHtml
                    remarkPlugins={[remarkGfm]}
                    disallowedElements={["img", "a"]}
                    unwrapDisallowed
                  >
                    {m.content}
                  </Markdown>
                </section>
              ))}
              {tools.map((t, i) => (
                <pre key={i}>{show(t)}</pre>
              ))}
              {live && (
                <Markdown
                  skipHtml
                  disallowedElements={["img", "a"]}
                  remarkPlugins={[remarkGfm]}
                >
                  {live}
                </Markdown>
              )}
            </>
          )}
        </article>
        <footer>
          <input
            type="file"
            hidden
            multiple
            ref={board}
            onChange={(e) => {
              upload(e.target.files, true);
              e.target.value = "";
            }}
          />
          <input
            hidden
            type="file"
            ref={doc}
            onChange={(e) => {
              upload(e.target.files, false);
              e.target.value = "";
            }}
          />
          <textarea
            rows={1}
            placeholder="输入问题，Enter 发送"
            value={text}
            onChange={(e) => write(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                go("对话");
                task("等待模型", send);
              }
            }}
          />
          <div className="row">
            <button aria-label="上传资料" onClick={() => doc.current?.click()}>
              <Paperclip />
            </button>
            <button onClick={() => go("设置")}>
              {config.ready ? config.model : "离线 · 未配置模型"}
            </button>
            {busy === "等待模型" ? (
              <button
                className="ml-auto primary"
                onClick={() => {
                  abort.current?.abort();
                  if (chat) get("stop/" + chat, {});
                }}
              >
                <Square />
                停止
              </button>
            ) : (
              <button
                aria-label="发送"
                className="ml-auto primary"
                onClick={() => {
                  go("对话");
                  task("等待模型", send);
                }}
              >
                <ArrowUp />
              </button>
            )}
          </div>
        </footer>
      </main>
      {right && tab !== "自主工程" && (
        <aside className="right">
          <div className="row justify-between">
            <b className="row">
              <Files />
              文件与证据
            </b>
            <button aria-label="关闭预览" onClick={() => rightTo(false)}>
              <X />
            </button>
          </div>
          <button
            onClick={() => {
              go("知识库");
              rightTo(false);
            }}
          >
            <Database />
            项目知识 · {data.docs.length}
          </button>
          {r && (
            <details>
              <summary>
                工程文件 · {r.coverage.parsed}/{r.coverage.expected}
              </summary>
              {Object.entries(r.inventory).map(([k, v]: [string, any]) => (
                <button className="item" key={k} onClick={() => inspect(v)}>
                  {v.name || k}　{v.status}
                </button>
              ))}
            </details>
          )}
          {detail ? (
            <>
              <h2>{detail.id || detail.ID || detail.name || "证据详情"}</h2>
              <pre>{show(detail)}</pre>
              {detail.source?.map?.((k: string) => (
                <button
                  key={k}
                  className="item"
                  onClick={() => inspect(r?.inventory[k])}
                >
                  {k} · 查看来源
                </button>
              ))}
            </>
          ) : (
            <p>选择检查项查看坐标、原始值及规则依据。</p>
          )}
        </aside>
      )}
    </div>
  );
}
async function init() {
  if (localStorage.dark === "1") document.body.classList.add("dark");
  const cfg = await fetch("/api/r9/settings", {
    headers: { "X-MFG": "local" },
  });
  if (
    location.hash === "#models" ||
    (cfg.ok && (await cfg.json()).mode === "cloud")
  ) {
    createRoot(document.getElementById("root")!).render(
      <div style={{ padding: "5vw", height: "100vh", overflow: "auto" }}>
        <h1>本机设置</h1>
        <Models />
      </div>,
    );
    return;
  }
  const personal = await fetch("/api/r9/user", { cache: "no-store" });
  if (personal.ok && (await personal.json()).mode === "cloud") {
    location.replace("#models");
    location.reload();
    return;
  }
  let info = await api("projects");
  if (!info.projects.length) {
    await api("projects", { name: "工艺验证" });
    info = await api("projects");
  }
  const p =
    info.projects.find((x: Obj) => x.id === localStorage.project)?.id ??
    info.projects[0].id;
  createRoot(document.getElementById("root")!).render(
    <Workbench {...info} p={p} />,
  );
}
init().catch(
  () => (document.body.textContent = "无法连接本机服务，请检查启动窗口。"),
);
