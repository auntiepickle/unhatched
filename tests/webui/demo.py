#!/usr/bin/env python3
"""One HTML file with the page and a pretend Hatch in it, for showing it to people: python3 tests/webui/demo.py OUT.html
Made from harness.html, options.js, www/hatch-config.js and lamp.pack; it reaches no device and nothing on the network."""
import base64, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
harness = (ROOT / "tests/webui/harness.html").read_text()
mock = harness[harness.index("const P = new URLSearchParams("):harness.index("// ---- steps ----")]


def swap(a, b):
    global mock
    assert mock.count(a) == 1, (a, mock.count(a))
    mock = mock.replace(a, b)


swap("decodeURIComponent(location.hash.slice(1))", "'light=rgb&upd=none'")
swap("try { localStorage.clear(); } catch (e) { log('localStorage unavailable', String(e)); }\n", "")
swap("return realFetch('../../components/hatch_rest/lamp.pack');", "return Promise.resolve(new Response(Uint8Array.from(atob(window.LAMP_PACK), c => c.charCodeAt(0))));")
swap("'light=rgb&upd=none'", "'light=rgb&upd=none&rest=10000'")
mock += "\nE.splice(E.findIndex(e => e.name === 'Time Zone'), 1);      // no question about the clock in a demo\n"
swap("title: 'Hatch Rest'", "title: 'Demo Hatch'")
page = (ROOT / "www/hatch-config.js").read_text()
again = "const startOver = () => location.reload();"      # a pretend Hatch forgets the password when the page is loaded again
assert page.count(again) == 1
page = page.replace(again, "const startOver = () => { asksNext = ''; if (screens.length) closeScreen(); listen(); say('A real Hatch asks for the password now. This demo does not.'); };")
safe = lambda js: js.replace("</script", "<\\/script")
out = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Hatch page demo</title>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"></head><body>
<p style="margin:0;padding:10px 16px;background:#2f2b38;color:#f3eef6;font:14px/1.4 system-ui,sans-serif;text-align:center">Demo with a pretend Hatch. Nothing here reaches a real one.</p>
<script>{safe((ROOT / "tests/webui/options.js").read_text())}</script>
<script>window.LAMP_PACK = "{base64.b64encode((ROOT / "components/hatch_rest/lamp.pack").read_bytes()).decode()}";</script>
<script>{{
{safe(mock)}
}}</script>
<script type="module">{safe(page)}</script></body></html>
"""
pathlib.Path(sys.argv[1]).write_text(out)
print(len(out), "bytes")
