'use strict';
const $ = (id) => document.getElementById(id);
const all = (selector) => [...document.querySelectorAll(selector)];
const ui = {data:{tasks:[], colleges:[], focus_end:0, focus_alarm_end:0, focus_minutes:25, voice:'connecting'},
  view:'overview', filter:'daily', minutes:25, editor:null, busy:false, offline:true};
const presence = {tab:crypto.randomUUID(), sequence:0};
const titles = {tasks:'Tasks', colleges:'College applications', focus:'Focus timer', meditate:'Meditate',
  prayer:'Prayer', rain:'Playlist', gmail:'Gmail', solver:'Problem solver'};

function element(tag, className = '', text = '') {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}
function flash(message, error = false, target = $('feedback')) {
  target.textContent = message;
  target.hidden = !message;
  target.classList.toggle('error', error);
}
function prettyDate(value) {
  const [year, month, day] = value.split('-').map(Number);
  return new Intl.DateTimeFormat(undefined, {month:'short', day:'numeric',
    ...(year === new Date().getFullYear() ? {} : {year:'numeric'})}).format(new Date(year,month-1,day));
}
function empty(title, detail) {
  const box = element('div','empty');
  box.append(element('strong','',title), element('p','',detail));
  return box;
}
function record(type, data) {
  const task = type === 'task';
  const title = task ? data.title : data.school;
  const label = task ? data.priority : data.stage;
  const completed = task && data.done && data.completed_at ? new Date(data.completed_at*1000) : null;
  const meta = [task ? data.category : data.program, completed ?
    'Completed ' + completed.toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'}) : data.due ? 'Due ' + prettyDate(data.due)
    : task ? '' : 'No deadline set'].filter(Boolean).join(' · ');
  const row = element('div','row' + (task ? ' task-row' : '') + (data.done ? ' done' : ''));
  if (task) {
    row.dataset.taskId = data.id;
    const toggle = element('button','check',data.done ? '✓' : '');
    toggle.setAttribute('aria-label',data.done ? 'Mark task open' : 'Complete task');
    toggle.setAttribute('aria-pressed',String(Boolean(data.done)));
    toggle.onclick = () => perform({action:'task_toggle',id:data.id});
    row.append(toggle);
  }
  const item = element('button','item');
  item.setAttribute('aria-label','Edit ' + title);
  item.append(element('strong','',title), element('small','',meta));
  item.onclick = () => showEditor(type,data);
  row.append(item,element('span','tag' + (label === 'High' ? ' urgent' : ''),label));
  if (task) {
    const actions = element('div','task-actions');
    const edit = element('button','task-edit','Edit');
    const remove = element('button','task-remove','Remove');
    edit.setAttribute('aria-label','Edit task ' + title);
    remove.setAttribute('aria-label','Remove task ' + title);
    edit.onclick = () => showEditor('task',data);
    remove.onclick = () => removeRecord('task',data);
    if (!data.done) {
      const focus = element('button','task-focus','Focus');
      focus.setAttribute('aria-label','Focus on ' + title);
      focus.onclick = () => {
        if (ui.data.focus_end > Date.now()/1000 || ui.data.focus_alarm_end)
          return flash('End the current timer or dismiss the alarm first.');
        setView('focus');
        $('focus-task').value = data.focus_key;
        $('focus-length').focus();
        $('focus-length').select();
      };
      actions.append(focus);
    }
    actions.append(edit,remove);
    row.append(actions);
  }
  return row;
}
const closedApplications = new Set(['Submitted','Decided']);
const applicationDate = new Intl.DateTimeFormat('en-GB', {day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});

function applicationLink(label, address) {
  if (!address) return null;
  const link = element('a','application-link',label + ' ↗');
  link.href = address;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return link;
}
function collegeRecord(data) {
  const row = element('div','row college-row');
  row.dataset.collegeId = data.id;
  const school = element('button','item college-school');
  school.type = 'button';
  school.setAttribute('aria-label','Edit ' + data.school);
  school.append(element('strong','',data.school), element('small','',data.program));
  school.onclick = () => showEditor('college',data);
  const info = element('div','college-info');
  info.append(school,element('span','tag',data.stage));
  const clock = element('div','application-clock');
  clock.append(element('span','application-round'),element('span','application-countdown'));
  const detail = element('p','application-detail');
  const timing = element('p','application-timing');
  const links = element('div','application-links');
  for (const link of [applicationLink('Portal',data.portal),applicationLink('Dates',data.deadline_source)]) {
    if (link) links.append(link);
  }
  row.append(info,clock,detail,timing,links);
  if (data.deadline_note) row.append(element('p','application-note',data.deadline_note));
  return row;
}
function activeDeadline(item, now) {
  const rounds = item.deadlines || [];
  const index = rounds.findIndex((round) => round.ends_at > now);
  return {next:rounds[index], previous:index > 0 ? rounds[index-1] : null, last:rounds.at(-1)};
}
function deadlineDate(round) {
  return applicationDate.format(new Date(round.date + 'T00:00:00Z'));
}
function deadlineCountdown(endsAt, now) {
  const seconds = Math.max(0, Math.ceil(endsAt - now));
  const days = Math.floor(seconds / 86400);
  const time = [Math.floor(seconds / 3600) % 24, Math.floor(seconds / 60) % 60, seconds % 60]
    .map((number) => String(number).padStart(2,'0')).join(':');
  return (days ? days + 'd ' : '') + time;
}
function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}
function renderApplicationClocks() {
  const now = Date.now() / 1000;
  for (const row of all('.college-row')) {
    const item = ui.data.colleges.find((college) => String(college.id) === row.dataset.collegeId);
    if (!item) continue;
    const {next, previous, last} = activeDeadline(item,now);
    const clock = row.querySelector('.application-clock');
    clock.hidden = !next;
    row.classList.toggle('near-deadline', Boolean(next && !closedApplications.has(item.stage)
      && next.ends_at - now <= 7*86400));
    if (next) {
      setText(row.querySelector('.application-round'),next.label);
      setText(row.querySelector('.application-countdown'),deadlineCountdown(next.ends_at,now));
    }
    const detail = next
      ? (previous ? previous.label + ' ended. ' : '') + next.label + ' deadline is ' + deadlineDate(next) + '.'
      : last ? last.label + ' ended on ' + deadlineDate(last) + '.' : 'No deadline set.';
    setText(row.querySelector('.application-detail'),detail);
    const timing = row.querySelector('.application-timing');
    timing.hidden = !next;
    if (next) {
      const zone = item.deadline_zone || 'Local time';
      setText(timing,(next.time || 'Estimated end of day') + ' · ' + zone);
    }
  }
  const open = ui.data.tasks.filter((task) => !task.done);
  const dated = open.filter((item) => item.due).map((item) => [item.due,item.title]);
  for (const item of ui.data.colleges) {
    const {next} = activeDeadline(item,now);
    if (next && !closedApplications.has(item.stage)) dated.push([next.date,'Apply to ' + item.school]);
  }
  dated.sort(([a],[b]) => a.localeCompare(b));
  setText($('next-item'),dated.length ? dated[0][1] + ' · Due ' + prettyDate(dated[0][0])
    : open[0]?.title || 'Add a task or an application deadline to get started.');
}

