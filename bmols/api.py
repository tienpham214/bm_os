"""Optional read-only local control panel. Do not run as root."""
import hmac,json,os
from pathlib import Path
from fastapi import FastAPI,HTTPException,Header
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

def create_app(snapshot=None,token=None,assets=None):
    snapshot=Path(snapshot or os.environ["BM_PANEL_SNAPSHOT"])
    token=token or os.environ["BM_PANEL_TOKEN"]
    if len(token)<32:raise ValueError("Panel token must be >=32 characters")
    app=FastAPI(title="BM-OLS Manager Pro",docs_url=None,redoc_url=None,openapi_url=None)
    @app.middleware("http")
    async def headers(request,call_next):
        response=await call_next(request)
        response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"})
        return response
    @app.get("/api/status")
    def status(authorization:str=Header(default="")):
        if not hmac.compare_digest(authorization.encode(),("Bearer "+token).encode()):raise HTTPException(401,"Unauthorized")
        try:
            if snapshot.stat().st_size>2_000_000:raise ValueError()
            return JSONResponse(json.loads(snapshot.read_text()))
        except (OSError,ValueError):raise HTTPException(503,"Snapshot unavailable")
    if assets and Path(assets).is_dir():app.mount("/",StaticFiles(directory=assets,html=True),name="panel")
    return app

def main():
    if os.geteuid()==0:raise SystemExit("Refusing to run panel as root")
    import uvicorn
    uvicorn.run(create_app(assets=Path(__file__).resolve().parent.parent/"web"/"dist"),host="127.0.0.1",port=8765,workers=1)
if __name__=="__main__":main()
