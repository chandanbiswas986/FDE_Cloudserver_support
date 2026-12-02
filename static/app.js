const MANUAL_DEFAULTS = {
  ticket_id: 'UI-TEST-001',
  channel: 'chat',
  subject: '',
  body: 'Our requests keep returning 429 after a traffic spike. Are limits per key or per organisation?',
  received_at: '2026-12-02T10:00:00Z',
  customer_id: 'CUST-UI',
  customer_name: 'UI Tester',
  customer_tier: 'business',
  customer_region: 'asia_pacific',
  language_fluency: 'fluent',
};

const FORM_FIELD_NAMES = [
  'ticket_id',
  'channel',
  'subject',
  'body',
  'received_at',
  'customer_id',
  'customer_name',
  'customer_tier',
  'customer_region',
  'language_fluency',
];

let currentDatasetTicket = null;

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `HTTP ${response.status}`);
  }
  return response.json();
}

function setText(id, value) {
  document.getElementById(id).textContent = value;
}

function currentMode() {
  return document.getElementById('input-mode-select').value;
}

function formElement(name) {
  return document.getElementById('ticket-form').elements.namedItem(name);
}

function applyTicketToForm(ticket) {
  for (const fieldName of FORM_FIELD_NAMES) {
    const field = formElement(fieldName);
    if (!field) continue;
    field.value = ticket[fieldName] ?? '';
  }
}

function setFormEditable(editable) {
  for (const fieldName of FORM_FIELD_NAMES) {
    const field = formElement(fieldName);
    if (!field) continue;
    if (field.tagName === 'SELECT') {
      field.disabled = !editable;
    } else {
      field.readOnly = !editable;
    }
  }
}

function updateModeState() {
  const datasetMode = currentMode() === 'dataset';
  document.getElementById('dataset-select').disabled = !datasetMode;
  document.getElementById('sample-select').disabled = !datasetMode;
  document.getElementById('load-sample-btn').disabled = !datasetMode;
  setFormEditable(!datasetMode);

  const note = datasetMode
    ? 'Dataset mode locks the ticket fields to the selected sample. Switch to manual input to edit ticket parameters and body.'
    : 'Manual input mode lets you edit every ticket field before processing.';
  setText('mode-note', note);

  if (datasetMode) {
    if (currentDatasetTicket) {
      applyTicketToForm(currentDatasetTicket);
    }
  } else {
    currentDatasetTicket = null;
    applyTicketToForm(MANUAL_DEFAULTS);
  }
}

function formatClassification(result) {
  const c = result.classification;
  return [
    `Ticket ID: ${result.ticket_id}`,
    `Intent: ${c.intent}`,
    `Urgency: ${c.urgency}`,
    `Source: ${c.source || 'unknown'}`,
    `Confidence: ${Number(c.confidence).toFixed(3)}`,
    `Answerable probability: ${Number(c.answerable_probability).toFixed(3)}`,
    `Auto-route probability: ${Number(c.route_probability).toFixed(3)}`,
    '',
    `Reasoning: ${c.reasoning || '(none provided)'}`,
  ].join('\n');
}

function formatRoute(result) {
  const r = result.route;
  const policyTags = (r.policy_tags || []).length ? r.policy_tags.join(', ') : 'none';
  return [
    `Ticket ID: ${result.ticket_id}`,
    `Final action: ${result.final_action}`,
    `Route decision: ${r.action}`,
    `Route score: ${Number(r.score).toFixed(3)}`,
    `Threshold: ${Number(r.threshold).toFixed(3)}`,
    `Routing source: ${r.routing_source || 'unknown'}`,
    `Routing intent used: ${r.classification_intent_used || 'unknown'}`,
    `Policy tags: ${policyTags}`,
    '',
    `Reason: ${r.reason}`,
  ].join('\n');
}

function formatRetrieval(result) {
  if (!result.retrieval || result.retrieval.length === 0) {
    return 'No documentation passages were retrieved for this ticket.';
  }
  return result.retrieval
    .map((item, index) => [
      `${index + 1}. ${item.passage_id}`,
      `Doc: ${item.doc_id}`,
      `Title: ${item.title}`,
      `Section: ${item.section}`,
      `Score: ${Number(item.score).toFixed(3)}`,
      `Text: ${item.text}`,
    ].join('\n'))
    .join('\n\n');
}

function formatGuardrails(result) {
  const checks = result.guardrails?.checks || [];
  if (!checks.length) {
    return 'No guardrail checks were returned.';
  }
  return checks
    .map((check) => `${check.name}: ${check.status}\n${check.details}`)
    .join('\n\n');
}