// Keep the daily list in priority and due-date order as checkmarks change.
function dailyOrder(a,b) {
  const priority = {High:0,Normal:1,Low:2};
  return priority[a.priority] - priority[b.priority] ||
    (a.due || '9999-12-31').localeCompare(b.due || '9999-12-31') || b.id - a.id;
}

function finishedToday(task, now = new Date()) {
  return task.done && task.completed_at && new Date(task.completed_at*1000).toDateString() === now.toDateString();
}

function renderOverviewStats(open, finished) {
  const total = open.length + finished;
  const now = new Date();
  const today = new Date(now - now.getTimezoneOffset()*60000).toISOString().slice(0,10);
  const due = open.filter(task => task.due === today).length;
  const overdue = open.filter(task => task.due && task.due < today).length;
  setText($('task-done'), finished + ' completed today');
  setText($('task-due'), (overdue ? overdue + ' overdue · ' : '') + due + ' due today');
  $('task-fill').style.transform = 'scaleX(' + (total ? (total-open.length)/total : 0) + ')';
  const groups = ['Planning','Researching','Preparing','Submitted','Decided'];
  $('application-summary').replaceChildren(...groups.flatMap(stage => {
    const count = ui.data.colleges.filter(item => item.stage === stage).length;
    if (!count) return [];
    const badge = element('span','',stage);
    badge.prepend(element('b','',String(count)));
    return [badge];
  }));
}

