'use strict';

const routinesUi = {meditationId:null, today:null, day:null, archive:null, dayRequest:0, dayKey:'', alertKey:'', busy:false};
const meditationGuidance = [
  'Let your next breath arrive on its own.',
  'Notice where you feel the breath most clearly. Stay there for a moment.',
  'A thought can pass through without needing an answer.',
  'Unclench your jaw. Let your shoulders settle.',
  'If your mind wanders, the next breath is a place to begin again.',
  'There’s nowhere else you need to be for this breath.'
];
const prayerVerses = [
  ['94:5', 'فَإِنَّ مَعَ الْعُسْرِ يُسْرًا', 'Surely with hardship comes ease.'],
  ['13:28', 'أَلَا بِذِكْرِ اللَّهِ تَطْمَئِنُّ الْقُلُوبُ', 'In the remembrance of Allah, hearts find comfort.'],
  ['2:153', 'إِنَّ اللَّهَ مَعَ الصَّابِرِينَ', 'Indeed, Allah is with the patient.']
];

function routineButton(label, onClick) {
  const button = element('button','button subtle',label);
  button.type = 'button';
  button.onclick = onClick;
  return button;
}

async function routineAction(payload, feedbackId) {
  if (routinesUi.busy) return;
  routinesUi.busy = true;
  updateRoutines();
  const feedback = $(feedbackId);
  try {
    const result = await send(payload);
    if ((payload.action === 'prayer_log' && routinesUi.day === payload.day) ||
        (payload.action === 'prayer_settings' && payload.enabled && routinesUi.day)) {
      await loadPrayerDay(routinesUi.day);
    }
    const resultTarget = payload.action === 'meditation_stop' && !$('meditation-session').open
      ? $(ui.view === 'meditate' ? 'meditation-feedback' : 'feedback') : feedback;
    flash(result.message,false,resultTarget);
  } catch (error) {
    flash(error.message,true,feedback);
  } finally {
    routinesUi.busy = false;
    updateRoutines();
  }
}

function routineDateShift(day, amount) {
  const shifted = new Date(day + 'T12:00:00Z');
  shifted.setUTCDate(shifted.getUTCDate() + amount);
  return shifted.toISOString().slice(0,10);
}

async function loadPrayerDay(day) {
  const prayer = ui.data.routines?.prayer;
  if (!prayer?.enabled || !day || day > prayer.today) return;
  const request = ++routinesUi.dayRequest;
  routinesUi.day = day;
  routinesUi.archive = null;
  if (day === prayer.today) {
    updateRoutines();
    return;
  }
  renderPrayerDay(prayer);
  try {
    const response = await fetch('/api/prayer?' + new URLSearchParams({day}),{cache:'no-store'});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Could not get the prayer log.');
    if (request === routinesUi.dayRequest && ui.data.routines?.prayer.enabled) {
      routinesUi.archive = data;
      renderPrayerDay(ui.data.routines.prayer);
    }
  } catch (error) {
    if (request === routinesUi.dayRequest) flash(error.message,true,$('prayer-feedback'));
  }
}

function prayerTime(timestamp, zone) {
  return new Intl.DateTimeFormat(undefined,{hour:'numeric',minute:'2-digit',timeZone:zone})
    .format(new Date(timestamp * 1000));
}

function renderPrayerDay(prayer) {
  const day = routinesUi.day === prayer.today ? prayer.day : routinesUi.archive;
  $('prayer-date').max = prayer.today;
  if (document.activeElement !== $('prayer-date')) $('prayer-date').value = routinesUi.day;
  $('prayer-next').disabled = routinesUi.day >= prayer.today;
  const logged = day?.prayers.filter(item => item.status === 'prayed' || item.status === 'later').length;
  setText($('prayer-total'),day ? logged + ' of ' + day.prayers.length + ' prayed · ' +
    day.prayers.filter(item => item.due && (!item.status || item.status === 'unlogged')).length + ' awaiting a log' : '');
  $('prayer-today').disabled = routinesUi.day === prayer.today;
  const key = JSON.stringify([day,prayer.zone]);
  if (key !== routinesUi.dayKey) {
    routinesUi.dayKey = key;
    const records = day?.prayers.map((item) => {
      const row = element('li','prayer-row');
      row.classList.toggle('logged',item.status === 'prayed' || item.status === 'later');
      const timing = element('time','prayer-time',prayerTime(item.at,prayer.zone));
      const status = document.createElement('select');
      status.setAttribute('aria-label', item.name + ' status');
      const choices = [['unlogged',item.due ? 'Unlogged' : 'Upcoming'],['prayed','Prayed on time'],
        ['later','Prayed later'],['missed','Didn’t pray']];
      for (const [value,label] of choices) status.add(new Option(label,value));
      status.value = item.status || 'unlogged';
      status.disabled = !item.due;
      status.onchange = async () => {
        const value = status.value;
        status.value = item.status || 'unlogged';
        await routineAction({action:'prayer_log',day:day.date,prayer:item.name,status:value},'prayer-feedback');
      };
      row.append(element('strong','',item.name),timing,status);
      return row;
    });
    $('prayer-list').replaceChildren(...(records || [element('li','routine-muted','Loading prayers…')]));
  }
  for (const row of $('prayer-list').querySelectorAll('select')) {
    row.disabled = routinesUi.busy || row.options[0].text === 'Upcoming';
  }
}

