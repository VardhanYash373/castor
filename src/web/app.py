import os
import time
import uuid
import secrets
import logging
from datetime import timedelta

from flask import Flask, Response, request, jsonify, send_from_directory, session
from werkzeug.middleware.proxy_fix import ProxyFix

from src import config, db, service, cleanup, ratelimit
from src.api import bp as api_bp
from src.crypto.formats import ImageError
from src.manifest.builder import source_type_from_key
from src.web import record_page

log = logging.getLogger("castor.web")

TRUE_VALUES = {"1", "true", "yes", "on"}


def resolve_secret(dev_server):
    secret = config.SECRET_KEY
    weak = secret in config.INSECURE_SECRETS or len(secret) < config.MIN_SECRET_LENGTH
    if not weak:
        return secret
    if config.ALLOW_INSECURE_SECRET:
        log.warning("FLASK_SECRET_KEY is missing or weak. Gallery sessions can be forged.")
        return secret or "dev-secret"
    if dev_server:
        print("[castor] FLASK_SECRET_KEY is not set. Using a temporary secret; gallery sessions reset on restart.")
        return secrets.token_hex(32)
    raise RuntimeError(
        "FLASK_SECRET_KEY is missing or too weak. Set it to a random value of at least "
        f"{config.MIN_SECRET_LENGTH} characters, for example: openssl rand -hex 32. "
        "For throwaway local use only, set CASTOR_ALLOW_INSECURE_SECRET=1."
    )


app = Flask(__name__)
app.secret_key = resolve_secret(__name__ == "__main__")
app.config["MAX_CONTENT_LENGTH"] = config.MAX_REQUEST_BYTES
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(seconds=max(config.FILE_TTL, 3600))

if config.TRUST_PROXY:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

service.ensure_dirs()
db.init_db()
app.register_blueprint(api_bp)

if config.CLEANUP_THREAD:
    cleanup.start_background()


HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Castor</title>
<link href="https://fonts.googleapis.com/css2?family=Bebas+Neue&family=DM+Sans:wght@300;400;500&display=swap" rel="stylesheet">
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
:root{
  --bg:#ffffff;
  --dark:#1c1c1c;
  --orange:#e8611a;
  --orange-d:#c44e10;
  --lgrey:#f0f0f0;
  --mgrey:#888;
  --font-title:'Bebas Neue',sans-serif;
  --font-body:'DM Sans',sans-serif;
}
html,body{height:100%;width:100%}
body{position:fixed;inset:0;background:var(--bg);font-family:var(--font-body);overflow:hidden}

.page{position:absolute;inset:0;display:none;opacity:0;transition:opacity .4s}
.page.active{display:flex;opacity:1}

#p1{flex-direction:column;align-items:center;justify-content:center;background:var(--bg);overflow:hidden}
.split-top,.split-bottom{
  position:absolute;left:0;width:100%;height:50%;
  background:var(--dark);
  display:flex;align-items:center;justify-content:center;
  transition:transform .7s cubic-bezier(.77,0,.18,1);z-index:2;
}
.split-top{top:0;transform:translateY(0)}
.split-bottom{bottom:0;transform:translateY(0)}
.split-top.open{transform:translateY(-100%)}
.split-bottom.open{transform:translateY(100%)}
.title-wrap{
  position:absolute;z-index:3;text-align:center;max-width:100%;padding:0 16px;
  display:flex;flex-direction:column;align-items:center;gap:8px;
  cursor:pointer;user-select:none;
}
.app-title{
  font-family:var(--font-title);font-size:clamp(64px,12vw,120px);
  color:var(--bg);letter-spacing:.06em;line-height:1;transition:color .3s;
}
.title-wrap:hover .app-title{color:var(--orange)}
.app-sub{font-size:13px;letter-spacing:.2em;text-transform:uppercase;color:rgba(255,255,255,.5);font-weight:300}
.click-hint{margin-top:16px;font-size:11px;letter-spacing:.15em;text-transform:uppercase;color:rgba(255,255,255,.3);animation:pulse 2s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:.3}50%{opacity:.7}}
.ripple{
  position:absolute;border-radius:50%;background:rgba(232,97,26,.25);
  transform:scale(0);pointer-events:none;z-index:4;
  animation:ripple-out .8s ease-out forwards;
}
@keyframes ripple-out{to{transform:scale(6);opacity:0}}
.bg-grid{
  position:absolute;inset:0;
  background-image:linear-gradient(var(--lgrey) 1px,transparent 1px),linear-gradient(90deg,var(--lgrey) 1px,transparent 1px);
  background-size:40px 40px;opacity:.5;z-index:1;
}

.back-btn{
  display:flex;align-items:center;justify-content:center;flex-shrink:0;
  border:none;background:none;padding:0;cursor:pointer;
  -webkit-tap-highlight-color:transparent;transition:transform .2s cubic-bezier(.34,1.56,.64,1);
}
.back-btn svg{width:34px;height:39px;display:block}
.back-btn:hover{transform:scale(1.12)}
.back-btn:active{transform:scale(.95)}

#p2{
  --hw:min(52vw,32vh);--cw:1.75;--ch:2.165;
  flex-direction:column;align-items:center;justify-content:center;
  background:var(--bg);overflow:hidden;
}
#p2::before{
  content:'';position:absolute;inset:0;z-index:0;opacity:.5;pointer-events:none;
  background-image:url("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 150 173.2'><defs><path id='h' d='M25 0h50l25 43.3-25 43.3h-50l-25-43.3z'/></defs><g fill='none' stroke='%23e8611a' stroke-width='3' stroke-linejoin='round'><use href='%23h' x='0' y='-43.3'/><use href='%23h' x='0' y='43.3'/><use href='%23h' x='0' y='129.9'/><use href='%23h' x='150' y='-43.3'/><use href='%23h' x='150' y='43.3'/><use href='%23h' x='150' y='129.9'/><use href='%23h' x='75' y='-86.6'/><use href='%23h' x='75' y='0'/><use href='%23h' x='75' y='86.6'/><use href='%23h' x='75' y='173.2'/><use href='%23h' x='-75' y='-86.6'/><use href='%23h' x='-75' y='0'/><use href='%23h' x='-75' y='86.6'/><use href='%23h' x='-75' y='173.2'/></g></svg>");
  background-repeat:repeat;
  background-size:calc(var(--hw)*1.5) calc(var(--hw)*1.732);
  background-position:calc(50% + var(--hw)*(.75 - .5*var(--cw))) calc(50% + var(--hw)*(.866 - .5*var(--ch)));
}
.p2-back{position:absolute;top:16px;left:16px;z-index:3}

