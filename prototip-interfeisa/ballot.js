"use strict";

const ballot = document.querySelector("[data-ballot]");
if (ballot) {
  const slots = Number(ballot.dataset.slots || 5);
  const choices = [...ballot.querySelectorAll('input[name="choice"]')];
  const count = ballot.querySelector("[data-pick-count]");
  const submit = ballot.querySelector('button[type="submit"]');
  const updateCount = () => {
    const selected = choices.filter((choice) => choice.checked).length;
    count.textContent = `${selected} из ${slots}`;
    submit.disabled = selected !== slots;
  };
  ballot.addEventListener("change", updateCount);
  window.addEventListener("pageshow", updateCount);
  updateCount();
}

if (document.querySelector("[data-waiting-for-votes]")) {
  window.setTimeout(() => location.reload(), 5000);
}