function renderRecords(tasksChanged = true, collegesChanged = true) {
  for (const filter of all('[data-filter]')) {
    filter.setAttribute('aria-pressed',String(filter.dataset.filter === ui.filter));
  }
  const open = ui.data.tasks.filter((item) => !item.done);
  const today = new Date();
  const finished = ui.data.tasks.filter(task => finishedToday(task,today))
    .sort((a,b) => b.completed_at - a.completed_at);
  renderOverviewStats(open,finished.length);
  setText($('task-count'),open.length + (open.length === 1 ? ' open task' : ' open tasks'));
  if (tasksChanged) {
    const overview = ui.view === 'overview';
    const query = overview ? '' : $('task-search').value.trim().toLowerCase();
    let tasks = overview ? [...open.slice(0,3), ...finished] : [...open, ...finished];
    if (overview || ui.filter === 'daily') tasks.sort(dailyOrder);
    if (!overview && ui.filter === 'all') tasks = ui.data.tasks;
    if (!overview && ui.filter === 'done') tasks = ui.data.tasks.filter(item => item.done)
      .sort((a,b) => b.completed_at - a.completed_at);
    if (query) tasks = tasks.filter(task => (task.title+' '+task.category).toLowerCase().includes(query));
    const existing = new Set(all('#task-list [data-task-id]').map(row => row.dataset.taskId));
    const focused = document.activeElement.closest('#task-list .check')?.parentElement.dataset.taskId;
    const rows = tasks.map(item => {
      const row = record('task',item);
      if (existing.has(String(item.id))) row.classList.add('retained');
      if (item.done && ui.newCompletions?.has(item.id)) row.classList.add('just-finished');
      return row;
    });
    ui.newCompletions = null;
    if (!rows.length) rows.push(query ? empty('No matching tasks','Try a different title or category.') :
      empty(ui.filter === 'done' && !overview ? 'No completed tasks yet' : 'Your task list is clear',
        'Add an assignment, a study block, or an application task.'));
    $('task-list').replaceChildren(...rows);
    if (focused) rows.find(row => row.dataset.taskId === focused)?.querySelector('.check')?.focus({preventScroll:true});
  }
  let colleges = ui.view === 'overview' ? ui.data.colleges.slice(0,5) : ui.data.colleges;
  if (ui.view === 'colleges') {
    const query = $('school-search').value.trim().toLowerCase();
    const scope = $('school-scope').value;
    const now = Date.now()/1000;
    colleges = colleges.filter(item => {
      const closed = closedApplications.has(item.stage);
      const due = activeDeadline(item,now).next?.ends_at;
      return (item.school+' '+item.program).toLowerCase().includes(query)
        && (scope === 'all' || (scope === 'closed' && closed) || (scope === 'active' && !closed)
          || (scope === 'soon' && !closed && due <= now + 30*86400));
    });
  }
  $('college-count').textContent = ui.data.colleges.length
    ? ui.data.colleges.length + (ui.data.colleges.length === 1 ? ' application tracked' : ' applications tracked')
    : 'School, deadlines, and application stages';
  if (collegesChanged) $('college-list').replaceChildren(...(colleges.length ? colleges.map(collegeRecord) : [
    ui.data.colleges.length ? empty('No matching applications','Try another stage or search term.') :
    empty('No applications tracked','Add a college to track its deadline, stage, and notes.')
  ]));
  renderApplicationClocks();
}
function renderStatus() {
  const state = ui.data.voice;
  const paused = state === 'paused';
  const active = ['activated','working','answering','reading screen','speaking','waiting for command','waiting for task name','waiting for focus duration'].includes(state);
  const ready = state.startsWith('listening');
  const listening = !ui.offline && (state === 'activated' || state.startsWith('waiting for ')
    || state === 'listening for a follow-up');
  const issue = state.includes('error');
  const alarmListening = ui.data.focus_alarm_end > 0 && !paused && !issue;
  const label = ui.offline ? 'Disconnected' : paused ? 'Mic paused' : alarmListening ? 'Focus alarm' : listening ? 'Listening' : ready ? 'Voice ready'
    : issue ? 'Audio issue' : active ? (state === 'speaking' ? 'Speaking' : 'Working') : 'Starting voice';
  const detail = ui.offline ? 'Restart Hey Jarvis to reconnect' : paused ? 'Resume to use the wake phrase'
    : issue ? 'Check the Windows microphone' : alarmListening ? 'Say “Stop” to silence the alarm'
    : state === 'waiting for task name' ? 'Listening for the task name'
    : state === 'waiting for focus duration' ? 'Listening for the focus duration'
    : state === 'waiting for command' || state === 'activated' ? 'Listening for your command'
    : state === 'answering' ? 'Preparing a spoken answer'
    : state === 'reading screen' ? 'Reading the active window'
    : state === 'speaking' ? 'Answering out loud'
    : state === 'working' ? 'Running the action' : 'Say “Hey Jarvis”';
  $('hero').classList.toggle('listening',listening);
  setText($('voice-status'),label);
  setText($('voice-prompt'),detail);
  $('side-status').textContent = label;
  $('side-dot').classList.toggle('online', !ui.offline && (ready || active));
  $('orb').classList.toggle('active', !ui.offline && (active || listening || alarmListening));
  $('orb').classList.toggle('idle', ui.offline || paused || issue);
  $('voice-toggle').textContent = paused ? 'Resume microphone' : 'Pause microphone';
  $('voice-toggle').disabled = ui.offline;
}
const clockDate = new Intl.DateTimeFormat(undefined, {weekday:'long', month:'long', day:'numeric'});
const clockDial = $('local-dial').getContext('2d');
let lastClockSecond = -1;
function renderLocalClock() {
  const now = new Date();
  const epochSecond = Math.floor(now.getTime() / 1000);
  if (epochSecond === lastClockSecond) return;
  if (lastClockSecond > 0 && new Date(lastClockSecond*1000).toDateString() !== now.toDateString()) {
    renderRecords();
  }
  lastClockSecond = epochSecond;
  const hours = now.getHours();
  const minutes = now.getMinutes();
  const seconds = now.getSeconds();
  const two = (value) => String(value).padStart(2,'0');
  $('local-minutes').textContent = two(hours) + ':' + two(minutes);
  $('local-seconds').textContent = ':' + two(seconds);
  $('local-time').dateTime = now.toISOString();
  const date = clockDate.format(now);
  if ($('today').textContent !== date) $('today').textContent = date;
  if (!clockDial) return;

  const dial = clockDial;
  const turn = 2 * Math.PI;
  const center = 56;
  const radius = 49;
  const start = -Math.PI / 2;
  dial.setTransform(dial.canvas.width / 112, 0, 0, dial.canvas.height / 112, 0, 0);
  dial.clearRect(0, 0, 112, 112);
  const glow = dial.createRadialGradient(center, center, 3, center, center, radius);
  glow.addColorStop(0, '#2b2b2b');
  glow.addColorStop(1, '#151515');
  dial.beginPath();
  dial.arc(center, center, radius, 0, turn);
  dial.fillStyle = glow;
  dial.fill();
  dial.strokeStyle = '#575757';
  dial.lineWidth = 2;
  dial.stroke();
  function hand(angle, from, to, color, width) {
    dial.beginPath();
    dial.moveTo(center + Math.cos(angle) * from, center + Math.sin(angle) * from);
    dial.lineTo(center + Math.cos(angle) * to, center + Math.sin(angle) * to);
    dial.strokeStyle = color;
    dial.lineWidth = width;
    dial.lineCap = 'round';
    dial.stroke();
  }
  for (let i = 0; i < 12; i++) {
    hand(start + i * turn / 12, i % 3 ? 36 : 33, 40, i % 3 ? '#818181' : '#d7d7d7', 2);
  }
  if (seconds) {
    dial.beginPath();
    dial.arc(center, center, radius, start, start + seconds * turn / 60);
    dial.strokeStyle = '#e1e1e1';
    dial.lineWidth = 2;
    dial.stroke();
  }
  hand(start + (hours + minutes / 60) * turn / 12, 0, 23, '#fafafa', 4);
  hand(start + (minutes + seconds / 60) * turn / 60, 0, 31, '#a0a0a0', 3);
  hand(start + seconds * turn / 60, -6, 37, '#e1e1e1', 2);
  dial.beginPath();
  dial.arc(center, center, 3, 0, turn);
  dial.fillStyle = '#f1f1f1';
  dial.fill();
}
function renderClock() {
  const remaining = Math.max(0, Math.ceil(ui.data.focus_end - Date.now()/1000));
  const running = remaining > 0;
  const finished = ui.data.focus_end > 0 && !running && (!ui.chosenDuration || ui.data.focus_alarm_end);
  const seconds = running ? remaining : finished ? 0 : ui.minutes*60;
  $('clock').textContent = [Math.floor(seconds/60),seconds%60].map((n) => String(n).padStart(2,'0')).join(':');
  const ringing = ui.data.focus_alarm_end > 0;
  const picker = $('focus-task'), length = $('focus-length');
  const target = ui.data.focus_target;
  const available = ui.data.tasks.filter(task => !task.done);
  const options = available.map(task => [task.focus_key,task.title]);
  if (target && !available.some(t => t.focus_key === target.task_key))
    options.push([target.task_key,target.title]);
  const signature = JSON.stringify(options);
  if (ui.optionKey !== signature) {
    const choice = picker.value;
    picker.replaceChildren(new Option('General study',''), ...options.map(([key,title]) => new Option(title,key)));
    picker.value = options.some(([key]) => key === choice) ? choice : '';
    ui.optionKey = signature;
  }
  if (running) picker.value = target?.task_key || '';
  picker.disabled = length.disabled = running || ringing;
  if (running && length.valueAsNumber !== ui.minutes) length.value = ui.minutes;
  $('focus-start').disabled = !running && !ringing && !length.validity.valid;
  const fraction = running ? Math.min(1,remaining / (60*ui.data.focus_minutes)) : finished ? 0 : 1;
  $('focus-arc').setAttribute('stroke-dashoffset',String(100*(1-fraction)));
  $('clock').parentElement.classList.toggle('ticking',running);
  setText($('focus-phase'),ringing ? 'TIME’S UP' : running ? 'REMAINING' : finished ? 'COMPLETE' : 'READY');
  const finish = running ? new Date(ui.data.focus_end*1000) : new Date(Date.now()+ui.minutes*60000);
  setText($('focus-detail'),finished ? 'Session finished' : (running ? 'Ends at ' : 'Finish by ') +
    finish.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'}));
  $('focus-status').textContent = running && target ? 'Focusing on ' + target.title : ringing ? 'Focus alarm ringing'
    : running ? 'Focus session running' : finished ? 'Focus session complete' : 'Choose a study block';
  $('focus-start').textContent = ringing ? 'Stop alarm' : running ? 'End focus' : 'Start focus';
  all('[data-minutes]').forEach((button) => {
    button.disabled = running;
    button.setAttribute('aria-pressed',String(Number(button.dataset.minutes) === ui.minutes));
  });
}
function shortDuration(seconds) {
  if (seconds > 0 && seconds < 60) return '<1m';
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return minutes + 'm';
  return Math.floor(minutes / 60) + 'h' + (minutes % 60 ? ' ' + minutes % 60 + 'm' : '');
}
function renderStudy(progress = ui.data.study) {
  if (!progress) return;
  $('study-time').textContent = shortDuration(progress.seconds);
  $('study-sessions').textContent = progress.sessions;
  $('study-tasks').textContent = progress.study_tasks;
  const days = progress.daily;
  $('study-week').textContent = (progress.week === ui.data.study?.week ? 'This week · ' : '')
    + prettyDate(days[0].day) + ' – ' + prettyDate(days.at(-1).day);
  const max = Math.max(1800, ...days.map((item) => item.seconds));
  const weekday = new Intl.DateTimeFormat(undefined, {weekday:'short'});
  const columns = days.map((item) => {
    const day = new Date(item.day + 'T12:00:00');
    const label = weekday.format(day);
    const box = element('div', 'study-day');
    const bar = element('progress');
    bar.max = max;
    bar.value = item.seconds;
    bar.setAttribute('aria-label', label + ': ' + shortDuration(item.seconds));
    box.title = label + ': ' + shortDuration(item.seconds);
    box.append(bar, element('small', '', label));
    return box;
  });
  $('study-days').replaceChildren(...columns);
  renderHours(progress);
  const totals = new Map();
  for (const session of progress.recent) {
    if (!session.task_key) continue;
    const entry = totals.get(session.task_key) || {title:ui.data.tasks.find(t => t.focus_key === session.task_key)?.title || session.subject,seconds:0,count:0};
    entry.seconds += session.seconds;
    entry.count++;
    totals.set(session.task_key,entry);
  }
  const breakdown = [...totals.values()].sort((a,b) => b.seconds-a.seconds).map(entry => {
    const row = element('div','time-row');
    const bar = element('progress');
    bar.max = progress.seconds;
    bar.value = entry.seconds;
    bar.setAttribute('aria-label',entry.title + ' share of weekly study time');
    const seconds = entry.seconds%60;
    const duration = [entry.seconds>=60 ? shortDuration(entry.seconds) : '',seconds ? seconds+'s' : ''].filter(Boolean).join(' ');
    row.append(element('strong','',entry.title),element('span','',duration),bar,
      element('small','',entry.count + (entry.count===1?' session':' sessions')));
    return row;
  });
  $('task-totals').replaceChildren(...(breakdown.length ? breakdown :
    [element('p','routine-muted','Choose a task before starting focus. Its time will appear here when the session ends.')]));
  const rows = progress.recent.map((session) => {
    const row = element('div', 'row study-session');
    const caption = element('div', 'item');
    const day = session.day ? prettyDate(session.day)
      : new Date(session.ended_at * 1000).toLocaleDateString(undefined, {month:'short', day:'numeric'});
    caption.append(element('strong', '', session.subject), element('small', '', day));
    row.append(caption, element('span', 'tag', shortDuration(session.seconds)));
    return row;
  });
  $('study-history').replaceChildren(...(rows.length ? rows :
    [empty('No study time logged yet', 'Finish a focus session or log time you already studied.')]));
}
function setView(view) {
  if (view === 'tasks' && ui.view !== view) {
    ui.filter = 'daily';
    $('task-search').value = '';
  }
  ui.view = view;
  const focus = view === 'focus';
  $('board').classList.toggle('focus-view',focus);
  $('focus-log').hidden = !focus;
  (focus ? $('focus-log') : document.querySelector('.study-card')).append($('session-block'));
  $('hero').hidden = view !== 'overview';
  $('view-title').hidden = view === 'overview';
  $('view-title').textContent = focus ? 'Focus' : titles[view] || '';
  $('board').classList.toggle('single', view !== 'overview');
  $('task-filters').hidden = view !== 'tasks';
  all('nav [data-view]').forEach((button) => {
    if (button.dataset.view === view) button.setAttribute('aria-current','page');
    else button.removeAttribute('aria-current');
  });
  all('[data-panel]').forEach((panel) => {
    const progressView = view === 'focus' && ['progress','calendar'].includes(panel.dataset.panel);
    panel.hidden = ['gmail','rain','meditate','prayer','solver'].includes(panel.dataset.panel) ? panel.dataset.panel !== view :
      view !== 'overview' && panel.dataset.panel !== view && !progressView;
  });
  all('.card > [data-view]').forEach((button) => { button.hidden = view !== 'overview'; });
  showNotebookLauncher(view);
  renderRecords();
  renderRain();
  updateRoutines();
}
const fields = {
  task:[['title','Task','text',160,true], ['category','Category',['Study','General','College']],
    ['priority','Priority',['High','Normal','Low']], ['due','Due date','date']],
  study:[['subject','Subject','text',100], ['minutes','Minutes studied','number',720,true]],
  college:[['school','College or university','text',130,true], ['program','Program','text',140],
    ['stage','Stage',['Planning','Researching','Preparing','Submitted','Decided']],
    ['portal','Application portal','url',1500], ['due','Single deadline','date'],
    ['deadline_zone','Deadline time zone','text',64], ['deadline_source','Source for application dates','url',1500],
    ['deadline_note','Deadline note','text',280], ['notes','Requirements and notes','textarea',3000]]
};

function roundEditor(data, singleDeadline) {
  const fieldset = element('fieldset','round-editor');
  const legend = element('legend','','Application rounds');
  const rows = element('div','round-edit-rows');
  const add = element('button','button subtle','Add round');
  add.type = 'button';
  const sync = () => {
    singleDeadline.disabled = rows.children.length > 0;
    singleDeadline.closest('.field').hidden = singleDeadline.disabled;
    add.disabled = rows.children.length >= 12;
  };
  const insert = (round = {}) => {
    const row = element('div','round-edit-row');
    for (const [name,label,type,maxLength] of [['label','Round name','text',60],['date','Deadline','date'],['time','Cutoff time','time']]) {
      const wrapper = element('label','field',label);
      const input = element('input');
      input.type = type;
      input.dataset.roundField = name;
      input.required = name !== 'time';
      if (maxLength) input.maxLength = maxLength;
      input.value = round[name] || '';
      wrapper.append(input);
      row.append(wrapper);
    }
    const remove = element('button','button subtle icon-button','×');
    remove.type = 'button';
    remove.setAttribute('aria-label','Remove application round');
    remove.onclick = () => { row.remove(); sync(); };
    row.append(remove);
    rows.append(row);
    sync();
  };
  add.onclick = () => { insert(); rows.lastElementChild.querySelector('input').focus(); };
  fieldset.append(legend,rows,add);
  for (const round of data.rounds || []) insert(round);
  sync();
  return fieldset;
}
function showEditor(type, data = {}) {
  ui.editor = {type,record:data,id:data.id};
  $('editor-title').textContent = type === 'study' ? 'Log study session'
    : (data.id ? 'Edit ' : 'Add ') + (type === 'task' ? 'task' : 'application');
  $('delete-record').hidden = !data.id;
  flash('',false,$('editor-error'));
  const controls = fields[type].map(([name,label,kind,limit,required]) => {
    const wrapper = element('label','field' + (['title','school','notes','portal','deadline_source','deadline_note'].includes(name) ? ' wide' : ''),label);
    const input = element(Array.isArray(kind) ? 'select' : kind === 'textarea' ? 'textarea' : 'input');
    if (Array.isArray(kind)) kind.forEach((option) => input.append(element('option','',option)));
    else if (kind !== 'textarea') input.type = kind;
    if (kind === 'number') {
      input.min = 1;
      input.max = limit;
      input.step = 1;
    } else if (limit) input.maxLength = limit;
    input.name = name;
    input.required = Boolean(required);
    input.value = data[name] || ({category:'Study',priority:'Normal',stage:'Researching'}[name] || '');
    if (name === 'deadline_zone') input.placeholder = 'Example: UTC';
    if (name === 'due' && data.rounds?.length) input.value = '';
    wrapper.append(input);
    return wrapper;
  });
  if (type === 'college') {
    const deadline = controls.flatMap((wrapper) => [...wrapper.querySelectorAll('input[name=due]')])[0];
    controls.splice(controls.length - 1,0,roundEditor(data,deadline));
  }
  $('editor-fields').replaceChildren(...controls);
  $('editor').showModal();
  controls[0].querySelector('input').focus();
}
function renderGmail() {
  const gmail = ui.data.gmail;
  $('gmail-nav').hidden = !gmail;
  $('gmail-email').textContent = gmail?.email || 'Gmail account';
  $('gmail-status').textContent = gmail ? (gmail.connected ? 'Connected' : 'Ready to connect') : 'Gmail setup is unavailable';
  $('gmail-form').hidden = !gmail || gmail.connected;
  $('gmail-connected').hidden = !gmail?.connected;
  for (const link of all('.mail-links a')) {
    if (gmail?.connected) link.href = 'https://mail.google.com/mail/u/?authuser=' +
      encodeURIComponent(gmail.email) + '#search/' + encodeURIComponent(link.dataset.query);
    else link.removeAttribute('href');
  }
}
function reportPresence(visible = document.visibilityState === 'visible') {
  if (!ui.data.token) return;
  fetch('/api/presence', {
    method:'POST', keepalive:true, headers:{
      'Content-Type':'application/json', 'X-Jarvis-Token':ui.data.token
    },
    body:JSON.stringify({tab:presence.tab, visible, sequence:++presence.sequence})
  }).catch(() => {});
}
async function refresh() {
  try {
    const response = await fetch('/api/state',{cache:'no-store'});
    if (!response.ok) throw new Error('Dashboard is unavailable.');
    const data = await response.json();
    const first = !ui.data.token;
    if (first || data.focus_end !== ui.data.focus_end) {
      ui.minutes = data.focus_minutes;
      $('focus-length').value = ui.minutes;
      ui.chosenDuration = false;
    }
    const tasksChanged = first || JSON.stringify(data.tasks) !== JSON.stringify(ui.data.tasks);
    const collegesChanged = first || JSON.stringify(data.colleges) !== JSON.stringify(ui.data.colleges);
    if (!first && tasksChanged) {
      const previouslyOpen = new Set(ui.data.tasks.filter(task => !task.done).map(task => task.id));
      ui.newCompletions = new Set(data.tasks.filter(task => task.done && previouslyOpen.has(task.id)).map(task => task.id));
    }
    const studyChanged = first || JSON.stringify([data.study,data.study_revision]) !==
      JSON.stringify([ui.data.study,ui.data.study_revision]);
    const reconnected = data.token !== ui.data.token;
    ui.data = {...data,rain:ui.data.rain};
    rememberPlaylist(data.rain);
    ui.offline = false;
    if (reconnected) { voiceFallback = false; reportPresence(); }
    if (tasksChanged || collegesChanged) renderRecords(tasksChanged,collegesChanged);
    if (studyChanged || tasksChanged) updateStudyHistory();
    renderGmail();
  } catch { ui.offline = true; }
  renderStatus();
  renderClock();
  renderRain();
  updateRoutines();
  updateNotebookControls();
  syncWorkspaceVideo();
}
async function send(payload) {
  if (!ui.data.token) throw new Error('The local dashboard is connecting. Try again in a moment.');
  const response = await fetch('/api/action',{method:'POST',headers:{
    'Content-Type':'application/json','X-Jarvis-Token':ui.data.token
  },body:JSON.stringify(payload)});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'The action did not finish.');
  await refresh();
  return result;
}
async function perform(payload) {
  if (ui.busy) return;
  ui.busy = true;
  try {
    const result = await send(payload);
    if (result.editor === 'task') {
      showEditor('task',result.record || {category:result.category});
      flash('');
    } else if (result.remove_task) {
      await removeRecord('task',result.remove_task);
    } else {
      if (result.view) setView(result.view);
      if (payload.action !== 'task_toggle') flash(result.message);
    }
  }
  catch (error) { flash(error.message,true); }
  finally { ui.busy = false; }
}
const rainUi = {sampleAt:0, tracksKey:'', busy:false, picking:false, scrubbing:false, polling:false, lastVideoSeek:0};

