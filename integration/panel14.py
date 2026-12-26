import re
from pathlib import Path
from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
from integration.access13 import ORIGIN
from integration.stencil14 import rectangle


def mount_panel(app):
    @app.get("/deepseek")
    async def page():
        return HTMLResponse((Path(__file__).parent.parent/"web"/"deepseek.html").read_text(encoding="utf8"),
            headers={"Cache-Control":"no-store","Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"})

    @app.get("/deepseek.js")
    async def script():
        from fastapi.responses import Response
        return Response((Path(__file__).parent.parent/"web"/"deepseek.js").read_bytes(),media_type="application/javascript")

    @app.post("/api/r14/question")
    async def ask(request: Request):
        h=request.headers
        if h.get("origin")!=ORIGIN or h.get("x-mfg")!="local":
            return JSONResponse({},403)
        try:
            raw=await request.body()
            if len(raw)>32000:
                raise ValueError()
            import json
            q=json.loads(raw)
            dim=q.get("dimensions")
            if q.get("offline") is True:
                return {"state":"OFFLINE","steps":[{"name":"stencil_rectangle","input":dim,"output":rectangle(dim)}]}
            text=q["question"]
            prior=q.get("history",[])
            if q.get("confirm") is not True or not isinstance(text,str) or not 0<len(text.strip())<=1500:
                raise ValueError()
            if not isinstance(prior,list) or len(prior)>8 or len(prior)%2:
                raise ValueError()
            for i,m in enumerate(prior):
                if (set(m)!={"role","content"} or m["role"]!=("assistant" if i%2 else "user")
                    or not isinstance(m["content"],str) or len(m["content"])>3000):
                    raise ValueError()
            if re.search(r"sk-[a-z0-9_-]{8,}|bearer\s|密码[:：]",raw.decode(),re.I):
                raise ValueError()
            return await app.state.access13.conversation(text,dim,prior)
        except (ValueError,KeyError,TypeError,AttributeError,ArithmeticError):
            return JSONResponse({"reason":"请检查输入、尺寸和密钥泄露风险"},400)
