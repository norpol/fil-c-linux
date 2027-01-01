const byId = id => document.getElementById(id);
const { lessons, sources, revision } = guide;
const pad = n => String(n).padStart(2, "0");
const escapeText = text => text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const prose = text => escapeText(text).replace(/`([^`]+)`/g, "<code>$1</code>");
const sourceUrl = (file, first, last = first) =>
  `https://github.com/norpol/fil-c-linux/blob/${revision}/${file}#L${first}${last === first ? "" : "-L" + last}`;

const glossary = [
  ["Array", "A row of values stored together. Position 0 is the first one in both C and Python."],
  ["Block", "A unit of data that a filesystem reads or writes. The accepted test disk uses 4,096-byte blocks."],
  ["Boot", "The sequence that starts a computer and its operating system. Here the computer is simulated by QEMU."],
  ["Compiler", "A program that translates code into instructions a processor can execute. Fil-C also adds memory checks."],
  ["Driver", "Kernel code that knows how to work with a device, such as a disk or network adapter."],
  ["ext4", "A Linux filesystem. It determines how files and directories are arranged on a disk."],
  ["Fil-C", "A C implementation that tracks memory objects and checks access to them. Only selected parts of this experiment are compiled with Fil-C."],
  ["Flag", "An option that selects a behavior. The boot flag fil.io asks this kernel to start the Fil-C service."],
  ["Function", "A named piece of code you can call. Parentheses hold its inputs. A return statement sends a result to the caller."],
  ["Garbage collector", "Code that follows references to find objects still in use, then recovers space from unreachable objects."],
  ["Heap", "Memory set aside for objects created while a program runs. This lab uses a small heap with 128 slots."],
  ["Kernel", "The part of Linux that manages memory, devices and which programs get CPU time."],
  ["Mount", "Attach a filesystem to a directory so its files are accessible there."],
  ["Patch", "A list of source changes. In a patch, + marks an added line and − marks a removed line."],
  ["Pointer", "A value that refers to a location in memory. In C, a->next reads the next field of the object that a points to."],
  ["QEMU", "A program that runs a virtual computer. Here it boots the experimental Linux kernel inside that computer."],
  ["Root", "A reference the collector can start from, such as a local variable or a global pointer."],
  ["Runtime", "Supporting code used while a program runs. This lab supplies memory management and handlers for failed checks."],
  ["Thread", "One sequence of work that the kernel can schedule. The parallel test gives different threads different virtual CPUs."],
  ["UDP", "A network protocol that sends individual messages. A port number identifies the intended receiving endpoint."],
  ["Virtual CPU", "A processor presented to a virtual computer by QEMU. Also written vCPU."],
];
byId("definitions").innerHTML = glossary.map(([term, definition]) =>
  `<dt>${term}</dt><dd>${definition}</dd>`).join("");
byId("terms").onclick = () => byId("glossary").showModal();
document.querySelectorAll("[data-icon]").forEach(el => { el.innerHTML = icon(el.dataset.icon); });

const chapterUrl = (index, step = 0) => `#${lessons[index].slug}/${step + 1}`;
byId("chapters").innerHTML = lessons.map((item, index) =>
  `<a href="${chapterUrl(index)}"><span>${pad(index + 1)}</span>${item.name}</a>`).join("");
byId("picker").innerHTML = lessons.map((item, index) =>
  `<option value="${index}">${pad(index + 1)} · ${item.name}</option>`).join("");
byId("picker").onchange = e => { location.hash = chapterUrl(Number(e.target.value)); };