function rememberPlaylist(state) {
  if (!state || (ui.data.rain?.sampled_at ?? -1) > (state.sampled_at ?? -1)) return;
  ui.data.rain = state;
  rainUi.sampleAt = performance.now();
}

async function pollPlaylist() {
  if (rainUi.polling || document.hidden) return;
  rainUi.polling = true;
  try {
    const response = await fetch('/api/playlist',{cache:'no-store'});
    if (!response.ok) return;
    rememberPlaylist(await response.json());
    renderRain();
    syncWorkspaceVideo();
  } catch {
    // The regular dashboard refresh handles connection status.
  } finally {
    rainUi.polling = false;
  }
}

const workspaceVideo = $('workspace-video');

function showWorkspaceVideo(show) {
  workspaceVideo.hidden = !show;
  document.body.classList.toggle('video-background',show);
}

function syncWorkspaceVideo() {
  const playlist = ui.data.rain;
  const track = playlist?.tracks.find((item) => item.id === playlist.selected);
  const current = workspaceVideo.dataset.track;
  if (ui.offline || document.hidden || ui.data.routines?.meditation.active || track?.kind !== 'video' || !playlist.playing) {
    showWorkspaceVideo(false);
    if (!workspaceVideo.paused) workspaceVideo.pause();
    if (current && (current !== track?.id || !playlist?.position || workspaceVideo.ended)) {
      delete workspaceVideo.dataset.track;
      delete workspaceVideo.dataset.revision;
      workspaceVideo.removeAttribute('src');
      workspaceVideo.load();
    }
    return;
  }
  if (current !== track.id) {
    showWorkspaceVideo(false);
    delete workspaceVideo.dataset.revision;
    workspaceVideo.dataset.track = track.id;
    workspaceVideo.preload = 'metadata';
    workspaceVideo.src = '/media/playlist?' + new URLSearchParams({track:track.id});
  }
  if (playlist.buffering) {
    if (!workspaceVideo.paused) workspaceVideo.pause();
    return;
  }
  if (workspaceVideo.paused && !workspaceVideo.ended && !workspaceVideo.error) {
    workspaceVideo.play().catch((error) => {
      if (error.name !== 'AbortError') {
        showWorkspaceVideo(false);
        flash('Could not show the background video in this browser.',true,$('rain-feedback'));
      }
    });
  }
  if (!workspaceVideo.readyState || workspaceVideo.error) return;

  const now = performance.now();
  const elapsed = Math.min(1.5,(now-rainUi.sampleAt)/1000);
  const lastFrame = Math.min(track.duration,workspaceVideo.duration) - 0.06;
  const target = Math.max(0,Math.min(lastFrame,playlist.position + elapsed - (playlist.output_latency || 0)));
  const revision = String(playlist.revision);
  const gap = Math.abs(workspaceVideo.currentTime-target);
  const newPosition = workspaceVideo.dataset.revision !== revision;
  if (!workspaceVideo.seeking && (newPosition || gap > 0.85 && now-rainUi.lastVideoSeek > 1000)) {
    workspaceVideo.dataset.revision = revision;
    if (gap > 0.12) {
      workspaceVideo.currentTime = target;
      rainUi.lastVideoSeek = now;
    }
  }
  showWorkspaceVideo(workspaceVideo.readyState >= 2 &&
    !workspaceVideo.paused && !workspaceVideo.ended &&
    (!workspaceVideo.seeking || !workspaceVideo.hidden));
}