async function loadSamples() {
  const dataset = document.getElementById('dataset-select').value;
  const select = document.getElementById('sample-select');
  select.innerHTML = '';
  const samples = await fetchJson(`/api/samples?dataset=${encodeURIComponent(dataset)}&limit=40`);
  for (const sample of samples) {
    const option = document.createElement('option');
    option.value = sample.ticket_id;
    option.textContent = `${sample.ticket_id} | ${sample.channel} | ${sample.body_preview}`;
    select.appendChild(option);
  }
  if (samples.length > 0) {
    select.value = samples[0].ticket_id;
  }
}

async function loadSelectedSample() {
  const dataset = document.getElementById('dataset-select').value;
  const ticketId = document.getElementById('sample-select').value;
  if (!ticketId) {
    currentDatasetTicket = null;
    return null;
  }
  currentDatasetTicket = await fetchJson(`/api/samples/${encodeURIComponent(ticketId)}?dataset=${encodeURIComponent(dataset)}`);
  applyTicketToForm(currentDatasetTicket);
  updateModeState();
  return currentDatasetTicket;
}

async function ensureDatasetTicketLoaded() {
  if (currentMode() !== 'dataset') {
    return null;
  }
  if (currentDatasetTicket) {
    return currentDatasetTicket;
  }
  return loadSelectedSample();
}

async function currentPayload() {
  if (currentMode() === 'dataset') {
    const datasetTicket = await ensureDatasetTicketLoaded();
    if (!datasetTicket) {
      throw new Error('Please select a dataset ticket first.');
    }
    return { ...datasetTicket };
  }
  const form = document.getElementById('ticket-form');
  return Object.fromEntries(new FormData(form).entries());
}

async function submitTicket(event) {
  event.preventDefault();
  setText('result-status', 'Processing ticket...');
  try {
    const payload = await currentPayload();
    const result = await fetchJson('/api/process/raw', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });

    setText('result-status', `Processed ${result.ticket_id} | Final action: ${result.final_action} | Latency: ${result.latency_seconds.toFixed(4)}s`);
    setText('classification-box', formatClassification(result));
    setText('route-box', formatRoute(result));
    setText('retrieval-box', formatRetrieval(result));
    setText('guardrails-box', formatGuardrails(result));
    setText('response-box', result.response.customer_message || '(empty)');
    setText('handoff-box', result.response.handoff_summary || '(empty)');
  } catch (error) {
    setText('result-status', `Error: ${error.message}`);
  }
}

function resetForm() {
  if (currentMode() === 'dataset') {
    if (currentDatasetTicket) {
      applyTicketToForm(currentDatasetTicket);
    }
  } else {
    applyTicketToForm(MANUAL_DEFAULTS);
  }
}

document.getElementById('input-mode-select').addEventListener('change', async () => {
  updateModeState();
  if (currentMode() === 'dataset') {
    try {
      await ensureDatasetTicketLoaded();
    } catch (error) {
      setText('result-status', `Failed to load dataset ticket: ${error.message}`);
    }
  }
});

document.getElementById('dataset-select').addEventListener('change', async () => {
  try {
    currentDatasetTicket = null;
    await loadSamples();
    await loadSelectedSample();
  } catch (error) {
    setText('result-status', `Failed to load dataset samples: ${error.message}`);
  }
});

document.getElementById('sample-select').addEventListener('change', async () => {
  try {
    currentDatasetTicket = null;
    await loadSelectedSample();
  } catch (error) {
    setText('result-status', `Failed to load selected sample: ${error.message}`);
  }
});

document.getElementById('load-sample-btn').addEventListener('click', async () => {
  try {
    await loadSelectedSample();
    setText('result-status', `Loaded dataset ticket ${currentDatasetTicket?.ticket_id || ''}`.trim());
  } catch (error) {
    setText('result-status', `Failed to load sample: ${error.message}`);
  }
});

document.getElementById('ticket-form').addEventListener('submit', submitTicket);
document.getElementById('reset-btn').addEventListener('click', resetForm);

(async function init() {
  try {
    applyTicketToForm(MANUAL_DEFAULTS);
    await loadSamples();
    updateModeState();
    if (currentMode() === 'dataset') {
      await loadSelectedSample();
    }
  } catch (error) {
    setText('result-status', `Failed to initialize UI: ${error.message}`);
  }
})();
