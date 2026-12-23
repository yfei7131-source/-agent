import { useEffect, useRef, useState } from "react";
type Session = {
  nonce: string;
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
  BLOCKED_COST: "未核验账户硬性停费与免费余量，已拦截请求",
  INVALID: "输入无效，请检查模型及北京工作空间编号",
  SUCCESS: "生成验证成功",
  FAILED: "调用失败，未重试",
};
export function Models() {
  const [s, set] = useState<Session>();
  const [mode, change] = useState("local");
  const [model, select] = useState("deepseek-flash");
  const [msg, notify] = useState("");
  const field = useRef<HTMLInputElement>(null),
    space = useRef<HTMLInputElement>(null);
  async function request(op = "", params: Record<string, string> = {}) {
    try {
      const r = await fetch("/api/r9/settings", {
        method: op ? "POST" : "GET",
        cache: "no-store",
        headers: {
          "X-MFG": "local",
          "Content-Type": "application/json",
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
                或空参数 ping，最大预算 {s.budget} token，重试 0
                次。未独立核验零费保障时禁止发送。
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
          <a href="/">返回当前模式首页</a>
        </>
      )}
      <strong role="status">{msg}</strong>
    </section>
  );
}