for (const name of ['loadedmetadata','loadeddata','playing','seeked','ended']) {
  workspaceVideo.addEventListener(name,syncWorkspaceVideo);
}
workspaceVideo.addEventListener('error',() => {
  showWorkspaceVideo(false);
  if (workspaceVideo.dataset.track) {
    flash('Could not show the background video in this browser.',true,$('rain-feedback'));
  }
});

function rainTime(seconds) {
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total/3600);
  const minutes = Math.floor(total/60) % 60;
  const remainder = String(total % 60).padStart(2,'0');
  return hours ? hours + ':' + String(minutes).padStart(2,'0') + ':' + remainder : minutes + ':' + remainder;
}

function renderRainTimeline() {
  if (ui.view !== 'rain') return;
  const rain = ui.data.rain;
  const track = rain?.tracks.find((item) => item.id === rain.selected);
  const seek = $('rain-seek');
  const duration = track?.duration || 0;
  const extra = rain?.playing && !rain.buffering && !ui.offline ? Math.min(1.5,(performance.now()-rainUi.sampleAt)/1000) : 0;
  seek.max = String(duration || 1);
  if (!rainUi.scrubbing) seek.value = String(Math.min(duration, (rain?.position || 0) + extra));
  $('rain-elapsed').textContent = rainTime(Number(seek.value));
  $('rain-total').textContent = rainTime(duration);
  seek.setAttribute('aria-valuetext', rainTime(Number(seek.value)));
}

