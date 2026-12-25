import { useEffect, useRef, useState } from "react";
import { UserModels } from "./UserModels";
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
  challenge?: Record<string, string>;
  proofState?: string;
  proofExpiry?: number;
  operation?: string;
  ceiling?: number;
  listedCeiling?: number;
  zeroOnly?: boolean;
  trusted?: boolean;
  activation?: Record<string, unknown>;
  disabled?: string[];
  requestCount?: number;
  pendingRequests?: {
    provider: string;
    request: string;
    binding: string;
    usage?: { time: number; tokens: number[]; id: string };
  }[];
  trace?: {
    step: number;
    frames: number;
    tokens: number[];
    id: string;
    max_micro: number;
  }[];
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
  CANCELLED: "已取消，待结费用保留",
  TIMEOUT: "已超时，未重试",
  BUSY: "已有请求运行中",
  FAILED: "调用失败，未重试",
};
export function Models() {
  return (
    <>
      <UserModels />
      <details style={{ maxWidth: 660, marginTop: 18 }}>
        <summary>
          企业审核（高级，可选）· R12 双公钥签审与零费账本
        </summary>
        <EnterpriseModels />
      </details>
    </>
  );
}
function EnterpriseModels() {
  const [s, set] = useState<Session>();
  const [mode, change] = useState("local");
  const [model, select] = useState("deepseek-flash");
  const [lower, setLower] = useState("");
  const [scope, setScope] = useState("all");
  const yuan = (n: number) => (n / 1000000).toFixed(6);
  const [preview, show] = useState("");
  const [streaming, watch] = useState(false);
  const [msg, notify] = useState("");
  const field = useRef<HTMLInputElement>(null),
    space = useRef<HTMLInputElement>(null);
  async function request(op = "", params: Record<string, unknown> = {}) {
    if (op === "stream") {
      watch(true);
      show("");
    }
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
    } finally {
      if (op === "stream") {
        watch(false);
        show("");
      }
    }
  }
  useEffect(() => {
    if (!streaming || !s) return;
    const controller = new AbortController();
    const timer = setInterval(async () => {
      try {
        const p = await fetch("/api/r9/progress", {
          headers: { "X-MFG": "local", "X-Session": s.nonce },
          signal: controller.signal,
          cache: "no-store",
        });
        if (p.ok) {
          const { preview } = await p.json();
          if (!controller.signal.aborted && ["", "O", "OK"].includes(preview))
            show(preview);
        }
      } catch {
        if (!controller.signal.aborted) show("");
      }
    }, 200);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [s, streaming]);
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
  function packetPicker(op: "activate" | "settle" | "attest", label: string) {
    return (
      <label style={{ display: "grid", gap: 5, minWidth: 0 }}>
        {label}
        <input
          type="file"
          accept=".json"
          style={{ width: "100%", minWidth: 0 }}
          onChange={async (e) => {
            const file = e.currentTarget.files?.[0];
            e.currentTarget.value = "";
            if (!file) return;
            try {
              if (file.size > 5500) throw Error();
              const packet = JSON.parse(await file.text());
              if (
                typeof packet?.public !== "string" ||
                typeof packet.signature !== "string" ||
                !packet.claims ||
                Object.keys(packet).length !== 3
              )
                throw Error();
              await request(op, { packet });
            } catch {
              notify("证明格式错误或过大");
            }
          }}
        />
      </label>
    );
  }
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
              <p>
                本轮付费限额为 0
                元。只有厂商已生效的零扣费硬限制和独立签名都通过核验，才能手动复验。绝不充值。
              </p>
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
              {s.configured && (
                <details style={{ minWidth: 0 }}>
                  <summary>账户证明与费用预检</summary>
                  <p>
                    {s.proofState === "READY"
                      ? "已核验本次操作，发送前将再次检查"
                      : s.proofState === "NO_ISSUER"
                        ? "请联系独立管理员安装或更新信任策略"
                        : s.proofState === "DISABLED"
                          ? "本轮已停用，禁止发送"
                          : s.proofState === "NO_VERIFIED_LEDGER"
                            ? "未连接本轮已对账账本，禁止付费"
                            : s.proofState === "INSUFFICIENT"
                              ? "本轮可用余额不足"
                              : "请导入由独立审核方签发、仍在有效期内的账户证明"}
                  </p>
                  {s.ceiling !== undefined && (
                    <p>
                      {s.operation} · 费用上界 {yuan(s.ceiling)} 元 · 至{" "}
                      {new Date(
                        (s.proofExpiry || 0) * 1000,
                      ).toLocaleTimeString()}
                      {s.listedCeiling !== undefined && (
                        <>
                          。按价目计算的含税保守上界为 {yuan(s.listedCeiling)}{" "}
                          元。仅允许已核验的免费路径。
                        </>
                      )}
                    </p>
                  )}
                  {s.challenge && (
                    <>
                      <p>
                        本机核验字段，仅供获授权的独立审核方核对。勿上传或发送凭据。
                      </p>
                      <code style={{ overflowWrap: "anywhere" }}>
                        {JSON.stringify(s.challenge)}
                      </code>
                    </>
                  )}
                  {s.challenge && packetPicker("attest", "导入零扣费签名证明")}
                  <button onClick={() => void request("drop_proof")}>
                    撤销本次证明
                  </button>
                </details>
              )}
              {streaming && (
                <small aria-live="polite">
                  流式预览（待核验） · {preview || "等待中"}
                </small>
              )}
              {s.trace?.map((t) => (
                <small key={t.step}>
                  第 {t.step + 1} 次 · {t.id} · {t.frames} 帧 · {t.tokens[2]}{" "}
                  token · 预留 {yuan(t.max_micro)} 元
                </small>
              ))}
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
            {s.zeroOnly && (
              <>
                <strong>R12 · 总付费上限 0.000000 元</strong>
                <span>
                  {s.trusted
                    ? "已连接独立审核策略"
                    : "信任策略缺失、到期或被撤销。请由独立管理员按 docs/CLOUD12.md 处理。"}
                </span>
                {s.activation && (
                  <details style={{ minWidth: 0 }}>
                    <summary>首次启用零费账本</summary>
                    <p>
                      已存在历史请求、未决记录或既有账本时不可重新启用。请先由独立账务审核方核对以下字段。
                    </p>
                    <code style={{ overflowWrap: "anywhere" }}>
                      {JSON.stringify(s.activation)}
                    </code>
                    {packetPicker("activate", "导入首次启用签名")}
                  </details>
                )}
                {s.pendingRequests && (
                  <>
                    <span>
                      累计请求 {s.requestCount} · 待结{" "}
                      {s.pendingRequests.length} 笔
                    </span>
                    {!!s.disabled?.length && (
                      <span>已停用 {s.disabled.join(" / ")}</span>
                    )}
                    {!!s.pendingRequests.length && (
                      <details style={{ minWidth: 0 }}>
                        <summary>核对待结记录</summary>
                        {s.pendingRequests.map((row) => (
                          <div
                            key={row.request}
                            style={{ overflowWrap: "anywhere" }}
                          >
                            <strong>
                              {row.provider} ·{" "}
                              {row.usage
                                ? row.usage.tokens[2] + " token"
                                : "未取回完整用量"}
                            </strong>
                            <p>请求 {row.request}</p>
                            <p>绑定 {row.binding}</p>
                          </div>
                        ))}
                        {packetPicker("settle", "导入独立签名终账")}
                      </details>
                    )}
                  </>
                )}
              </>
            )}
            <p>
              {s.reason === "SEALED"
                ? "本轮已封存，仅允许待结对账。"
                : s.proofState === "READY"
                  ? "证明已核验，显示的余额包含独立的厂商上限。"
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
              待结按最高可能费用占用，余额不代表发送许可。停用或调低限额后本轮不可撤销。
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
              {!s.zeroOnly && (
                <>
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
                </>
              )}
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
