# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

"""
Common look of the pages of the gateway: Wi-Fi setup (captive-portal) and
device settings (gateway-web). Everything comes from the gateway itself, there
is no internet connection while the access point runs. The pages work without
JavaScript, it only adds the button that shows a password.
"""

from html import escape

# docs/logo/Logo.svg
LOGO = """\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><defs><linearGradient id="t" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#12957F"/><stop offset="1" stop-color="#0B3B52"/></linearGradient></defs>
<rect width="512" height="512" rx="104" fill="url(#t)"/><g transform="translate(0 30)">
<g fill="none" stroke="#fff" stroke-width="30" stroke-linecap="round"><path d="M202 206A76 76 0 0 1 202 98"/>
<path d="M310 98A76 76 0 0 1 310 206"/><path d="M154 254A144 144 0 0 1 154 50"/><path d="M358 50A144 144 0 0 1 358 254"/>
</g><path d="M256 152V310" stroke="#fff" stroke-width="30"/><circle cx="256" cy="152" r="32" fill="#FFC145"/>
<rect x="84" y="300" width="344" height="116" rx="30" fill="#fff"/><circle cx="152" cy="358" r="20" fill="#0F6A6B"/>
<circle cx="222" cy="358" r="20" fill="#0F6A6B"/><rect x="284" y="342" width="96" height="32" rx="16" fill="#FFC145"/>
</g></svg>
"""

# Eye, crossed out while the password is visible
EYE = (
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/>'
    '<circle cx="12" cy="12" r="3"/><path class="slash" d="M4 4l16 16"/></svg>'
)

# Button of field(reveal=True), hidden without JavaScript
SCRIPT = """\
for (const button of document.querySelectorAll("[data-reveal]")) {
  const input = document.getElementById(button.dataset.reveal);
  const show = (visible) => {
    input.type = visible ? "text" : "password";
    button.setAttribute("aria-pressed", visible);
    button.title = visible ? "Hide password" : "Show password";
  };
  button.hidden = false;
  button.addEventListener("click", () => show(input.type === "password"));
  // Send it as password, so the browser does not offer the value again
  input.form.addEventListener("submit", () => show(false));
}
"""

STYLE = """\
:root{color-scheme:light dark;--bg:#eef3f3;--card:#fff;--text:#12303a;--muted:#5a727a;--line:#cfdbdc;--field:#fff;
--accent:#0f6a6b;--accent-hover:#0b5556;--on-accent:#fff;--ok:#0d6b4f;--ok-bg:#dcf3ea;--err:#9b1c1c;--err-bg:#fde4e1;
--warn:#7a4d00;--warn-bg:#fff0cf}
@media(prefers-color-scheme:dark){:root{--bg:#0b1a20;--card:#12272f;--text:#e4eeee;--muted:#9bb1b6;--line:#2b444d;
--field:#0d1f26;--accent:#3cc3aa;--accent-hover:#62d3be;--on-accent:#06231f;--ok:#7fe0bd;--ok-bg:#103a30;--err:#ffb4ab;
--err-bg:#4a1a1a;--warn:#ffd280;--warn-bg:#40300d}}
*{box-sizing:border-box;margin:0;padding:0}[hidden]{display:none!important}
body{font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--text)}
header{background:linear-gradient(120deg,#12957f,#0b3b52);color:#fff}
.bar{max-width:760px;margin:auto;padding:16px 20px;display:flex;align-items:center;gap:14px}
.bar img{width:44px;height:44px;border-radius:10px;box-shadow:0 0 0 1px rgba(255,255,255,.35)}
.bar b{display:block;font-size:1.1rem;line-height:1.25}.bar span{font-size:.85rem;opacity:.9;overflow-wrap:anywhere}
nav{max-width:760px;margin:auto;padding:0 12px;display:flex;overflow-x:auto}
nav a{color:#fff;opacity:.85;text-decoration:none;padding:10px 12px;white-space:nowrap;border-bottom:3px solid transparent}
nav a:hover{opacity:1}nav a.on{opacity:1;font-weight:600;border-color:#ffc145}
main{max-width:760px;margin:24px auto;padding:0 16px}main.narrow{max-width:460px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:22px;margin-bottom:18px}
h1{font-size:1.3rem;margin-bottom:4px}h2{font-size:1.05rem;margin-bottom:8px}
p+p,.card>form,.card>table,.card>pre{margin-top:12px}.sub,.hint{color:var(--muted)}.hint{font-size:.85rem;margin-top:4px}
label{display:block;font-weight:600;font-size:.9rem;margin:16px 0 4px}
input,select,textarea{width:100%;font:inherit;color:inherit;background:var(--field);border:1px solid var(--line);
border-radius:9px;padding:10px 12px}
:focus-visible{outline:3px solid #ffc145;outline-offset:2px}
button,.button{display:inline-block;margin-top:20px;font:inherit;font-weight:600;cursor:pointer;text-decoration:none;
background:var(--accent);color:var(--on-accent);border:1px solid var(--accent);border-radius:9px;padding:10px 20px}
button:hover,.button:hover{background:var(--accent-hover)}
button.plain{background:none;color:var(--accent)}.narrow button{width:100%}
.reveal{position:relative}.reveal input{padding-right:52px}
.reveal button,.narrow .reveal button{position:absolute;top:0;right:0;width:48px;height:100%;margin:0;padding:0;
background:none;border:0;color:var(--muted);display:grid;place-items:center}
.reveal button:hover{color:var(--accent)}.reveal svg{width:24px;height:24px;fill:none;stroke:currentColor;
stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.reveal .slash{display:none}.reveal [aria-pressed=true] .slash{display:inline}
.msg{padding:12px 14px;border-radius:9px;margin-bottom:18px;overflow-wrap:anywhere}
.ok{background:var(--ok-bg);color:var(--ok)}.err{background:var(--err-bg);color:var(--err)}
.warn{background:var(--warn-bg);color:var(--warn)}
table{width:100%;border-collapse:collapse}td{padding:8px 0;border-top:1px solid var(--line);overflow-wrap:anywhere}
tr:first-child td{border-top:0}td:last-child{text-align:right}
.tag{display:inline-block;border-radius:99px;padding:1px 10px;font-size:.85rem;font-weight:600}
.off{color:var(--muted);border:1px solid var(--line)}
pre,.address{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:.85rem;white-space:pre-wrap;overflow-wrap:anywhere;
background:var(--bg);border-radius:9px;padding:12px}
.log{max-height:70vh;overflow-y:auto;font-size:.78rem}
.address{font-size:1rem;font-weight:600;margin-top:8px}
"""

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; form-action 'self'; "
    "base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    # Not no-referrer: browsers then send "Origin: null" with a form
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

