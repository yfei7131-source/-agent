"""R14 on loopback. Minimal mode loads the same personal routes as mfg.api."""
import sys
from fastapi import FastAPI, Request
from fastapi.responses import Response, RedirectResponse
from integration.access13 import ORIGIN, register
from integration.access14 import PersonalAccess
from integration.panel14 import mount_panel


def app_for(access):
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)

    @app.middleware("http")
    async def guard(req:Request,call_next):
        h=req.headers
        if (h.get("host")!="127.0.0.1:8765" or h.get("origin",ORIGIN)!=ORIGIN
                or h.get("sec-fetch-site","none") not in ("same-origin","none")
                or (req.method!="GET" and (h.get("origin")!=ORIGIN or h.get("x-mfg")!="local"
                    or not h.get("content-length","").isdigit() or int(h["content-length"])>32000
                    or "transfer-encoding" in h))):
            return Response(status_code=403)
        return await call_next(req)

    @app.get("/")
    def home():
        return RedirectResponse("/deepseek")
    register(app,access)
    mount_panel(app)
    return app


if __name__=="__main__":
    import uvicorn
    if "--full" in sys.argv:
        from mfg.api import app
    else:
        app=app_for(PersonalAccess())
    print(ORIGIN+"/deepseek")
    uvicorn.run(app,host="127.0.0.1",port=8765,access_log=False,proxy_headers=False)
