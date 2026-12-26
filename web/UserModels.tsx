import { useEffect, useRef, useState } from "react";

type Price = { hit: [number, number]; miss: [number, number]; out: [number, number] };
type ModelRow = {
  provider: string;
  id: string;
  label: string;
  context: number;
  maxOutput: number;
  enabled: boolean;
  note: string;
  cnyPerMillion: Price;
};
type RequestRow = {
  attempt: string;
  ts: number;
  op: string;
  round: number;
  model: string;
  state: string;
  reserved_micro: number;
  settled_micro: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
};
type OpResult = {
  state: string;
  reason?: string;
  content?: string;
  finish?: string;
  frames?: number;
  roundCount?: number;
  cost_micro?: number;
  reserved_micro?: number;
  usage?: Record<string, number>;
  rounds?: Record<string, unknown>[];
  http_status?: number;
  seconds?: number;
};
type UserView = {
  round: string;
  priceTable: string;
  models: ModelRow[];
  selected: { provider: string; model: string };
  mode: string;
  modes: string[];
  key: { configured: boolean; tail: string; ttl: number };
  caps: {
    deepseek: number;
    qwen: number;
    total: number;
    authorized: { deepseek: number; qwen: number };
  };
  cost: {
    settled: number;
    reserved: number;
    committed: number;
    available: number;
    sealed: boolean;
  };
  proxy: string;
  sealed: boolean;
  state: string;
  busy: string;
  requests: RequestRow[];
  result?: OpResult;
  diag?: Record<string, unknown>;
  cancelled?: boolean;
};

const modeText: Record<string, string> = {
  local: "本地（默认，不发出云端请求）",
  hybrid: "混合（工程留在本机，可确认提交问题）",
  cloud: "云端（仅云端合成任务，工程接口关闭）",
};
const stateText: Record<string, string> = {
  NO_KEY: "请先填写并保存 API Key",
  LOCAL_MODE: "当前为本地模式；要用云端模型，请显式切换到「混合」或「云端」",
  NO_BUDGET: "费用上限已用完或被设为 0",
  READY: "已就绪",
  SEALED: "本轮账本已封账，不再发送",
  BUSY: "已有请求运行中",
};
const opText: Record<string, string> = {
  SUCCESS: "成功",
  FAILED: "失败（未自动重试）",
  UNKNOWN: "结果未知（已按最坏可能保留费用，不自动重试）",
  BLOCKED_BUDGET: "费用约束不满足，已在发送前停止",
  BLOCKED_STORAGE: "账本不可写，已停止",
  LOCAL_MODE: "本地模式：未发送任何云端请求",
  NO_KEY: "未配置密钥",
  SEALED: "账本已封账",
  CANCELLED: "已取消（取消后不再新增请求）",
  TOOL_MISMATCH: "模型未按要求调用白名单工具",
  LEDGER_ERROR: "结算失败",
};

const yuan = (n: number) => (n / 1000000).toFixed(6);

