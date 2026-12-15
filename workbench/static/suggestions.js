// Templates keep the sketch, numbers and calculations in Studio. Clients return field names.
function createTemplateSuggestions(request, getProvider) {
  const el = name => document.getElementById('suggest' + name);
  const dialog = el('Dialog'), note = el('Note'), reply = el('Reply'), prompt = el('Prompt');
  const status = el('Status'), apply = el('Apply'), external = el('External');
  const examples = {
    'window-v1':'Horizontal hole spacing 80 mm, edge margin 8 mm',
    'flange-v1':'Bore 16 mm, hub diameter 34 mm, outside diameter 72 mm',
    'tray-v1':'Floor 3 mm, wall 4 mm, outside width 102 mm'
  };
  const outside = {OutsideX:'Outside X', OutsideY:'Outside Y', OutsideDiameter:'Outside diameter'};
  let session, proposed, generation = 0, waiting = false;

  function buttons() {
    el('Ask').disabled = el('Copy').disabled = waiting || !note.value.trim();
    el('Check').disabled = waiting || !note.value.trim() || !reply.value.trim();
    apply.disabled = !proposed;
  }
  function reset() {
    generation++;
    proposed = null;
    el('Result').hidden = true;
    status.textContent = '';
    status.classList.remove('valid');
    buttons();
  }
  function show(result) {
    const {design, spec} = session;
    const label = key => spec.inputs[key]?.[0] || outside[key];
    el('Matches').textContent = result.fields.map((key,i)=>label(key)+' '+result.values_mm[i]).join(' · ');
    const rows = el('Rows');
    rows.replaceChildren();
    for (const [key, value] of Object.entries(result.inputs)) {
      const current = design.variables[key];
      if (current === value && !result.fields.includes(key)) continue;
      const row = rows.insertRow();
      if (current !== value) row.className = 'changed';
      for (const text of [label(key), current, value]) row.insertCell().textContent = text;
    }
    el('Size').textContent = result.size_mm ? 'Outside size · '+result.size_mm.join(' × ')+' mm' : '';
    el('Result').hidden = false;
    status.textContent = result.problem || 'Check each match. You can undo all changes in one step. Save the revision after you inspect the sketch.';
    if (!result.problem) {
      proposed = result.inputs;
      status.classList.add('valid');
    }
  }
  async function send(mode) {
    if (waiting) return;
    const {design, provider} = session;
    const body = {mode, template:design.template, note:note.value.trim()};
    if (mode !== 'prompt') body.inputs = design.variables;
    if (mode === 'ask') Object.assign(body, provider);
    if (mode === 'review') body.reply = reply.value;
    waiting = true;
    reset();
    const id = generation;
    status.textContent = mode === 'ask' ? 'Waiting for the assistant…' : 'Checking measurements…';
    try {
      const result = await request('/api/manual/suggestions', {
        method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
      });
      if (generation !== id || !dialog.open) return;
      if (mode === 'prompt') {
        prompt.value = result.prompt;
        prompt.hidden = false;
        try {
          await navigator.clipboard.writeText(result.prompt);
          if (generation === id) status.textContent = 'Prompt copied.';
        } catch {
          if (generation !== id) return;
          prompt.select();
          status.textContent = 'Copy the selected prompt.';
        }
      } else {
        if (mode === 'review') external.open = false;
        show(result);
      }
    } catch (error) {
      if (generation === id) status.textContent = error.message;
    } finally {
      waiting = false;
      buttons();
      if (generation === id && dialog.open && mode !== 'prompt') dialog.scrollTop = dialog.scrollHeight;
    }
  }
  note.oninput = () => {
    prompt.value = reply.value = '';
    prompt.hidden = true;
    reset();
  };
  reply.oninput = reset;
  el('Ask').onclick = () => send('ask');
  el('Copy').onclick = () => send('prompt');
  el('Check').onclick = () => send('review');
  el('Cancel').onclick = () => dialog.close();
  apply.onclick = () => {
    if (!proposed) return;
    session.accept(proposed);
    dialog.close();
  };
  dialog.onclose = () => {
    if (dialog.open) return;
    session = null;
    note.value = reply.value = prompt.value = '';
    reset();
  };
  return (design, spec, accept) => {
    const provider = getProvider();
    session = {design, spec, accept, provider};
    el('Template').textContent = spec.name;
    el('Provider').hidden = !provider;
    el('Notice').textContent = provider
      ? 'Ask sends your note and template fields to '+provider.provider+' · '+provider.model+'. Charges may apply.' : '';
    external.open = !provider;
    note.placeholder = examples[design.template];
    note.value = '';
    note.oninput();
    dialog.showModal();
    dialog.scrollTop = 0;
  };
}