function renderPrayerAlert(prayer) {
  const now = Date.now()/1000;
  const upcoming = prayer?.enabled && prayer.next && prayer.next.at - now <= 1200 && prayer.next.at > now ? prayer.next : null;
  const notice = prayer?.notice;
  const audio = prayer?.audio;
  const listening = ui.data.voice === 'listening for Hey Jarvis';
  const key = JSON.stringify([notice,audio,upcoming,routinesUi.busy,listening]);
  if (key === routinesUi.alertKey) return;
  routinesUi.alertKey = key;
  $('prayer-alert').hidden = !prayer?.enabled || !(notice || audio || upcoming);
  if ($('prayer-alert').hidden) return;
  const buttons = [];
  const log = () => { setView('prayer'); loadPrayerDay(notice?.day || prayer.today); };
  const voiceHint = listening ? 'Say “Stop” to silence the adhan.' : 'The adhan is playing.';
  if (audio) buttons.push(routineButton('Stop adhan',() => routineAction({action:'adhan_stop'},'feedback')));
  if (notice) {
    $('prayer-alert-title').textContent = notice.prayer + ' prayer';
    $('prayer-alert-detail').textContent = audio ? voiceHint : 'Log your prayer when you’re ready.';
    if (!audio) {
      for (const [label,status] of [['Prayed','prayed'],['Didn’t pray','missed']]) {
        buttons.push(routineButton(label,() => routineAction({action:'prayer_log',day:notice.day,
          prayer:notice.prayer,status},'feedback')));
      }
    }
    buttons.push(routineButton('Open prayer log',log));
  } else if (audio) {
    $('prayer-alert-title').textContent = 'Adhan preview';
    $('prayer-alert-detail').textContent = voiceHint;
  } else {
    $('prayer-alert-title').textContent = upcoming.name + ' is coming up';
    $('prayer-alert-detail').textContent = 'Prayer at ' + prayerTime(upcoming.at,prayer.zone) + '.';
    buttons.push(routineButton('Open prayer log',log));
  }
  for (const button of buttons) button.disabled = routinesUi.busy;
  $('prayer-alert-actions').replaceChildren(...buttons);
}

function renderRoutineClock() {
  const data = ui.data.routines;
  if (!data) return;
  const active = data.meditation.active;
  if (active && $('meditation-session').open) {
    const seconds = Math.max(0,Math.ceil(active.ends_at - Date.now()/1000));
    const mins = String(Math.floor(seconds/60)).padStart(2,'0');
    const rest = String(seconds%60).padStart(2,'0');
    setText($('meditation-clock'),mins + ':' + rest);
    const turn = Math.floor(Math.max(0,Date.now()/1000-active.started_at)/35);
    setText($('meditation-guidance'),meditationGuidance[turn % meditationGuidance.length]);
  }
  if (data.prayer.enabled) {
    const remaining = Math.max(0,Math.ceil(data.prayer.next.at - Date.now()/1000));
    setText($('prayer-countdown'),[Math.floor(remaining/3600),Math.floor(remaining/60)%60,remaining%60]
      .map(n => String(n).padStart(2,'0')).join(':'));
    renderPrayerAlert(data.prayer);
  }
  if (ui.view === 'meditate') previewMeditation();
}

function previewMeditation() {
  const field = $('meditation-minutes');
  const finish = new Date(Date.now() + field.valueAsNumber*60000);
  setText($('meditation-finish'),field.validity.valid ? 'Finish at ' +
    finish.toLocaleTimeString([], {hour:'numeric',minute:'2-digit'}) : 'Choose 1 to 120 minutes');
}