function renderRain() {
  const rain = ui.data.rain;
  const tracks = rain?.tracks || [];
  const selected = tracks.find((track) => track.id === rain.selected);
  const playing = Boolean(rain?.playing);
  const waitingForAudio = Boolean(rain?.paused_for_audio);
  const wantsPlayback = playing || waitingForAudio;
  const disabled = !selected || ui.offline || rainUi.busy;
  const trackKey = JSON.stringify(tracks);
  if (trackKey !== rainUi.tracksKey) {
    rainUi.tracksKey = trackKey;
    $('rain-list').replaceChildren(...tracks.map((track) => {
      const item = element('li');
      const button = element('button','rain-track');
      const symbol = element('span','','▶');
      symbol.setAttribute('aria-hidden','true');
      button.type = 'button';
      button.dataset.track = track.id;
      const duration = (track.kind === 'video' ? 'Video · ' : '') + rainTime(track.duration);
      button.append(symbol, element('span','',track.title), element('span','rain-track-duration',duration));
      button.onclick = () => {
        const state = ui.data.rain;
        return rainAction(state.selected === track.id && (state.playing || state.paused_for_audio) ? 'pause' : 'play',{track:track.id});
      };
      item.append(button);
      return item;
    }));
  }
  const search = $('track-search').value.trim().toLowerCase();
  let count = 0, seconds = 0;
  document.querySelector('.rain-card').classList.toggle('playing',playing && !rain?.buffering);
  for (const id of ['track-prev','track-next']) $(id).disabled = disabled || tracks.length < 2;
  for (const [index,row] of all('.rain-track').entries()) {
    const track = tracks[index];
    row.parentElement.hidden = !(track.title+' '+track.kind).toLowerCase().includes(search);
    if (!row.parentElement.hidden) { count++; seconds += track.duration || 0; }
    const current = row.dataset.track === rain?.selected;
    row.setAttribute('aria-current', String(current));
    row.firstElementChild.textContent = current && wantsPlayback ? 'Ⅱ' : '▶';
    row.disabled = disabled;
  }
  setText($('library-size'),count ? count + (count === 1 ? ' track' : ' tracks') + ' · ' + rainTime(seconds) : search ? 'No matches' : 'Add audio or video to begin');
  $('rain-current').textContent = selected?.title || 'Local playlist';
  const status = ui.offline ? 'Jarvis disconnected' : !rain?.ready ? 'Loading playlist'
    : !selected ? 'No tracks in the local playlist'
    : rain.error || (waitingForAudio ? 'Paused while other audio plays' : rain.buffering ? 'Buffering'
      : playing ? 'Playing' : rain.position > 0 ? 'Paused' : 'Ready');
  if ($('rain-status').textContent !== status) $('rain-status').textContent = status;
  $('playlist-add').disabled = !rain?.ready || ui.offline || rainUi.picking;
  $('rain-play').disabled = disabled;
  $('playlist-stop').disabled = disabled || (!wantsPlayback && !(rain?.position > 0));
  $('rain-seek').disabled = disabled;
  $('rain-volume').disabled = disabled;
  $('rain-play-label').textContent = waitingForAudio ? 'Stay paused' : playing ? 'Pause' : 'Play';
  $('rain-play-symbol').textContent = wantsPlayback ? 'Ⅱ' : '▶';
  if (document.activeElement !== $('rain-volume')) $('rain-volume').value = rain?.volume ?? 35;
  renderRainTimeline();
}