# Path -> content type, content
ASSETS = {
    "/style.css": ("text/css; charset=utf-8", STYLE.encode()),
    "/reveal.js": ("text/javascript; charset=utf-8", SCRIPT.encode()),
    "/logo.svg": ("image/svg+xml", LOGO.encode()),
}


def message(text: str, kind: str = "err") -> str:
    """kind: ok, warn or err"""
    return f'<p class="msg {kind}" role="status">{escape(text)}</p>' if text else ""


def field(
    name: str, label: str, value: str = "", kind: str = "text", hint: str = "", attrs: str = "", reveal: bool = False
) -> str:
    """Input with label, attrs = fixed HTML attributes of the caller. reveal adds
    a button that shows the password."""
    note = f'<p class="hint" id="{name}-h">{escape(hint)}</p>' if hint else ""
    described = f' aria-describedby="{name}-h"' if hint else ""
    control = f'<input id="{name}" name="{name}" type="{kind}" value="{escape(value)}"{described} {attrs}>'
    if reveal:
        button = (
            f'<button type="button" data-reveal="{name}" aria-controls="{name}" aria-pressed="false" '
            f'aria-label="Show: {escape(label)}" title="Show password" hidden>{EYE}</button>'
        )
        control = f'<div class="reveal">{control}{button}</div>'
    return f'<label for="{name}">{escape(label)}</label>{control}{note}'


def textarea(name: str, label: str, value: str = "", hint: str = "", attrs: str = "") -> str:
    note = f'<p class="hint" id="{name}-h">{escape(hint)}</p>' if hint else ""
    # The first line break after the tag is not part of the value
    control = f'<textarea id="{name}" name="{name}" aria-describedby="{name}-h" {attrs}>\n{escape(value)}</textarea>'
    return f'<label for="{name}">{escape(label)}</label>{control}{note}'


def page(title: str, body: str, subtitle: str = "", nav: str = "", narrow: bool = False, refresh: int = 0) -> bytes:
    """Whole page. title and subtitle are escaped, body and nav are HTML."""
    meta = f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ""
    script = '<script src="/reveal.js" defer></script>' if "data-reveal" in body else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{meta}
<title>{escape(title)} – IoT-Gateway</title>
<link rel="icon" href="/logo.svg">
<link rel="stylesheet" href="/style.css">
{script}
</head>
<body>
<header><div class="bar"><img src="/logo.svg" alt=""><div><b>IoT-Gateway</b><span>{escape(subtitle)}</span></div></div>
{f"<nav>{nav}</nav>" if nav else ""}</header>
<main{' class="narrow"' if narrow else ""}>
{body}
</main>
</body>
</html>
""".encode()
