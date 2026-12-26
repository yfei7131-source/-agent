import { useState, useEffect, useRef } from "react";
import {
  ArrowUp,
  Square,
  ArrowUpRight,
  FolderOpen,
  ScanLine,
  Box,
  Undo2,
  FileDown,
  Layers3,
  PanelTop,
  Plus,
  Cpu,
  Usb,
  MessagesSquare,
  SlidersHorizontal,
  ClipboardCheck,
  BookOpen,
  Power,
} from "lucide-react";
import { UserModels } from "./UserModels";
import "./studio15.css";
type Row = Record<string, any>;
const uid = () => crypto.randomUUID().replaceAll("-", "");
const prompts = [
  "请计算钢网厚0.1mm，矩形开口长0.5mm，宽0.3mm的面积比、宽厚比和体积",
  "请评审当前PCB并生成NPI报告",
  "分析当前工艺和载具设计，复验改版",
];
const views = ["任务", "工程", "设计", "制品", "复验", "设置"];
const marks = [
  MessagesSquare,
  Layers3,
  Box,
  FileDown,
  BookOpen,
  SlidersHorizontal,
];
const states: Row = {
  SUCCESS: "已核算",
  CLARIFY: "需补充",
  BLOCKED: "已阻断",
  RUNNING: "执行中",
  CANCELLED: "已取消",
  INTERRUPTED: "已中断",
  FAIL: "不符",
  PASS: "设计自检",
  UNKNOWN: "缺证",
  REVIEW: "待复核",
};
function dump(x: any) {
  return JSON.stringify(x, null, 2);
}
async function request(url: string, data?: any) {
  const r = await fetch(url, {
    method: data ? "POST" : "GET",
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
      (await r.json().catch(() => ({}))).detail || "请求未执行 · " + r.status,
    );
  return r.json();
}
function Board({
  index,
  pick,
  select,
}: {
  index: Row;
  pick?: Row;
  select: (r: Row) => void;
}) {
  const [space, tilt] = useState(false);
  const canvas = useRef<HTMLCanvasElement>(null);
  const coords = (x: number, y: number, z = 0) =>
    space ? [x * 0.86 - y * 0.53, x * 0.3 + y * 0.47 + z] : [x, y];
  const points = index.outline.flat().map(([x, y]: number[]) => coords(x, y)),
    xs = points.map((a: number[]) => a[0]),
    ys = points.map((a: number[]) => a[1]);
  const start = [Math.min(...xs), Math.min(...ys)],
    scale = Math.min(
      940 / (Math.max(...xs) - start[0]),
      460 / (Math.max(...ys) - start[1]),
    );
  function pt(xy: number[], z = 0) {
    const [x, y] = coords(xy[0], xy[1], z);
    return [30 + (x - start[0]) * scale, 28 + (y - start[1]) * scale] as const;
  }
  useEffect(() => {
    const c = canvas.current!.getContext("2d")!;
    c.clearRect(0, 0, 1000, 540);
    function line(a: number[], b: number[], col: string, w: number, z = 0) {
      c.beginPath();
      c.moveTo(...pt(a, z));
      c.lineTo(...pt(b, z));
      c.strokeStyle = col;
      c.lineWidth = w;
      c.stroke();
    }
    for (const [a, b] of index.outline) {
      if (space) line(a, b, "#174b51", 6, 2);
      line(a, b, "#b3ded2", 2);
    }
    for (const row of index.rows) {
      if (row.end)
        line(
          row.xy,
          row.end,
          row.layer === "F.Cu" ? "#6bc0a1" : "#477d93",
          Math.max(0.95, scale * row.value),
          space && row.layer === "B.Cu" ? 1 : 0,
        );
      if (row.rule === "drill") {
        c.beginPath();
        c.arc(...pt(row.xy), 2.6, 0, 7);
        c.fillStyle = row.status === "FAIL" ? "#fbab66" : "#cadacc";
        c.fill();
      }
    }
    if (pick?.xy) {
      c.beginPath();
      c.arc(...pt(pick.xy), 12, 0, 7);
      c.strokeStyle = "#fff";
      c.lineWidth = 4;
      c.stroke();
    }
  });
  return (
    <>
      <div className="sbar">
        <b>板系 · mm</b>
        <button onClick={() => tilt(!space)}>
          <Box />
          {space ? "二维视图" : "三维投影"}
        </button>
        <small>{space ? "分层示意，未测高度" : "橙色为不匹配孔"}</small>
      </div>
      <canvas
        aria-label="对象定位图"
        width="1000"
        height="540"
        ref={canvas}
        onClick={(e) => {
          const box = e.currentTarget.getBoundingClientRect(),
            x = ((e.clientX - box.left) * 1000) / box.width,
            y = ((e.clientY - box.top) * 540) / box.height;
          let d = Infinity,
            hit;
          for (const row of index.rows) {
            if (!row.xy) continue;
            const [u, v] = pt(row.xy);
            const dist = Math.hypot(u - x, v - y);
            if (dist < d) {
              d = dist;
              hit = row;
            }
          }
          if (hit) select(hit);
        }}
      />
    </>
  );
}
export function Studio15({ p, go }: { p: string; go: (t: string) => void }) {
  const base = "/api/" + p,
    root = base + "/r15",
    api = (path: string, data?: any) => request(root + path, data);
  const [view, V] = useState("任务"),
    [ctx, C] = useState<Row>({}),
    [turns, T] = useState<Row[]>([]),
    [sessions, S] = useState<Row[]>([]),
    [sid, I] = useState(uid),
    [text, X] = useState(""),
    [mode, M] = useState("offline"),
    [busy, B] = useState(""),
    [error, E] = useState(""),
    [pending, A] = useState(""),
    [progress, P] = useState<string[]>([]),
    [index, J] = useState<Row>(),
    [focus, F] = useState<Row>(),
    [query, Q] = useState(""),
    [kind, K] = useState(""),
    [design, D] = useState<Row>(),
    [img, H] = useState<Row>(),
    [packet, U] = useState(""),
    [version, W] = useState("");
  const file = useRef<HTMLInputElement>(null),
    documents = useRef<HTMLInputElement>(null),
    tail = useRef<HTMLDivElement>(null),
    photo = useRef<HTMLCanvasElement>(null),
    loading = useRef(false);
  async function guard(name: string, fn: () => Promise<any>) {
    if (loading.current) return;
    loading.current = true;
    E("");
    B(name);
    try {
      await fn();
    } catch (e: any) {
      E(e.message || "服务中断，请检查本机端口");
    } finally {
      loading.current = false;
      B("");
    }
  }
  async function refresh(key = "") {
    const x = await api("/context" + (key ? "?key=" + key : ""));
    C(x);
    W(x.id || "");
    D(undefined);
    J(undefined);
    F(undefined);
    Q("");
    K("");
    H(undefined);
    U("");
    if (x.id) {
      const idx = await api("/index/" + x.id);
      if (idx.rows) {
        J(idx);
        F(idx.rows.find((a: Row) => a.status === "FAIL") || idx.rows[0]);
      }
    }
  }
  async function load(id?: string) {
    const list = await api("/agent");
    S(list.sessions);
    const active = id || list.sessions[0]?.session;
    if (active) {
      I(active);
      const t = (await api("/agent/" + active)).turns;
      T(t);
      A(t.at(-1)?.state === "RUNNING" ? t.at(-1).id : "");
    }
  }
  useEffect(() => {
    void guard("恢复工作区", async () => {
      await refresh();
      await load();
    });
  }, [p]);
  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(() => {
      api("/agent/" + sid)
        .then((r) => {
          T(r.turns);
          if (
            r.turns.some((x: Row) => x.id === pending && x.state !== "RUNNING")
          )
            A("");
        })
        .catch(() => {});
    }, 700);
    return () => clearInterval(timer);
  }, [pending, sid]);
  useEffect(() => {
    if (view === "任务") tail.current?.scrollIntoView({ block: "nearest" });
  }, [turns.length, view, busy]);
  function send(resume = "") {
    const value = text.trim() || (resume ? "继续" : "");
    if (!value || busy || pending) return;
    if (
      mode === "deepseek" &&
      !confirm(
        "向 DeepSeek 官方接口发送本次公开问题、最近三轮已公开问答及最小工具回执。工程文件与私有结果留在本机。可能按轮计费，继续前请核对以下内容是否可公开。\n\n" +
          value,
      )
    )
      return;
    void guard("规划与调用", async () => {
      const id = uid();
      X("");
      A(id);
      try {
        await api("/agent", {
          session: sid,
          id,
          text: value,
          mode,
          confirm_public: mode === "deepseek",
          ...(resume ? { resume } : {}),
        });
      } catch (e) {
        X(value);
        throw e;
      } finally {
        A("");
        await load(sid);
      }
    });
  }
  function review(source?: string) {
    void guard("本机联合评审", async () => {
      V("工程");
      P(["核对来源"]);
      const f = new FormData();
      if (source) {
        const raw = await fetch(root + "/public/" + source);
        if (!raw.ok) throw Error("公开原板不可用");
        f.append("file", await raw.blob(), source + ".kicad_pcb");
        if (source === "Sofle") f.append("published_cam", "true");
      } else {
        if (!file.current?.files?.length)
          throw Error("请选择已登记的 KiCad 文件");
        f.append("file", file.current.files[0]);
        for (const x of Array.from(documents.current?.files || []))
          f.append("attachments", x);
      }
      f.append("instruction", "分析走线铜层与间距，复验改版");
      f.append("adaptive", "true");
      f.append("detailed", "true");
      const resp = await fetch(base + "/r6", {
        method: "POST",
        body: f,
        headers: { "X-MFG": "local" },
      });
      if (!resp.ok) throw Error((await resp.json()).detail || "文件校验失败");
      const rd = resp.body!.pipeThrough(new TextDecoderStream()).getReader();
      let carry = "",
        id = "";
      for (;;) {
        const { value, done } = await rd.read();
        if (done) break;
        const rows = (carry + value).split("\n");
        carry = rows.pop()!;
        for (const line of rows) {
          if (!line) continue;
          const a = JSON.parse(line);
          P((x) => [...x, a.tool || a.name || a.state]);
          if (a.state === "complete") id = a.id;
        }
      }
      if (!id)
        throw Error(
          "未生成新版本。请检查取消状态、文件摘要、CAM 组合或 CSV 表头与单位。",
        );
      await refresh();
      P((x) => [...x, "已保存"]);
    });
  }
  const rows: Row[] =
    index?.rows.filter(
      (r: Row) =>
        (!kind || r.domain === kind) &&
        (!query ||
          [r.locator, r.label, r.ref, r.rule, r.status]
            .join(" ")
            .toLowerCase()
            .includes(query.toLowerCase())),
    ) || [];
  const current = ctx.id && ctx.id === ctx.history?.[0];
  async function picture(form: HTMLFormElement) {
    if (!focus) throw Error("请先导入实板并选择关联对象");
    let f = new FormData(form),
      blob = f.get("photo") as File;
    if (
      !blob.size ||
      blob.size > 6000000 ||
      !["image/jpeg", "image/png"].includes(blob.type)
    )
      throw Error("请选择 6 MB 内的 PNG 或 JPEG");
    const bm = await createImageBitmap(blob);
    const a = photo.current!,
      c = a.getContext("2d")!,
      s = Math.min(640 / bm.width, 640 / bm.height, 1);
    a.width = Math.round(s * bm.width);
    a.height = Math.round(s * bm.height);
    c.fillStyle = "white";
    c.fillRect(0, 0, a.width, a.height);
    c.drawImage(bm, 0, 0, a.width, a.height);
    bm.close();
    const px = c.getImageData(0, 0, a.width, a.height).data;
    let rgb = "";
    for (let i = 0; i < px.length; i += 4)
      rgb += String.fromCharCode(px[i], px[i + 1], px[i + 2]);
    const x = await api("/visual/" + version, {
      kind: f.get("kind"),
      object: focus.locator,
      label: f.get("label"),
      width: a.width,
      height: a.height,
      rgb: btoa(rgb),
    });
    H(x);
    c.lineWidth = 2;
    c.strokeStyle = "#fc781b";
    for (const {
      box: [l, t, r, b],
    } of x.candidates)
      c.strokeRect(l, t, r - l, b - t);
    C(await api("/context?key=" + version));
  }
  const viewTo = (t: string) => {
    V(t);
    E("");
  };
  const noBoard = (
    <button className="solid" onClick={() => viewTo("工程")}>
      <FolderOpen />
      导入原板
    </button>
  );
  return (
    <div className="studio">
      <div className="sbar topline">
        <strong>Ω　工程助手</strong>
        <small>R15</small>
        <span className="hold">HOLD</span>
        <span className="push" />
        <a href="/deepseek">
          DeepSeek <ArrowUpRight />
        </a>
        <button
          title="退出桌面软件"
          onClick={() =>
            void guard("退出", async () => {
              await request("/desktop-exit", {});
              document.body.textContent = "本机服务已退出，可以关闭页面。";
            })
          }
        >
          <Power />
        </button>
      </div>
      <nav>
        {views.map((s, i) => {
          const Icon = marks[i];
          return (
            <button key={s} aria-pressed={view === s} onClick={() => viewTo(s)}>
              <Icon />
              {s}
            </button>
          );
        })}
      </nav>
      <div className="sbar crumb">
        {ctx.id ? (
          <>
            <Cpu />
            <b>{ctx.meta[0]}</b>
            <code>{ctx.meta[1].slice(0, 9)}</code>
            <small>{current ? "当前版" : "历史快照 · 对话仍使用当前版"}</small>
            <select
              disabled={!!busy}
              value={version}
              onChange={(e) =>
                void guard("切换版本", () => refresh(e.target.value))
              }
            >
              {ctx.history.map((v: string, i: number) => (
                <option key={v} value={v}>
                  {i ? "历史" : "最新"} · {v.slice(0, 7)}
                </option>
              ))}
            </select>
            <button onClick={() => go("原板复验")}>完整评审 ↗</button>
          </>
        ) : (
          <>
            <small>尚未载入原板 · 可先离线计算</small>
            {view !== "工程" && noBoard}
          </>
        )}
      </div>
      {busy && (
        <div className="sbar activity" role="status">
          <span className="pulse" />
          {busy}{" "}
          {busy === "本机联合评审" && (
            <button onClick={() => void request(base + "/r6/stop", {})}>
              停止评审
            </button>
          )}
        </div>
      )}
      {error && (
        <div role="alert" className="warn">
          {error}
        </div>
      )}
      {view === "任务" && (
        <>
          <div className="sbar">
            <select
              disabled={!!busy || !!pending}
              aria-label="工程会话"
              value={sid}
              onChange={(e) =>
                void guard("读取记录", () => load(e.target.value))
              }
            >
              {!sessions.some((t) => t.session === sid) && (
                <option value={sid}>新工程会话</option>
              )}
              {sessions.map((s) => (
                <option key={s.session} value={s.session}>
                  {s.text.slice(0, 26)}
                </option>
              ))}
            </select>
            <button
              disabled={!!busy || !!pending}
              onClick={() => {
                I(uid());
                T([]);
                X("");
              }}
            >
              <Plus />
              新会话
            </button>
          </div>
          {!turns.length && (
            <div className="intro">
              <div className="emblem">
                <Cpu />
              </div>
              <h1>这次要复核什么？</h1>
              <p>以当前工程为依据，计算和原始观测始终由本机保管。</p>
              <div className="queries">
                {prompts.map((s, i) => (
                  <button key={s} onClick={() => X(s)}>
                    <b>{["开口复算", "实板评审", "改版追踪"][i]}</b>
                    {s}
                    <ArrowUpRight />
                  </button>
                ))}
              </div>
            </div>
          )}
          {turns.map((t) => (
            <div className="turn" key={t.id}>
              <div className="question">{t.text}</div>
              <div className="sbar">
                <strong>
                  {t.mode === "deepseek" ? "DeepSeek" : "本机引擎"}
                </strong>
                <small>
                  {states[t.state] || t.state} · {t.cost / 1000000} 元
                </small>
              </div>
              {t.plan?.length > 0 && (
                <p className="route">{t.plan.join("　→　")}</p>
              )}
              {t.steps?.map((s: Row, i: number) => (
                <details key={i}>
                  <summary>
                    {i + 1}　{s.name}　{states[s.state] || s.state}
                  </summary>
                  <pre>{dump({ 输入: s.input, 输出: s.output })}</pre>
                </details>
              ))}
              <p className="answer">{t.answer}</p>
              {!!t.rounds?.length && (
                <details>
                  <summary>费用与回执 · {t.rounds.length} 轮</summary>
                  <pre>{dump(t.rounds)}</pre>
                </details>
              )}
              {["CANCELLED", "INTERRUPTED", "BLOCKED"].includes(t.state) && (
                <button disabled={!!busy} onClick={() => send(t.id)}>
                  <Undo2 />
                  续作
                </button>
              )}
            </div>
          ))}
          <div ref={tail} />
          <div className="composer">
            <textarea
              aria-label="工程问题"
              rows={3}
              maxLength={1500}
              placeholder="描述尺寸、约束、目标或要复验的问题…"
              value={text}
              onChange={(e) => X(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  send();
                }
              }}
            />
            <div className="sbar">
              <select
                aria-label="推理模式"
                disabled={!!busy}
                value={mode}
                onChange={(e) => M(e.target.value)}
              >
                <option value="offline">离线 · 本机规则</option>
                <option value="deepseek">DeepSeek · 自主选具</option>
              </select>
              <span className="push" />
              {pending ? (
                <button
                  onClick={() =>
                    void api("/agent/" + sid + "/cancel", {
                      id: pending,
                    }).catch((e) => E(e.message))
                  }
                >
                  <Square />
                  停止调用
                </button>
              ) : (
                <button
                  className="solid"
                  aria-label="提交工程问题"
                  disabled={!!busy || !text.trim()}
                  onClick={() => send()}
                >
                  <ArrowUp />
                  提交
                </button>
              )}
            </div>
          </div>
          <small>
            {mode === "offline"
              ? "离线规则不调用大模型。未安装可选本机权重时仍可复算和导出。"
              : "首次使用请在设置中选择混合模式、配钥并设个人限额。仅发送获准公开内容。"}
          </small>
        </>
      )}
      {view === "工程" && (
        <>
          <h2>联合评审</h2>
          <p>
            使用内置 MIT 授权的 Sofle 实板设计，依次导入两版。新版同时校核公开
            CAM。
          </p>
          <div className="sbar">
            <button disabled={!!busy} onClick={() => review("prior")}>
              <Layers3 />
              导入前版
            </button>
            <button
              disabled={!!busy}
              className="solid"
              onClick={() => review("Sofle")}
            >
              导入新版与 CAM
            </button>
            <a href="/quick">CSV 与线宽速查 ↗</a>
          </div>
          <details>
            <summary>导入已登记原板与配套资料</summary>
            <p>
              双面 KiCad 20171130 已登记样本。配套文件可选
              bom.csv、positions.csv、stencil.csv 和同版四件
              CAM。锚点模板只能用作核对。
            </p>
            <label>
              原板
              <input ref={file} type="file" accept=".kicad_pcb" />
            </label>
            <label>
              配套资料
              <input
                ref={documents}
                type="file"
                multiple
                accept=".csv,.gtl,.gbl,.gm1,.drl"
              />
            </label>
            <button disabled={!!busy} onClick={() => review()}>
              核验并导入
            </button>
            {index && (
              <div className="sbar">
                {["bom", "positions", "stencil"].map((k) => (
                  <a key={k} href={root + "/template/" + version + "/" + k}>
                    {k} 模板
                  </a>
                ))}
              </div>
            )}
          </details>
          {!!progress.length && <p className="route">{progress.join(" → ")}</p>}
          {index && (
            <>
              <div className="metrics">
                {[
                  ["铜段", index.counts.tracks],
                  ["焊盘", index.counts.pads],
                  ["孔", index.counts.holes],
                  ["不符", index.states.FAIL || 0],
                ].map(([n, v]) => (
                  <div key={n}>
                    <small>{n}</small>
                    <strong>{v}</strong>
                  </div>
                ))}
              </div>
              {index.cam.state === "REJECT_CAM" && (
                <div className="warn">
                  CAM 冲突已阻断。孔匹配 {index.cam.drill.matched} /{" "}
                  {index.cam.drill.eda}，板框 {index.cam.profile.matched} /{" "}
                  {index.cam.profile.board}。须核对导出版本与坐标原点。
                </div>
              )}
              <Board index={index} pick={focus} select={F} />
              {focus && (
                <div className="selection">
                  <b>
                    {focus.domain}　{focus.locator}　{states[focus.status]}
                  </b>
                  <p>
                    {focus.xy?.join(", ")} mm　{focus.basis}
                  </p>
                  {focus.action}
                </div>
              )}
              <div className="sbar">
                <select
                  aria-label="专业域"
                  value={kind}
                  onChange={(e) => K(e.target.value)}
                >
                  {["", "DFM", "DFA", "DFT", "SMT"].map((n) => (
                    <option key={n} value={n}>
                      {n || "全部域"}
                    </option>
                  ))}
                </select>
                <input
                  value={query}
                  placeholder="位号、网络、规则或 FAIL"
                  onChange={(e) => Q(e.target.value)}
                />
                <small>{rows.length} 项</small>
              </div>
              <div className="gridlist">
                {rows.slice(0, 160).map((r, i) => (
                  <button key={i} onClick={() => F(r)}>
                    <b>{r.rule}</b>
                    <span>{r.ref || r.label || r.locator}</span>
                    {states[r.status]}
                  </button>
                ))}
              </div>
              <details>
                <summary>图像区域与当前对象关联</summary>
                <p>本机提取像素候选区域。测量值需手填单位，不据图像签审。</p>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const target = e.currentTarget;
                    void guard("图像复核", () => picture(target));
                  }}
                >
                  <select name="kind">
                    <option value="drawing">图纸</option>
                    <option value="equipment">设备截图</option>
                    <option value="defect">缺陷标记</option>
                  </select>
                  <input
                    type="file"
                    name="photo"
                    accept="image/png,image/jpeg"
                    required
                  />
                  <input name="label" placeholder="人工读数，例如 125 μm" />
                  <button>读取区域</button>
                </form>
                <canvas hidden={!img} ref={photo} />
                {img && <pre>{dump(img)}</pre>}
                {ctx.observations?.map((o: Row) => (
                  <small key={o.id}>
                    {o.object} · {o.kind} · {o.state} · {o.original}
                  </small>
                ))}
              </details>
              <details>
                <summary>配准、缺项与未匹配</summary>
                <pre>
                  {dump({
                    资料: index.attachments,
                    缺项: index.missing,
                    配准: index.cam,
                  })}
                </pre>
              </details>
            </>
          )}
        </>
      )}
      {view === "设计" && (
        <>
          <h2>工艺与候选几何</h2>
          {!version ? (
            noBoard
          ) : (
            <>
              <p>使用当前板版次生成参数与风险。STEP 供复核，禁止下发加工。</p>
              <div className="sbar">
                {Object.entries({
                  process: "SMT 工艺",
                  stencil: "钢网开口",
                  reflow: "回流载具",
                  wave: "波峰载具",
                }).map(([k, n]) => (
                  <button
                    key={k}
                    onClick={() =>
                      void guard("独立复算", async () =>
                        D({
                          ...(await api("/design/" + version + "/" + k)),
                          kind: k,
                        }),
                      )
                    }
                  >
                    {n}
                  </button>
                ))}
              </div>
              {design && (
                <div className="selection">
                  <b>{design.summary}</b>
                  <p>
                    {design.state} · {design.missing?.join(" / ")}
                  </p>
                  <div className="sbar">
                    {design.files?.map((s: string) => (
                      <a
                        key={s}
                        href={
                          root +
                          "/artifact/" +
                          version +
                          "/" +
                          design.kind +
                          "/" +
                          s.split("/").pop()
                        }
                      >
                        <FileDown />
                        {s.split("/").pop()}
                      </a>
                    ))}
                  </div>
                  <pre>{dump(design.metrics)}</pre>
                </div>
              )}
              <details>
                <summary>导入受控工艺观测 JSON</summary>
                <p>当前范围 {dump([p, ...ctx.meta])}</p>
                <textarea
                  rows={6}
                  value={packet}
                  onChange={(e) => U(e.target.value)}
                />
                <button
                  onClick={() =>
                    void guard("核验测量数据", async () =>
                      D({
                        ...(await api(
                          "/process/" + version,
                          JSON.parse(packet),
                        )),
                        kind: "process",
                      }),
                    )
                  }
                >
                  复算工艺窗口
                </button>
              </details>
            </>
          )}
        </>
      )}
      {view === "制品" && (
        <>
          <h2>版本制品</h2>
          {!version ? (
            noBoard
          ) : (
            <>
              <small>{ctx.sha256}</small>
              <div className="sbar">
                {["xlsx", "docx", "csv", "md"].map((k) => (
                  <a key={k} href={base + "/r6/" + version + "/" + k}>
                    <FileDown />
                    {k.toUpperCase()}
                  </a>
                ))}
                {index && (
                  <a href={root + "/review/" + version + ".csv"}>逐对象 CSV</a>
                )}
              </div>
              <h2>NPI 试产草案</h2>
              <div className="sbar">
                {["PFMEA", "Control", "SOP", "FAI", "8D"].map((k) => (
                  <a key={k} href={base + "/r11/" + version + "/" + k}>
                    {k} ↗
                  </a>
                ))}
              </div>
              <p>待补　{ctx.gaps.join(" / ")}</p>
              {ctx.rows.map((r: Row) => (
                <details key={r.id}>
                  <summary>
                    {r.domain}　{r.id}　{states[r.status] || r.status}
                  </summary>
                  <p>
                    {r.note}　{r.fix}
                  </p>
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      const note = new FormData(e.currentTarget).get("note");
                      void guard("保存备注", async () => {
                        await request(base + "/r6/" + version + "/note", {
                          row: r.id,
                          note,
                        });
                        C(await api("/context?key=" + version));
                      });
                    }}
                  >
                    <input
                      name="note"
                      maxLength={500}
                      defaultValue={r.review}
                      placeholder="填写复核意见"
                      required
                    />
                    <button>写入报告</button>
                  </form>
                </details>
              ))}
            </>
          )}
        </>
      )}
      {view === "复验" && (
        <>
          <h2>版本差异与经验</h2>
          {version && (
            <>
              <p>仅同项目、同规则及对象可比。所有关闭候选均需独立签审。</p>
              <pre>{dump(ctx.changes?.counts)}</pre>
              <details>
                <summary>逐项改版记录</summary>
                <pre>{dump(ctx.changes?.items)}</pre>
              </details>
              {ctx.suggestions.map((x: Row) => (
                <p className="selection" key={x.id}>
                  相似项 · {x.row}　{x.fix}　{x.role}
                </p>
              ))}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget;
                  void guard("记录经验", async () => {
                    await api("/memory/" + version, {
                      action: "record",
                      ...Object.fromEntries(new FormData(form)),
                    });
                    form.reset();
                    await refresh(version);
                  });
                }}
              >
                <select name="row">
                  {ctx.rows.map((r: Row) => (
                    <option key={r.id}>{r.id}</option>
                  ))}
                </select>
                {["原因", "纠正", "复验结果"].map((a, i) => (
                  <input
                    key={a}
                    name={["cause", "fix", "retest"][i]}
                    placeholder={a}
                    maxLength={320}
                    required
                  />
                ))}
                <button>记录本机经验</button>
              </form>
              {ctx.memory.map((m: Row) => (
                <div className="selection" key={m.id}>
                  <b>
                    {m.row} · {m.sha256.slice(0, 10)}
                  </b>
                  <p>
                    {m.cause} → {m.fix} → {m.retest}
                  </p>
                  <button
                    onClick={() =>
                      void guard("更新授权", async () => {
                        await api("/memory/" + version, {
                          target: m.id,
                          action: m.active ? "revoke" : "approve",
                          confirm: true,
                        });
                        await refresh(version);
                      })
                    }
                  >
                    {m.active ? "撤销复用" : "允许同项目参考"}
                  </button>
                </div>
              ))}
            </>
          )}
          <h2>专业来源 · 候选</h2>
          <p>检索候选不改变工程门限。当前已批准绑定 {ctx.approved || 0} 条。</p>
          {ctx.sources?.map((r: Row) => (
            <div key={r.id} className="sbar">
              <a target="_blank" rel="noreferrer" href={r.url}>
                {r.domain} · L{r.lines[0]} ↗
              </a>
              <span>{r.condition}</span>
              <button
                onClick={() => {
                  if (confirm("从本项目撤回此来源，重新导出时将排除它。"))
                    void guard("撤回", async () => {
                      await api("/withdraw", { source: r.id });
                      await refresh(version);
                    });
                }}
              >
                撤回
              </button>
            </div>
          ))}
          <a href={root + "/sources"}>导出当前来源索引</a>
        </>
      )}
      {view === "设置" && (
        <>
          <UserModels />
          <details>
            <summary>核销未决费用</summary>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const d = new FormData(e.currentTarget);
                if (confirm("已逐笔核对官方账单并确认实际费用？"))
                  void guard("对账", async () => {
                    await api("/reconcile", {
                      attempt: d.get("attempt"),
                      actual_micro: Number(d.get("amount")),
                      confirm: true,
                    });
                    V("任务");
                  });
              }}
            >
              <input name="attempt" placeholder="未决请求编号" required />
              <input
                name="amount"
                type="number"
                min="0"
                step="1"
                required
                placeholder="官方实际费用 · 微元"
              />
              <button>确认核销</button>
            </form>
          </details>
        </>
      )}
    </div>
  );
}
