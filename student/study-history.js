'use strict';

const studyArchive = {data:null, week:null, year:null, request:0, calendarKey:'', reminderKey:''};
const studyDate = (day) => new Date(day + 'T12:00:00Z');
const studyDateKey = (day) => day.toISOString().slice(0,10);
const daysInWeek = ['M','T','W','T','F','S','S'];
const studyDateLabel = new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeZone:'UTC'});
const monthName = new Intl.DateTimeFormat(undefined,{month:'short',timeZone:'UTC'});

function shiftStudyDay(day, amount) {
  const date = studyDate(day);
  date.setUTCDate(date.getUTCDate() + amount);
  return studyDateKey(date);
}

function selectStudyDay(day) {
  const offset = (studyDate(day).getUTCDay() + 6) % 7;
  studyArchive.week = shiftStudyDay(day,-offset);
  $('study-calendar-day').textContent = studyDateLabel.format(studyDate(day)) +
    ' · ' + shortDuration(studyArchive.data.days[day] || 0);
  loadStudyArchive();
}

function renderStudyCalendar(archive) {
  const key = JSON.stringify([archive.year,archive.today,archive.days]);
  if (studyArchive.calendarKey !== key) {
    studyArchive.calendarKey = key;
    const months = [];
    const focusDay = archive.today.startsWith(String(archive.year)) ? archive.today : archive.year + '-01-01';
    for (let month = 0; month < 12; month++) {
      const first = new Date(Date.UTC(archive.year,month,1,12));
      const cells = element('div','calendar-month-grid');
      const card = element('section','calendar-month');
      card.append(element('h3','',monthName.format(first)),cells);
      for (const label of daysInWeek) cells.append(element('span','calendar-weekday',label));
      for (let i = 0; i < (first.getUTCDay()+6)%7; i++) cells.append(element('span'));
      for (let date = new Date(first); date.getUTCMonth() === month; date.setUTCDate(date.getUTCDate()+1)) {
        const day = studyDateKey(date);
        const seconds = archive.days[day] || 0;
        const box = element('button','study-box',String(date.getUTCDate()));
        box.type = 'button';
        box.disabled = day > archive.today;
        box.dataset.studyDay = day;
        box.dataset.level = seconds >= 3600 ? 3 : seconds >= 1800 ? 2 : seconds > 0 ? 1 : 0;
        box.tabIndex = day === focusDay ? 0 : -1;
        if (day === archive.today) box.classList.add('today');
        box.title = studyDateLabel.format(date) + ' · ' + shortDuration(seconds);
        box.setAttribute('aria-label',box.title);
        box.onclick = () => selectStudyDay(day);
        cells.append(box);
      }
      months.push(card);
    }
    $('study-calendar').replaceChildren(...months);
  }
  const nextWeek = shiftStudyDay(archive.weekly.week,7);
  for (const box of all('.study-box')) {
    box.classList.toggle('in-week', box.dataset.studyDay >= archive.weekly.week && box.dataset.studyDay < nextWeek);
  }
  const count = Object.keys(archive.days).length;
  $('study-year-total').textContent = count + (count === 1 ? ' day studied in ' : ' days studied in ') + archive.year;
  const yearSelect = $('study-year');
  if ([...yearSelect.options].map((entry) => Number(entry.value)).join() !== archive.years.join()) {
    yearSelect.replaceChildren(...archive.years.map((year) => new Option(String(year),String(year))));
  }
  yearSelect.value = archive.year;
  yearSelect.disabled = false;
}

function renderStudyArchive(archive) {
  renderStudy(archive.weekly);
  renderStudyCalendar(archive);
  const sameWeek = archive.weekly.week === archive.current_week;
  $('study-week-prev').disabled = false;
  $('study-week-current').disabled = sameWeek;
  $('study-week-next').disabled = sameWeek;
  $('study-streak-current').textContent = archive.streak.current;
  $('study-streak-longest').textContent = archive.streak.longest;
  $('study-streak-status').textContent = archive.streak.studied_today ? "Today's study time is logged."
    : archive.streak.current ? 'Log study time today to extend your streak.' : 'Log study time to start a streak.';
  const key = JSON.stringify(archive.reminder);
  if (key !== studyArchive.reminderKey) {
    studyArchive.reminderKey = key;
    $('study-reminder-enabled').checked = archive.reminder.enabled;
    $('study-reminder-time').value = archive.reminder.time;
  }
  $('study-reminder-save').disabled = false;
}

async function loadStudyArchive() {
  const id = ++studyArchive.request;
  const query = new URLSearchParams();
  if (studyArchive.year) query.set('year',studyArchive.year);
  if (studyArchive.week) query.set('week',studyArchive.week);
  try {
    const response = await fetch('/api/study?' + query,{cache:'no-store'});
    const archive = await response.json();
    if (id !== studyArchive.request) return;
    if (!response.ok) throw new Error(archive.error || 'Could not load study history.');
    studyArchive.data = archive;
    renderStudyArchive(archive);
  } catch (error) {
    if (id === studyArchive.request) flash(error.message,true,$('study-archive-feedback'));
  }
}

