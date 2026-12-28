"""Summary of observed milestones in the successful boots."""

import csv
import json
import os
import subprocess as sp
from html import escape
from pathlib import Path


def diagram(out, r):
    n = r["by_level"]
    worker = r["experiments"]["kthread"]["pid"]
    target = r["next_native_entry"]["pc"]
    dot = r"""digraph boot {
      graph [bgcolor="#f7fafb" pad=0.25 ranksep=0.28 nodesep=0.28 splines=polyline]
      node [shape=box style="filled,rounded" width=3.45 height=0.62 margin="0.14,0.11"
            fontname="DejaVu Sans" fontsize=11 color="#b4c8db" fontcolor="#153452" fillcolor="#e8f1fa"]
      edge [color="#7690a1" arrowsize=0.65 penwidth=1.3]
      source [label="32-bit entry   →   64-bit entry\nextract_kernel   →   startup_64"]
      reserve [label="x86_64_start_reservations\nBoot command line copied"]
      source -> reserve
      native [label="Native Linux   /   start_kernel\nMemory, scheduler, IRQs, console"]
      fork [label="rest_init\nCreate PID 1, then kthreadd (PID 2)"]
      early [label="PID 1 in kernel mode\nEarly initialization callbacks"]
      reserve -> native -> fork -> early
      rest [label="Core through late initcalls\n@fs@ filesystem   ·   @dev@ device   ·   @late@ late"]
      init [label="PID 1 enters userspace\nexec /init"]
      mod [label="finit_module   →   test_module.ko\nModule initializer returned 0"]
      early -> rest -> init -> mod
      node [fillcolor="#d9f4ed" color="#72bda8" fontcolor="#10483c"]
      edge [color="#31907d"]
      switch [label="Strict boot   /   CPU 0\nSwitch CR3 before start_kernel"]
      parser [label="Fil-C at CPL 0\nLinux command-line parser"]
      gc [label="Synchronous collection\n12 cycles   ·   9 reclaimed   ·   6 reused"]
      cut [label="Execution stopped by NX\nstart_kernel   ·   @addr@" fillcolor="#fff0d9" color="#da9c48" fontcolor="#76440c"]
      reserve -> switch -> parser -> gc -> cut
      node [fillcolor="#eee8fe" color="#b4a1ea" fontcolor="#443571"]
      edge [color="#8a6ec7"]
      thread [label="Worker boot   /   PID @pid@\nfil-gc sleeps and resumes"]
      again [label="Switch CR3 from the kernel thread\nSame parser and collector"]
      done [label="Worker test complete\nQEMU exits before /init"]
      early -> thread -> again -> done
      {rank=same; native;switch}
      {rank=same; fork;parser}
      {rank=same; early;gc}
      {rank=same; rest;thread;cut}
      {rank=same; init;again}
      {rank=same; mod;done}
    }"""
    for key, val in {
        "fs": n["fs"],
        "dev": n["device"],
        "late": n["late"],
        "addr": target,
        "pid": worker,
    }.items():
        dot = dot.replace("@" + key + "@", str(val))
    (out / "boot.dot").write_text(dot + "\n")
    sp.run(
        ["dot", "-Tsvg", out / "boot.dot", "-o", out / "boot.svg"],
        check=True,
        env=dict(os.environ, XDG_CACHE_HOME=str(out.parent / ".work/cache")),
    )
    svg = (out / "boot.svg").read_text()
    svg = svg[svg.index("<svg") :]
    page = (Path(__file__).parent / "report.html").read_text()

    def tab(data):
        return "".join(
            "<tr>" + "".join("<td>" + escape(str(s)) + "</td>" for s in row) + "</tr>"
            for row in data
        )

    with (out / "initcalls.tsv").open() as f:
        calls = list(csv.reader(f, delimiter="\t"))[1:]
    labels = ["reference", "strict", "kthread", "bounds"]
    probes = [
        (m, i, d["symbol"], d["pc"], d["cr3"])
        for m in labels
        for i, d in enumerate(json.loads((out / (m + ".steps.json")).read_text()), 1)
    ]
    with (out / "start_kernel.direct.tsv").open() as f:
        sites = list(csv.reader(f, delimiter="\t"))[1:]
    logs = "".join(
        "<h3>" + m + "</h3><pre>" + escape((out / (m + ".debug")).read_text()) + "</pre>"
        for m in labels[1:]
    )
    for name, val in dict(
        svg=svg,
        events=r["events"],
        calls=r["calls"],
        errors=len(r["nonzero"]),
        sites=len(sites),
        worker=worker,
        target=target,
        init=tab(calls),
        probes=tab(probes),
        edges=tab(sites),
        logs=logs,
    ).items():
        page = page.replace("@" + name + "@", str(val))
    (out / "report.html").write_text(page)
