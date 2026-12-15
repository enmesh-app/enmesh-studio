// The draft lives only in this dialog. A check never submits a design run.
function createDraftReview(request, save) {
  const el = id => document.getElementById('draft' + id);
  const dialog = el('Dialog'), choice = el('Dimension'), prompt = el('Prompt');
  const input = el('Input'), status = el('Status'), review = el('Check'), accept = el('Save');
  let version = 0, inspect, approval, projectId, revisionId, saving = false;

  function reset() {
    version++;
    approval = null;
    el('Form').hidden = false;
    el('Result').hidden = true;
    status.textContent = '';
    accept.disabled = true;
    review.disabled = !prompt.value || !input.value.trim();
  }
  async function loadPrompt() {
    input.value = prompt.value = '';
    el('Copy').disabled = input.disabled = true;
    reset();
    const current = version;
    try {
      const result = await inspect({dimension:choice.value});
      if (current !== version) return;
      prompt.value = result.prompt;
      el('Copy').disabled = input.disabled = false;
    } catch (error) {
      if (current === version) status.textContent = error.message;
    }
  }
  choice.onchange = loadPrompt;
  el('Copy').onclick = async () => {
    const current = version;
    try {
      await navigator.clipboard.writeText(prompt.value);
      if (current === version) status.textContent = 'Copied. Add your request in the other app.';
    } catch {
      if (current !== version) return;
      prompt.select();
      status.textContent = 'Copy the selected prompt with your keyboard.';
    }
  };
  input.oninput = reset;
  el('Edit').onclick = () => {
    reset();
    input.focus();
  };
  review.onclick = async () => {
    reset();
    const current = version, draft = input.value;
    review.disabled = true;
    status.textContent = 'Building a temporary solid on the Studio server…';
    try {
      const data = await inspect({draft});
      if (current !== version) return;
      if (data.dimension !== choice.value) throw new Error('Choose the dimension in the draft and review it again.');
      const rows = el('Rows');
      rows.replaceChildren();
      const row = (label, before, after) => {
        const tr = rows.insertRow();
        tr.classList.toggle('changed', before !== after);
        for (const value of [label, before, after]) tr.insertCell().textContent = value;
      };
      row(data.dimension, data.before_mm, data.value_mm);
      for (const [i, axis] of ['Overall X', 'Overall Y', 'Overall Z'].entries()) {
        row(axis, data.before_size_mm[i], data.size_mm[i]);
      }
      approval = {approve_draft:draft, review_token:data.review_token, revision_id:revisionId,
                  request_id:sketchRequestId()};
      el('Form').hidden = true;
      el('Result').hidden = false;
      accept.disabled = false;
      status.textContent = 'One closed solid · ' + Number(data.volume_mm3.toFixed(3)) + ' mm³ · Original unchanged';
      dialog.scrollTop = 0;
      el('Edit').focus();
    } catch (error) {
      if (current === version) {
        status.textContent = error.message;
        review.disabled = false;
      }
    }
  };
  accept.onclick = async () => {
    if (!approval || saving || input.value !== approval.approve_draft) return;
    saving = true;
    el('Edit').disabled = el('Dismiss').disabled = accept.disabled = true;
    status.textContent = 'Checking the solid and saving a new revision…';
    try {
      await save(projectId, approval);
      dialog.close();
    } catch (error) {
      if (error instanceof TypeError) accept.disabled = false;
      else reset();
      status.textContent = error.message;
    } finally {
      saving = false;
      el('Edit').disabled = el('Dismiss').disabled = false;
    }
  };
  el('Dismiss').onclick = () => dialog.close();
  dialog.oncancel = event => { if (saving) event.preventDefault(); };
  dialog.onclose = () => {
    reset();
    input.value = prompt.value = '';
    inspect = null;
  };
  return (project, revision) => {
    projectId = project.id;
    revisionId = revision.id;
    const names = Object.entries(revision.manual.variables).filter(([,v]) => typeof v === 'number');
    choice.replaceChildren(...names.map(([k,v]) => new Option(k + ' · ' + v + ' mm', k)));
    inspect = body => request('/api/projects/' + project.id + '/drafts/review', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({revision_id:revision.id, ...body})
    });
    el('Source').textContent = 'Revision ' + project.revisions.length;
    dialog.showModal();
    loadPrompt();
  };
}