function updateRoutines() {
  const data = ui.data.routines;
  const disabled = !data || ui.offline || routinesUi.busy;
  $('meditation-start').disabled = disabled || Boolean(data?.meditation.active);
  $('prayer-enabled').disabled = disabled;
  if (!data) return;

  const {meditation,prayer} = data;
  const modal = $('meditation-session');
  $('meditation-stop').disabled = disabled;
  $('meditation-stop-adhan').hidden = !prayer.audio;
  $('meditation-stop-adhan').disabled = disabled;
  if (meditation.active) {
    if (routinesUi.meditationId !== meditation.active.id) flash('',false,$('meditation-session-feedback'));
    routinesUi.meditationId = meditation.active.id;
    if (!modal.open) modal.showModal();
  } else if (modal.open) {
    modal.close();
    if (meditation.last?.id === routinesUi.meditationId && meditation.last.status === 'completed') {
      flash('Meditation complete. Today counts toward your streak.',false,
        ui.view === 'meditate' ? $('meditation-feedback') : $('feedback'));
    }
    routinesUi.meditationId = null;
  }
  setText($('meditation-streak'),meditation.streak.current);
  setText($('meditation-longest'),meditation.streak.longest);
  setText($('meditation-days'),meditation.days);
  setText($('meditation-today'),meditation.streak.studied_today ? 'You meditated today.' : 'Finish a session to count today toward your streak.');

  const last = meditation.last;
  setText($('meditation-last'),last && last.status !== 'running' ?
    'Last session · ' + new Date(last.started_at*1000).toLocaleDateString([], {month:'short',day:'numeric'})
    + (last.status === 'completed' ? ' · ' + Math.round((last.ends_at-last.started_at)/60) + ' min' : ' · stopped early') : '');
  $('prayer-enabled').checked = prayer.enabled;
  $('prayer-content').hidden = !prayer.enabled;
  if (prayer.enabled) {
    const city = $('prayer-city');
    if (!city.options.length) city.replaceChildren(...prayer.cities.map(name => new Option(name,name)));
    if (document.activeElement !== city) city.value = prayer.city;
    city.disabled = disabled;
    $('adhan-preview').disabled = disabled;
    setText($('adhan-preview'),prayer.audio ? 'Stop adhan' : 'Preview adhan');
    if (!routinesUi.day || routinesUi.day > prayer.today || routinesUi.day === routinesUi.today) routinesUi.day = prayer.today;
    routinesUi.today = prayer.today;
    renderPrayerDay(prayer);
    for (const [status,id] of [['prayed','prayed-count'],['later','later-count'],['missed','missed-count']]) {
      setText($(id),prayer.counts[status] || 0);
    }
    setText($('next-prayer-name'),prayer.next.name);
    setText($('next-prayer-time'),prayerTime(prayer.next.at,prayer.zone) + (prayer.next.at > prayer.day.prayers.at(-1).at ? ' tomorrow' : ''));
    const verse = prayerVerses[Math.floor(Date.parse(prayer.today)/86400000) % prayerVerses.length];
    setText($('prayer-verse'),verse[1]);
    setText($('prayer-translation'),verse[2]);
    setText($('prayer-verse-link'),'Qur’an ' + verse[0]);
    $('prayer-verse-link').href = 'https://quran.com/' + verse[0].replace(':','/');
  } else {
    routinesUi.day = null;
    routinesUi.archive = null;
    renderPrayerAlert(prayer);
  }
  renderRoutineClock();
}

function bindDailyRoutines() {
  const durations = all('[data-meditation-minutes]');
  function indicateDuration() {
    previewMeditation();
    for (const button of durations) {
      button.setAttribute('aria-pressed',String(button.dataset.meditationMinutes === $('meditation-minutes').value));
    }
  }
  for (const button of durations) button.onclick = () => {
    $('meditation-minutes').value = button.dataset.meditationMinutes;
    indicateDuration();
  };
  $('meditation-minutes').oninput = indicateDuration;
  $('meditation-form').onsubmit = (event) => {
    event.preventDefault();
    routineAction({action:'meditation_start',minutes:Number($('meditation-minutes').value)},'meditation-feedback');
  };
  const stopMeditation = () => routineAction({action:'meditation_stop',session:routinesUi.meditationId},'meditation-session-feedback');
  $('meditation-stop').onclick = stopMeditation;
  $('meditation-session').oncancel = (event) => { event.preventDefault(); stopMeditation(); };
  $('meditation-stop-adhan').onclick = () => routineAction({action:'adhan_stop'},'meditation-session-feedback');
  $('prayer-enabled').onchange = (event) => routineAction({action:'prayer_settings',enabled:event.target.checked,
    city:ui.data.routines.prayer.city},'prayer-feedback');
  $('prayer-city').onchange = (event) => routineAction({action:'prayer_settings',enabled:true,
    city:event.target.value},'prayer-feedback');
  $('adhan-preview').onclick = () => routineAction({action:ui.data.routines.prayer.audio ? 'adhan_stop' : 'adhan_preview'},'prayer-feedback');
  $('prayer-today').onclick = () => loadPrayerDay(ui.data.routines.prayer.today);
  $('prayer-date').onchange = (event) => loadPrayerDay(event.target.value);
  $('prayer-previous').onclick = () => loadPrayerDay(routineDateShift(routinesUi.day,-1));
  $('prayer-next').onclick = () => loadPrayerDay(routineDateShift(routinesUi.day,1));
}
