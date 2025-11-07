import io, base64, os
from typing import Optional
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import Response
from pydantic import BaseModel
from rembg import remove
from PIL import Image
import requests

AUTH = os.getenv("REMBG_AUTH_TOKEN", "")

class Req(BaseModel):
    imageDataURL: str
    backdropUrl: Optional[str] = None  # optional; if set, we composite

app = FastAPI(title="rembg-service")

@app.get("/health")
def health():
    return {"ok": True}

def require_token(authorization: Optional[str]):
    if not AUTH:
        return
    if not authorization or authorization.strip() != f"Bearer {AUTH}":
        raise HTTPException(status_code=401, detail="Unauthorized")

def dataurl_to_bytes(dataurl: str) -> bytes:
    try:
        _, b64 = dataurl.split(',', 1)
        return base64.b64decode(b64)
    except Exception as e:
        raise HTTPException(400, f'Invalid data URL: {e}')

@app.post("/remove")
def remove_bg(req: Req, authorization: Optional[str] = Header(default=None)):
    require_token(authorization)

    raw = dataurl_to_bytes(req.imageDataURL)
    cutout = remove(raw)  # returns RGBA PNG bytes

    if not req.backdropUrl:
        return Response(content=cutout, media_type="image/png")

    # Composite onto backdrop
    try:
        bg_bytes = requests.get(req.backdropUrl, timeout=10).content
        fg = Image.open(io.BytesIO(cutout)).convert("RGBA")
        bg = Image.open(io.BytesIO(bg_bytes)).convert("RGBA")

        fw, fh = fg.size
        bw, bh = bg.size
        f_ratio, b_ratio = (fw / fh), (bw / bh)

        # Cover crop backdrop to match foreground aspect
        if b_ratio > f_ratio:
            new_w = int(bh * f_ratio); x0 = (bw - new_w) // 2
            bg = bg.crop((x0, 0, x0 + new_w, bh))
        else:
            new_h = int(bw / f_ratio); y0 = (bh - new_h) // 2
            bg = bg.crop((0, y0, bw, y0 + new_h))

        bg = bg.resize((fw, fh), Image.LANCZOS)
        out = Image.new("RGBA", (fw, fh))
        out.paste(bg, (0,0))
        out.alpha_composite(fg)

        buf = io.BytesIO()
        out.convert("RGB").save(buf, format="JPEG", quality=92)
        return Response(content=buf.getvalue(), media_type="image/jpeg")
    except Exception as e:
        raise HTTPException(500, f'Composite failed: {e}')
