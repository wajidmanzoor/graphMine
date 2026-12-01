/* Shared, optional review fields for both GraphMine conversation screens. */
"use strict";
window.GraphMineFeedback = prefix => {
  const root = document.getElementById(`${prefix}-fields`);
  const tags = {
    misunderstood_question: "Misunderstood question", wrong_problem: "Wrong calculation",
    wrong_parameters: "Wrong parameters", bad_explanation: "Bad explanation",
    query_or_graph_wrong: "Query or graph wrong", too_slow: "Too slow", other: "Other",
  };
  root.innerHTML = `<p>Fill in any one field. Everything else is optional.</p>
    <fieldset><legend>Right analysis?</legend><div class="feedback-chips" role="group" aria-label="Right analysis?">
      <button type="button" data-right="true" aria-pressed="false">Yes</button>
      <button type="button" data-right="false" aria-pressed="false">No</button></div></fieldset>
    <label>Answer quality<select id="${prefix}-rating"><option value="">Not rated</option>${[1,2,3,4,5].map(n => `<option value="${n}">${n} / 5</option>`).join("")}</select></label>
    <fieldset><legend>Failure tags (up to 6)</legend><div class="feedback-chips">${Object.entries(tags).map(([id, text]) => `<button type="button" data-tag="${id}" aria-pressed="false">${text}</button>`).join("")}</div>
      <p data-suggestion hidden>Suggested: wrong_problem (Wrong calculation). Select the chip if it fits.</p></fieldset>
    <label>Your note (optional)<textarea id="${prefix}-note" rows="3" maxlength="20000"></textarea></label>
    <label>Expected answer (optional)<textarea id="${prefix}-expected" rows="3" maxlength="20000"></textarea></label>`;
  const field = name => document.getElementById(`${prefix}-${name}`);
  let right = null;
  const selected = () => [...root.querySelectorAll('[data-tag][aria-pressed="true"]')].map(el => el.dataset.tag);
  const suggest = () => { root.querySelector("[data-suggestion]").hidden = right !== false; };
  root.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    if (button.dataset.right !== undefined) {
      const value = button.dataset.right === "true";
      right = right === value ? null : value;
      root.querySelectorAll("[data-right]").forEach(el => el.setAttribute("aria-pressed", String(right === (el.dataset.right === "true"))));
      suggest();
    } else if (button.dataset.tag) {
      const pressed = button.getAttribute("aria-pressed") === "true";
      if (!pressed && selected().length >= 6) return;
      button.setAttribute("aria-pressed", String(!pressed));
    }
  });
  return {
    reset() { right = null; root.querySelectorAll("button").forEach(el => el.setAttribute("aria-pressed", "false")); suggest(); },
    read() {
      const answer_quality = field("rating").value ? Number(field("rating").value) : null;
      const what_went_wrong = field("note").value.trim() || null;
      const expected_behavior = field("expected").value.trim() || null;
      const failure_tags = selected();
      if (right === null && !answer_quality && !what_went_wrong && !expected_behavior && !failure_tags.length)
        throw new Error("Give a rating, select a tag, or add a note or expected answer.");
      return {right_analysis: right, answer_quality, failure_tags, what_went_wrong, expected_behavior,
        category: expected_behavior ? "correction" : "feedback"};
    },
  };
};