.hex-cluster{position:relative;z-index:1;flex-shrink:0;width:calc(var(--hw)*var(--cw));height:calc(var(--hw)*var(--ch))}
.hex-btn{
  position:absolute;width:var(--hw);height:calc(var(--hw)*.866);
  left:calc(var(--hw)*var(--x));top:calc(var(--hw)*var(--y));
  border:none;background:none;padding:0;cursor:pointer;font-family:inherit;
  -webkit-tap-highlight-color:transparent;outline:none;
}
.hb-title{--x:.75;--y:0;cursor:default}
.hb-sign{--x:0;--y:.433}
.hb-verify{--x:.75;--y:.866}
.hb-gallery{--x:0;--y:1.299}
button.hex-btn:hover,button.hex-btn:focus-visible{z-index:2}
.hex-face{
  position:absolute;inset:2.5%;display:flex;flex-direction:column;align-items:center;justify-content:center;
  gap:calc(var(--hw)*.02);color:#fff;background:var(--dark);--key:var(--dark);
  clip-path:polygon(25% 0,75% 0,100% 50%,75% 100%,25% 100%,0 50%);
  transition:transform .25s cubic-bezier(.34,1.56,.64,1),background .2s;
}
.hb-sign .hex-face{background:var(--orange);--key:var(--orange)}
button.hex-btn:hover .hex-face,button.hex-btn:focus-visible .hex-face{transform:scale(1.06);background:var(--orange-d);--key:var(--orange-d)}
button.hex-btn:active .hex-face{transform:scale(1.02)}
.hex-label{
  font-family:var(--font-title);font-size:max(18px,calc(var(--hw)*.13));letter-spacing:.1em;
  line-height:1;color:#fff;margin-top:calc(var(--hw)*.02);
}
.hex-desc{
  font-size:max(8px,calc(var(--hw)*.05));letter-spacing:.1em;text-transform:uppercase;
  color:#fff;text-align:center;line-height:1.2;max-width:72%;
}
.hex-ico{width:calc(var(--hw)*.27);height:calc(var(--hw)*.27);margin-top:calc(var(--hw)*.03);display:block}

.hb-title .hex-face{background:var(--orange);gap:calc(var(--hw)*.03)}
.hb-title .hex-face::before{
  content:'';position:absolute;inset:3.5%;background:#fff;z-index:0;
  clip-path:polygon(25% 0,75% 0,100% 50%,75% 100%,25% 100%,0 50%);
}
.hb-title .hex-face>*{position:relative;z-index:1}
.p2-title{
  font-family:var(--font-title);font-size:max(30px,calc(var(--hw)*.21));color:var(--dark);
  letter-spacing:.05em;line-height:1;
}
.p2-sub{
  font-size:max(8px,calc(var(--hw)*.045));letter-spacing:.14em;text-transform:uppercase;
  color:var(--mgrey);text-align:center;line-height:1.3;max-width:70%;
}

@media (min-aspect-ratio:5/4){
  #p2{--hw:min(30vw,44vh,420px);--cw:2.5;--ch:1.732}
  #p2 .hb-gallery{--x:1.5;--y:.433}
  .p2-back{top:24px;left:24px}
}

#p3a,#p3b,#p3c{flex-direction:column;background:var(--bg)}
.p3-header{
  padding:20px 32px;border-bottom:1px solid var(--lgrey);
  display:flex;align-items:center;gap:16px;flex-shrink:0;
}
.p3-mode{font-family:var(--font-title);font-size:32px;letter-spacing:.06em;color:var(--dark)}
.p3-dot{width:8px;height:8px;border-radius:50%;background:var(--orange);flex-shrink:0}
.p3-hint{font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:var(--mgrey);margin-left:auto}
.p3-body{flex:1;min-height:0;display:grid;grid-template-columns:1fr 1fr;gap:1px;background:var(--lgrey);overflow:hidden}
.p3-col{background:var(--bg);padding:32px;display:flex;flex-direction:column;gap:20px;overflow-y:auto;min-width:0}
.col-label{
  font-size:10px;letter-spacing:.2em;text-transform:uppercase;color:var(--mgrey);
  display:flex;align-items:center;gap:8px;
}
.col-label::after{content:'';flex:1;height:1px;background:var(--lgrey)}

