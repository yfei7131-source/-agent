import { useEffect, useRef, useState } from "react";
import { ArrowUp, Crosshair, MessageCircle, RotateCcw } from "lucide-react";
import "./assistant14.css";

type Mode = "plan" | "report" | "local" | "deepseek";
type Item = {id: string; rule: string; domain: string; status: string};
type Message = {
  question: string;
  mode: Mode;
  answer: string;
  ids?: string[];
  order?: string[];
  alternatives?: number;
  pending?: boolean;
};
type Props = {
  project: string;
  digest: string;
  report: string;
  board: string;
  selected: string;
  rows: Item[];
  stages: Record<string, string>;
  labels: Record<string, string>;
  locked: boolean;
  onPlan: (instruction: string) => void;
  onLocate: (id: string) => void;
};
const names = {plan:"评审计划", report:"报告追问", local:"本机 Qwen", deepseek:"DeepSeek"};
const samples = {
  plan:["帮我检查这块 PCB 有哪些制造风险", "检查板框和走线间距", "只检查钢网开口", "检查回流焊"],
  report:["有哪些风险", "钢网缺什么", "这项怎么改", "上次遗留", "引用来源"],
  local:["解释钢网面积比", "SPI 和 AOI 各检查什么？"],
  deepseek:["解释回流焊的预热阶段"],
};
const sessionId = () => crypto.randomUUID().replaceAll("-", "");
export function Assistant14(props: Props) {
  const {project, digest, report, board, selected, rows, stages, labels, locked} = props;
  const [mode, choose] = useState<Mode>(report ? "report" : "plan");
  const [session, reset] = useState(sessionId);
  const [draft, write] = useState("");
  const [turns, update] = useState<Message[]>([]);
  const [pending, wait] = useState(false);
  const [notice, inform] = useState("");
  const [cloud, allowCloud] = useState(false);
  const active = useRef<AbortController | null>(null);
  const feed = useRef<HTMLDivElement>(null);
  const url = "/api/" + project + "/r14/turn";
  const busy = locked || pending;
  const selectedRow = rows.find(r => r.id === selected);
  useEffect(() => {
    const request = new AbortController();
    fetch("/api/r9/user", {signal: request.signal, cache:"no-store"})
      .then(r => r.ok ? r.json() : null)
      .then(v => allowCloud(v?.publicQuestions === true && v?.mode === "hybrid" && v?.state === "READY"))
      .catch(() => {});
    return () => {request.abort(); active.current?.abort()};
  }, [project]);
  useEffect(() => {
    const node = feed.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [turns]);
  const post = (fields: object, signal?: AbortSignal) => fetch(url, {
    method:"POST", headers:{"Content-Type":"application/json","X-MFG":"local"},
    body:JSON.stringify({session,...fields}), signal,
  });
  async function clear() {
    if (busy || active.current) return;
    wait(true);
    try {
      for (const hash of new Set([board, ""])) {
        if (!(await post({kind:"clear", board:hash})).ok) throw Error();
      }
      reset(sessionId()); update([]); write(""); inform(""); props.onPlan("");
    } catch { inform("清除失败，临时上下文可能仍在。"); }
    finally { wait(false); }
  }
  async function send(value: string) {
    const text = value.trim();
    if (!text || busy || active.current) return;
    if (/sk-[a-z0-9_-]{8,}|bearer\s|api[ _-]?key\s*[:=]|密码[:：]/i.test(text)) {
      inform("请勿在对话中输入凭据。"); write(""); return;
    }
    if (mode === "report" && !report) {inform("请先完成一次评审或打开历史报告。");return;}
    if (mode === "deepseek" && (!cloud || !window.confirm(
      "仅向 DeepSeek 发送以下公开问题，不携带附件或历史。请确认不含工程、个人或受限资料。\n\n"+text
    ))) return;
    const ctrl = new AbortController();
    active.current = ctrl;
    const prior = turns.slice(-11);
    const draw = (patch: Partial<Message>) => update([...prior,
      {mode,question:text,answer:"",...patch}]);
    wait(true); write(""); inform(""); draw({pending:true});
    if (mode === "plan") props.onPlan("");
    try {
      const fields = mode === "report" ? {report, row:selected, board:digest}
        : mode === "plan" ? {board} : mode === "deepseek" ? {confirm_public:true} : {};
      const res = await post({kind:mode,text,...fields},ctrl.signal);
      if (!res.ok) {
        const err = await res.json().catch(()=>({}));
        throw Error(typeof err.detail === "string" ? err.detail : "请核对模式、项目和输入。");
      }
      if (mode === "local" && res.body) {
        const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
        let buffer = "", answer = "", complete = false;
        for (;;) {
          const {done,value} = await reader.read();
          if (done) break;
          const lines = (buffer+value).split("\n");
          buffer = lines.pop() || "";
          for (const line of lines) {
            const ev = JSON.parse(line);
            if (ev.error) throw Error(ev.error);
            if (ev.done) complete = true;
            if (ev.delta) { answer += ev.delta; draw({answer,pending:true}); }
          }
        }
        if (!complete) throw Error("本机响应中断，未完成。");
        draw({answer});
      } else {
        const data = await res.json();
        if (ctrl.signal.aborted) throw Error("已停止");
        if (mode === "plan" && data.plan?.action === "plan") {
          props.onPlan(data.plan.instruction);
        }
        draw({answer:data.answer,ids:data.rows,order:data.schedule?.order,
          alternatives:data.schedule?.candidates});
      }
    } catch(e) {
      draw({answer:ctrl.signal.aborted ? "已停止。" : e instanceof Error ? e.message : "请求未完成。"});
    } finally {active.current = null; wait(false);}
  }
  return <section className="assistant14" aria-label="工程助手">
    <a href="/deepseek" target="_blank" rel="noreferrer">DeepSeek 对话与钢网工具 ↗</a>
    <div className="a14-head"><MessageCircle/><strong>工程助手</strong>
      <span>本机工程 · HOLD</span>
      <button disabled={busy} onClick={clear} aria-label="清除工程对话"><RotateCcw/>清空</button>
    </div>
    <div className="a14-modes">
      {(Object.keys(names) as Mode[]).map(k=>
        <button key={k} aria-pressed={k===mode}
          disabled={busy || (k==="deepseek" && !cloud) || (k==="report" && !report)}
          onClick={()=>{choose(k);write("");inform("");}}>
          {names[k]}{k==="deepseek" && !cloud ? " · 请配置" : ""}
        </button>)}
    </div>
    {turns.length>0 && <div ref={feed} className="a14-feed" role="log" aria-live="polite">
      {turns.map((m,n)=><div key={n}>
        <div className="a14-question">{m.question}</div>
        <small>{names[m.mode]}{m.mode==="local" || m.mode==="deepseek" ? " · 模型解释，仅供参考" : ""}</small>
        <div className="a14-answer">{m.answer || (m.pending ? "处理中…" : "")}</div>
        {m.order && <small>离线预排 · {m.alternatives} 种合法顺序 · {m.order.map(k=>stages[k] || k).join(" → ")}</small>}
        {m.ids && m.ids.length>0 && <div className="a14-links">
          {m.ids.map(id=>rows.find(r=>r.id===id)).map(r=>r &&
            <button key={r.id} disabled={busy} onClick={()=>props.onLocate(r.id)}>
              <Crosshair/>{labels[r.rule] || r.rule} · {r.status}
            </button>)}
        </div>}
      </div>)}
    </div>}
    <div className="a14-samples">
      {samples[mode].map(s=><button key={s} disabled={busy} onClick={()=>send(s)}>{s}</button>)}
    </div>
    <div className="a14-input">
      <textarea disabled={busy} rows={2} aria-label="工程助手提问" value={draft}
        placeholder={mode==="plan" ? "说明检查对象和要求，补充问题可直接回答…" :
          mode==="report" ? "问这份报告里的问题，或追问选中项…" : "输入通用问题，不要粘贴密钥或工程资料…"}
        maxLength={mode==="plan" || mode==="report" ? 240 : 800}
        onChange={e=>write(e.target.value)}
        onKeyDown={e=>{
          if (e.key==="Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault(); void send(draft);
          }
        }}/>
      {pending ? <button onClick={()=>active.current?.abort()}>停止回答</button> :
        <button className="primary" aria-label="提交问题" disabled={busy || !draft.trim()} onClick={()=>send(draft)}><ArrowUp/></button>}
    </div>
    <small>{mode==="plan" ? "仅生成计划。确认下方指令与原件后点击「开始评审」。" :
      mode==="report" ? "报告 "+digest.slice(0,12)+" · 选中 "+(selectedRow?.id || "无")+" · 按服务器现存记录查询" :
      mode==="local" ? "仅发给本机 Qwen，5 分钟内最多记忆 3 轮。不能操作工具。" :
      "单次公开问题，逐条确认，不含本地对话和文件。"}</small>
    {notice && <div role="alert">{notice}</div>}
  </section>;
}
