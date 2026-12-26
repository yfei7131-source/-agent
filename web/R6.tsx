import { useEffect, useState, useRef } from "react";
import { FileUp, Download, Crosshair } from "lucide-react";
import { Assistant14 } from "./Assistant14";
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
  followup?: {source:string; target:string; prior:string; status:string; owner:string; method:string};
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
type Plan = {
  instruction?: string;
  memory?: string;
  action: string;
  goals: string[];
  params: Record<string, number>;
  units: Record<string, string>;
  questions: string[];
  bindings?: {quantity:string; role:string; unit:string; value:number; strict:boolean}[];
  excluded?: string[];
  requires: Record<string, string[]>;
};
type Report = {
  scheduling?: {order:string[]; reference:string[]; candidates:number; positionsSaved:number}[];
  reading?: {id:string; rule:string; condition:string; version:string; lines:number[]}[];
  thickness?: number;
  plan?: Plan;
  extras?: {
    design?: {status:string; modules:number; symbols:number; comparisons:Record<string,number>};
    uncertainty?: { coupled?: {metric:string; state:string; unit:string; interval?:number[]; reason?:string}[]; rows: {metric:string; state:string; unit:string; interval?:number[]; reason?:string}[] };
    process?: {
      complete: boolean;
      checked: {
        metric: string;
        state: string;
        after: number | null;
        unit: string;
      }[];
    };
  };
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
  process: "工艺核验",
  parse: "原件解析",
  geometry: "铜层分析",
  evidence: "来源盘点",
  calculate: "设计自检",
  retrieve: "资料检索",
  cite: "引用核对",
  report: "报告生成",
};
const label: Record<string, string> = {
  pad_gap: "焊盘间距",
  gap: "走线净距",
  geometry: "几何",
  reflow: "回流焊",
  printing: "印刷",
  aperture: "钢网开口",
  change: "改版",
  outline: "板框",
  test: "测试可达",
  evidence: "引用",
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
function PlanView({ plan }: { plan: Plan }) {
  return (
    <section data-testid="r8-plan" className="r8-plan" aria-live="polite">
      <strong>
        {plan.action === "plan"
          ? "评审计划"
          : plan.action === "clarify"
            ? "需要补充"
            : plan.action === "statement" ? "事实陈述，未执行" : "已拒绝"}
      </strong>
      <span>
        {plan.goals.map((k) => label[k] || k).join(" · ")}{" "}
        {Object.entries(plan.params)
          .map(([k, v]) =>
            k === "zones"
              ? v + " 温区"
              : (label[k] || k) + " " + v + " " + plan.units[k],
          )
          .join(" / ")}
      </span>
      {plan.bindings?.map((b,i)=><span key={i}>
        {b.quantity==="oxygen_ppm"?"残氧":label[b.quantity] || b.quantity} {b.role==="upper"?(b.strict?"<":"≤"):b.role==="lower"?(b.strict?">":"≥"):({observation:"实测",target:"目标",setting:"设定"} as Record<string,string>)[b.role] || b.role} {b.value} {b.unit}
      </span>)}
      {!!plan.excluded?.length && <span>排除 {plan.excluded.map(g=>label[g] || g).join("、")}</span>}
      {plan.questions.map((q) => (
        <span key={q}>{q}</span>
      ))}
      {plan.action === "plan" && (
        <details>
          <summary>工具依赖</summary>
          {Object.entries(plan.requires).map(([k, v]) => (
            <div key={k}>
              {stage[k]} ← {v.map((n) => stage[n]).join(" / ") || "原件摘要"}
            </div>
          ))}
        </details>
      )}
    </section>
  );
}
function Outline({
  r,
  row,
  choose,
}: {
  r: Report;
  row: Check;
  choose: (i: number) => void;
}) {
  const [tilt, rotate] = useState(35);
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
        {r.rows.map(
          (item, i) =>
            item.xy && (
              <circle
                key={item.id}
                tabIndex={0}
                role="button"
                aria-label={"定位 " + (label[item.rule] || item.rule)}
                data-testid="r8-point"
                data-xy={item.xy.join(", ")}
                data-index={i}
                className="r8-point"
                cx={item.xy[0]}
                cy={item.xy[1]}
                r={1.55 * u}
                onClick={() => choose(i)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    choose(i);
                  }
                }}
              >
                <title>{item.locator}</title>
              </circle>
            ),
        )}
        {row.xy && (
          <g
            pointerEvents="none"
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
      <details>
        <summary>三维定位 · 板面投影</summary>
        <label>
          旋转 {tilt}°{" "}
          <input
            aria-label="旋转板面"
            type="range"
            min="-90"
            max="90"
            value={tilt}
            onChange={(e) => rotate(+e.target.value)}
          />
        </label>
        <svg aria-label="板框空间定位" viewBox={[-65, -54, 130, 108].join(" ")}>
          {(() => {
            const a = (tilt * Math.PI) / 180;
            function iso(pt: Point, z = 0) {
              const dx = ((pt[0] - x - w / 2) / u) * 0.8,
                dy = ((pt[1] - y - h / 2) / u) * 0.8;
              return [
                dx * Math.cos(a) - dy * Math.sin(a),
                0.62 * (dx * Math.sin(a) + dy * Math.cos(a)) -
                  ((0.785 * z) / u) * 0.8,
              ];
            }
            return (
              <>
                {r.outline.map(([p, q], i) => (
                  <polygon
                    key={i}
                    points={[
                      iso(p),
                      iso(q),
                      iso(q, -(r.thickness || 0)),
                      iso(p, -(r.thickness || 0)),
                    ]
                      .map((v) => v.join(","))
                      .join(" ")}
                    fill="#278473"
                    stroke="#498b88"
                    strokeWidth=".38"
                  />
                ))}
                {r.rows.map(
                  (item, i) =>
                    item.xy && (
                      <circle
                        key={item.id}
                        data-testid="space-point"
                        data-id={item.id}
                        data-xy={item.xy.join(", ")}
                        onClick={() => choose(i)}
                        cx={iso(item.xy)[0]}
                        cy={iso(item.xy)[1]}
                        r={item.id === row.id ? 2.6 : 1.4}
                        fill={item.id === row.id ? "#eb6a31" : "#26769c"}
                      >
                        <title>{item.id}</title>
                      </circle>
                    ),
                )}
                {row.xy && (
                  <circle
                    data-testid="space-focus"
                    data-id={row.id}
                    data-xy={row.xy.join(", ")}
                    pointerEvents="none"
                    cx={iso(row.xy)[0]}
                    cy={iso(row.xy)[1]}
                    r="3.5"
                    fill="none"
                    stroke="#eb6a31"
                  />
                )}
              </>
            );
          })()}
        </svg>
        <small>
          {row.id} · {row.xy?.join(", ")} mm · {row.status} · {row.evidence}
          。未建模器件高度。
        </small>
      </details>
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
  const [digest, setDigest] = useState("");
  const [adaptive, setAdaptive] = useState(true);
  const [fromAssistant, setFromAssistant] = useState(false);
  const inputRevision = useRef(0);
  const explicitInput = useRef(false);
  const details = useRef<HTMLElement>(null);
  const sequence = useRef(0);
  const [instruction, setInstruction] =
    useState("分析走线间距，完成联合评审与改版复验");
  const [preview, setPreview] = useState<Plan>();
  const [feedback, setFeedback] = useState<string[]>([]);
  async function directPlan(text: string, signal?: AbortSignal) {
    const rev = ++inputRevision.current;
    const res = await fetch("/api/" + p + "/r8/plan", {
      method: "POST", signal,
      headers: {"X-MFG": "local", "Content-Type":"application/json"},
      body:JSON.stringify({instruction:text}),
    });
    if (!res.ok) throw Error("无法核对计划");
    const data: Plan = await res.json();
    if (!signal?.aborted && rev === inputRevision.current) setPreview(data);
    return data;
  }
  async function inspect(signal?: AbortSignal) {
    const rev = ++inputRevision.current;
    const res = await fetch("/api/" + p + "/r11/dialog", {
      method: "POST",
      signal,
      headers: { "X-MFG": "local", "Content-Type": "application/json" },
      body: JSON.stringify({ instruction: instruction.trim() }),
    });
    if (!res.ok) throw Error("无法核对指令");
    const answer: Plan = await res.json();
    if(signal?.aborted) throw Error("已停止");
    if (rev !== inputRevision.current) return answer;
    if (answer.memory === "recalled" && answer.instruction && !signal) {
      setFromAssistant(true); setInstruction(answer.instruction);
    }
    setPreview(answer);
    return answer;
  }
  useEffect(() => {
    setPreview(undefined);
    setFeedback([]);
  }, [p]);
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
    const version = ++sequence.current;
    const data: Report = await request("/" + id);
    if (sequence.current !== version) return;
    if (!data.rows[i]) throw Error("报告行不存在");
    setReport(data);
    setKey(id);
    focus(i);
    edit(data.rows[i].review || "");
  }
  async function load(exact?: string) {
    const version = sequence.current;
    const list: RecordId[] = await request("");
    if (version !== sequence.current) return;
    historyTo(list);
    if (exact) await open(exact);
    else if (list.length) await open(list[0].id);
  }
  useEffect(() => {
    load().catch(problem);
    return () => cancel.current?.abort();
  }, [p]);
  async function attach(source?: File, sample = false) {
    const version = ++sequence.current;
    inputRevision.current++;
    selectFile(undefined);
    setDigest("");
    setFixture(false);
    setReport(undefined);
    setKey("");
    setSteps([]);
    setFeedback([]);
    setPreview(undefined);
    if (fromAssistant || (!explicitInput.current && (digest || key))) manual("分析走线间距，完成联合评审与改版复验");
    fail("");
    if (!source && !sample) return;
    working(true);
    try {
      if (sample) {
        const res = await fetch("/api/"+p+"/r14/control");
        if (!res.ok) throw Error("请切回本地或混合模式后再打开标尺");
        source = new File([await res.blob()], "control.kicad_pcb");
      }
      if (!source || source.size > 8000000) throw Error("原件最大 8 MB");
      const hash = await crypto.subtle.digest("SHA-256", await source.arrayBuffer());
      if (sequence.current !== version) return;
      setDigest(Array.from(new Uint8Array(hash), n=>n.toString(16).padStart(2,"0")).join(""));
      selectFile(source);
      setFixture(sample);
      show(sample ? "合成标尺已载入，不代表现场制造数据" : "文件已选择，开始评审时核对原件");
    } catch(e) { problem(e); }
    finally { working(false); }
  }
  function locate(id:string) {
    const n = r?.rows.findIndex(x=>x.id === id) ?? -1;
    if (!r || n < 0) return;
    setFilter("全部");
    focus(n);
    edit(r.rows[n].review || "");
    requestAnimationFrame(()=>details.current?.scrollIntoView({block:"center"}));
  }
  function manual(text:string) {
    inputRevision.current++;
    setPreview(undefined); setFeedback([]);
    explicitInput.current = !!text;
    setFromAssistant(false);
    setInstruction(text);
  }
  async function run() {
    if (!file || busy || cancel.current) return;
    explicitInput.current = false;
    const controller = new AbortController();
    cancel.current = controller;
    const data = new FormData();
    data.set("file", file);
    data.set("instruction", instruction.trim());
    data.set("fixture", String(fixture));
    data.set("adaptive", String(adaptive && !model));
    data.set("expected_digest", digest);
    setSteps([]);
    setFilter("全部");
    fail("");
    working(true);
    show("正在核对文件摘要");
    try {
      setFeedback([]);
      const result = fromAssistant
        ? await directPlan(instruction, controller.signal)
        : await inspect(controller.signal);
      if (result.action !== "plan") {
        show(result.questions.join(" / "));
        return;
      }
      data.set("instruction", result.instruction || instruction.trim());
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
            if (ev.feedback)
              setFeedback((xs) => [
                ...xs,
                stage[ev.step] + " · " + ev.feedback,
              ]);
            show(stage[ev.step] + "已执行");
            setSteps((xs) => [...xs, stage[ev.step]]);
          } else if (ev.state === "stream")
            show("模型响应中 · 第 " + ev.turn + " 轮");
          else if (ev.state === "complete" && ev.id) {
            await load(ev.id);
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
      {r && <div className="r15-summary">
        <strong>{r.meta[0]} · {r.meta[1].slice(0,12)} · {r.meta[2]==="synthetic" ? "合成样板" : "登记原板"}</strong>
        <p>共 {r.rows.length} 项，{r.rows.filter(x=>x.status==="FAIL").length} 项异常，
          {r.rows.filter(x=>!["PASS","FAIL"].includes(x.status)).length} 项待核或阻断。
          有效引用 {r.effective} 项。可在「报告追问」中定位问题。</p>
      </div>}
      <Assistant14 key={p+":"+digest+":"+key}
        project={p} locked={busy} digest={r?.sha256 || ""} report={key}
        board={digest} selected={row?.id || ""} rows={r?.rows || []}
        stages={stage} labels={label} onLocate={locate}
        onPlan={text=>{inputRevision.current++;setPreview(undefined);setFeedback([]);setFromAssistant(!!text);setInstruction(text);}}
      />
      <div className="r7-intent">
        <label htmlFor="r7-task">评审指令</label>
        <input
          id="r7-task"
          maxLength={240}
          disabled={busy}
          value={instruction}
          onChange={(e) => manual(e.target.value)}
        />
        <button
          disabled={busy}
          onClick={() => manual("检查走线间距和铜层分布")}
        >
          几何专项
        </button>
        <button
          disabled={busy}
          onClick={() => manual("核查引用来源与撤回记录")}
        >
          引用专项
        </button>
        <button
          disabled={busy || !instruction.trim()}
          onClick={() => (fromAssistant ? directPlan(instruction) : inspect()).catch(problem)}
        >
          核对计划
        </button>
      </div>
      <small>
        授权本机模型可读取评审指令。工程文件留在本机，离线模式按确定性流程计算。
      </small>
      <div className="r11-dialog">
        <small aria-live="polite">{preview?.memory === "recalled" ? "已补全 · " + preview.instruction : preview?.memory === "stored" ? "本项目可在 5 分钟内补充单位、数值或温区" : "支持在本项目内追问或更正工艺条件"}</small>
        <button disabled={busy} onClick={async()=>{
          try {
            const response=await fetch("/api/"+p+"/r11/dialog/clear",{method:"POST",headers:{"X-MFG":"local","Content-Type":"application/json"},body:"{}"});
            if(!response.ok) throw Error("清除失败");
            setPreview(undefined);manual("");show("已清除本项目临时记忆");
          }catch(e){problem(e)}
        }}>清除临时记忆</button>
      </div>
      {preview && <PlanView plan={preview} />}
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
              const chosen = e.target.files?.[0];
              e.target.value = "";
              if (chosen) void attach(chosen);
            }}
          />
        </label>
        <button disabled={busy} className="outlineBtn" onClick={()=>attach(undefined,true)}>使用合成样板</button>
        {!r && history.length>0 && <button disabled={busy} onClick={()=>{
          selectFile(undefined);setDigest("");setFixture(false);manual("");
          open(history[0].id).catch(problem);
        }}>返回历史报告</button>}
        <span>{file ? file.name+" · "+digest.slice(0,10) : "KiCad 20171130"}</span>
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
      {!model && <label className="r7-demonstration">
        <input type="checkbox" style={{width:"auto"}} checked={adaptive} disabled={busy} onChange={e=>setAdaptive(e.target.checked)} />
        优先执行专项检查，保留全部必需步骤
      </label>}
      <label className="r7-demonstration">
        <input
          type="checkbox"
          disabled={busy}
          checked={fixture}
          onChange={(e) => setFixture(e.target.checked)}
        />
        载入合成工艺数据（仅限 control 标尺，残氧分辨率和不确定度各 1 ppm）
      </label>
      <small data-testid="r6-progress" aria-live="polite">
        {message}
      </small>
      {steps.length > 0 && (
        <p className="r7-steps" aria-label="执行记录">
          {steps.join(" → ")}
        </p>
      )}
      {feedback.length > 0 && (
        <details>
          <summary>工具反馈</summary>
          {feedback.map((x) => (
            <p key={x}>{x}</p>
          ))}
        </details>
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
                setPreview(undefined);
                setFeedback([]);
                if (key !== e.target.value) {
                  selectFile(undefined); setDigest(""); setFixture(false);
                  if (fromAssistant) manual("");
                  open(e.target.value).catch(problem);
                }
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
          {r.scheduling?.length ? <details>
            <summary>离线调度 · 初始 {r.scheduling[0].candidates} 种合法顺序</summary>
            <p>原序 {r.scheduling[0].reference.map(k=>stage[k]).join(" → ")}</p>
            <p>实际 {r.scheduling.map(step=>stage[step.order[0]]).join(" → ")}</p>
            <small>只比较专项出现的先后，不代表精度或耗时提升。</small>
          </details> : null}
          {r.extras?.design && <section className="r12-review">
            <strong>网表拒合 · 设计坐标已独立核对</strong>
            <p>PCB 共 {r.extras.design.modules} 个封装，网表共 {r.extras.design.symbols} 个元件。{r.extras.design.comparisons.package_conflict} 个同名位号封装标识不一致。禁止将模块原点作为机器贴装中心。</p>
            {!!r.reading?.length && <details><summary>候选资料 · 未批准</summary>
            {r.reading.map(c=><p key={c.id}>{c.condition}<br/><small>KiCad pcbnew · {c.version.slice(0,10)} · L{c.lines.join("–")}</small></p>)}
            </details>}
          </section>}
          {r.plan && <section className="r11-forms">
            <strong>试产准备 · HOLD</strong>
            <p>当前版 {r.sha256.slice(0,12)} · {r.rows.filter(x=>x.status!=="PASS").length} 项仍需核查。实测和签审栏待补，所有文件均为可编辑草案。</p>
            <div className="r6-bar">
              {Object.entries({PFMEA:"PFMEA",SOP:"作业指导书",Control:"控制计划",FAI:"首件检验","8D":"8D 整改"}).map(([kind,name])=>
              <a key={kind} href={"/api/"+p+"/r11/"+key+"/"+kind} download><Download/>{name}</a>)}
            </div>
          </section>}
          {r.plan && (
            <details>
              <summary>本次归档计划</summary>
              <PlanView plan={r.plan} />
            </details>
          )}
          {r.extras?.process && (
            <details>
              <summary>
                工艺目标 · {r.extras.process.complete ? "仅供复核" : "证据不齐"}
              </summary>
              {r.extras.process.checked.map((c) => (
                <p key={c.metric}>
                  {label[c.metric]} · {c.state} ·{" "}
                  {c.after == null ? "无候选" : c.after + " " + c.unit}
                </p>
              ))}
            </details>
          )}
          {r.extras?.uncertainty && <details>
            <summary>测量不确定度与同批工艺复算</summary>
            {[...r.extras.uncertainty.rows, ...(r.extras.uncertainty.coupled || [])].map(x=><p key={x.metric}>{label[x.metric] || x.metric} · {x.state} · {x.interval ? x.interval.join(" ～ ") + " " + x.unit : x.reason || "待补实测"}</p>)}
          </details>}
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
                      data-index={i}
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
            <section ref={details}>
              <h2>
                {label[row.rule] || row.rule} ·{" "}
                {row.value == null
                  ? "待核"
                  : Number(row.value.toPrecision(10)) + " " + row.unit}
              </h2>
              <Outline
                r={r}
                row={row}
                choose={(i) => {
                  setFilter("全部");
                  focus(i);
                  edit(r.rows[i].review || "");
                  requestAnimationFrame(() =>
                    document
                      .querySelector(".r6-check.chosen")
                      ?.scrollIntoView({ block: "nearest" }),
                  );
                }}
              />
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
                  {row.followup && <p data-testid="recheck">前次已备注 · {row.followup.prior} → {row.status} · {row.followup.status} · 未关闭</p>}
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