async function rainAction(command, details = {}) {
  if (rainUi.busy) return;
  rainUi.busy = true;
  renderRain();
  try {
    await send({action:'rain',command,...details});
    flash('',false,$('rain-feedback'));
  } catch (error) {
    flash(error.message,true,$('rain-feedback'));
  } finally {
    rainUi.busy = false;
    rainUi.scrubbing = false;
    renderRain();
  }
}

$('rain-play').onclick = () => rainAction(ui.data.rain?.playing || ui.data.rain?.paused_for_audio ? 'pause' : 'play');
$('playlist-add').onclick = async () => {
  rainUi.picking = true;
  const feedback = $('rain-feedback');
  renderRain();
  flash('Choose audio or video in the Windows file picker.',false,feedback);
  try {
    const result = await send({action:'playlist_add'});
    flash(result.message,false,feedback);
  } catch (error) {
    flash(error.message,true,feedback);
  } finally {
    rainUi.picking = false;
    renderRain();
  }
};
$('playlist-stop').onclick = () => rainAction('stop');
$('rain-seek').oninput = () => {
  rainUi.scrubbing = true;
  renderRainTimeline();
};
$('rain-seek').onchange = (event) => rainAction('seek',{position:Number(event.target.value)});
$('rain-volume').onchange = (event) => rainAction('volume',{volume:Number(event.target.value)});

