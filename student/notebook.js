'use strict';

const notebookStorageKey = 'jarvis.notebook.draft';
const notebookPositionKey = 'jarvis.notebook.position';
const notebookUi = {draft:null, selected:null, entries:[], before:null, generation:0, busy:false};
const notebookLauncher = {position:null, drag:null, ignoreClick:false};
const notebookDate = new Intl.DateTimeFormat(undefined,{weekday:'long',month:'long',day:'numeric',year:'numeric'});
const notebookStamp = new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});

function showNotebookLauncher(view) {
  const button = $('notebook-open');
  button.hidden = view !== 'overview' && view !== 'tasks';
  if (!button.hidden) placeNotebookLauncher(button);
}

function notebookLauncherBounds(button) {
  const edge = 10;
  return {edge,
    width:Math.max(0,document.documentElement.clientWidth - button.offsetWidth - 2*edge),
    height:Math.max(0,document.documentElement.clientHeight - button.offsetHeight - 2*edge)};
}

function placeNotebookLauncher(button) {
  const position = notebookLauncher.position;
  button.classList.toggle('positioned',Boolean(position));
  if (!position || button.hidden) return;
  const {edge,width,height} = notebookLauncherBounds(button);
  button.style.setProperty('--notebook-left', `${edge + position.x * width}px`);
  button.style.setProperty('--notebook-top', `${edge + position.y * height}px`);
}

function moveNotebookLauncher(button, left, top) {
  const {edge,width,height} = notebookLauncherBounds(button);
  const proportion = (value, available) => available ? Math.max(0,Math.min(1,(value-edge)/available)) : 0;
  notebookLauncher.position = {x:proportion(left,width),y:proportion(top,height)};
  placeNotebookLauncher(button);
}

function rememberNotebookPosition() {
  try {
    if (notebookLauncher.position) localStorage.setItem(notebookPositionKey,JSON.stringify(notebookLauncher.position));
    else localStorage.removeItem(notebookPositionKey);
  } catch {
    // Position remains available for this workspace tab.
  }
}

function bindNotebookLauncher(openNotebook) {
  const button = $('notebook-open');
  try {
    const position = JSON.parse(localStorage.getItem(notebookPositionKey));
    if (position && [position.x,position.y].every(value => Number.isFinite(value) && value >= 0 && value <= 1)) {
      notebookLauncher.position = position;
    }
  } catch {
    // Use the default position if the saved one is unavailable.
  }
  placeNotebookLauncher(button);
  window.addEventListener('resize',() => placeNotebookLauncher(button));
  button.onpointerdown = (event) => {
    if (event.button !== 0 || notebookLauncher.drag) return;
    const {left,top} = button.getBoundingClientRect();
    notebookLauncher.ignoreClick = false;
    notebookLauncher.drag = {id:event.pointerId,x:event.clientX,y:event.clientY,left,top,moved:false};
    button.setPointerCapture(event.pointerId);
  };
  window.addEventListener('pointermove',(event) => {
    const drag = notebookLauncher.drag;
    if (!drag || drag.id !== event.pointerId) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx,dy) < 5) return;
    drag.moved = true;
    button.classList.add('dragging');
    moveNotebookLauncher(button,drag.left + dx,drag.top + dy);
  });
  const finish = (event) => {
    const drag = notebookLauncher.drag;
    if (!drag || drag.id !== event.pointerId) return;
    notebookLauncher.drag = null;
    notebookLauncher.ignoreClick = drag.moved;
    button.classList.remove('dragging');
    if (drag.moved) rememberNotebookPosition();
  };
  window.addEventListener('pointerup',finish);
  window.addEventListener('pointercancel',finish);
  button.onlostpointercapture = finish;
  button.onclick = (event) => {
    if (event.detail && notebookLauncher.ignoreClick) return;
    openNotebook();
  };
  button.onkeydown = (event) => {
    const step = {ArrowLeft:[-18,0],ArrowRight:[18,0],ArrowUp:[0,-18],ArrowDown:[0,18]}[event.key];
    if (!step && event.key !== 'Home') return;
    event.preventDefault();
    if (step) {
      const {left,top} = button.getBoundingClientRect();
      moveNotebookLauncher(button,left + step[0],top + step[1]);
    } else {
      notebookLauncher.position = null;
      placeNotebookLauncher(button);
    }
    rememberNotebookPosition();
  };
}

function getNotebookDraft() {
  try {
    const draft = JSON.parse(localStorage.getItem(notebookStorageKey));
    if (typeof draft?.body === 'string' && typeof draft?.request === 'string') return draft;
  } catch {
    // The notebook still works if this browser blocks local draft storage.
  }
  return {body:'',request:crypto.randomUUID()};
}

function rememberNotebookDraft() {
  const body = $('notebook-text').value;
  showJournalHint(body);
  if (body !== notebookUi.draft.body) notebookUi.draft = {body,request:crypto.randomUUID()};
  try {
    localStorage.setItem(notebookStorageKey,JSON.stringify(notebookUi.draft));
  } catch {
    // The current draft also stays in memory until it is saved or the page closes.
  }
}

function updateNotebookControls() {
  const viewing = Boolean(notebookUi.selected);
  const length = $('notebook-text').value.length;
  const disabled = notebookUi.busy || ui.offline || !ui.data.token || !$('notebook-text').value.trim();
  $('notebook-text').readOnly = viewing || notebookUi.busy;
  for (const id of ['notebook-save-note','notebook-save-tasks']) {
    $(id).hidden = viewing;
    $(id).disabled = disabled;
  }
  $('notebook-new').hidden = !viewing;
  setText($('notebook-count'),viewing ? 'Saved entry' : `${length.toLocaleString()} / 4,000`);
}

