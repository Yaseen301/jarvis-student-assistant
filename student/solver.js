'use strict';
function bindSolver() {
  const panel = $('solver'), drop = $('solve-drop'), file = $('solve-file'), preview = $('solve-preview');
  const focus = $('solve-focus'), ask = $('solve-ask'), question = $('solve-question');
  const status = $('solve-status'), submit = $('solve-submit'), reset = $('solve-new');
  const hint = $('solve-tip').textContent;
  let image = '', solution = null, history = [], pending = null, generation = 0;

  function message(text = '', loading = false) {
    status.hidden = !text;
    status.classList.toggle('loading', loading);
    status.textContent = text;
    $('solve-empty').hidden = !!solution || !!text;
  }
  function controls() {
    submit.disabled = !image || !!pending;
    submit.textContent = solution ? 'Solve again →' : 'Solve step by step →';
    reset.hidden = !image;
    $('solve-send').disabled = !!pending;
    focus.disabled = question.disabled = !!pending;
    for (const button of $('solve-steps').querySelectorAll('button')) button.disabled = !!pending;
    preview.hidden = !image;
    $('solve-placeholder').hidden = !!image;
    $('solve-tip').textContent = image ? 'Click the image to replace it, or paste another screenshot.' : hint;
    ask.hidden = $('solve-work').hidden = !solution;
  }
  function clearWork() {
    history = [];
    solution = null;
    $('solve-steps').replaceChildren();
    $('solve-chat').replaceChildren();
    $('solve-problem').textContent = $('solve-count').textContent = question.value = '';
    message();
  }
  function startOver() {
    generation++;
    pending?.abort();
    pending = null;
    image = focus.value = '';
    preview.width = preview.height = 1;
    clearWork();
    controls();
  }
  reset.onclick = () => { startOver(); drop.focus(); };
  drop.onclick = () => file.click();
  file.onchange = () => {
    if (file.files.length) loadImage(file.files[0]);
    file.value = '';
  };
  async function loadImage(blob) {
    if (!blob || !['image/png','image/jpeg','image/webp'].includes(blob.type) || blob.size > 20*1024*1024) {
      message('Choose a PNG, JPG or WebP image up to 20 MB.');
      return;
    }
    const version = ++generation;
    let bitmap;
    try {
      bitmap = await createImageBitmap(blob);
      if (version !== generation) return;
      const scale = Math.min(1, 2000/bitmap.width, 1800/bitmap.height);
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(bitmap.width*scale);
      canvas.height = Math.round(bitmap.height*scale);
      if (Math.min(canvas.width,canvas.height) < 12) throw Error();
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = 'white';
      ctx.fillRect(0,0,canvas.width,canvas.height);
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);
      let data = canvas.toDataURL('image/jpeg', .94).split(',')[1];
      if (data.length > 4900000) data = canvas.toDataURL('image/jpeg', .82).split(',')[1];
      if (!data || data.length > 4900000) throw Error();
      startOver();
      image = data;
      preview.width = canvas.width;
      preview.height = canvas.height;
      preview.getContext('2d').drawImage(canvas,0,0);
      controls();
      submit.focus({preventScroll:true});
    } catch {
      if (version === generation) message('I couldn’t open that image. Try a closer crop of the problem.');
    } finally { bitmap?.close(); }
  }
  document.addEventListener('paste', event => {
    if (panel.hidden || document.querySelector('dialog[open]')) return;
    const pasted = [...event.clipboardData.files].find(f => f.type.startsWith('image/'));
    if (pasted) { event.preventDefault(); loadImage(pasted); }
  });
  for (const type of ['dragover','drop']) document.addEventListener(type,event => {
    if (panel.hidden || !event.dataTransfer.types.includes('Files')) return;
    event.preventDefault();
    drop.classList.toggle('over', type === 'dragover');
    if (type === 'drop') loadImage(event.dataTransfer.files[0]);
  });
  document.addEventListener('dragleave', event => {
    if (!event.relatedTarget) drop.classList.remove('over');
  });

  let currentStep = -1;
  function showStep(index) {
    const rows = [...$('solve-steps').children];
    const single = index >= 0;
    currentStep = index;
    rows.forEach((row,i) => { row.hidden = single && i !== index; });
    $('step-tools').hidden = rows.length <= 1;
    $('step-mode').setAttribute('aria-pressed',String(single));
    $('step-mode').textContent = single ? 'Show all steps' : 'One step at a time';
    $('step-back').hidden = $('step-next').hidden = !single;
    $('step-back').disabled = index <= 0;
    $('step-next').disabled = index >= rows.length - 1;
    $('solve-count').textContent = single ? 'Step ' + (index+1) + ' of ' + rows.length :
      rows.length + (rows.length === 1 ? ' step' : ' steps');
  }
  $('step-mode').onclick = () => showStep(currentStep < 0 ? 0 : -1);
  $('step-back').onclick = () => showStep(currentStep-1);
  $('step-next').onclick = () => showStep(currentStep+1);

  function display(result) {
    clearWork();
    solution = result;
    $('solve-problem').textContent = result.problem;
    result.steps.forEach((step,i) => {
      const row = element('li');
      const detail = element('div');
      const explain = element('button','button subtle','Explain');
      explain.type = 'button';
      explain.setAttribute('aria-label','Explain step ' + (i+1));
      explain.onclick = () => request('Can you explain step ' + (i+1) + ' in simpler terms?');
      detail.append(element('strong','',step.write),element('p','',step.say));
      row.append(element('span','solve-number',String(i+1)),detail,explain);
      $('solve-steps').append(row);
    });
    showStep(-1);
  }
  function reveal(node) {
    if (!panel.hidden) node.scrollIntoView({block:'nearest'});
  }
  async function request(prompt = '', typed = false) {
    if (pending || !image || (prompt && !solution)) return;
    if (!ui.data.token || ui.offline) return message('Waiting for Jarvis to connect. Please try again in a moment.');
    const controller = new AbortController();
    pending = controller;
    const timeout = setTimeout(() => controller.abort(), 140000);
    const data = prompt ? {image, ...solution, history:history.slice(-4), question:prompt}
                        : {image,focus:focus.value.trim()};
    controls();
    message(prompt ? 'Thinking through your follow-up…' : 'Reading the screenshot and working through the steps…',true);
    reveal(status);
    try {
      const response = await fetch('/api/solver', {method:'POST',signal:controller.signal,
        headers:{'Content-Type':'application/json','X-Jarvis-Token':ui.data.token},body:JSON.stringify(data)});
      const result = await response.json();
      if (controller !== pending) return;
      if (!response.ok) { message(result.error || 'Please try again.'); return; }
      if (prompt) {
        history.push({question:prompt,answer:result.answer});
        const chat = $('solve-chat');
        chat.append(element('p','solve-user',prompt),element('p','solve-answer',result.answer));
        if (typed) question.value = '';
      } else display(result);
      message();
    } catch {
      if (controller === pending) message('Jarvis couldn’t finish the request. Try again with a smaller screenshot.');
    } finally {
      clearTimeout(timeout);
      if (controller === pending) {
        pending = null;
        controls();
        if (status.hidden) {
          reveal(prompt ? ask : $('solve-results'));
          if (typed && !panel.hidden) question.focus({preventScroll:true});
        } else reveal(status);
      }
    }
  }
  $('solve-form').onsubmit = e => { e.preventDefault(); request(); };
  ask.onsubmit = e => { e.preventDefault(); if (question.value.trim()) request(question.value.trim(),true); };
  controls();
}
