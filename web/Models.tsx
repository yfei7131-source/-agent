import { useEffect, useRef, useState } from "react";
type Session = {
  nonce: string;
  ticket: string;
  reason: string;
  cost: Record<
    string,
    {
      limit: number;
      settled: number;
      reserved: number;
      pending: number;
      available: number;
    }
  > | null;
  mode: string;
  configured: boolean;
  model: string;
  modelOptions: Record<string, string>;
  ttl: number;
  budget: number;
  state?: string;
  id?: string;
};
const modes: Record<string, string> = {
  local: "本地",
  cloud: "云端",
  hybrid: "混合",
};
const status: Record<string, string> = {
  BLOCKED_KEY: "未配置本次会话凭据",
  BLOCKED_COST: "账户、计价或账本条件未满足，已拦截请求",
  INVALID: "输入无效，请检查模型及北京工作空间编号",
  SUCCESS: "生成验证成功",
  FAILED: "调用失败，未重试",
};
export function Models() {
  const [s, set] = useState<Session>();
  const [mode, change] = useState("local");
  const [model, select] = useState("deepseek-flash");
  const [lower, setLower] = useState("");
  const [scope, setScope] = useState("all");
  const yuan = (n: number) => (n / 1000000).toFixed(6);
  const [msg, notify] = useState("");
  const field = useRef<HTMLInputElement>(null),
    space = useRef<HTMLInputElement>(null);
  async function request(
    op = "",
    params: Record<string, string | number> = {},
  ) {
    try {
      const r = await fetch("/api/r9/settings", {
        method: op ? "POST" : "GET",
        cache: "no-store",
        headers: {
          "X-MFG": "local",
          "Content-Type": "application/json",
          "X-Attempt": s?.ticket || "",
          "X-Session": s?.nonce || "",
        },
        body: op ? JSON.stringify({ op, ...params }) : undefined,
      });
      if (!r.ok) {
        notify(r.status === 403 ? "会话已失效，请刷新页面" : status.INVALID);
        return;
      }
      const next: Session = await r.json();
      set(next);
      change(next.mode);
      if (
        next.mode !== "local" &&
        next.configured !== undefined &&
        Object.values(next.modelOptions).includes(next.model)
      )
        select(next.model);
      notify(
        next.state
          ? (status[next.state] || next.state) +
              (next.id ? " · " + next.id : "")
          : op
            ? "设置已更新"
            : "",
      );
    } catch {
      notify("本机服务不可用，未切换到其他线路");
    }
  }
  useEffect(() => {
    void request();
  }, []);
  useEffect(() => {
    if (!s) return;
    const t = setTimeout(
      () => {
        set(undefined);
        notify("会话到期，请刷新页面");
      },
      s.ttl * 1000 + 500,
    );
    return () => clearTimeout(t);
  }, [s]);
  function clear() {
    if (field.current) field.current.value = "";
  }
  return (
    <section
      data-testid="models9"
      style={{
        maxWidth: 660,
        display: "grid",
        gap: 14,
        padding: "16px 0",
        overflowWrap: "anywhere",
      }}
    >
      <h2>国产模型与数据边界</h2>
      {s && (
        <>
          <b>
            当前 · {modes[s.mode]}　{s.model || "尚未选定官方线路"}
          </b>
          <div role="group" aria-label="部署模式" className="row flex-wrap">
            {Object.entries(modes).map(([id, title]) => (
              <button
                key={id}
                aria-pressed={mode === id}
                className={mode === id ? "primary" : "outlineBtn"}
                onClick={() => {
                  clear();
                  change(id);
                }}
              >
                {title}
              </button>
            ))}
          </div>
          <p>
            {mode === "cloud"
              ? "仅限固定合成探针，工程接口关闭。"
              : mode === "hybrid"
                ? "工程在本机处理。只有手动探针可请求官方服务。"
                : "默认离线。经校验的本机 Qwen3 由专用启动器加载。"}
          </p>
          {mode !== "local" && (
            <>
              <select
                aria-label="官方模型"
                value={model}
                onChange={(e) => {
                  clear();
                  select(e.target.value);
                }}
              >
                {Object.entries(s.modelOptions).map(([k, v]) => (
                  <option key={k} value={v}>
                    {k === "deepseek" ? "DeepSeek" : "通义千问"} · {v}
                  </option>
                ))}
              </select>
              {model === s.modelOptions.qwen && (
                <input
                  ref={space}
                  autoComplete="off"
                  aria-label="北京工作空间"
                  placeholder="北京 Workspace ID（llm-…）"
                />
              )}
            </>
          )}
          <button
            className="primary"
            onClick={() => {
              clear();
              void request("select", {
                mode,
                model: mode === "local" ? "Qwen3-1.7B-Q8_0" : model,
                workspace:
                  mode !== "local" && model === s.modelOptions.qwen
                    ? space.current?.value || ""
                    : "",
              });
            }}
          >
            应用并清除旧凭据
          </button>
          {s.mode !== "local" && s.mode === mode && s.model === model && (
            <>
              <label>
                API Key · {s.configured ? "已临时配置" : "未配置"}
                <input
                  style={{ width: "100%" }}
                  type="password"
                  autoComplete="off"
                  ref={field}
                  maxLength={256}
                  placeholder="仅保留至本次会话结束，最长 10 分钟"
                  onKeyDown={(e) => e.stopPropagation()}
                />
              </label>
              <div className="row flex-wrap">
                <button
                  className="outlineBtn"
                  onClick={() => {
                    const credential = field.current?.value || "";
                    clear();
                    void request("replace", { credential });
                  }}
                >
                  保存或替换
                </button>
                <button
                  onClick={() => {
                    clear();
                    void request("revoke");
                  }}
                >
                  撤销本机凭据
                </button>
              </div>
              <small>
                撤销仅清除本机副本。正式停用请到厂商控制台。探针固定为 OK
                或两次空参数 ping 和固定 pong。最多 3 个请求，每次输出上限 128
                token，逐次预留，不自动重试。禁止工程内容外发。
              </small>
              <div className="row flex-wrap">
                {Object.entries({
                  generate: "生成复验",
                  stream: "流式复验",
                  tool: "工具复验",
                  cancel: "取消",
                }).map(([k, title]) => (
                  <button
                    className="outlineBtn"
                    key={k}
                    onClick={() => void request(k)}
                  >
                    {title}
                  </button>
                ))}
              </div>
            </>
          )}
          <fieldset style={{ minWidth: 0, display: "grid", gap: 10 }}>
            <legend>本轮费用 · 人民币</legend>
            <p>
              {s.reason === "SEALED"
                ? "本轮已封存，仅允许待结对账。"
                : s.cost
                  ? "账户绑定、自动充值状态及计费上界未核准，禁止发送。"
                  : "未连接经复核的本轮账本，无法查账或计费。"}
            </p>
            {s.cost &&
              Object.entries(s.cost).map(([k, a]) => (
                <div key={k}>
                  <b>
                    {k === "all"
                      ? "合计"
                      : k === "qwen"
                        ? "通义千问"
                        : "DeepSeek"}{" "}
                    · 限额 {yuan(a.limit)}
                  </b>
                  <div>
                    已结 {yuan(a.settled)} · 可用余额 {yuan(a.available)}
                  </div>
                  <div>
                    待结 {yuan(a.pending)}（含预留 {yuan(a.reserved)}）
                  </div>
                </div>
              ))}
            <small>
              待结按最高可能费用占用，余额不代表发送许可。下调限额本轮不可撤销。
            </small>
            <div className="row flex-wrap">
              <select
                aria-label="限额范围"
                value={scope}
                onChange={(e) => setScope(e.target.value)}
              >
                <option value="all">合计</option>
                <option value="deepseek">DeepSeek</option>
                <option value="qwen">通义千问</option>
              </select>
              <input
                style={{ width: 120 }}
                aria-label="降低限额"
                inputMode="decimal"
                placeholder="元"
                value={lower}
                onChange={(e) => setLower(e.target.value)}
              />
              <button
                disabled={
                  !s.cost ||
                  s.reason === "SEALED" ||
                  !/^\d{1,2}(\.\d{1,6})?$/.test(lower) ||
                  Number(lower) * 1000000 > s.cost[scope].limit
                }
                onClick={() =>
                  void request("lower", {
                    provider: scope,
                    micro: Math.round(Number(lower) * 1000000),
                  })
                }
              >
                调低上限
              </button>
              <button
                disabled={!s.cost || s.reason === "SEALED"}
                onClick={() =>
                  void request("lower", { provider: scope, micro: 0 })
                }
              >
                本轮停用
              </button>
              <button onClick={() => void request()}>刷新费用</button>
            </div>
          </fieldset>
          <a href="/">返回当前模式首页</a>
        </>
      )}
      <strong role="status">{msg}</strong>
    </section>
  );
}
