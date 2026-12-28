"""Build an offline comparison from the verified guest logs and CPU traces."""

import csv
import json
import sys
from html import escape
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "drivers"))
from run import audit, check, digest, proof, symbols

out = root / "results/drivers"
report = json.loads((out / "verification.json").read_text())
check(report["status"] == "pass", "no passing run")
for file, expected in report["images_sha256"].items():
    check(digest(out / file) == expected, "image changed: " + file)
check((out / "proof.txt").read_bytes() == proof, "offline readback")
check(report["ext4"]["denied_before_sha256"] == report["ext4"]["denied_after_sha256"], "disk hash")
entries = symbols(out)


def trace(folder, role, enabled):
    data = report if enabled else report["control"]
    guest = data["guests"][role]
    check(guest == audit(folder, role, entries, proof, enabled), "trace changed")
    rows = []
    verdicts = iter(guest.get("verdicts", []))
    with (folder / f"{role}.tsv").open() as file:
        for index, pc, name in list(csv.reader(file, delimiter="\t"))[1:]:
            label = ""
            style = ""
            if name.startswith("pizlonatedFIP"):
                v = next(verdicts)
                decision = {0: "Denied", 4096: "4 KiB block", 2054: "ARP", 2048: "IPv4"}[
                    v["result"]
                ]
                label = f"{v['bytes']} B → {decision}"
                style = "ok" if v["result"] else "deny"
            elif name == "start_kernel":
                label = "Linux starts"
            elif name == "service_main":
                label = "CPL 0 runtime"
            rows.append(
                f'<tr class="{style}"><td>{index}</td><td>{pc}</td><td>{escape(name)}</td><td>{label}</td></tr>'
            )
    serial = (folder / f"{role}.serial").read_text()
    debug = (folder / f"{role}.debug").read_text()
    summary = "\n".join(
        line
        for line in serial.splitlines()
        if any(tag in line for tag in ("FIL ", "PASS ", "EXT4 v", "UDP received", "SERVER ready"))
    )
    return f"""<article><h3>{role.title()} guest</h3><pre>{escape(summary)}</pre>
    <details><summary>CPU trace · {len(rows)} selected entries</summary>
    <div class="scroll"><table><thead><tr><th>#</th><th>PC</th><th>Function</th><th>Decision</th></tr></thead>
    <tbody>{"".join(rows)}</tbody></table></div></details>
    <details><summary>Runtime log</summary><pre>{escape(debug)}</pre></details>
    <details><summary>Serial console</summary><pre>{escape(serial)}</pre></details></article>"""


def guests(enabled):
    folder = out if enabled else out / "native"
    return "".join(trace(folder, role, enabled) for role in ("client", "server"))


desktop = ""
if (out / "desktop.json").exists():
    cfg = json.loads((out / "desktop.json").read_text())
    desktop = f"""<h2>NixOS host</h2><p>The GNOME configuration evaluated with NixOS
    {escape(cfg["nixos"])}. The optional runner kept host kernel {escape(cfg["hostKernel"])} in place.
    This checks configuration only. No desktop was built or booted.</p>"""
html = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fil-C in Linux | Driver comparison</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:32px 22px 65px;max-width:980px;background:#f4f6f7;color:#152e38;font:16px/1.5 system-ui,sans-serif}
header{border-top:5px solid #098071;padding:23px 0 8px}h1{font-size:clamp(30px,5vw,47px);letter-spacing:-.05em;line-height:1.08;margin:.32em 0}
h2{font-size:23px;letter-spacing:-.03em;margin:28px 0 9px}h3{margin:0 0 12px}
p{max-width:83ch;margin:8px 0 16px}.kicker{color:#00695d;font:700 13px ui-monospace,monospace;letter-spacing:.08em}
table{width:100%;border-collapse:collapse;background:white}td,th{text-align:left;padding:11px 14px;border-bottom:1px solid #dfe7ea}
th{font-size:.88em;color:#3c5762;background:#e6edef}td:first-child{font-weight:600}
.ok{color:#00685b;font-weight:650}.deny{color:#943b1e;font-weight:650}
article{margin:12px 0;padding:17px 20px;background:white;border:1px solid #dae1e2;border-radius:10px;min-width:0}
pre,.scroll{overflow:auto;max-height:430px;font:13px/1.55 ui-monospace,monospace}
pre{padding:14px;border-radius:5px;background:#122e38;color:#dcf4f1}
.scroll td{padding:6px;white-space:nowrap}summary{cursor:pointer;color:#115e60;font-weight:580;padding:6px 0}
label{cursor:pointer;display:inline-block;background:#e0e9eb;padding:7px 16px;border-radius:6px;font-weight:600}
input{position:absolute;opacity:0}input:checked+label{background:#09695e;color:white}input:focus-visible+label{outline:3px solid #e67d22}
#active:checked~.native,#native:checked~.active{display:none}
footer{border-top:1px solid #cad7db;color:#46606a;font-size:14px;margin-top:24px;padding-top:15px}
@media(max-width:600px){body{padding:23px 12px}article{padding:12px}td,th{padding:9px 5px}table{font-size:14px}label{padding:7px 11px}}
</style>
<header><div class=kicker>LINUX 6.12 &nbsp; / &nbsp; x86-64 &nbsp; / &nbsp; QEMU TCG</div>
<h1>Fil-C on the I/O path</h1>
<p>Fil-C ran before <code>start_kernel</code>, returned to native Linux, then handled two decisions at kernel privilege. Four guest boots passed. Both runs used the same kernel, initramfs and initial disk bytes.</p></header>
<table><thead><tr><th>Observation</th><th>With fil.io</th><th>Native control</th></tr></thead>
<tbody><tr><td>FIL_DENY volume</td><td class=deny>Denied · EACCES</td><td>Mounted</td></tr>
<tr><td>FIL_OK volume</td><td class=ok>Write and remount</td><td>Write and remount</td></tr>
<tr><td>DROP datagram</td><td class=deny>Discarded before GRO</td><td>Received by PID 1</td></tr>
<tr><td>File echoed over UDP</td><td class=ok>33 bytes matched</td><td>33 bytes matched</td></tr></tbody></table>
<h2>Follow the call sequence</h2>
<p>Choose a boot and expand its CPU trace. Each row is a selected function entry observed by QEMU. The decision column joins Fil-C calls to the runtime log in order.</p>
<input id=active name=mode type=radio checked><label for=active>Fil-C enabled</label>
<input id=native name=mode type=radio><label for=native>Native control</label>"""
html += f'<div class="active">{guests(True)}</div><div class="native">{guests(False)}</div>'
html += """<h2>Scope</h2><p>Each guest has one virtual CPU. Linux owns disk I/O, scheduling and the network stack. Fil-C selects the ext4 block size and classifies small virtio-net frames. The lab permits ARP and a limited IPv4 UDP format. It cannot run a desktop or handle general network traffic.</p>"""
html += desktop
html += f"""<details><summary>Verification and image hashes</summary><pre>{escape(json.dumps(report, indent=2))}</pre></details>
<details><summary>Filesystem checks</summary><pre>{escape((out / "fsck.log").read_text())}</pre></details>
<footer>{escape(report["qemu"])} · Private socket pair · No external network</footer></html>"""
(out / "report.html").write_text(html)
