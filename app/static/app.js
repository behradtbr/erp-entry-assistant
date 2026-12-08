const $ = (id) => document.getElementById(id);
let token = '', session = null, draft = null, busy = false;
const examples = {
  customer: 'Create a customer; name: Acme Supplies; email: orders@acme.example',
  purchase_order: 'Create a purchase order; vendor: Acme Supplies; item: Office chairs; quantity: 12; unit_price: 2400; currency: INR',
  expense: 'Create an expense; description: Office supplies; amount: 850; currency: INR; date: 2026-11-15'
};
function showError(error) { $('global-error').textContent = error?.message || String(error); }
async function api(path, method = 'GET', body = undefined) {
  const response = await fetch(path, {method, headers: {'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json'}, body: body === undefined ? undefined : JSON.stringify(body)});
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Check the entered values and try again.');
  return result;
}
function el(tag, text, className) { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; }
function setBusy(value, message = '') {
  busy = value;
  for (const id of ['prepare','save-entry','cancel-entry','refresh-history','disconnect']) $(id).disabled = value;
  $('instruction-form').setAttribute('aria-busy', String(value));
  $('live-status').textContent = message;
  $('prepare').textContent = value ? 'Working…' : 'Prepare entry ↗';
}
function addMessage(text, user = false) {
  const article = el('article', undefined, user ? 'user-message' : 'assistant-message');
  article.append(el('span', user ? 'YOU' : 'ASSISTANT', 'speaker'), el('p', text));
  $('messages').append(article); $('messages').scrollTop = $('messages').scrollHeight;
}
async function connect() {
  session = await api('/api/session');
  $('connect').hidden = true; $('workspace').hidden = false;
  $('connection').textContent = session.mode === 'demo' ? 'Demo workspace' : 'ERP connected';
  $('connection').className = 'pill success'; $('workspace-name').textContent = session.tenant;
  $('demo-notice').hidden = session.mode !== 'demo';
  $('extractor-label').textContent = session.extractor === 'demo' ? 'Demo parser' : 'Local AI';
  $('examples').replaceChildren();
  if (session.mode === 'demo') for (const [name, form] of Object.entries(session.forms)) {
    const button = el('button', form.label); button.type = 'button';
    button.addEventListener('click', () => { $('instruction').value = examples[name] || ''; $('instruction').focus(); });
    $('examples').append(button);
  }
  document.querySelector('.examples').hidden = session.mode !== 'demo';
  $('token').value = ''; $('global-error').textContent = '';
  await history(); $('instruction').focus();
}
$('connect-form').addEventListener('submit', async (event) => {
  event.preventDefault(); token = $('token').value.trim();
  try { await connect(); } catch (error) { token = ''; showError(error); }
});
$('demo-connect').addEventListener('click', async () => {
  $('demo-connect').disabled = true;
  try { token = (await api('/api/demo-session', 'POST')).token; await connect(); } catch (error) { token = ''; showError(error); }
  finally { $('demo-connect').disabled = false; }
});
$('disconnect').addEventListener('click', () => {
  token = ''; session = null; draft = null;
  $('workspace').hidden = true; $('connect').hidden = false;
  $('connection').textContent = 'Not connected'; $('connection').className = 'pill';
  $('history').replaceChildren(); $('fields').replaceChildren();
  $('messages').replaceChildren(); $('preview-form').hidden = true; $('empty-preview').hidden = false;
  $('activity').hidden = true; $('instruction').value = ''; $('global-error').textContent = '';
  $('draft-status').textContent = 'Awaiting instruction'; $('token').focus();
});
$('instruction-form').addEventListener('submit', async (event) => {
  event.preventDefault(); if (busy) return;
  const message = $('instruction').value.trim(); if (!message) return;
  $('global-error').textContent = ''; setBusy(true, 'Preparing your entry.'); addMessage(message, true);
  try {
    draft = await api('/api/drafts', 'POST', {message}); renderDraft(); await history();
    addMessage(draft.status === 'ready' ? 'Your entry is ready to review. Check the details, then select Save entry.' : 'I need a few more details. Complete the highlighted fields in the preview.');
    $('instruction').value = '';
    const first = $('fields').querySelector('[aria-invalid="true"]') || $('fields').querySelector('input,select');
    first?.focus();
  } catch (error) { showError(error); addMessage(error.message); }
  finally { setBusy(false, 'Entry preparation finished.'); }
});
function renderDraft() {
  $('empty-preview').hidden = true; $('preview-form').hidden = false; $('activity').hidden = false;
  const form = session.forms[draft.form];
  $('form-title').textContent = form?.label || draft.form;
  $('entry-reference').textContent = draft.record_id ? `Reference ${draft.record_id}` : `Draft ${draft.id.slice(0, 8)}`;
  const labels = {needs_input:'Details needed',ready:'Ready for review',executing:'Checking ERP outcome',saved:'Saved',cancelled:'Discarded',uncertain:'Reconciliation needed',rejected:'ERP rejected'};
  $('draft-status').textContent = labels[draft.status] || draft.status;
  $('draft-status').className = 'pill ' + (draft.status === 'saved' ? 'success' : 'warning');
  const editable = ['needs_input', 'ready'].includes(draft.status);
  $('fields').replaceChildren();
  for (const [key, spec] of Object.entries(form?.fields || {})) {
    const group = el('div', undefined, 'field'), id = `field-${key}`;
    const label = el('label', spec.label + (spec.required ? ' *' : '')); label.htmlFor = id;
    const input = document.createElement(spec.type === 'enum' ? 'select' : 'input'); input.id = id; input.name = key;
    if (spec.type === 'enum') {
      input.append(new Option('Choose…', ''));
      for (const value of spec.values) input.append(new Option(value, value));
    } else {
      input.type = spec.type === 'email' ? 'email' : spec.type === 'date' ? 'date' : 'text';
      if (['integer','decimal'].includes(spec.type)) input.inputMode = 'decimal';
    }
    input.value = draft.fields[key] ?? ''; input.required = !!spec.required; input.disabled = !editable;
    if (spec.max_length) input.maxLength = spec.max_length;
    const error = el('span', draft.errors[key] || '', 'field-error'); error.id = `${id}-error`;
    input.setAttribute('aria-invalid', draft.errors[key] ? 'true' : 'false'); input.setAttribute('aria-describedby', error.id);
    input.addEventListener('input', () => { input.setAttribute('aria-invalid', 'false'); error.textContent = ''; });
    group.append(label, input, error); $('fields').append(group);
  }
  $('save-entry').hidden = !editable; $('cancel-entry').hidden = !editable;
  const outcome = $('entry-outcome'); outcome.className = ''; outcome.textContent = '';
  if (draft.status === 'saved') { outcome.className = 'success'; outcome.textContent = `Saved successfully. ${draft.record_id}`; }
  if (['uncertain','executing','rejected'].includes(draft.status)) { outcome.className = 'problem'; outcome.textContent = draft.error || 'An ERP write may have occurred. Ask your administrator to reconcile this draft before creating it again.'; }
  if (draft.status === 'cancelled') outcome.textContent = 'Draft discarded. No ERP write was attempted.';
  $('review-note').hidden = !editable;
  $('activity-list').replaceChildren(...draft.trace.map(t => el('li', `${t.event.replaceAll('_',' ')}${t.result ? ' · ' + t.result : ''}`)));
}
$('preview-form').addEventListener('submit', async (event) => {
  event.preventDefault(); if (busy || !draft) return;
  $('global-error').textContent = ''; setBusy(true, 'Validating and saving entry.');
  try {
    const fields = Object.fromEntries(new FormData($('preview-form')).entries());
    draft = await api(`/api/drafts/${draft.id}`, 'PATCH', {version:draft.version, fields});
    if (draft.status === 'ready') draft = await api(`/api/drafts/${draft.id}/confirm`, 'POST', {version:draft.version});
    renderDraft(); await history();
    if (draft.status === 'saved') addMessage(`Saved ${session.forms[draft.form].label.toLowerCase()} with reference ${draft.record_id}.`);
    else if (draft.status === 'needs_input') $('fields').querySelector('[aria-invalid="true"]')?.focus();
  } catch (error) {
    showError(error);
    try { draft = await api(`/api/drafts/${draft.id}`); renderDraft(); } catch (_) { /* original error remains visible */ }
  } finally { setBusy(false, 'Save request finished.'); }
});
$('cancel-entry').addEventListener('click', async () => {
  if (busy || !draft) return; setBusy(true);
  try { draft = await api(`/api/drafts/${draft.id}/cancel`, 'POST', {version:draft.version}); renderDraft(); await history(); }
  catch (error) { showError(error); } finally { setBusy(false, 'Draft discarded.'); }
});
async function history() {
  const drafts = await api('/api/drafts'); $('history-empty').hidden = drafts.length > 0;
  $('history').replaceChildren(...drafts.map(item => {
    const button = el('button');
    button.append(el('span', `${session.forms[item.form]?.label || item.form} · ${item.fields.name || item.fields.vendor || item.fields.description || item.id.slice(0,8)}`), el('span', item.status.replaceAll('_',' ')));
    button.addEventListener('click', async () => {
      if (busy) return;
      try { draft = await api(`/api/drafts/${item.id}`); renderDraft(); $('preview-heading').scrollIntoView({block:'nearest'}); }
      catch (error) { showError(error); }
    }); return button;
  }));
}
$('refresh-history').addEventListener('click', async () => { try { await history(); } catch (error) { showError(error); } });
// Same-origin ERP hosts can inject a short-lived token after iframe load. Never accept other origins.
window.addEventListener('message', async (event) => {
  if (event.origin !== window.location.origin || event.source !== window.parent || event.data?.type !== 'erp-session' || typeof event.data.token !== 'string') return;
  token = event.data.token;
  try { await connect(); } catch (error) { token = ''; showError(error); }
});