async function manageGmail(payload, button) {
  button.disabled = true;
  const feedback = $('gmail-feedback');
  flash(payload.action === 'gmail_connect' ? 'Connecting to Gmail…' : 'Disconnecting…', false, feedback);
  try {
    const result = await send(payload);
    flash(result.message, false, feedback);
  } catch (error) {
    flash(error.message, true, feedback);
  } finally {
    button.disabled = false;
  }
}
$('gmail-form').onsubmit = (event) => {
  event.preventDefault();
  const input = $('gmail-password');
  const password = input.value;
  input.value = '';
  manageGmail({action:'gmail_connect', email:$('gmail-address').value, app_password:password}, $('gmail-connect'));
};
$('gmail-disconnect').onclick = () => manageGmail({action:'gmail_disconnect'}, $('gmail-disconnect'));
all('[data-view]').forEach((button) => button.onclick = () => setView(button.dataset.view));
all('[data-add]').forEach((button) => button.onclick = () => showEditor(button.dataset.add));
all('[data-dismiss]').forEach((button) => button.onclick = () => $('editor').close());
all('[data-command]').forEach((button) => button.onclick = () => perform({action:'command',command:button.dataset.command}));
all('[data-minutes]').forEach((button) => button.onclick = () => { ui.minutes = Number(button.dataset.minutes); $('focus-length').value = ui.minutes; ui.chosenDuration = true; renderClock(); });
all('[data-filter]').forEach((button) => button.onclick = () => {
  ui.filter = button.dataset.filter;
  renderRecords();
});
$('task-search').oninput = () => renderRecords(true,false);
$('school-search').oninput = $('school-scope').onchange = () => renderRecords(false,true);
$('track-search').oninput = renderRain;
for (const [id,delta] of [['track-prev',-1],['track-next',1]]) {
  $(id).onclick = () => {
    const {tracks,selected} = ui.data.rain;
    const index = tracks.findIndex(track => track.id === selected);
    const next = tracks[(index + delta + tracks.length) % tracks.length];
    if (next) rainAction('play',{track:next.id});
  };
}
$('command-form').onsubmit = (event) => {
  event.preventDefault();
  const command = $('command-input').value.trim();
  if (command) perform({action:'command',command});
};
$('focus-length').oninput = () => {
  const length = $('focus-length');
  if (length.validity.valid) {
    ui.minutes = length.valueAsNumber;
    ui.chosenDuration = true;
  }
  renderClock();
};
$('focus-start').onclick = () => {
  const deadline = ui.data.focus_alarm_end;
  return perform(deadline ? {action:'focus_alarm_dismiss',deadline}
    : {action:'focus',task_key:$('focus-task').value || null,minutes:ui.data.focus_end > Date.now()/1000 ? 0 : ui.minutes});
};
$('voice-toggle').onclick = () => perform({action:'toggle_voice'});
$('editor-form').onsubmit = async (event) => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    const data = Object.fromEntries(new FormData(event.currentTarget));
    if (ui.editor.type === 'college') {
      data.rounds = all('#editor .round-edit-row').map((row) => Object.fromEntries(
        [...row.querySelectorAll('[data-round-field]')].map((input) => [input.dataset.roundField,input.value])
      ));
      if (!data.due) data.due = '';
    }
    const payload = ui.editor.type === 'study'
      ? {action:'study_log', subject:data.subject, minutes:Number(data.minutes)}
      : {action:ui.editor.type + '_save', id:ui.editor.id, ...data};
    const result = await send(payload);
    $('editor').close();
    flash(result.message);
  } catch (error) { flash(error.message,true,$('editor-error')); }
  finally { button.disabled = false; }
};
async function removeRecord(type, record, fromEditor = false) {
  const name = type === 'task' ? record.title : record.school;
  if (!window.confirm('Remove “' + name + '”?')) return;
  try {
    const payload = {action:type + '_delete',id:record.id};
    if (type === 'task') payload.title = record.title;
    await send(payload);
    if (fromEditor) $('editor').close();
    flash('Removed.');
  } catch (error) {
    flash(error.message,true,fromEditor ? $('editor-error') : $('feedback'));
  }
}
$('delete-record').onclick = () => removeRecord(ui.editor.type,ui.editor.record,true);
document.addEventListener('keydown',(event) => {
  if (event.key === '/' && !$('editor').open && !$('notebook').open && !['INPUT','TEXTAREA','SELECT'].includes(event.target.tagName)) {
    event.preventDefault();
    $('command-input').focus();
  }
});
renderLocalClock();
const initialView = window.location.hash.slice(1);
setView(['gmail','rain','focus','meditate','prayer','solver','tasks','colleges'].includes(initialView) ? initialView : 'overview');
bindSolver();
bindStudyHistory();
bindDailyRoutines();
bindNotebook();
document.addEventListener('visibilitychange', () => {
  reportPresence();
  syncWorkspaceVideo();
  pollPlaylist();
});

window.addEventListener('pageshow', () => reportPresence());
window.addEventListener('pagehide', () => reportPresence(false));
refresh();
setInterval(() => { if (document.visibilityState === 'visible') reportPresence(true); },2000);
// Older running services serve the new dashboard before they restart.
let voiceFallback = false, pollingVoice = false, nextVoiceCheck = 0;
async function pollVoice() {
  if (document.hidden || ui.view !== 'overview' || pollingVoice || ui.offline ||
      performance.now() < nextVoiceCheck) return;
  pollingVoice = true;
  try {
    const response = await fetch(voiceFallback ? '/api/state' : '/api/voice',{cache:'no-store'});
    if (response.status === 404) {
      voiceFallback = true;
      return;
    }
    if (!response.ok) return;
    const {voice} = await response.json();
    if (voice !== ui.data.voice && typeof voice === 'string') {
      ui.data.voice = voice;
      renderStatus();
    }
  } catch {
    // The full workspace refresh handles disconnections.
  } finally {
    pollingVoice = false;
    if (voiceFallback) nextVoiceCheck = performance.now()+750;
  }
}
setInterval(pollVoice,350);
setInterval(() => { if (!ui.busy) refresh(); },3000);
setInterval(renderClock,450);
setInterval(renderRoutineClock,450);
setInterval(renderRainTimeline,450);
setInterval(pollPlaylist,550);
setInterval(renderLocalClock,250);
setInterval(renderApplicationClocks,1000);
