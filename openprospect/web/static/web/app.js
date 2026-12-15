// Batch validation: count the ticked leads and show how long sending them takes.
document.querySelectorAll("form[data-batch]").forEach((form) => {
  const boxes = [...form.querySelectorAll('input[name="lead"]')];
  const perDay = Number(form.dataset.perDay);
  const perWeek = Number(form.dataset.perWeek);
  const update = () => {
    const count = boxes.filter((box) => box.checked).length;
    let text = "";
    if (count && perDay > 0) {
      const days = Math.ceil(count / perDay);
      text = `Environ ${days} jour${days > 1 ? "s" : ""} d'envoi`;
      if (perWeek > 0 && count > perWeek) {
        text += `, sur au moins ${Math.ceil(count / perWeek)} semaines`;
      }
      text += ".";
    }
    form.querySelector("[data-count]").textContent = count;
    form.querySelector("[data-estimate]").textContent = text;
  };
  form.querySelector("[data-select-all]").addEventListener("change", (event) => {
    boxes.forEach((box) => {
      box.checked = event.target.checked;
    });
  });
  form.addEventListener("change", update);
  update();
});