const keyword = /\b(?:return|int|unsigned|static|char|void|if|else|elif|for|in|def|from|import|class|is|not|and|or|try|except|pass|struct|const|volatile|sizeof|None|True|False|while|__init|bool)\b/;
const tokens = new RegExp(String.raw`(\/\*.*?\*\/|\/\/.*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|${keyword.source}|\b(?:0x[\da-fA-F]+|\d+U?)\b|\b\w+(?=\())`, "g");
function highlight(line) {
  return line.split(tokens).map((part, i) => {
    if (i % 2 === 0) return escapeText(part);
    const kind = part.startsWith("/") ? "comment" : /^["']/.test(part) ? "string" :
      /^\d/.test(part) ? "number" : keyword.test(part) ? "keyword" : "call";
    return `<span class="${kind}">${escapeText(part)}</span>`;
  }).join("");
}
function codeLines(lines, first, [lo, hi], file) {
  const indentation = Math.min(...lines.filter(line => line.trim()).map(line => line.search(/\S/)));
  return lines.map((line, i) => {
    const n = first + i;
    const label = file ? `<a href="${sourceUrl(file, n)}" aria-label="View line ${n} on GitHub" target="_blank" rel="noopener">${n}</a>` : `<span>${n}</span>`;
    return `<div class="line${n >= lo && n <= hi ? " selected" : ""}">${label}<code>${highlight(line.slice(indentation))}</code></div>`;
  }).join("");
}

let chapter = -1;
let stepIndex = 0;
const selected = lessons.map(() => 0);
const answers = new Map();
let example = "";
let copyingTimer;

function showChapter(item) {
  byId("picker").value = chapter;
  byId("counter").textContent = `${pad(chapter+1)} / ${pad(lessons.length)}`;
  [...byId("chapters").children].forEach((a, i) => {
    if (i === chapter) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  document.title = item.title + " · Fil-C Linux";
  byId("chapter-id").textContent = `Chapter ${pad(chapter + 1)}`;
  byId("title").textContent = item.title;
  byId("lead").innerHTML = prose(item.lead);
  byId("diagram").innerHTML = item.steps.map((stage, i) =>
    `<button data-index="${i}">${illustration(stage.icon)}<span class="caption"><b>${i+1}</b>${stage.label}</span></button>`).join("");
  byId("experiment").textContent = item.experiment;
  byId("choices").innerHTML = item.cases.map((c, i) =>
    `<button data-index="${i}">${escapeText(c.label)}</button>`).join("");
  const record = sources[item.evidence];
  byId("proof").open = false;
  byId("takeaway").textContent = item.takeaway;
  byId("log-path").href = sourceUrl(record.path, record.first, record.last);
  const range = record.first === record.last ? record.first : `${record.first}–${record.last}`;
  byId("log-path").innerHTML = `${record.path} · L${range} ${icon("external")}`;
  byId("log").textContent = record.lines.join("\n");
  byId("question").textContent = item.quiz[0];
  byId("answers").innerHTML = item.quiz[1].map((answer, i) =>
    `<button data-index="${i}">${escapeText(answer)}</button>`).join("");
  showAnswer();
  const next = (chapter + 1) % lessons.length;
  byId("continue").href = chapterUrl(next);
  byId("continue").innerHTML = (next ? lessons[next].name : "Restart guide") + icon("right");
}

function showAnswer() {
  const choice = answers.get(chapter);
  const [, , correct, why] = lessons[chapter].quiz;
  const right = correct === choice;
  for (const [i, button] of [...byId("answers").children].entries()) {
    button.setAttribute("aria-pressed", i === choice);
    button.className = right ? "right" : "wrong";
  }
  byId("feedback").textContent = choice === undefined ? "" : (right ? "Correct. " : "Try again. ") + why;
}

function visualize(item, test) {
  const cells = (bytes, position) => '<div class="bytes">' + bytes.map(([i, value]) =>
    `<span class="${i === position ? "pointer" : ""}"><small>${i}</small><b>${escapeText(value)}</b></span>`).join("") + '</div>';
  if (item.slug === "boot") {
    const path = test.input.includes("fil.strict") ? ["hook", "one-way test"] :
      test.input.includes("fil.io") ? ["hook", "Fil-C", "Linux"] : ["hook", "Linux"];
    return '<div class="roots">' + path.map(name => `<span>${name}</span>`).join(" → ") + '</div>';
  }
  if (item.slug === "bounds") {
    return cells([[0,"f"], [1,"i"], [2,"l"], [3,"c"], [4,"\\0"], ["…","…"], [31,"0"], [32,"×"]], test.input);
  }
  if (item.slug === "parser") {
    const probe = test.input.filter(word => word.startsWith("fil.probe=")).pop().split("=")[1];
    return cells([...probe, "\\0"].map((char, i) => [i, char]), 4);
  }
  if (item.slug === "memory") {
    const drop = test.input;
    return `<div class="roots"><span>root</span>${drop ? "×" : "→"}<span class="${drop ? "gone" : ""}">A ⇄ B</span></div>`;
  }
  if (item.slug === "disk") {
    return cells([...test.input].map((letter, i) => [120+i, letter]), 120);
  }
  if (item.slug === "network") {
    return cells([...test.input.slice(0, 4)].map((letter, i) => [42+i, letter]), 42);
  }
  if (item.slug === "parallel") {
    const events = test.output.split(" → ");
    const rows = [0, 1, 2].map(cpu => {
      const start = events.indexOf("start " + cpu);
      const span = events.indexOf("wait " + cpu) - start;
      const slot = cpu === 2 ? "6 / span 1" : `${start + 2} / span ${span}`;
      return `<span>CPU ${cpu}</span><b style="grid-column:${slot}">${cpu === 2 ? "scan" : "work"}</b>`;
    });
    return `<div class="schedule">${rows.join("")}</div><small>Possible order, with time moving right</small>`;
  }
  return "";
}

function showExample() {
  const item = lessons[chapter];
  const index = selected[chapter];
  const test = item.cases[index];
  [...byId("choices").children].forEach((b, i) => b.setAttribute("aria-pressed", i === index));
  example = item.program.replace("INPUT", test.value);
  byId("python").innerHTML = codeLines(example.split("\n"), 1, item.steps[stepIndex].python);
  byId("save").download = item.slug + ".py";
  byId("save").href = "data:text/plain;charset=utf-8," + encodeURIComponent(example + "\n");
  byId("copy-text").textContent = "Copy";
  byId("output").textContent = test.output;
  byId("why").textContent = test.why;
  byId("visual").innerHTML = visualize(item, test);
}

function showStep() {
  const item = lessons[chapter];
  const current = item.steps[stepIndex];
  const src = sources[current.source];
  [...byId("diagram").children].forEach((b, i) => {
    b.setAttribute("aria-pressed", i === stepIndex);
    b.classList.toggle("passed", i < stepIndex);
  });
  byId("step-title").textContent = `Step ${stepIndex+1} of ${item.steps.length}`;
  byId("note").innerHTML = prose(current.note);
  byId("prev").disabled = chapter === 0 && stepIndex === 0;
  byId("next-text").textContent = stepIndex === item.steps.length - 1 ? "Try it" : "Next step";
  byId("source").href = sourceUrl(src.path, ...current.focus);
  byId("source").innerHTML = src.path + icon("external");
  const [lo, hi] = current.focus;
  byId("range").textContent = lo === hi ? "L" + lo : `L${lo}–${hi}`;
  byId("c").innerHTML = codeLines(src.lines, src.first, current.focus, src.path);
  byId("patch-note").hidden = src.path !== "kernel/linux-6.12.patch";
  byId("build-path").href = sourceUrl("tools/patch.sh", 10, 16);
  showExample();
}

function navigate() {
  const [slug, n] = location.hash.slice(1).split("/");
  const index = Math.max(0, lessons.findIndex(l => l.slug === slug));
  const item = lessons[index];
  stepIndex = Number.isInteger(+n) && n > 0 && n <= item.steps.length ? n - 1 : 0;
  const changed = index !== chapter;
  chapter = index;
  if (changed) showChapter(item);
  showStep();
  if (changed) window.scrollTo(0, 0);
}
function advance(amount) {
  const i = stepIndex + amount;
  if (i >= lessons[chapter].steps.length) {
    document.querySelector(".lab").scrollIntoView({block: "start"});
    byId("choices").children[selected[chapter]].focus({preventScroll: true});
  } else if (i >= 0) location.hash = chapterUrl(chapter, i);
  else if (chapter > 0) location.hash = chapterUrl(chapter-1, lessons[chapter-1].steps.length-1);
}
function onPick(id, handler) {
  byId(id).onclick = e => {
    const button = e.target.closest("button");
    if (button) handler(Number(button.dataset.index));
  };
}
onPick("diagram", i => { location.hash = chapterUrl(chapter, i); });
onPick("choices", i => { selected[chapter] = i; showExample(); });
onPick("answers", i => { answers.set(chapter, i); showAnswer(); });
byId("prev").onclick = () => advance(-1);
byId("next").onclick = () => advance(1);
byId("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(example + "\n");
    byId("copy-text").textContent = "Copied";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(byId("python"));
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    byId("copy-text").textContent = "Selected";
  }
  clearTimeout(copyingTimer);
  copyingTimer = setTimeout(() => { byId("copy-text").textContent = "Copy"; }, 1800);
};
document.addEventListener("keydown", e => {
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.target.matches("select") || byId("glossary").open) return;
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
    e.preventDefault();
    advance(e.key === "ArrowRight" ? 1 : -1);
  }
});
window.addEventListener("hashchange", navigate);
navigate();
