// Each pair is [concurrent, rounds] during the measured workload. Serial is last.
const measurements = {
  client: [[119,1152],[132,1140],[93,1426],[0,157]],
  server: [[273,1799],[335,1788],[103,2151],[0,711]]
};
const notes = {
  client: document.getElementById("note").textContent,
  server: "The server starts measuring before the client boots. Its totals include that wait. It has no test disks."
};
const controls = document.querySelector(".switch");
controls.hidden = false;
for (const button of controls.querySelectorAll("button")) {
  button.addEventListener("click", () => {
    const role = button.dataset.guest;
    for (const other of controls.querySelectorAll("button")) {
      other.setAttribute("aria-pressed", String(other === button));
    }
    document.querySelectorAll(".row:not(.cap)").forEach((row, i) => {
      const [overlap, rounds] = measurements[role][i];
      const percent = (100 * overlap / rounds).toFixed(2) + "%";
      row.querySelector("i").style.width = percent;
      row.querySelector("b").textContent = percent;
      row.children[2].textContent = overlap.toLocaleString("en-US");
      row.children[3].textContent = rounds.toLocaleString("en-US");
    });
    document.getElementById("note").textContent = notes[role];
  });
}
const copy = document.getElementById("copy");
const commands = document.getElementById("commands");
copy.hidden = !navigator.clipboard;
copy.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(commands.textContent);
    copy.textContent = "Copied";
  } catch {
    window.getSelection().selectAllChildren(commands);
    copy.textContent = "Selected";
  }
  setTimeout(() => { copy.textContent = "Copy"; }, 2200);
});