export function UserModels() {
  const [v, setV] = useState<UserView>();
  const [msg, setMsg] = useState("");
  const [keyInput, setKeyInput] = useState("");
  const [limitInput, setLimitInput] = useState("");
  const [proxyInput, setProxyInput] = useState("");
  const [running, setRunning] = useState("");
  const keyRef = useRef<HTMLInputElement>(null);

  async function call(op = "", params: Record<string, unknown> = {}) {
    setMsg("");
    try {
      const r = await fetch("/api/r9/user", {
        method: op ? "POST" : "GET",
        cache: "no-store",
        headers: op
          ? { "X-MFG": "local", "Content-Type": "application/json" }
          : undefined,
        body: op ? JSON.stringify({ op, ...params }) : undefined,
      });
      if (!r.ok) {
        setMsg(
          r.status === 403
            ? "会话校验失败，请刷新页面"
            : r.status === 413
              ? "输入过大"
              : "操作无效，请检查输入",
        );
        return;
      }
      const data: UserView = await r.json();
      setV(data);
      if (op === "key") setKeyInput("");
      if (op === "proxy") setProxyInput("");
      if (op === "") setMsg("");
    } catch {
      setMsg("本机服务不可用，未切换到其他线路");
    }
  }

  async function run(op: string) {
    if (running) return;
    setRunning(op);
    try {
      await call(op);
    } finally {
      setRunning("");
    }
  }

  useEffect(() => {
    void call();
  }, []);

  if (!v) return <p role="status">{msg || "正在读取本机模型设置…"}</p>;

  const current = v.models.find((m) => m.id === v.selected.model) || v.models[0];
  const p = current?.cnyPerMillion;
  const result = v.result;
  const diag = v.diag;

  return (
    <section
      data-testid="user-models13"
      style={{ maxWidth: 660, display: "grid", gap: 14, padding: "16px 0", overflowWrap: "anywhere" }}
    >
      <h2>国产大模型 · {v.round}</h2>
      <p>
        工程对话在工作台的「工程助手」。本页可配置模型，个人费用上限默认 0 元，企业审核在页面底部。
      </p>

      <fieldset style={{ minWidth: 0, display: "grid", gap: 8 }}>
        <legend>1 · 运行模式与模型</legend>
        {!v.caps.authorized.deepseek && <strong>本轮云端预算为 0 元，不需要填写密钥。可使用本机工具和本地模型。</strong>}
        {v.mode !== "cloud" && <a href="/#assistant" onClick={e=>{e.preventDefault();location.hash="assistant";location.reload()}}>打开工程助手</a>}
        <div role="group" aria-label="运行模式" className="row flex-wrap">
          {v.modes.map((m) => (
            <button
              key={m}
              aria-pressed={v.mode === m}
              className={v.mode === m ? "primary" : "outlineBtn"}
              onClick={() => void call("mode", { mode: m })}
            >
              {m === "local" ? "本地（默认）" : m === "cloud" ? "云端" : "混合"}
            </button>
          ))}
        </div>
        <small>{modeText[v.mode]}</small>
        <select
          aria-label="选择模型"
          value={v.selected.model}
          disabled={v.sealed || !v.caps.authorized.deepseek}
          onChange={(e) => void call("select", { model: e.target.value })}
        >
          {v.models.map((m) => (
            <option key={m.id} value={m.id} disabled={!m.enabled}>
              {m.label}
            </option>
          ))}
        </select>
        {p && (
          <small>
            官方价（人民币/百万 token，峰时 / 谷时）：输入未命中 ¥{p.miss[0]} / ¥{p.miss[1]}，缓存命中 ¥{p.hit[0]} / ¥{p.hit[1]}，输出 ¥{p.out[0]} / ¥{p.out[1]}。价目表 {v.priceTable}；周末与 9–12、14–18 点外为谷时，边界按峰时保守估算。
          </small>
        )}
      </fieldset>

      <fieldset disabled={!v.caps.authorized.deepseek || v.sealed} style={{ minWidth: 0, display: "grid", gap: 8 }}>
        <legend>2 · API Key（Windows 当前账户加密保存）</legend>
        <p>
          {v.key.configured
            ? `已配置 ${v.key.tail}，剩余 ${v.key.ttl} 秒；重启自动读取。`
            : "未配置。密钥由 Windows 加密保存、不进日志、不在页面回显。"}
        </p>
        <input
          style={{ width: "100%" }}
          type="password"
          autoComplete="off"
          aria-label="API Key"
          maxLength={256}
          ref={keyRef}
          value={keyInput}
          onChange={(e) => setKeyInput(e.target.value)}
          placeholder="粘贴 DeepSeek 官方 API Key"
          onKeyDown={(e) => e.stopPropagation()}
        />
        <div className="row flex-wrap">
          <button
            className="primary"
            onClick={() => {
              const credential = keyInput.trim();
              if (!credential) return setMsg("请输入 API Key");
              void call("key", { credential });
            }}
          >
            保存密钥
          </button>
          <button className="outlineBtn" onClick={() => void call("key", { credential: "" })}>
            清除密钥
          </button>
        </div>
      </fieldset>

      <fieldset style={{ minWidth: 0, display: "grid", gap: 8 }}>
        <legend>3 · 费用上限（DeepSeek ≤ {yuan(v.caps.authorized.deepseek)} 元，通义千问 ≤ {yuan(v.caps.authorized.qwen)} 元）</legend>
        <b>
          DeepSeek 上限 {yuan(v.caps.deepseek)} 元 · 已结 {yuan(v.cost.settled)} 元 · 预留{" "}
          {yuan(v.cost.reserved)} 元 · 可用 {yuan(v.cost.available)} 元
        </b>
        <small>
          通义千问 {yuan(v.caps.qwen)} 元（本轮未授权，不可调用）。账本：~/.omega-manufacturing/{v.round}；发送前按官方价做最坏预留，响应后按官方 usage 结算，不自动重试、不自动充值。
        </small>
        <div className="row flex-wrap">
          <input
            style={{ width: 120 }}
            inputMode="decimal"
            aria-label="设置上限（元）"
            placeholder="元，如 0.50"
            value={limitInput}
            onChange={(e) => setLimitInput(e.target.value)}
          />
          <button
            disabled={v.sealed || !/^\d{1,2}(\.\d{1,6})?$/.test(limitInput)}
            onClick={() => {
              const micro = Math.round(Number(limitInput) * 1000000);
              if (micro > v.caps.authorized.deepseek) {
                setMsg("不能超过本轮授权上限 " + yuan(v.caps.authorized.deepseek) + " 元");
                return;
              }
              void call("limit", { provider: "deepseek", micro }).then(() =>
                setLimitInput(""),
              );
            }}
          >
            设置上限
          </button>
          <button
            className="outlineBtn"
            onClick={() => void call("limit", { provider: "deepseek", micro: 0 })}
          >
            暂停花费（设为 0）
          </button>
        </div>
      </fieldset>

      <fieldset disabled={!v.caps.authorized.deepseek || v.sealed} style={{ minWidth: 0, display: "grid", gap: 8 }}>
        <legend>4 · 接口自检（仅服务端预置合成任务）</legend>
        <p role="status">
          状态：{stateText[v.state] || v.state}
          {v.busy ? ` · 运行中：${v.busy}` : ""}
        </p>
        <div className="row flex-wrap">
          <button className="primary" disabled={v.sealed || !!running} onClick={() => void run("test")}>
            {running === "test" ? "测试中…" : "测试连接"}
          </button>
          <button className="outlineBtn" disabled={v.sealed || !!running} onClick={() => void run("generate")}>
            {running === "generate" ? "生成中…" : "AI 生成"}
          </button>
          <button className="outlineBtn" disabled={v.sealed || !!running} onClick={() => void run("stream")}>
            {running === "stream" ? "流式中…" : "AI 流式输出"}
          </button>
          <button className="outlineBtn" disabled={v.sealed || !!running} onClick={() => void run("tool")}>
            {running === "tool" ? "工具调用中…" : "AI 多轮工具调用"}
          </button>
          <button
            className="outlineBtn"
            disabled={!v.busy}
            onClick={() => void call("cancel")}
          >
            取消
          </button>
          <button className="outlineBtn" onClick={() => void call("diag")}>
            网络 / 代理诊断
          </button>
        </div>
        <small>
          合成任务：连接自检「Reply OK.」、算术题、1–5 数数、一次 ping→pong 工具回合。绝不发送工程资料或用户输入。
        </small>
        {result && (
          <div aria-live="polite" style={{ display: "grid", gap: 4 }}>
            <b>
              {opText[result.state] || result.state}
              {typeof result.cost_micro === "number"
                ? ` · 实结 ${yuan(result.cost_micro)} 元（预留 ${yuan(result.reserved_micro || 0)} 元）`
                : ""}
              {typeof result.seconds === "number" ? ` · ${result.seconds}s` : ""}
            </b>
            {result.content && <span>模型返回：{result.content}</span>}
            {result.usage && (
              <span>
                token：输入 {result.usage.prompt_tokens} / 输出 {result.usage.completion_tokens}
                {typeof result.frames === "number" ? ` · 流帧 ${result.frames}` : ""}
                {typeof result.roundCount === "number" ? ` · 回合 ${result.roundCount}` : ""}
              </span>
            )}
            {result.reason && <span>原因：{result.reason}</span>}
            {result.rounds && (
              <details>
                <summary>多轮明细</summary>
                <pre style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(result.rounds, null, 1)}</pre>
              </details>
            )}
          </div>
        )}
      </fieldset>

      {diag && (
        <fieldset style={{ minWidth: 0, display: "grid", gap: 6 }}>
          <legend>网络 / 代理诊断（免费）</legend>
          <pre style={{ whiteSpace: "pre-wrap", fontSize: 12 }}>
            {JSON.stringify(diag, null, 1)}
          </pre>
          <div className="row flex-wrap">
            <input
              style={{ minWidth: 220 }}
              aria-label="显式代理"
              placeholder="可选：http://127.0.0.1:端口（留空=直连）"
              value={proxyInput}
              onChange={(e) => setProxyInput(e.target.value)}
            />
            <button
              className="outlineBtn"
              onClick={() => void call("proxy", { url: proxyInput.trim() })}
            >
              保存代理设置
            </button>
          </div>
          <small>当前应用代理：{v.proxy || "无（直连，忽略系统/环境代理）"}</small>
        </fieldset>
      )}

      {!!v.requests.length && (
        <details open>
          <summary>费用账本流水（最近 {v.requests.length} 笔）</summary>
          <table>
            <thead>
              <tr>
                <th>时间</th>
                <th>任务</th>
                <th>轮</th>
                <th>状态</th>
                <th>预留</th>
                <th>实结</th>
                <th>token 入/出</th>
              </tr>
            </thead>
            <tbody>
              {v.requests.map((r) => (
                <tr key={r.attempt}>
                  <td>{new Date(r.ts * 1000).toLocaleTimeString()}</td>
                  <td>{r.op}</td>
                  <td>{r.round}</td>
                  <td>{r.state}</td>
                  <td>{yuan(r.reserved_micro)}</td>
                  <td>{r.settled_micro === null ? "—" : yuan(r.settled_micro)}</td>
                  <td>
                    {r.prompt_tokens ?? "—"}/{r.completion_tokens ?? "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}

      <strong role="status">{msg}</strong>
    </section>
  );
}