function displayNotebookEntry(entry) {
  notebookUi.selected = entry || null;
  $('notebook-text').value = entry?.body ?? notebookUi.draft.body;
  $('notebook-text').scrollTop = 0;
  $('notebook-page-date').textContent = notebookDate.format(entry ? new Date(entry.created_at * 1000) : new Date());
  const result = entry?.result;
  $('notebook-response').hidden = !result;
  $('notebook-reply').textContent = result?.reply || '';
  const changes = result?.changes || [];
  $('notebook-changes').replaceChildren(...changes.map((change) => {
    const row = element('li');
    row.append(element('span','tag',change.kind),element('span','',change.title));
    if (change.due) row.append(element('small','routine-muted','Due ' + prettyDate(change.due)));
    return row;
  }));
  $('notebook-view-tasks').hidden = !changes.length;
  const unmatched = result?.unresolved || [];
  $('notebook-unmatched').hidden = !unmatched.length;
  $('notebook-unmatched').textContent = unmatched.length ? 'I couldn’t match these to a single task: ' + unmatched.join(', ') + '.' : '';
  updateNotebookControls();
}

function drawNotebookHistory() {
  $('notebook-history-list').replaceChildren(...notebookUi.entries.map((entry) => {
    const button = element('button','button subtle notebook-history-entry');
    button.type = 'button';
    const stamp = notebookStamp.format(new Date(entry.created_at * 1000));
    const snippet = entry.body.replace(/\s+/g,' ');
    button.append(element('small','',stamp),element('span','',snippet.slice(0,100) + (snippet.length > 100 ? '…' : '')));
    button.onclick = () => {
      if (notebookUi.busy) return;
      flash('',false,$('notebook-status'));
      displayNotebookEntry(entry);
      $('notebook').scrollTop = 0;
    };
    return button;
  }));
  if (!notebookUi.entries.length) $('notebook-history-list').append(element('p','routine-muted','Your saved entries will appear here.'));
  $('notebook-more').hidden = notebookUi.before === null;
}

async function fetchNotebookHistory(older = false) {
  if (!ui.data.token) return;
  const generation = ++notebookUi.generation;
  const search = older ? '?' + new URLSearchParams({before:notebookUi.before}) : '';
  try {
    const response = await fetch('/api/notebook' + search,{
      cache:'no-store',headers:{'X-Jarvis-Token':ui.data.token}
    });
    const page = await response.json();
    if (!response.ok) throw new Error(page.error || 'Could not load your notebook.');
    if (generation !== notebookUi.generation) return;
    notebookUi.entries = older ? [...notebookUi.entries,...page.entries] : page.entries;
    notebookUi.before = page.more;
    drawNotebookHistory();
  } catch (error) {
    if (generation === notebookUi.generation) flash(error.message,true,$('notebook-status'));
  }
}

async function submitNotebook(event) {
  event.preventDefault();
  if (notebookUi.busy || notebookUi.selected) return;
  rememberNotebookDraft();
  const {body,request} = notebookUi.draft;
  const update = event.submitter?.value !== 'note';
  const status = $('notebook-status');
  notebookUi.busy = true;
  updateNotebookControls();
  flash(update ? 'Jarvis is reading your entry and checking your tasks…' : 'Saving your entry…',false,status);
  try {
    const result = await send({action:'notebook_save',body,request_id:request,update_tasks:update});
    notebookUi.draft = {body:'',request:crypto.randomUUID()};
    showJournalHint('');
    try { localStorage.removeItem(notebookStorageKey); } catch { /* The in-memory draft was cleared. */ }
    displayNotebookEntry(result.entry);
    flash('',false,status);
    await fetchNotebookHistory();
  } catch (error) {
    flash(error.message,true,status);
  } finally {
    notebookUi.busy = false;
    updateNotebookControls();
  }
}

function showJournalHint(body) {
  const count = body.trim() ? body.trim().split(/\s+/).length : 0;
  setText($('journal-hint'),count ? 'Continue draft · ' + count + (count === 1 ? ' word' : ' words')
    : 'Turn a note into tasks or check in on your day');
}

function bindNotebook() {
  notebookUi.draft = getNotebookDraft();
  showJournalHint(notebookUi.draft.body);
  $('journal-shortcut').onclick = () => $('notebook-open').click();
  bindNotebookLauncher(() => {
    if (!notebookUi.busy) displayNotebookEntry(null);
    $('notebook').showModal();
    fetchNotebookHistory();
    if (!notebookUi.busy) $('notebook-text').focus();
  });
  $('notebook-close').onclick = () => $('notebook').close();
  $('notebook-text').oninput = () => {
    rememberNotebookDraft();
    updateNotebookControls();
  };
  $('notebook-form').onsubmit = submitNotebook;
  $('notebook-new').onclick = () => {
    flash('',false,$('notebook-status'));
    displayNotebookEntry(null);
    $('notebook-text').focus();
    $('notebook').scrollTop = 0;
  };
  $('notebook-more').onclick = () => fetchNotebookHistory(true);
  $('notebook-view-tasks').onclick = () => {
    $('notebook').close();
    const taskFilter = notebookUi.selected?.result.changes.some(change => change.kind === 'Completed');
    ui.filter = taskFilter ? 'all' : 'open';
    setView('tasks');
  };
}