.drop-zone{
  flex:1;min-height:200px;border:1.5px dashed #ddd;border-radius:8px;
  display:flex;flex-direction:column;align-items:center;justify-content:center;
  gap:12px;cursor:pointer;transition:border-color .2s,background .2s;position:relative;padding:12px;
}
.drop-zone:hover,.drop-zone.over{border-color:var(--orange);background:rgba(232,97,26,.03)}
.drop-zone input{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%}
.dz-icon{width:48px;height:48px;border:1.5px solid #ddd;border-radius:8px;display:flex;align-items:center;justify-content:center;transition:border-color .2s}
.drop-zone:hover .dz-icon,.drop-zone.over .dz-icon{border-color:var(--orange)}
.dz-icon-inner{width:20px;height:20px;background:var(--lgrey);border-radius:3px}
.dz-text{font-size:13px;color:var(--mgrey);text-align:center;line-height:1.5}
.dz-text strong{color:var(--orange);font-weight:500}
.dz-fname{font-size:12px;color:var(--dark);font-weight:500;text-align:center;word-break:break-all}
.img-preview{width:100%;border-radius:6px;object-fit:contain;max-height:220px;border:1px solid var(--lgrey);display:none}

.field{display:flex;flex-direction:column;gap:6px}
.field-label{font-size:10px;letter-spacing:.15em;text-transform:uppercase;color:var(--mgrey)}
.select{
  width:100%;padding:12px 14px;border-radius:6px;border:1px solid #ddd;background:var(--bg);
  font-family:var(--font-body);font-size:13px;color:var(--dark);cursor:pointer;transition:border-color .2s;
}
.select:hover,.select:focus{border-color:var(--orange);outline:none}
.check{display:flex;align-items:center;gap:10px;font-size:13px;color:var(--dark);cursor:pointer;line-height:1.4}
.check input{accent-color:var(--orange);width:16px;height:16px;flex-shrink:0}

.action-btn{
  padding:14px;border:none;border-radius:6px;background:var(--dark);color:#fff;
  font-family:var(--font-body);font-size:13px;font-weight:500;
  letter-spacing:.08em;text-transform:uppercase;cursor:pointer;transition:background .2s,transform .1s;
}
.action-btn:hover{background:var(--orange)}
.action-btn:active{transform:scale(.98)}
.action-btn:disabled{background:var(--lgrey);color:var(--mgrey);cursor:not-allowed}

.info-panel{display:flex;flex-direction:column;gap:12px}
.info-row{display:flex;flex-direction:column;gap:4px}
.info-label{font-size:10px;letter-spacing:.15em;text-transform:uppercase;color:var(--mgrey)}
.info-value{font-size:13px;color:var(--dark);word-break:break-all;line-height:1.5}
.info-value.mono{font-family:monospace;font-size:11px;color:#555}
.info-list{display:flex;flex-direction:column;gap:4px}
.info-list div{font-size:12px;color:var(--orange-d);line-height:1.4}
.info-list div.ok{color:var(--dark)}
.link{color:var(--orange-d);font-size:13px;word-break:break-all;text-decoration:none}
.link:hover{text-decoration:underline}
.info-placeholder{flex:1;display:flex;flex-direction:column;gap:10px;justify-content:center}
.ph-bar{height:12px;background:var(--lgrey);border-radius:3px;animation:ph-pulse 1.5s ease-in-out infinite}
.ph-bar:nth-child(2){width:70%}
.ph-bar:nth-child(3){width:85%}
.ph-bar:nth-child(4){width:60%}
@keyframes ph-pulse{0%,100%{opacity:.4}50%{opacity:.8}}

.src-badge{
  display:inline-block;padding:4px 10px;border-radius:999px;border:1px solid var(--dark);
  font-size:11px;letter-spacing:.1em;text-transform:uppercase;font-weight:500;color:var(--dark);
}
.src-badge.camera{background:var(--dark);color:#fff}
.src-badge.ai{background:var(--orange);border-color:var(--orange);color:#fff}

.tile-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;width:150px}
.tile{aspect-ratio:1;border-radius:3px;background:var(--lgrey)}
.tile.hit{background:#e74c3c}

.status-badge{padding:12px 16px;border-radius:6px;display:flex;align-items:center;gap:10px;font-size:13px;font-weight:500;display:none}
.status-badge.show{display:flex}
.status-badge.valid{background:rgba(46,160,67,.08);border:1px solid rgba(46,160,67,.2);color:#1a7f37}
.status-badge.tampered{background:rgba(231,76,60,.08);border:1px solid rgba(231,76,60,.2);color:#c0392b}
.status-badge.error,.status-badge.success{background:rgba(232,97,26,.08);border:1px solid rgba(232,97,26,.2);color:var(--orange-d)}
.sb-dot{width:8px;height:8px;border-radius:50%;flex-shrink:0}
.valid .sb-dot{background:#2ea043}
.tampered .sb-dot{background:#e74c3c}
.error .sb-dot,.success .sb-dot{background:var(--orange)}

.processing{display:none;align-items:center;gap:10px;font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:var(--mgrey)}
.processing.show{display:flex}
.spinner{width:14px;height:14px;border:2px solid var(--lgrey);border-top-color:var(--orange);border-radius:50%;animation:spin .7s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}

.gal-body{flex:1;min-height:0;overflow-y:auto;padding:32px;display:flex;flex-direction:column;gap:12px;background:var(--bg)}
.gal-empty{font-size:13px;color:var(--mgrey);text-align:center;padding:60px 0;display:none}
.gal-row{border:1px solid var(--lgrey);border-radius:8px;padding:16px 20px;display:flex;flex-direction:column;gap:10px;transition:border-color .2s}
.gal-row:hover{border-color:var(--orange)}
.gal-top{display:flex;align-items:center;gap:16px}
.gal-name{font-size:14px;font-weight:500;color:var(--dark);word-break:break-all;flex:1;min-width:0}
.gal-meta{font-size:11px;letter-spacing:.05em;color:var(--mgrey);display:flex;gap:18px;flex-wrap:wrap}
.gal-actions{display:flex;gap:8px;flex-wrap:wrap}
.mini-btn{
  display:inline-block;padding:8px 14px;border-radius:6px;border:1px solid var(--dark);
  background:var(--bg);color:var(--dark);font-family:var(--font-body);font-size:11px;
  letter-spacing:.1em;text-transform:uppercase;text-decoration:none;cursor:pointer;
  transition:background .2s,border-color .2s,color .2s;
}
.mini-btn:hover{background:var(--orange);border-color:var(--orange);color:#fff}
.mini-btn:disabled{background:var(--lgrey);border-color:var(--lgrey);color:var(--mgrey);cursor:not-allowed}
.gal-result{display:none;padding:10px 14px;border-radius:6px;font-size:12px;line-height:1.5}
.gal-result.show{display:block}
.gal-result.valid{background:rgba(46,160,67,.08);border:1px solid rgba(46,160,67,.2);color:#1a7f37}
.gal-result.tampered{background:rgba(231,76,60,.08);border:1px solid rgba(231,76,60,.2);color:#c0392b}
.gal-result.error{background:rgba(232,97,26,.08);border:1px solid rgba(232,97,26,.2);color:var(--orange-d)}

@media (max-width:820px){
  .p3-header{padding:12px 16px;gap:12px}
  .p3-mode{font-size:26px}
  .p3-hint{display:none}
  .back-btn svg{width:30px;height:34px}
  .p3-body{grid-template-columns:1fr;grid-auto-rows:min-content;overflow-y:auto;-webkit-overflow-scrolling:touch}
  .p3-col{padding:20px 16px;overflow:visible}
  .drop-zone{flex:none;min-height:150px}
  .gal-body{padding:16px}
  .gal-row{padding:14px}
  .gal-top{flex-wrap:wrap;gap:8px}
}
@media (max-width:480px){
  .app-sub{font-size:11px;letter-spacing:.14em}
  .p2-back{top:12px;left:12px}
}
</style>
</head>
<body>

<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
  <defs>
    <symbol id="backIcon" viewBox="0 0 100 115">
      <polygon points="50,4 97,31 97,85 50,111 3,84 3,31" fill="#e8611a" stroke="#000" stroke-width="5" stroke-linejoin="round"/>
      <polygon points="22,58 68,31 68,86" fill="#fff" stroke="#000" stroke-width="5" stroke-linejoin="round"/>
    </symbol>
  </defs>
</svg>

<div class="page active" id="p1">
  <div class="bg-grid"></div>
  <div class="split-top" id="st"></div>
  <div class="split-bottom" id="sb"></div>
  <div class="title-wrap" id="titleBtn">
    <div class="app-title">CASTOR</div>
    <div class="app-sub">Cryptographic Image Provenance</div>
    <div class="click-hint">click to enter</div>
  </div>
</div>

<div class="page" id="p2">
  <button class="back-btn p2-back" aria-label="Back" onclick="goTo('p1')"><svg><use href="#backIcon"/></svg></button>
  <div class="hex-cluster">
    <div class="hex-btn hb-title">
      <div class="hex-face">
        <span class="p2-title">CASTOR</span>
        <span class="p2-sub">Choose an action</span>
      </div>
    </div>
    <button class="hex-btn hb-sign" onclick="goTo('p3a')">
      <span class="hex-face">
        <span class="hex-label">SIGN</span>
        <span class="hex-desc">Embed manifest</span>
        <svg class="hex-ico" viewBox="0 0 60 60" fill="none">
          <path d="M19 27V17a11 11 0 0 1 22 0v3" stroke="#fdeee4" stroke-width="4.5" stroke-linecap="round"/>
          <rect x="11" y="27" width="38" height="28" rx="4" fill="#fdeee4"/>
          <circle cx="30" cy="41" r="4" style="fill:var(--key)"/>
        </svg>
      </span>
    </button>
    <button class="hex-btn hb-verify" onclick="goTo('p3b')">
      <span class="hex-face">
        <span class="hex-label">VERIFY</span>
        <span class="hex-desc">Check authenticity</span>
        <svg class="hex-ico" viewBox="0 0 60 60" fill="none">
          <path d="M19 27V19a11 11 0 0 1 22 0v8" stroke="#ececec" stroke-width="4.5" stroke-linecap="round"/>
          <rect x="11" y="27" width="38" height="28" rx="4" fill="#ececec"/>
          <circle cx="30" cy="41" r="4" style="fill:var(--key)"/>
        </svg>
      </span>
    </button>
    <button class="hex-btn hb-gallery" onclick="goTo('p3c')">
      <span class="hex-face">
        <span class="hex-label">GALLERY</span>
        <span class="hex-desc">Recently signed</span>
        <svg class="hex-ico" viewBox="0 0 60 60">
          <rect x="8" y="8" width="20" height="20" rx="3" fill="#ececec"/>
          <rect x="32" y="8" width="20" height="20" rx="3" fill="#e8611a"/>
          <rect x="8" y="32" width="20" height="20" rx="3" fill="#ececec"/>
          <rect x="32" y="32" width="20" height="20" rx="3" fill="#ececec"/>
        </svg>
      </span>
    </button>
  </div>
</div>

<div class="page" id="p3a" style="flex-direction:column">
  <div class="p3-header">
    <button class="back-btn" aria-label="Back" onclick="goTo('p2')"><svg><use href="#backIcon"/></svg></button>
    <div class="p3-dot"></div>
    <div class="p3-mode">SIGN IMAGE</div>
    <div class="p3-hint">ECDSA P-256 &middot; SHA-256 &middot; XMP</div>
  </div>
  <div class="p3-body">
    <div class="p3-col">
      <div class="col-label">Image Input</div>
      <div class="drop-zone" id="signZone">
        <input type="file" id="signFile" multiple accept="image/*,.heic,.heif,.avif,.tif,.tiff">
        <div class="dz-icon"><div class="dz-icon-inner"></div></div>
        <div class="dz-text"><strong>Choose images</strong><br>any format &middot; one or many &middot; or drag them here</div>
        <div class="dz-fname" id="signFname"></div>
      </div>
      <img class="img-preview" id="signPreview" alt="preview">
      <div class="field">
        <label class="field-label" for="signSource">Digital Source Type</label>
        <select class="select" id="signSource">
          <option value="camera_capture">Camera Capture</option>
          <option value="digitised_from_film">Digitised from Film</option>
          <option value="composite">Composite</option>
          <option value="ai_generated">AI Generated</option>
        </select>
      </div>
      <label class="check"><input type="checkbox" id="signQr" checked><span>Stamp a QR code in the corner that links to the signature record</span></label>
      <div class="processing" id="signProc"><div class="spinner"></div>Signing...</div>
      <button class="action-btn" id="signBtn" disabled onclick="doSign()">Sign &amp; Embed Manifest</button>
    </div>
    <div class="p3-col">
      <div class="col-label">Manifest Properties</div>
      <div class="info-placeholder" id="signPlaceholder">
        <div class="ph-bar"></div><div class="ph-bar"></div><div class="ph-bar"></div><div class="ph-bar"></div>
      </div>
      <div class="info-panel" id="signInfo" style="display:none">
        <div class="info-row"><div class="info-label">Schema</div><div class="info-value" id="si-schema">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Timestamp</div><div class="info-value" id="si-ts">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Signed By</div><div class="info-value" id="si-signer">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Source Type</div><div class="info-value"><span class="src-badge" id="si-source">&mdash;</span></div></div>
        <div class="info-row"><div class="info-label">EXIF Authenticity</div><div class="info-value" id="si-exif">&mdash;</div></div>
        <div class="info-row"><div class="info-label">QR Code</div><div class="info-value" id="si-qr">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Algorithm</div><div class="info-value">ECDSA P-256 &middot; SHA-256</div></div>
        <div class="info-row"><div class="info-label">Pixel Hash</div><div class="info-value mono" id="si-hash">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Ledger</div><div class="info-value" id="si-ledger">&mdash;</div></div>
        <div class="info-row" id="si-record-row" style="display:none"><div class="info-label">Record</div><div class="info-value"><a class="link" id="si-record" target="_blank" rel="noopener"></a></div></div>
        <div class="info-row" id="si-notes-row" style="display:none"><div class="info-label">Notes</div><div class="info-list" id="si-notes"></div></div>
      </div>
      <div class="info-panel" id="batchInfo" style="display:none">
        <div class="info-row"><div class="info-label">Signed</div><div class="info-value" id="bi-signed">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Failed</div><div class="info-value" id="bi-failed">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Files</div><div class="info-list" id="bi-list"></div></div>
      </div>
      <div class="status-badge" id="signStatus"></div>
    </div>
  </div>
</div>

<div class="page" id="p3b" style="flex-direction:column">
  <div class="p3-header">
    <button class="back-btn" aria-label="Back" onclick="goTo('p2')"><svg><use href="#backIcon"/></svg></button>
    <div class="p3-dot"></div>
    <div class="p3-mode">VERIFY IMAGE</div>
    <div class="p3-hint">Re-hash &middot; Compare &middot; Authenticate</div>
  </div>
  <div class="p3-body">
    <div class="p3-col">
      <div class="col-label">Signed Image Input</div>
      <div class="drop-zone" id="verifyZone">
        <input type="file" id="verifyFile" accept="image/*,.heic,.heif,.avif,.tif,.tiff">
        <div class="dz-icon"><div class="dz-icon-inner"></div></div>
        <div class="dz-text"><strong>Choose a signed image</strong><br>any format &middot; or drag it here</div>
        <div class="dz-fname" id="verifyFname"></div>
      </div>
      <img class="img-preview" id="verifyPreview" alt="preview">
      <div class="processing" id="verifyProc"><div class="spinner"></div>Verifying...</div>
      <button class="action-btn" id="verifyBtn" disabled onclick="doVerify()">Verify Authenticity</button>
    </div>
    <div class="p3-col">
      <div class="col-label">Verification Result</div>
      <div class="info-placeholder" id="verifyPlaceholder">
        <div class="ph-bar"></div><div class="ph-bar"></div><div class="ph-bar"></div><div class="ph-bar"></div>
      </div>
      <div class="info-panel" id="verifyInfo" style="display:none">
        <div class="info-row"><div class="info-label">Status</div><div class="info-value" id="vi-status">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Signed By</div><div class="info-value" id="vi-signer">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Source Type</div><div class="info-value"><span class="src-badge" id="vi-source">&mdash;</span></div></div>
        <div class="info-row"><div class="info-label">EXIF Authenticity</div><div class="info-value" id="vi-exif">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Signed At</div><div class="info-value" id="vi-ts">&mdash;</div></div>
        <div class="info-row" id="vi-ledger-row" style="display:none"><div class="info-label">Ledger</div><div class="info-value" id="vi-ledger">&mdash;</div></div>
        <div class="info-row"><div class="info-label">Pixel Hash</div><div class="info-value mono" id="vi-hash">&mdash;</div></div>
        <div class="info-row" id="vi-tamper-row" style="display:none">
          <div class="info-label">Expected Hash</div><div class="info-value mono" id="vi-stored">&mdash;</div>
        </div>
        <div class="info-row" id="vi-tiles-row" style="display:none">
          <div class="info-label">Changed Regions (3 &times; 3)</div>
          <div class="tile-grid" id="vi-tiles"></div>
        </div>
        <div class="info-row" id="vi-record-row" style="display:none"><div class="info-label">Record</div><div class="info-value"><a class="link" id="vi-record" target="_blank" rel="noopener"></a></div></div>
        <div class="info-row" id="vi-notes-row" style="display:none"><div class="info-label">Notes</div><div class="info-list" id="vi-notes"></div></div>
      </div>
      <div class="status-badge" id="verifyStatus"></div>
    </div>
  </div>
</div>

<div class="page" id="p3c" style="flex-direction:column">
  <div class="p3-header">
    <button class="back-btn" aria-label="Back" onclick="goTo('p2')"><svg><use href="#backIcon"/></svg></button>
    <div class="p3-dot"></div>
    <div class="p3-mode">GALLERY</div>
    <div class="p3-hint">This session &middot; files expire automatically</div>
  </div>
  <div class="gal-body">
    <div class="gal-empty" id="galEmpty">No signed images in this session yet.</div>
    <div id="galList" style="display:flex;flex-direction:column;gap:12px"></div>
  </div>
</div>

<script>
const pages=['p1','p2','p3a','p3b','p3c'];
const STATUS_LABELS={
  VALID:'Authentic',
  TAMPERED:'Tampered',
  INVALID_SIGNATURE:'Invalid signature',
  KEY_MISMATCH:'Key mismatch',
  NO_MANIFEST:'No manifest found',
  MANIFEST_CORRUPT:'Manifest unreadable'
};

function goTo(id){
  pages.forEach(p=>{
    const el=document.getElementById(p);
    el.style.display='none';el.classList.remove('active');el.style.opacity='0';
  });
  const t=document.getElementById(id);
  t.style.display='flex';
  requestAnimationFrame(()=>{t.style.opacity='1';t.classList.add('active');});
  if(id==='p3c')loadGallery();
}

function setStatus(el,cls,msg){
  el.className='status-badge '+cls+' show';
  el.textContent='';
  const dot=document.createElement('div');dot.className='sb-dot';
  el.appendChild(dot);
  el.appendChild(document.createTextNode(msg));
}

function fillList(row,box,items){
  box.textContent='';
  items.forEach(t=>{
    const d=document.createElement('div');
    d.textContent='\u26a0 '+t;
    box.appendChild(d);
  });
  row.style.display=items.length?'flex':'none';
}

function exifText(e){
  if(!e||e.score===null||e.score===undefined)return 'Unavailable';
  return e.score+' / 100 \u00b7 '+e.grade;
}

function signerText(s){
  if(!s)return '\u2014';
  if(!s.name)return 'Unnamed signer (default key)';
  const parts=[s.name,s.organisation,s.role].filter(Boolean).join(' \u00b7 ');
  return parts+(s.revoked?' (revoked)':'');
}

function setRecord(row,anchor,url){
  if(url){
    anchor.href=url;anchor.textContent=url;row.style.display='flex';
  }else{
    row.style.display='none';
  }
}

function sourceClass(label){
  if(label==='Camera Capture')return 'camera';
  if(label==='AI Generated')return 'ai';
  return '';
}

function setSource(el,label){
  el.textContent=label||'\u2014';
  el.className='src-badge '+sourceClass(label);
}

function drawTiles(box,changed,grid){
  box.textContent='';
  for(let i=0;i<grid*grid;i++){
    const c=document.createElement('div');
    c.className='tile'+(changed.includes(i)?' hit':'');
    box.appendChild(c);
  }
}

function triggerDownload(url,name){
  const a=document.createElement('a');
  a.href=url;a.download=name||'';
  document.body.appendChild(a);a.click();document.body.removeChild(a);
}

document.getElementById('titleBtn').addEventListener('click',function(e){
  const rip=document.createElement('div');
  const size=120;rip.className='ripple';
  rip.style.cssText=`width:${size}px;height:${size}px;top:${e.clientY-size/2}px;left:${e.clientX-size/2}px`;
  document.getElementById('p1').appendChild(rip);
  setTimeout(()=>rip.remove(),900);
  document.getElementById('st').classList.add('open');
  document.getElementById('sb').classList.add('open');
  setTimeout(()=>{
    goTo('p2');
    document.getElementById('st').classList.remove('open');
    document.getElementById('sb').classList.remove('open');
  },750);
});

function wireZone(zoneId,inputId,fnameId,previewId,btnId,onChange){
  const zone=document.getElementById(zoneId),inp=document.getElementById(inputId);
  const fn=document.getElementById(fnameId),preview=document.getElementById(previewId);
  const btn=document.getElementById(btnId);
  preview.onerror=()=>{preview.style.display='none';};
  function show(files){
    if(!files.length)return;
    fn.textContent=files.length>1?files.length+' files selected':files[0].name;
    btn.disabled=false;
    if(files.length===1){
      preview.src=URL.createObjectURL(files[0]);preview.style.display='block';
    }else{
      preview.style.display='none';
    }
    if(onChange)onChange(files.length);
  }
  inp.addEventListener('change',()=>show(Array.from(inp.files)));
  zone.addEventListener('dragover',e=>{e.preventDefault();zone.classList.add('over');});
  zone.addEventListener('dragleave',()=>zone.classList.remove('over'));
  zone.addEventListener('drop',e=>{
    e.preventDefault();zone.classList.remove('over');
    const dropped=Array.from(e.dataTransfer.files);if(!dropped.length)return;
    const list=inp.multiple?dropped:dropped.slice(0,1);
    const dt=new DataTransfer();list.forEach(f=>dt.items.add(f));inp.files=dt.files;
    show(list);
  });
}
wireZone('signZone','signFile','signFname','signPreview','signBtn',n=>{
  document.getElementById('signBtn').textContent=n>1?'Sign '+n+' Images \u2192 ZIP':'Sign & Embed Manifest';
});
wireZone('verifyZone','verifyFile','verifyFname','verifyPreview','verifyBtn');

function showBatch(d){
  document.getElementById('signInfo').style.display='none';
  document.getElementById('batchInfo').style.display='flex';
  document.getElementById('bi-signed').textContent=String(d.signed);
  document.getElementById('bi-failed').textContent=String(d.failed);
  const list=document.getElementById('bi-list');
  list.textContent='';
  (d.results||[]).forEach(r=>{
    const row=document.createElement('div');
    row.className=r.ok?'ok':'';
    row.textContent=(r.ok?'\u2713 ':'\u2717 ')+r.name+(r.ok?'':' \u2014 '+r.error);
    list.appendChild(row);
  });
}

async function doSign(){
  const files=Array.from(document.getElementById('signFile').files);if(!files.length)return;
  const btn=document.getElementById('signBtn'),proc=document.getElementById('signProc');
  const status=document.getElementById('signStatus'),info=document.getElementById('signInfo');
  const batch=document.getElementById('batchInfo'),ph=document.getElementById('signPlaceholder');
  const multi=files.length>1;
  btn.disabled=true;proc.classList.add('show');
  status.className='status-badge';info.style.display='none';batch.style.display='none';ph.style.display='flex';
  const fd=new FormData();
  if(multi){files.forEach(f=>fd.append('images',f));}else{fd.append('image',files[0]);}
  fd.append('source_type',document.getElementById('signSource').value);
  fd.append('stamp_qr',document.getElementById('signQr').checked?'1':'0');
  try{
    const r=await fetch(multi?'/sign-batch':'/sign',{method:'POST',body:fd});
    const d=await r.json();
    proc.classList.remove('show');
    if(multi){
      ph.style.display='none';
      if(d.results)showBatch(d);
      if(r.ok){
        setStatus(status,'success','Archive ready \u2014 downloading ZIP...');
        triggerDownload(d.download_url,d.zip);
      }else{
        setStatus(status,'error',d.error||'Batch failed');
      }
    }else if(r.ok){
      ph.style.display='none';info.style.display='flex';
      document.getElementById('si-schema').textContent='chain-of-trust/v2';
      document.getElementById('si-ts').textContent=new Date(d.timestamp).toLocaleString();
      document.getElementById('si-signer').textContent=signerText(d.signer);
      setSource(document.getElementById('si-source'),d.source_type);
      document.getElementById('si-exif').textContent=exifText(d.exif);
      document.getElementById('si-qr').textContent=d.qr_stamped?'Stamped in the bottom-right corner':'Not stamped';
      document.getElementById('si-hash').textContent=d.pixel_hash;
      document.getElementById('si-ledger').textContent=d.ledger;
      setRecord(document.getElementById('si-record-row'),document.getElementById('si-record'),d.record_url);
      fillList(document.getElementById('si-notes-row'),document.getElementById('si-notes'),
        ((d.exif&&d.exif.flags)||[]).concat(d.warnings||[]));
      setStatus(status,'success','Manifest embedded \u2014 downloading signed image (kept in gallery for '+Math.max(1,Math.round(d.expires_in/60))+' min)...');
      triggerDownload(d.download_url,d.filename);
    }else{
      ph.style.display='none';
      setStatus(status,'error',d.error||'Unknown error');
    }
  }catch(e){
    proc.classList.remove('show');ph.style.display='none';
    setStatus(status,'error','Request failed');
  }
  btn.disabled=false;
}

function renderVerify(d,status,elements){
  elements.info.style.display='flex';
  document.getElementById('vi-status').textContent=STATUS_LABELS[d.status]||d.status;
  document.getElementById('vi-signer').textContent=signerText(d.signer);
  setSource(document.getElementById('vi-source'),d.source_type);
  document.getElementById('vi-exif').textContent=d.exif?exifText(d.exif):'\u2014';
  document.getElementById('vi-ts').textContent=d.timestamp?new Date(d.timestamp).toLocaleString():'\u2014';
  document.getElementById('vi-hash').textContent=d.pixel_hash||'\u2014';
  const ledgerRow=document.getElementById('vi-ledger-row');
  if(d.ledger&&d.ledger.label){
    document.getElementById('vi-ledger').textContent=d.ledger.label;
    ledgerRow.style.display='flex';
  }else{
    ledgerRow.style.display='none';
  }
  setRecord(document.getElementById('vi-record-row'),document.getElementById('vi-record'),d.record_url);
  const tamperRow=document.getElementById('vi-tamper-row');
  const tilesRow=document.getElementById('vi-tiles-row');
  tamperRow.style.display='none';tilesRow.style.display='none';
  fillList(document.getElementById('vi-notes-row'),document.getElementById('vi-notes'),
    ((d.exif&&d.exif.flags)||[]).concat(d.warnings||[]));
  if(d.status==='VALID'){
    setStatus(status,'valid','Image is authentic \u2014 pixels and signature verified.');
  }else if(d.status==='TAMPERED'){
    document.getElementById('vi-stored').textContent=d.stored_hash||'\u2014';
    tamperRow.style.display='flex';
    drawTiles(document.getElementById('vi-tiles'),d.changed_tiles||[],d.grid||3);
    tilesRow.style.display='flex';
    setStatus(status,'tampered','Pixel data has been modified since signing.');
  }else if(d.status==='INVALID_SIGNATURE'){
    setStatus(status,'tampered',d.message||'Signature is invalid.');
  }else{
    setStatus(status,'error',d.message||'Verification failed');
  }
}

async function doVerify(){
  const file=document.getElementById('verifyFile').files[0];if(!file)return;
  const btn=document.getElementById('verifyBtn'),proc=document.getElementById('verifyProc');
  const status=document.getElementById('verifyStatus'),info=document.getElementById('verifyInfo');
  const ph=document.getElementById('verifyPlaceholder');
  btn.disabled=true;proc.classList.add('show');
  status.className='status-badge';info.style.display='none';ph.style.display='flex';
  const fd=new FormData();fd.append('image',file);
  try{
    const r=await fetch('/verify',{method:'POST',body:fd});
    const d=await r.json();
    proc.classList.remove('show');ph.style.display='none';
    if(!r.ok){
      info.style.display='none';
      setStatus(status,'error',d.error||'Verification failed');
      btn.disabled=false;
      return;
    }
    renderVerify(d,status,{info:info});
  }catch(e){
    proc.classList.remove('show');ph.style.display='none';
    setStatus(status,'error','Request failed');
  }
  btn.disabled=false;
}

function galButton(label){
  const b=document.createElement('button');
  b.className='mini-btn';b.textContent=label;
  return b;
}

async function galVerify(item,button,result){
  button.disabled=true;
  result.className='gal-result';
  try{
    const r=await fetch('/gallery/'+item.id+'/verify',{method:'POST'});
    const d=await r.json();
    if(!r.ok){
      result.className='gal-result error show';
      result.textContent=d.error||'Verification failed';
    }else{
      const cls=d.status==='VALID'?'valid':(d.status==='TAMPERED'||d.status==='INVALID_SIGNATURE'?'tampered':'error');
      result.className='gal-result '+cls+' show';
      result.textContent=(STATUS_LABELS[d.status]||d.status)+' \u2014 '+d.message;
    }
  }catch(e){
    result.className='gal-result error show';
    result.textContent='Request failed';
  }
  button.disabled=false;
}

async function galRemove(item,row){
  try{
    const r=await fetch('/gallery/'+item.id,{method:'DELETE'});
    if(r.ok){
      row.remove();
      if(!document.getElementById('galList').children.length){
        const empty=document.getElementById('galEmpty');
        empty.textContent='No signed images in this session yet.';
        empty.style.display='block';
      }
    }
  }catch(e){}
}

function galRow(item){
  const row=document.createElement('div');row.className='gal-row';

  const top=document.createElement('div');top.className='gal-top';
  const name=document.createElement('div');name.className='gal-name';name.textContent=item.original_name;
  const badge=document.createElement('span');setSource(badge,item.source_type);
  top.appendChild(name);top.appendChild(badge);

  const meta=document.createElement('div');meta.className='gal-meta';
  [
    new Date(item.created_at*1000).toLocaleString(),
    'hash '+item.pixel_hash.slice(0,12)+'\u2026',
    Math.max(1,Math.round(item.remaining/60))+' min left'
  ].forEach(t=>{
    const s=document.createElement('span');s.textContent=t;meta.appendChild(s);
  });

  const actions=document.createElement('div');actions.className='gal-actions';
  const dl=document.createElement('a');
  dl.className='mini-btn';dl.textContent='Download';dl.href=item.download_url;dl.download=item.filename;
  const vf=galButton('Verify');
  const rm=galButton('Remove');
  actions.appendChild(dl);
  if(item.record_url){
    const rec=document.createElement('a');
    rec.className='mini-btn';rec.textContent='Record';rec.href=item.record_url;
    rec.target='_blank';rec.rel='noopener';
    actions.appendChild(rec);
  }
  actions.appendChild(vf);actions.appendChild(rm);

  const result=document.createElement('div');result.className='gal-result';

  vf.addEventListener('click',()=>galVerify(item,vf,result));
  rm.addEventListener('click',()=>galRemove(item,row));

  row.appendChild(top);row.appendChild(meta);row.appendChild(actions);row.appendChild(result);
  return row;
}

async function loadGallery(){
  const list=document.getElementById('galList'),empty=document.getElementById('galEmpty');
  list.textContent='';
  empty.textContent='No signed images in this session yet.';
  try{
    const r=await fetch('/gallery');
    const d=await r.json();
    const items=d.items||[];
    empty.style.display=items.length?'none':'block';
    items.forEach(it=>list.appendChild(galRow(it)));
  }catch(e){
    empty.textContent='Could not load the gallery.';
    empty.style.display='block';
  }
}

if(location.hash==='#verify')goTo('p3b');
</script>
</body>
</html>"""


def gallery_owner():
    gid = session.get("gid")
    if not gid:
        gid = uuid.uuid4().hex
        session["gid"] = gid
    session.permanent = True
    return gid


def web_limited(cost=1):
    info = ratelimit.check(f"ip:{request.remote_addr}", config.WEB_RATE_LIMIT, cost)
    if info["allowed"]:
        return None
    return ratelimit.deny(info)


def stamp_requested():
    return request.form.get("stamp_qr", "0").strip().lower() in TRUE_VALUES


def owned_row(item_id):
    row = db.get_file(item_id)
    if (
        row is None
        or row["kind"] != "image"
        or row["owner_type"] != "session"
        or row["owner_id"] != session.get("gid")
        or row["expires_at"] <= time.time()
    ):
        return None
    return row


def gallery_item(row):
    return {
        "id": row["id"],
        "filename": row["filename"],
        "original_name": row["original_name"],
        "source_type": row["source_type"] or "",
        "pixel_hash": row["pixel_hash"] or "",
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "remaining": max(int(row["expires_at"] - time.time()), 0),
        "download_url": f"/download/{row['filename']}",
        "record_url": f"/r/{row['manifest_id']}" if row["manifest_id"] else "",
    }


@app.errorhandler(413)
def too_large(_):
    request_mb = config.MAX_REQUEST_BYTES // (1024 * 1024)
    file_mb = config.MAX_FILE_BYTES // (1024 * 1024)
    return jsonify({
        "error": f"The upload is too large. Limits: {request_mb} MB per request, {file_mb} MB per file."
    }), 413


@app.get("/")
def index():
    return Response(HTML, mimetype="text/html")


@app.get("/r/<manifest_id>")
def record(manifest_id):
    denied = web_limited(1)
    if denied:
        return denied
    view = service.record_view(manifest_id)
    if view is None:
        return Response(record_page.render_missing(), status=404, mimetype="text/html")
    return Response(record_page.render_record(view), mimetype="text/html")


@app.post("/sign")
def sign():
    denied = web_limited(1)
    if denied:
        return denied

    f = request.files.get("image")
    if f is None or not f.filename:
        return jsonify({"error": "No image uploaded"}), 400

    try:
        source_type = source_type_from_key(request.form.get("source_type", "camera_capture"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    try:
        payload = service.sign_upload(
            f,
            source_type,
            "session",
            gallery_owner(),
            stamp_qr=stamp_requested(),
            base_url=service.public_base(),
        )
    except ImageError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        log.exception("sign failed")
        return jsonify({"error": "The image could not be signed because of a server error."}), 500

    payload["download_url"] = f"/download/{payload['filename']}"
    return jsonify(payload)


@app.post("/sign-batch")
def sign_batch():
    files = [f for f in request.files.getlist("images") if f and f.filename]
    if not files:
        return jsonify({"error": "No images uploaded"}), 400
    if len(files) > config.MAX_BATCH_FILES:
        return jsonify({"error": f"A batch can hold at most {config.MAX_BATCH_FILES} images."}), 400

    denied = web_limited(len(files))
    if denied:
        return denied

    try:
        source_type = source_type_from_key(request.form.get("source_type", "camera_capture"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    try:
        outcome = service.sign_batch(
            files,
            source_type,
            "session",
            gallery_owner(),
            stamp_qr=stamp_requested(),
            base_url=service.public_base(),
        )
    except Exception:
        log.exception("batch failed")
        return jsonify({"error": "The batch could not be completed because of a server error."}), 500

    if not outcome["signed"]:
        return jsonify(outcome), 400

    outcome["download_url"] = f"/download/{outcome['zip']}"
    return jsonify(outcome)


@app.post("/verify")
def verify():
    denied = web_limited(1)
    if denied:
        return denied

    f = request.files.get("image")
    if f is None or not f.filename:
        return jsonify({"error": "No image uploaded"}), 400

    try:
        return jsonify(service.verify_upload(f))
    except ImageError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        log.exception("verify failed")
        return jsonify({"error": "The image could not be verified because of a server error."}), 500


@app.get("/gallery")
def gallery():
    rows = db.list_files("session", gallery_owner(), kind="image")
    return jsonify({"items": [gallery_item(r) for r in rows]})


@app.post("/gallery/<item_id>/verify")
def gallery_verify(item_id):
    denied = web_limited(1)
    if denied:
        return denied

    row = owned_row(item_id)
    if row is None:
        return jsonify({"error": "Item not found or expired"}), 404

    try:
        return jsonify(service.verify_stored(row))
    except FileNotFoundError:
        db.delete_file(row["id"])
        return jsonify({"error": "The file is no longer available"}), 410
    except ImageError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        log.exception("gallery verify failed")
        return jsonify({"error": "The image could not be verified because of a server error."}), 500


@app.delete("/gallery/<item_id>")
def gallery_delete(item_id):
    row = owned_row(item_id)
    if row is None:
        return jsonify({"error": "Item not found or expired"}), 404
    try:
        os.remove(os.path.join(config.SIGNED_FOLDER, row["filename"]))
    except OSError:
        pass
    db.delete_file(row["id"])
    return jsonify({"status": "removed"})


@app.get("/download/<filename>")
def download(filename: str):
    row = db.get_file_by_name(filename)
    if (
        row is None
        or row["owner_type"] != "session"
        or row["owner_id"] != session.get("gid")
        or row["expires_at"] <= time.time()
        or not os.path.exists(os.path.join(config.SIGNED_FOLDER, row["filename"]))
    ):
        return jsonify({"error": "File not found or expired"}), 404
    return send_from_directory(config.SIGNED_FOLDER, row["filename"], as_attachment=True)


if __name__ == "__main__":
    port = int(os.getenv("FLASK_PORT", 5000))
    print(f"[castor] Running on http://localhost:{port}")
    app.run(port=port, debug=False)
