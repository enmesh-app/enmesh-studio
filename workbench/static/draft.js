// The draft lives only in this dialog. A check never submits a design run.
function createDraftReview(request, save) {
  const el = id => document.getElementById('draft' + id);
  const dialog = el('Dialog'), choice = el('Dimension'), prompt = el('Prompt');
  const input = el('Input'), status = el('Status'), review = el('Check'), accept = el('Save');
  const kind = el('Kind'), target = el('Target'), first = el('First'), second = el('Second');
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
  function updateTarget() {
    el('TargetLabel').hidden = !kind.value;
    el('Pair').hidden = kind.value !== 'spacing';
    el('Hint').textContent = kind.value === 'spacing'
      ? 'Choose two cuts on the same plane and offset. Coordinates show the current sketch in mm.'
      : kind.value ? 'Studio checks the rebuilt part within 0.001 mm. This target stays in Studio.'
                   : 'Choose a target to check a size independently of the reply.';
    reset();
  }
  function constraintFields() {
    if (!kind.value) return {};
    const target_mm = target.valueAsNumber;
    if (!target.value || !target.validity.valid) throw new Error('Enter a positive target up to 1000 mm.');
    if (kind.value !== 'spacing') return {constraint:{kind:'overall', axis:kind.value, target_mm}};
    if (!first.value || !second.value || first.value === second.value) throw new Error('Choose two different holes.');
    return {constraint:{kind:'spacing', first:Number(first.value), second:Number(second.value), target_mm}};
  }
  kind.onchange = updateTarget;
  first.onchange = second.onchange = target.oninput = reset;
  async function loadPrompt() {
    input.value = prompt.value = '';
    el('Requirement').disabled = el('Copy').disabled = input.disabled = true;
    updateTarget();
    const current = version;
    try {
      const result = await inspect({dimension:choice.value});
      if (current !== version) return;
      prompt.value = result.prompt;
      const holes = result.holes || [];
      kind.querySelector('[value="spacing"]').disabled = holes.length < 2;
      for (const field of [first, second]) {
        const selected = field.value;
        field.replaceChildren(new Option('Choose a hole', ''), ...holes.map(h =>
          new Option('#' + h.feature + ' · ' + h.plane + ' (' + h.x + ', ' + h.y + ') · offset ' + h.offset, h.feature)));
        field.value = selected;
      }
      el('Requirement').disabled = el('Copy').disabled = input.disabled = false;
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
      el('Share').open = true;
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
      const fields = constraintFields();
      const data = await inspect({draft, ...fields});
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
      const check = data.constraint_result;
      if (fields.constraint && !check) throw new Error('Studio did not verify your target. Check the draft again.');
      el('Verified').classList.toggle('matched', Boolean(check));
      el('Verified').textContent = check
        ? check.label + ' matches. Target ' + check.target_mm + ' mm · Result ' + check.actual_mm + ' mm.'
        : 'Studio checked the sizes in the reply only. Edit the draft to add an independent target.';
      approval = {approve_draft:draft, ...fields, review_token:data.review_token, revision_id:revisionId,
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
        status.scrollIntoView({block:'nearest'});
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
    kind.value = target.value = first.value = second.value = '';
    el('Share').open = false;
    dialog.showModal();
    dialog.scrollTop = 0;
    loadPrompt();
  };
}