function updateStudyHistory() {
  if (!studyArchive.week) renderStudy();
  loadStudyArchive();
}

function bindStudyHistory() {
  $('study-week-prev').onclick = () => {
    studyArchive.week = shiftStudyDay(studyArchive.data.weekly.week,-7);
    loadStudyArchive();
  };
  $('study-week-current').onclick = () => {
    studyArchive.week = null;
    renderStudy();
    loadStudyArchive();
  };
  $('study-week-next').onclick = () => {
    const next = shiftStudyDay(studyArchive.data.weekly.week,7);
    studyArchive.week = next < studyArchive.data.current_week ? next : null;
    loadStudyArchive();
  };
  $('study-year').onchange = (event) => {
    studyArchive.year = Number(event.target.value);
    $('study-calendar-day').textContent = 'Select a day to view its week.';
    loadStudyArchive();
  };
  $('study-calendar').onkeydown = (event) => {
    const offset = {ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7}[event.key];
    const current = event.target.dataset.studyDay;
    if (offset === undefined || !current) return;
    const next = document.querySelector('[data-study-day="' + shiftStudyDay(current,offset) + '"]');
    if (!next || next.disabled) return;
    event.preventDefault();
    event.target.tabIndex = -1;
    next.tabIndex = 0;
    next.focus();
  };
  $('study-reminder-form').onsubmit = async (event) => {
    event.preventDefault();
    const button = $('study-reminder-save');
    button.disabled = true;
    try {
      const result = await send({action:'study_reminder',enabled:$('study-reminder-enabled').checked,
        time:$('study-reminder-time').value});
      flash(result.message,false,$('study-archive-feedback'));
    } catch (error) {
      flash(error.message,true,$('study-archive-feedback'));
    } finally {
      button.disabled = false;
    }
  };
}

function renderHours(progress) {
  const grid = $('hours-grid'), days = progress.daily;
  const key = JSON.stringify(days);
  if (grid.dataset.week === key) return;
  grid.dataset.week = key;
  const peak = Math.max(...days.map(d => d.seconds));
  const scale = peak <= 3600 ? 900 : peak <= 7200 ? 1800 : Math.ceil(peak/14400)*3600;
  const active = days.filter(d => d.seconds > 0).length;
  $('hours-mean').textContent = active + ' of 7 days · ' + shortDuration(progress.seconds/7) + ' daily average';
  const lines = element('div','hours-lines');
  lines.setAttribute('aria-hidden','true');
  for (let n=4;n>=0;n--) lines.append(element('span','',n*scale/3600+'h'));
  const chart = element('div','hours-columns');
  const summary = peak ? 'Peak day · ' + days.filter(d => d.seconds===peak).map(d =>
    studyDate(d.day).toLocaleDateString(undefined,{weekday:'short',timeZone:'UTC'})).join(', ') +
    ' · ' + shortDuration(peak) : 'No study time logged for this week.';
  $('hours-detail').textContent = summary;
  const today = new Date();
  today.setMinutes(today.getMinutes()-today.getTimezoneOffset());
  const stamp = today.toISOString().slice(0,10);
  days.forEach(({day,seconds},i) => {
    const date = studyDate(day);
    const name = date.toLocaleDateString(undefined,{weekday:'short',timeZone:'UTC'});
    const button = element('button','hours-day');
    button.type='button';
    const future = day>stamp && !seconds;
    const amount = future ? 'Upcoming' : shortDuration(seconds);
    const description = name + ', ' + studyDateLabel.format(date) + ' · ' + amount;
    button.setAttribute('aria-label',description);
    button.setAttribute('aria-pressed','false');
    button.title=description;
    if (day===stamp) button.classList.add('is-today');
    if (future) button.classList.add('future');
    const track = element('span','hours-track');
    const bar = element('span','hours-fill');
    bar.style.height = seconds ? Math.max(1,seconds/(4*scale)*100)+'%' : '0';
    bar.style.animationDelay = i*55+'ms';
    if (peak && seconds===peak) bar.classList.add('peak');
    const value = element('span','hours-value',future ? '–' : amount);
    track.append(bar,value);
    button.append(track,element('span','hours-name',name),element('span','hours-date',String(date.getUTCDate())));
    button.onclick = () => {
      const selected = button.getAttribute('aria-pressed') !== 'true';
      chart.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed',String(selected && b === button)));
      $('hours-detail').textContent = selected ? description : summary;
    };
    chart.append(button);
  });
  grid.replaceChildren(lines,chart);
}
