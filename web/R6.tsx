import { useEffect, useState, useRef } from "react";
import { FileUp, Download, Crosshair } from "lucide-react";
import "./r6.css";

type Point = [number, number];
type RecordId = { id: string; meta: string[] };
type Check = {
  id: string;
  domain: string;
  rule: string;
  status: string;
  note: string;
  fix?: string;
  ecn?: string;
  detail?: { window?: number[]; unit?: string; source?: string[] };
  value: number | null;
  unit: string;
  xy: Point | null;
  locator: string;
  evidence: string;
  review?: string;
  limit: number | number[] | null;
  citation?: { source: string; location: string };
};
type Candidate = {
  source: string;
  line: number;
  version: string;
  locator: string;
  state: string;
};
type Report = {
  rows: Check[];
  meta: string[];
  effective: number;
  outline: [Point, Point][];
  coverage: Record<string, number>;
  sha256: string;
  candidates: Record<string, Candidate[]>;
  retrieval: string;
  excluded: string;
  diff: {
    state: string;
    objects?: Record<string, { added: number; removed: number; same: number }>;
  };
};
const statusNames: Record<string, string> = {
  PASS: "设计符合",
  FAIL: "设计异常",
  UNKNOWN: "缺证",
  REVIEW: "待复核",
  BLOCKED: "阻断",
  CONFLICT: "冲突",
};
const stage: Record<string, string> = {
  parse: "原件解析",
  geometry: "铜层分析",
  evidence: "来源盘点",
  calculate: "设计自检",
  retrieve: "资料检索",
  cite: "引用核对",
  report: "报告生成",
};
const label: Record<string, string> = {
  width: "线宽",
  clearance: "异网铜距",
  assembly: "装配一致性",
  access: "探针可达性",
  inventory: "齐套检查",
  ratio: "面积比",
  volume: "名义锡膏体积",
  bridge: "钢网桥宽",
  peak: "板温峰值",
  tal: "液相线以上时间",
  ramp: "最大升温速率",
  oxygen: "氮气残氧",
  speed: "印刷速度",
  line_force: "刮刀线压力",
  separation: "脱模速度",
  spi_area: "SPI 面积",
  spi_volume: "SPI 体积",
  spi_height: "SPI 高度",
  "via-drill": "过孔孔径",
  "via-size": "过孔外径",
  ring: "名义孔环",
  profile: "板框闭合",
  zones: "铺铜",
  "duplicate-ref": "位号重复",
  placement: "封装位置",
  paste: "锡膏层",
  files: "资料齐套",
  trial: "试产条件",
  release: "制造放行",
};
const types: Record<string, string> = {
  tracks: "铜段",
  vias: "过孔",
  parts: "封装",
  pads: "焊盘",
  holes: "孔",
};
function Outline({ r, row }: { r: Report; row: Check }) {
  const pts = r.outline.flat();
  const xs = pts.map((p) => p[0]),
    ys = pts.map((p) => p[1]);
  const x = Math.min(...xs),
    y = Math.min(...ys),
    w = Math.max(...xs) - x,
    h = Math.max(...ys) - y;
  const u = Math.max(w, h) / 100;
  return (
    <div className="plot r6-map">
      <svg
        role="img"
        aria-label="原始板框与问题位置"
        viewBox={[x - 5 * u, y - 5 * u, w + 10 * u, h + 10 * u].join(" ")}
      >
        {r.outline.map(([a, b], i) => (
          <line
            key={i}
            stroke="currentColor"
            strokeWidth={0.45 * u}
            x1={a[0]}
            y1={a[1]}
            x2={b[0]}
            y2={b[1]}
          />
        ))}
        {row.xy && (
          <g
            data-testid="r6-marker"
            transform={"translate(" + row.xy.join(" ") + ")"}
            stroke="#ce5b29"
            fill="none"
            strokeWidth={0.55 * u}
          >
            <circle r={2.2 * u} />
            <path d={`M${-4 * u} 0 h${8 * u} M0 ${-4 * u} v${8 * u}`} />
          </g>
        )}
      </svg>
      <small data-testid="r6-location">
        <Crosshair />
        {row.locator} · {row.xy ? row.xy.join(", ") + " mm" : "无独立坐标"}
      </small>
    </div>
  );
}
export function R6({ p }: { p: string }) {
  const path = "/api/" + p + "/r6";
  const [fixture, setFixture] = useState(false);
  const [instruction, setInstruction] =
    useState("分析走线间距，完成联合评审与改版复验");
  const [steps, setSteps] = useState<string[]>([]);
  const [filter, setFilter] = useState("全部");
  const [history, historyTo] = useState<RecordId[]>([]);
  const [r, setReport] = useState<Report>(),
    [key, setKey] = useState("");
  const [file, selectFile] = useState<File>(),
    [model, setModel] = useState(false);
  const [index, focus] = useState(0),
    [note, edit] = useState(""),
    [busy, working] = useState(false);
  const [message, show] = useState("就绪"),
    [error, fail] = useState("");
  const cancel = useRef<AbortController | null>(null);
  const row = r?.rows[index];
  function problem(e: unknown) {
    fail(e instanceof Error ? e.message : "请求失败");
  }
  async function request(suffix: string, body?: object) {
    const res = await fetch(
      path + suffix,
      body
        ? {
            method: "POST",
            headers: { "X-MFG": "local", "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }
        : {},
    );
    if (!res.ok) throw Error("读取失败，请核对项目与输入");
    return res.json();
  }
  async function open(id: string, i = 0) {
    const data: Report = await request("/" + id);
    setReport(data);
    setKey(id);
    focus(i);
    edit(data.rows[i].review || "");
  }
  async function load() {
    const list: RecordId[] = await request("");
    historyTo(list);
    if (list.length) await open(list[0].id);
  }
  useEffect(() => {
    load().catch(problem);
    return () => cancel.current?.abort();
  }, [p]);
  async function run() {
    if (!file || busy) return;
    const controller = new AbortController();
    cancel.current = controller;
    const data = new FormData();
    data.set("file", file);
    data.set("instruction", instruction.trim());
    data.set("fixture", String(fixture));
    setSteps([]);
    setFilter("全部");
    fail("");
    working(true);
    show("正在核对文件摘要");
    try {
      const res = await fetch(path + "?use_model=" + model, {
        method: "POST",
        headers: { "X-MFG": "local" },
        body: data,
        signal: controller.signal,
      });
      if (!res.ok || !res.body)
        throw Error((await res.json()).detail || "评审失败");
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "",
        finished = false;
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        const lines = (buffer + value).split("\n");
        buffer = lines.pop() || "";
        for (const line of lines) {
          const ev = JSON.parse(line);
          if (ev.step) {
            show(stage[ev.step] + "已执行");
            setSteps((xs) => [...xs, stage[ev.step]]);
          } else if (ev.state === "stream")
            show("模型响应中 · 第 " + ev.turn + " 轮");
          else if (ev.state === "complete" && ev.id) {
            await load();
            finished = true;
            show("已完成 · " + ev.calls + " 步 · 禁止制造放行");
          } else if (ev.state !== "recovering")
            throw Error("未完成，请检查文件或切换离线模式");
        }
      }
      if (!finished) throw Error("响应中断，未确认完成");
    } catch (e) {
      if (controller.signal.aborted) show("已停止");
      else {
        problem(e);
        show("未完成");
      }
    } finally {
      working(false);
      cancel.current = null;
    }
  }
  async function save() {
    if (!row || !note.trim()) return;
    await request("/" + key + "/note", { row: row.id, note });
    await open(key, index);
    show("已保存复核备注，判定保持不变");
  }
  return (
    <div className="r6">
      <h1>原板复验</h1>
      <p>Sofle v1 两版原件与合成标尺 · 工程辅助 · 禁止制造放行</p>
      <div className="r7-intent">
        <label htmlFor="r7-task">评审指令</label>
        <input
          id="r7-task"
          maxLength={240}
          disabled={busy}
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
        />
        <button
          disabled={busy}
          onClick={() => setInstruction("检查走线间距和铜层分布")}
        >
          几何专项
        </button>
        <button
          disabled={busy}
          onClick={() => setInstruction("核查引用来源与撤回记录")}
        >
          引用专项
        </button>
      </div>
      <small>
        本机模型只接收意图类别、可用工具和执行状态。离线模式按确定性流程计算。
      </small>
      <div className="r6-bar">
        <label className="r6-pick">
          <FileUp />
          选择原件
          <input
            id="r6-file"
            type="file"
            accept=".kicad_pcb"
            disabled={busy}
            onChange={(e) => {
              selectFile(e.target.files?.[0]);
              setFixture(false);
            }}
          />
        </label>
        <span>{file?.name || "KiCad 20171130"}</span>
        <select
          aria-label="评审模式"
          disabled={busy}
          value={model ? "local" : "offline"}
          onChange={(e) => setModel(e.target.value === "local")}
        >
          <option value="offline">离线计算</option>
          <option value="local">已授权本机模型</option>
        </select>
        <button
          className="primary"
          disabled={busy || !file || !instruction.trim()}
          onClick={run}
        >
          开始评审
        </button>
        {busy && (
          <button
            onClick={() => {
              cancel.current?.abort();
              request("/stop", {}).catch(problem);
            }}
          >
            停止
          </button>
        )}
      </div>
      <label className="r7-demonstration">
        <input
          type="checkbox"
          disabled={busy}
          checked={fixture}
          onChange={(e) => setFixture(e.target.checked)}
        />
        载入合成工艺数据（仅限 control 标尺）
      </label>
      <small data-testid="r6-progress" aria-live="polite">
        {message}
      </small>
      {steps.length > 0 && (
        <p className="r7-steps" aria-label="执行记录">
          {steps.join(" → ")}
        </p>
      )}
      {error && (
        <p className="warn" role="alert">
          {error}
        </p>
      )}
      {r && row && (
        <>
          <div className="r6-bar">
            <select
              aria-label="复验历史"
              value={key}
              onChange={(e) => {
                setFilter("全部");
                setSteps([]);
                open(e.target.value).catch(problem);
              }}
              disabled={busy}
            >
              {history.map((h, i) => (
                <option value={h.id} key={h.id}>
                  {history.length - i} · {h.meta[0]} / {h.meta[1].slice(0, 10)}
                </option>
              ))}
            </select>
            {["xlsx", "docx", "csv", "md"].map((ext) => (
              <a key={ext} href={path + "/" + key + "/" + ext} download>
                <Download />
                {ext.toUpperCase()}
              </a>
            ))}
          </div>
          {r.meta[2] === "synthetic" && (
            <p className="warn">合成演示 · 所有工艺窗口和观测仅用于软件测试</p>
          )}
          <div className="r6-stats">
            {Object.entries(types).map(([k, name]) => (
              <div key={k}>
                <small>{name}</small>
                <b>{r.coverage[k]}</b>
              </div>
            ))}
          </div>
          <p>
            {r.diff.objects
              ? Object.entries(r.diff.objects)
                  .map(
                    ([k, v]) => types[k] + " +" + v.added + " / −" + v.removed,
                  )
                  .join("　")
              : r.diff.state === "baseline"
                ? "已建立本项目基准"
                : "与前版原件一致"}{" "}
            · 有效引用 {r.effective}/{r.rows.length}
          </p>
          <div className="r7-tabs">
            {["全部", ...new Set(r.rows.map((x) => x.domain))].map((k) => (
              <button
                key={k}
                aria-pressed={filter === k}
                onClick={() => {
                  setFilter(k);
                  const i =
                    k === "全部" ? 0 : r.rows.findIndex((x) => x.domain === k);
                  focus(i);
                  edit(r.rows[i].review || "");
                }}
              >
                {k === "stencil" ? "钢网" : k}{" "}
                {r.rows.filter((x) => k === "全部" || x.domain === k).length}
              </button>
            ))}
          </div>
          <div className="r6-grid">
            <div className="r6-rows">
              {r.rows.map(
                (item, i) =>
                  (filter === "全部" || filter === item.domain) && (
                    <button
                      className={"r6-check" + (i === index ? " chosen" : "")}
                      key={item.id}
                      onClick={() => {
                        focus(i);
                        edit(item.review || "");
                      }}
                    >
                      <span>
                        {item.domain === "stencil" ? "钢网" : item.domain}
                      </span>
                      <b>{label[item.rule] || item.rule}</b>
                      <span
                        className={
                          item.status === "FAIL" || item.status === "BLOCKED"
                            ? "r6-stop"
                            : ""
                        }
                      >
                        {statusNames[item.status]}
                      </span>
                    </button>
                  ),
              )}
            </div>
            <section>
              <h2>
                {label[row.rule] || row.rule} ·{" "}
                {row.value == null
                  ? "待核"
                  : Number(row.value.toPrecision(10)) + " " + row.unit}
              </h2>
              <Outline r={r} row={row} />
              <p>{row.note}</p>
              {row.detail?.window && (
                <p>
                  候选区间 {row.detail.window.join(" – ")} {row.detail.unit}
                </p>
              )}
              {row.fix && (
                <div className="r7-action">
                  <b>改版 · {row.ecn}</b>
                  <p>{row.fix}</p>
                </div>
              )}
              <small>证据 · {row.evidence}</small>
              {row.citation && (
                <p>
                  {row.citation.source} · {row.citation.location}
                </p>
              )}
              {r.candidates[row.domain]?.map((h) => (
                <details key={h.source}>
                  <summary>
                    候选 · {h.source} · L{h.line}
                  </summary>
                  <p>
                    {h.locator} · {h.version} · {h.state}
                  </p>
                </details>
              ))}
              {!r.candidates[row.domain]?.length && (
                <p>当前没有可显示的候选资料。</p>
              )}
              <textarea
                aria-label="人工复核备注"
                placeholder="人工复核备注，不改变计算或批准状态"
                maxLength={500}
                value={note}
                onChange={(e) => edit(e.target.value)}
              />
              <button
                className="outlineBtn"
                onClick={() => save().catch(problem)}
                disabled={!note.trim()}
              >
                保存备注
              </button>
            </section>
          </div>
          <details>
            <summary>原件与适用范围</summary>
            <p>SHA256 {r.sha256}</p>
            <p>{r.excluded}</p>
          </details>
        </>
      )}
    </div>
  );
}
