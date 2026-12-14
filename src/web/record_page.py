from markupsafe import escape

STYLE = """
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
:root{--bg:#ffffff;--dark:#1c1c1c;--orange:#e8611a;--orange-d:#c44e10;--lgrey:#f0f0f0;--mgrey:#888}
body{background:var(--bg);font-family:'DM Sans',sans-serif;color:var(--dark);min-height:100vh;display:flex;flex-direction:column}
header{background:var(--dark);padding:28px 32px}
.brand{font-family:'Bebas Neue',sans-serif;font-size:44px;letter-spacing:.06em;color:#fff;line-height:1}
.brand span{color:var(--orange)}
.sub{font-size:11px;letter-spacing:.2em;text-transform:uppercase;color:rgba(255,255,255,.5);margin-top:6px}
main{flex:1;width:100%;max-width:720px;margin:0 auto;padding:32px 24px;display:flex;flex-direction:column;gap:24px}
.badge{display:flex;align-items:center;gap:10px;padding:14px 18px;border-radius:6px;font-size:14px;font-weight:500;background:rgba(46,160,67,.08);border:1px solid rgba(46,160,67,.2);color:#1a7f37}
.badge.warn{background:rgba(231,76,60,.08);border-color:rgba(231,76,60,.2);color:#c0392b}
.badge.miss{background:rgba(232,97,26,.08);border-color:rgba(232,97,26,.2);color:var(--orange-d)}
.dot{width:8px;height:8px;border-radius:50%;background:currentColor;flex-shrink:0}
.panel{border:1px solid var(--lgrey);border-radius:8px;padding:24px;display:flex;flex-direction:column;gap:16px}
.row{display:flex;flex-direction:column;gap:4px}
.label{font-size:10px;letter-spacing:.15em;text-transform:uppercase;color:var(--mgrey)}
.value{font-size:14px;line-height:1.5;word-break:break-all}
.value.mono{font-family:monospace;font-size:12px;color:#555}
.note{font-size:13px;line-height:1.6;color:#555;background:var(--lgrey);border-radius:6px;padding:16px 18px}
.btn{align-self:flex-start;display:inline-block;padding:12px 20px;border-radius:6px;background:var(--dark);color:#fff;font-size:12px;letter-spacing:.1em;text-transform:uppercase;text-decoration:none;font-weight:500}
.btn:hover{background:var(--orange)}
footer{padding:24px;text-align:center;font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--mgrey)}
"""

FONTS = '<link href="https://fonts.googleapis.com/css2?family=Bebas+Neue&family=DM+Sans:wght@300;400;500&display=swap" rel="stylesheet">'


def _page(title, body):
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">'
        f"<title>{escape(title)}</title>{FONTS}<style>{STYLE}</style></head><body>"
        '<header><div class="brand">CAST<span>O</span>R</div>'
        '<div class="sub">Signature record</div></header>'
        f"<main>{body}</main>"
        "<footer>Castor &middot; Cryptographic Image Provenance</footer>"
        "</body></html>"
    )


def _row(label, value, mono=False):
    cls = "value mono" if mono else "value"
    return (
        f'<div class="row"><div class="label">{escape(label)}</div>'
        f'<div class="{cls}">{escape(value)}</div></div>'
    )


def render_missing():
    body = (
        '<div class="badge miss"><div class="dot"></div>No record found for this ID</div>'
        '<div class="note">The record may have expired, or the link may be mistyped. '
        "To check an image file directly, upload it to Verify.</div>"
        '<a class="btn" href="/#verify">Verify an image file</a>'
    )
    return _page("Record not found", body)


def render_record(view):
    if view["named"]:
        signer_rows = _row("Signed by", view["signer_name"])
        if view["organisation"]:
            signer_rows += _row("Organisation", view["organisation"])
        if view["role"]:
            signer_rows += _row("Role", view["role"])
    else:
        signer_rows = _row("Signed by", "Unnamed signer (default Castor key)")

    badge = '<div class="badge"><div class="dot"></div>Signature record found</div>'
    if view["revoked"]:
        badge += (
            '<div class="badge warn"><div class="dot"></div>'
            "This signer's registration has been revoked</div>"
        )

    exif = "Unavailable" if view["exif_score"] is None else f"{view['exif_score']} / 100"

    details = (
        signer_rows
        + _row("Signed at (UTC)", view["signed_at"])
        + _row("Source type", view["source_type"])
        + _row("EXIF authenticity", exif)
        + _row("Ledger", view["ledger"])
        + _row("QR code stamped", "Yes" if view["qr_stamped"] else "No")
        + _row("Pixel hash", view["pixel_hash"], mono=True)
        + _row("Key fingerprint", view["fingerprint"], mono=True)
        + _row("Record ID", view["manifest_id"], mono=True)
    )

    note = (
        '<div class="note">This page shows that this Castor server signed an image carrying this ID. '
        "It cannot see the picture you scanned, so it cannot tell you whether that copy was edited. "
        "To check the image file itself, upload it to Verify.</div>"
    )

    body = (
        badge
        + f'<div class="panel">{details}</div>'
        + note
        + '<a class="btn" href="/#verify">Verify an image file</a>'
    )
    return _page("Signature record", body)
