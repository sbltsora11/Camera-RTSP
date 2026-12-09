const $ = id => document.getElementById(id);
const demo = document.body.dataset.demo === 'true';
const integratedDemo = document.body.dataset.integratedDemo === 'true';
const apiRoot = integratedDemo ? '/demo/api/v1' : '/api/v1';
const playbackRoot = integratedDemo ? apiRoot : '/api/v1/demo';
const labels = {
  monitoring: 'Đang giám sát', paused: 'Tạm dừng',
  outside_schedule: 'Ngoài lịch', camera_offline: 'Mất camera',
  model_error: 'Lỗi model'
};
const eventLabels = { person_present: 'Người xuất hiện', camera_offline: 'Mất kết nối camera',
  suspected_fall: 'Nghi té ngã', suspected_inactivity: 'Nghi bất động sau té ngã' };
const clipLabels = { pending: 'Clip đang tạo', ready: 'Tải clip', failed: 'Không tạo được clip', expired: 'Clip đã hết hạn', deleted: 'Video đã xoá', none: '' };
let cameraId = 'c6n';
let enabled = true;
let currentView = 'overview';
let eventPage = 1;
let eventTotal = 0;
let revision = 1;
let roi = [];
let roiDrag = null;
let roiHistory = [];
let statusBusy = false;
let previewBusy = false;
let eventsBusy = false;
let eventsRefreshPending = false;
let recentBusy = false;
let demoUploadBusy = false;
let demoZoom = 100;

function csrf() {
  const name = demo && !integratedDemo ? 'guard_demo_csrf=' : 'guard_csrf=';
  return document.cookie.split('; ').find(value => value.startsWith(name))?.split('=')[1] || '';
}

function localTime(value) {
  return new Date(value).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
}

async function api(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  if (options.method && options.method !== 'GET') headers['X-CSRF-Token'] = csrf();
  const response = await fetch(path, { ...options, headers, cache: 'no-store' });
  if (response.status === 401) {
    location.href = '/';
    throw Error('Cần đăng nhập');
  }
  let data;
  try { data = await response.json(); } catch { data = {}; }
  if (!response.ok) throw Error(data.detail || `Lỗi ${response.status}`);
  return data;
}

function showView(name) {
  currentView = name;
  for (const view of document.querySelectorAll('.view')) view.hidden = view.id !== name;
  for (const button of document.querySelectorAll('.nav[data-view]')) {
    button.classList.toggle('active', button.dataset.view === name);
  }
  $('page-title').textContent = { overview: integratedDemo ? 'Thử video' : 'Tổng quan', events: 'Sự kiện', settings: 'Cài đặt' }[name];
  if (name === 'events') loadEvents();
  if (name === 'settings') loadSettings();
  if (name === 'overview') { loadPreview(); loadRecent(); }
}

function renderStatus(status) {
  cameraId = status.camera_id;
  enabled = status.manual_enabled;
  $('camera-name').textContent = status.camera_name;
  const badge = $('main-status');
  badge.textContent = labels[status.state] || 'Không rõ';
  badge.className = 'status ' + (status.state === 'monitoring' ? 'good' :
    ['paused', 'outside_schedule'].includes(status.state) ? 'warn' : 'bad');
  $('monitor-button').disabled = false;
  $('monitor-button').textContent = enabled ? 'Tạm dừng cảnh báo' : 'Bật cảnh báo';
  $('monitor-detail').textContent = enabled ?
    (status.in_schedule ? 'Cảnh báo đang bật.' : 'Cảnh báo sẽ hoạt động theo lịch.') :
    'Cảnh báo đang tạm dừng. Xem trước vẫn tiếp tục.';
  $('camera-status').textContent = status.camera_connected ? 'Đã kết nối' :
    (status.camera_error || 'Mất tín hiệu');
  $('telegram-status').textContent = status.telegram_error ||
    (status.telegram_configured ? 'Đã cấu hình' : 'Chưa cấu hình');
  $('model-status').textContent = status.model_error || 'Sẵn sàng';
  $('backend').textContent = status.backend;
  $('fps').textContent = String(status.fps);
  const v2 = status.v2 || {};
  $('v2-status').textContent = !v2.enabled ? 'Đang tắt' : v2.error ||
    `${v2.quality === 'VALID' ? 'Đang phân tích' : 'Không đủ dữ liệu'} · ${v2.backend}${!demo && v2.source_freshness === 'waived' ? ' · Chưa đo trễ nguồn' : ''}`;
  $('v2-fps').textContent = String(v2.fps || 0);
  $('v2-skipped').textContent = String(v2.skipped_frames || 0);
  const fallStatus = $('fall-status');
  const tracks = v2.tracks || [];
  const confirmed = tracks.filter(track => track.quality === 'VALID' && track.state === 'CONFIRMED');
  const suspected = tracks.filter(track => track.quality === 'VALID' && track.state === 'SUSPECTED');
  const recovering = tracks.some(track => track.quality === 'VALID' && track.state === 'RECOVERING');
  let fallText = 'Không đủ dữ liệu tư thế';
  let fallTone = 'neutral';
  if (!v2.enabled) fallText = 'Phát hiện té ngã đang tắt';
  else if (status.state === 'paused') fallText = 'Phân tích té ngã tạm dừng';
  else if (status.state === 'outside_schedule') fallText = 'Phân tích té ngã ngoài lịch';
  else if (!status.camera_connected || v2.error) fallText = 'Phân tích té ngã mất dữ liệu';
  else if (confirmed.length) {
    fallText = confirmed.some(track => track.inactivity_state === 'CONFIRMED') ?
      'Cảnh báo: nghi bất động sau té ngã' : `Phát hiện nghi té ngã: ${confirmed.length} người`;
    fallTone = 'bad';
  } else if (suspected.length) { fallText = 'Đang xác nhận nghi té ngã'; fallTone = 'warn'; }
  else if (recovering) { fallText = 'Người đang đứng dậy sau té ngã'; fallTone = 'warn'; }
  else if (v2.quality === 'VALID') { fallText = 'Đang theo dõi té ngã'; fallTone = 'good'; }
  fallStatus.textContent = fallText;
  fallStatus.className = 'status ' + fallTone;
  $('preview-time').textContent = status.preview_at ? 'Chụp lúc ' + localTime(status.preview_at) : 'Chưa có ảnh';
  const fresh = status.preview_at && Date.now() - new Date(status.preview_at).getTime() <= 2000;
  $('preview-badge').textContent = fresh ? 'Mới cập nhật' : 'Ảnh cũ / mất cập nhật';
  $('preview-badge').className = 'status ' + (fresh ? 'good' : 'warn');
  if (demo) {
    const state = status.demo_state;
    const playback = { empty: 'Chưa có video', ready: 'Sẵn sàng phát', playing: 'Đang phát', finished: 'Đã hết video', error: 'Lỗi phát video' };
    const busy = demoUploadBusy || status.demo_uploading || state === 'playing';
    badge.textContent = playback[state];
    badge.className = 'status ' + ({ playing: 'good', error: 'bad' }[state] || 'neutral');
    $('demo-play').disabled = busy || state === 'empty';
    $('demo-file').disabled = $('demo-upload-button').disabled = busy;
    $('demo-play').textContent = state === 'finished' || state === 'error' ? 'Phát lại' : 'Phát video';
    $('demo-message').textContent = status.camera_error ||
      (status.model_error ? `Người xuất hiện (V1) · ${status.model_error}` :
        state === 'playing' && !status.preview_at ? 'Đang chuẩn bị video…' : '');
    $('camera-status').textContent = playback[state];
    $('telegram-status').textContent = 'Tắt trong phiên demo';
    $('preview-time').textContent = status.preview_at ? 'Cập nhật lúc ' + localTime(status.preview_at) : 'Chưa có khung hình';
    $('preview-badge').textContent = playback[state];
    $('preview-badge').className = badge.className;
    $('preview-empty').textContent = state === 'empty' ? 'Tải video MP4 lên để bắt đầu.' : 'Bấm Phát video để bắt đầu.';
    if (state !== 'playing') {
      fallStatus.textContent = state === 'finished' ? 'Đã phân tích xong video' : 'Đang chờ video';
      fallStatus.className = 'status neutral';
    }
  }
}

async function loadStatus() {
  if (document.hidden || statusBusy) return;
  statusBusy = true;
  try { renderStatus(await api(`${apiRoot}/status`)); }
  catch {
    $('main-status').textContent = 'Web mất kết nối';
    $('main-status').className = 'status bad';
    $('monitor-button').disabled = true;
    if (demo) $('demo-play').disabled = $('demo-file').disabled = $('demo-upload-button').disabled = true;
  } finally { statusBusy = false; }
}

async function loadPreview() {
  if (document.hidden || currentView !== 'overview' || previewBusy) return;
  previewBusy = true;
  try {
    const response = await fetch(`${apiRoot}/cameras/${encodeURIComponent(cameraId)}/preview.jpg`, { cache: 'no-store' });
    if (response.status === 401) { location.href = '/'; return; }
    if (!response.ok) {
      if (demo && response.status === 503) {
        $('preview').hidden = true;
        $('preview-empty').hidden = false;
        $('demo-people').hidden = true;
        $('demo-zoom').hidden = true;
      }
      return;
    }
    const url = URL.createObjectURL(await response.blob());
    const image = $('preview');
    const old = image.dataset.url;
    image.src = url;
    image.dataset.url = url;
    image.hidden = false;
    $('preview-empty').hidden = true;
    if (demo) {
      $('demo-zoom').hidden = false;
      const count = response.headers.get('X-Person-Count');
      const people = $('demo-people');
      people.hidden = count === null;
      if (count !== null) {
        const message = count === '0' ? 'Không phát hiện người trong khung hình' : `Phát hiện ${count} người trong khung hình`;
        if (people.textContent !== message) people.textContent = message;
      }
    }
    if (old) URL.revokeObjectURL(old);
  } catch { /* Status polling reports connectivity. */ }
  finally { previewBusy = false; }
}

function setDemoZoom(percent) {
  const viewport = $('demo-preview');
  const centerX = (viewport.scrollLeft + viewport.clientWidth / 2) / viewport.scrollWidth;
  const centerY = (viewport.scrollTop + viewport.clientHeight / 2) / viewport.scrollHeight;
  demoZoom = Math.max(50, Math.min(300, percent));
  viewport.style.setProperty('--demo-zoom', `${demoZoom}%`);
  viewport.scrollLeft = centerX * viewport.scrollWidth - viewport.clientWidth / 2;
  viewport.scrollTop = centerY * viewport.scrollHeight - viewport.clientHeight / 2;
  $('demo-zoom-in').disabled = demoZoom === 300;
  $('demo-zoom-out').disabled = demoZoom === 50;
  $('demo-zoom-level').textContent = `${demoZoom}%`;
}

function eventQuery() {
  const query = new URLSearchParams({ page: eventPage });
  if ($('filter-start').value) query.set('start', $('filter-start').value);
  if ($('filter-end').value) query.set('end', $('filter-end').value);
  if ($('filter-status').value) query.set('status', $('filter-status').value);
  if ($('filter-kind').value) query.set('kind', $('filter-kind').value);
  return query;
}

function openPhoto(item) {
  if (!item.has_photo) return;
  $('event-photo').src = `${apiRoot}/events/${encodeURIComponent(item.id)}/photo`;
  $('photo-meta').textContent = `${localTime(item.captured_at)} · ${item.id}`;
  $('photo-dialog').showModal();
}

function openClip(item) {
  $('event-clip').src = `${apiRoot}/events/${encodeURIComponent(item.id)}/clip`;
  $('clip-meta').textContent = `${localTime(item.captured_at)}${item.clip_partial ? ' · Clip thiếu đoạn' : ''}`;
  $('clip-dialog').showModal();
}

function renderEvents(data) {
  eventTotal = data.total;
  const list = $('event-list');
  list.replaceChildren();
  if (!data.items.length) {
    const empty = document.createElement('p');
    empty.className = 'muted';
    empty.textContent = 'Chưa có sự kiện phù hợp.';
    list.append(empty);
  }
  for (const item of data.items) {
    const row = document.createElement('div');
    row.className = 'event';
    const image = document.createElement(item.has_photo ? 'img' : 'span');
    if (item.has_photo) image.alt = 'Ảnh sự kiện';
    if (item.has_photo) image.src = `${apiRoot}/events/${encodeURIComponent(item.id)}/photo`;
    const info = document.createElement('div');
    const title = document.createElement('strong');
    title.textContent = `${eventLabels[item.kind] || item.kind} · ${localTime(item.captured_at)}`;
    const detail = document.createElement('small');
    detail.textContent = `${item.send_status} · ${item.id.slice(0, 12)}${item.last_error ? ' · ' + item.last_error : ''}`;
    info.append(title, detail);
    const button = document.createElement('button');
    button.textContent = item.has_photo ? 'Xem ảnh' : item.kind === 'camera_offline' ? 'Không có ảnh' : 'Ảnh đã hết hạn';
    button.disabled = !item.has_photo;
    button.addEventListener('click', () => openPhoto(item));
    const actions = document.createElement('div');
    actions.className = 'event-actions';
    actions.append(button);
    if (item.clip_status && item.clip_status !== 'none') {
      const clip = document.createElement(item.clip_status === 'ready' ? 'a' : 'span');
      clip.textContent = (clipLabels[item.clip_status] || item.clip_status) + (item.clip_partial ? ' (thiếu đoạn)' : '');
      if (item.clip_status === 'ready') {
        const clipUrl = `${apiRoot}/events/${encodeURIComponent(item.id)}/clip`;
        clip.href = `${clipUrl}?download=true`;
        clip.className = 'clip-link';
        const watch = document.createElement('button');
        watch.textContent = 'Xem clip';
        watch.onclick = () => openClip(item);
        const remove = document.createElement('button');
        remove.textContent = 'Xoá video';
        remove.setAttribute('aria-label', `Xoá video của sự kiện lúc ${localTime(item.captured_at)}`);
        remove.onclick = async () => {
          if (!window.confirm(`Xoá vĩnh viễn video của sự kiện lúc ${localTime(item.captured_at)}?`)) return;
          const result = $('event-action-status');
          result.textContent = '';
          remove.disabled = true;
          try {
            await api(clipUrl, { method: 'DELETE' });
            result.className = 'success';
            result.textContent = 'Đã xoá video.';
            const deleted = document.createElement('span');
            deleted.textContent = clipLabels.deleted;
            clip.replaceWith(deleted);
            watch.remove();
            remove.remove();
          } catch (error) {
            result.className = 'error';
            result.textContent = error.message;
            remove.disabled = false;
          }
        };
        actions.append(watch, clip, remove);
      } else {
        actions.append(clip);
      }
    }
    if (item.kind !== 'camera_offline') {
      const feedbackStatus = document.createElement('small');
      feedbackStatus.setAttribute('role', 'status');
      feedbackStatus.textContent = item.feedback === 'correct' ? 'Đã ghi: Báo đúng' : item.feedback === 'false_alarm' ? 'Đã ghi: Báo nhầm' : '';
      for (const [verdict, label] of [['correct', 'Báo đúng'], ['false_alarm', 'Báo nhầm']]) {
        const feedback = document.createElement('button');
        feedback.textContent = label;
        feedback.setAttribute('aria-label', `${label} cho sự kiện ${item.id.slice(0, 12)}`);
        feedback.onclick = async () => {
          feedback.disabled = true;
          feedbackStatus.textContent = 'Đang lưu…';
          try {
            await api(`${apiRoot}/events/${encodeURIComponent(item.id)}/feedback`, { method: 'PUT', body: JSON.stringify({ verdict }) });
            feedbackStatus.textContent = `Đã ghi: ${label}`;
          } catch (error) { feedbackStatus.textContent = error.message; }
          finally { feedback.disabled = false; }
        };
        actions.append(feedback);
      }
      actions.append(feedbackStatus);
    }
    const removeEvent = document.createElement('button');
    removeEvent.textContent = 'Xoá sự kiện';
    removeEvent.setAttribute('aria-label', `Xoá sự kiện: ${title.textContent}`);
    removeEvent.onclick = async () => {
      if (!window.confirm(`Xoá vĩnh viễn sự kiện “${title.textContent}” cùng ảnh và video lưu trên máy?`)) return;
      const result = $('event-action-status');
      result.textContent = '';
      removeEvent.disabled = true;
      try {
        await api(`${apiRoot}/events/${encodeURIComponent(item.id)}`, { method: 'DELETE' });
        row.remove();
        result.className = 'success';
        result.textContent = 'Đã xoá sự kiện.';
      } catch (error) {
        result.className = 'error';
        result.textContent = error.message;
        removeEvent.disabled = false;
      }
      await loadEvents();
    };
    actions.append(removeEvent);
    row.append(image, info, actions);
    list.append(row);
  }
  $('page-info').textContent = `Trang ${eventPage} / ${Math.max(1, Math.ceil(eventTotal / 20))}`;
  $('prev-page').disabled = eventPage <= 1;
  $('next-page').disabled = eventPage * 20 >= eventTotal;
}

async function loadEvents() {
  if (document.hidden || currentView !== 'events') return;
  if (eventsBusy) {
    eventsRefreshPending = true;
    return;
  }
  eventsBusy = true;
  try {
    const data = await api(`${apiRoot}/events?` + eventQuery());
    if (eventsRefreshPending) return;
    const lastPage = Math.max(1, Math.ceil(data.total / 20));
    if (eventPage > lastPage) {
      eventPage = lastPage;
      eventsRefreshPending = true;
      return;
    }
    renderEvents(data);
  }
  catch (error) { $('event-list').textContent = error.message; }
  finally {
    eventsBusy = false;
    if (eventsRefreshPending) {
      eventsRefreshPending = false;
      void loadEvents();
    }
  }
}

async function loadRecent() {
  if (document.hidden || currentView !== 'overview' || recentBusy) return;
  recentBusy = true;
  try {
    const data = await api(`${apiRoot}/events?page=1`);
    const item = data.items[0];
    $('recent-event').textContent = item ? `${eventLabels[item.kind] || item.kind} · ${localTime(item.captured_at)} · ${item.send_status}` : 'Chưa có sự kiện.';
  } catch { $('recent-event').textContent = 'Không tải được sự kiện.'; }
  finally { recentBusy = false; }
}

async function loadSettings() {
  try {
    const data = await api(`${apiRoot}/settings`);
    revision = data.revision;
    const camera = data.camera;
    $('setting-name').value = camera.name;
    $('setting-confidence').value = camera.confidence;
    $('setting-confirm').value = camera.confirm_frames;
    $('setting-absence').value = camera.absence_seconds;
    $('setting-person').checked = camera.person_present_enabled !== false;
    const v2 = camera.v2 || {};
    $('setting-v2').checked = !!v2.enabled;
    $('setting-fall').checked = !!v2.fall_enabled;
    $('setting-inactivity').checked = !!v2.inactivity_enabled;
    $('setting-source-waiver').checked = !!v2.source_freshness_waived;
    $('setting-inactivity-seconds').value = v2.inactivity_seconds || 30;
    roi = camera.roi || [];
    roiHistory = [];
    $('roi-points').value = JSON.stringify(roi);
    $('setting-schedule').value = JSON.stringify(camera.schedule || [], null, 2);
    renderSchedule(camera.schedule || []);
    $('telegram-config').textContent = data.telegram_configured ?
      'Bot và chat đã được cấu hình tại máy.' : 'Telegram chưa được cấu hình tại máy.';
    drawRoi();
    loadRoiImage();
  } catch (error) { $('settings-error').textContent = error.message; }
}

async function loadRoiImage() {
  try {
    const response = await fetch(`${apiRoot}/cameras/${encodeURIComponent(cameraId)}/preview.jpg`, { cache: 'no-store' });
    if (!response.ok) return;
    const url = URL.createObjectURL(await response.blob());
    const image = $('roi-image');
    if (image.dataset.url) URL.revokeObjectURL(image.dataset.url);
    image.dataset.url = url;
    image.src = url;
    image.onload = drawRoi;
  } catch { /* ROI may still be entered by keyboard. */ }
}

function syncSchedule() {
  const periods = [...$('schedule-list').querySelectorAll('.schedule-period')].map(row => ({
    start: row.querySelector('[data-time="start"]').value,
    end: row.querySelector('[data-time="end"]').value,
    days: [...row.querySelectorAll('[data-day]:checked')].map(input => Number(input.dataset.day))
  }));
  $('setting-schedule').value = JSON.stringify(periods, null, 2);
  return periods;
}

function renderSchedule(periods) {
  const list = $('schedule-list');
  list.replaceChildren();
  if (!periods.length) {
    const empty = document.createElement('p');
    empty.className = 'muted';
    empty.textContent = 'Đang hoạt động cả ngày, mọi ngày.';
    list.append(empty);
  }
  const dayNames = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN'];
  for (const period of periods) {
    const row = document.createElement('div');
    row.className = 'schedule-period';
    const times = document.createElement('div');
    times.className = 'schedule-times';
    for (const [field, title] of [['start', 'Từ giờ'], ['end', 'Đến giờ']]) {
      const label = document.createElement('label');
      label.textContent = title;
      const input = document.createElement('input');
      input.type = 'time';
      input.dataset.time = field;
      input.value = period[field] || (field === 'start' ? '08:00' : '18:00');
      input.required = true;
      input.addEventListener('change', syncSchedule);
      label.append(input);
      times.append(label);
    }
    const days = document.createElement('fieldset');
    days.className = 'schedule-days';
    const legend = document.createElement('legend');
    legend.textContent = 'Ngày trong tuần';
    days.append(legend);
    dayNames.forEach((name, index) => {
      const label = document.createElement('label');
      const input = document.createElement('input');
      input.type = 'checkbox';
      input.dataset.day = index;
      input.checked = (period.days || [0, 1, 2, 3, 4, 5, 6]).includes(index);
      input.addEventListener('change', syncSchedule);
      label.append(input, document.createTextNode(name));
      days.append(label);
    });
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.textContent = 'Xóa khung giờ';
    remove.addEventListener('click', () => {
      row.remove();
      renderSchedule(syncSchedule());
    });
    row.append(times, days, remove);
    list.append(row);
  }
  syncSchedule();
}

function drawRoi() {
  const canvas = $('roi-canvas');
  const rect = canvas.getBoundingClientRect();
  const dpr = devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.round(rect.width * dpr));
  canvas.height = Math.max(1, Math.round(rect.height * dpr));
  const context = canvas.getContext('2d');
  context.scale(dpr, dpr);
  context.strokeStyle = '#176c45';
  context.lineWidth = 3;
  if (!roi.length) return;
  context.beginPath();
  roi.forEach(([x, y], index) => index ?
    context.lineTo(x * rect.width, y * rect.height) : context.moveTo(x * rect.width, y * rect.height));
  if (roi.length >= 3) {
    context.closePath();
    context.fillStyle = 'rgba(22, 163, 74, .16)';
    context.fill();
  }
  context.stroke();
  context.fillStyle = '#176c45';
  for (const [x, y] of roi) {
    context.beginPath();
    context.arc(x * rect.width, y * rect.height, 5, 0, 2 * Math.PI);
    context.fill();
  }
}

document.querySelectorAll('.nav[data-view]').forEach(button =>
  button.addEventListener('click', () => showView(button.dataset.view)));
$('close-photo').onclick = () => $('photo-dialog').close();
$('close-clip').onclick = () => $('clip-dialog').close();
$('clip-dialog').addEventListener('close', () => {
  $('event-clip').pause();
  $('event-clip').removeAttribute('src');
  $('event-clip').load();
});
$('filter-form').onsubmit = event => { event.preventDefault(); eventPage = 1; loadEvents(); };
$('prev-page').onclick = () => { eventPage--; loadEvents(); };
$('next-page').onclick = () => { eventPage++; loadEvents(); };
$('monitor-button').onclick = async () => {
  const button = $('monitor-button');
  button.disabled = true;
  try {
    renderStatus(await api(`${apiRoot}/cameras/${encodeURIComponent(cameraId)}/monitoring`, {
      method: 'PUT', body: JSON.stringify({ enabled: !enabled })
    }));
  } catch (error) { alert(error.message); }
  finally { button.disabled = false; }
};
const passwordForm = $('password-form');
if (passwordForm) {
  passwordForm.onsubmit = async event => {
    event.preventDefault();
    const button = event.submitter;
    const error = $('password-error');
    button.disabled = true;
    error.textContent = '';
    try {
      await api('/api/v1/auth/password', {
        method: 'POST',
        body: JSON.stringify({
          current_password: $('current-password').value,
          new_password: $('new-password').value,
          confirm_password: $('confirm-password').value
        })
      });
      passwordForm.reset();
      location.href = '/';
    } catch (err) {
      error.textContent = err.message;
    } finally {
      button.disabled = false;
    }
  };
}

$('logout').onclick = async () => {
  try { await api('/api/v1/auth/logout', { method: 'POST' }); location.href = '/'; }
  catch (error) { alert(error.message); }
};
new ResizeObserver(drawRoi).observe($('roi-canvas'));
function roiPoint(event) {
  const rect = $('roi-canvas').getBoundingClientRect();
  return [Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)),
    Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height))]
    .map(value => Number(value.toFixed(4)));
}

function syncRoi() {
  $('roi-points').value = JSON.stringify(roi);
  $('settings-message').textContent = 'Bấm Lưu cấu hình để áp dụng vùng quét.';
  drawRoi();
}

function moveRoi(event) {
  if (!roiDrag || event.pointerId !== roiDrag.id) return;
  const [x, y] = roiPoint(event);
  const [startX, startY] = roiDrag.start;
  const left = Math.min(x, startX), right = Math.max(x, startX);
  const top = Math.min(y, startY), bottom = Math.max(y, startY);
  roi = [[left, top], [right, top], [right, bottom], [left, bottom]];
  drawRoi();
}

$('roi-canvas').addEventListener('pointerdown', event => {
  if ($('roi-mode').value !== 'rectangle' || event.button !== 0 || !event.isPrimary || roiDrag) return;
  if (!$('roi-image').naturalWidth) {
    $('settings-error').textContent = 'Chờ ảnh camera trước khi vẽ vùng quét.';
    return;
  }
  event.preventDefault();
  roiDrag = { id: event.pointerId, start: roiPoint(event), previous: roi };
  event.currentTarget.setPointerCapture(event.pointerId);
});
$('roi-canvas').addEventListener('pointermove', moveRoi);
$('roi-canvas').addEventListener('pointerup', event => {
  if (!roiDrag || event.pointerId !== roiDrag.id) return;
  moveRoi(event);
  const rect = event.currentTarget.getBoundingClientRect();
  if ((roi[1][0] - roi[0][0]) * rect.width < 3 || (roi[2][1] - roi[0][1]) * rect.height < 3) {
    roi = roiDrag.previous;
  } else {
    roiHistory.push(roiDrag.previous);
    $('settings-error').textContent = '';
  }
  roiDrag = null;
  syncRoi();
});
$('roi-canvas').addEventListener('lostpointercapture', event => {
  if (!roiDrag || event.pointerId !== roiDrag.id) return;
  roi = roiDrag.previous;
  roiDrag = null;
  syncRoi();
});
$('roi-canvas').addEventListener('click', event => {
  if ($('roi-mode').value !== 'polygon') return;
  roiHistory.push(roi);
  roi = [...roi, roiPoint(event)];
  syncRoi();
});
$('roi-undo').onclick = () => { roi = roiHistory.pop() || []; syncRoi(); };
$('roi-clear').onclick = () => { roiHistory.push(roi); roi = []; syncRoi(); };
$('roi-points').addEventListener('change', () => {
  try {
    const points = JSON.parse($('roi-points').value);
    if (!Array.isArray(points) || points.some(point => !Array.isArray(point) || point.length !== 2 || point.some(value => typeof value !== 'number' || !Number.isFinite(value) || value < 0 || value > 1))) throw Error();
    roiHistory.push(roi);
    roi = points;
    syncRoi();
    $('settings-error').textContent = '';
  }
  catch { $('settings-error').textContent = 'Điểm ROI không phải JSON hợp lệ'; }
});
$('schedule-add').onclick = () => {
  try {
    const periods = JSON.parse($('setting-schedule').value);
    if (!Array.isArray(periods)) throw Error('Lịch cần là một danh sách');
    periods.push({ start: '08:00', end: '18:00', days: [0, 1, 2, 3, 4, 5, 6] });
    renderSchedule(periods);
    $('settings-error').textContent = '';
  } catch (error) { $('settings-error').textContent = error.message; }
};
$('setting-schedule').addEventListener('change', () => {
  try {
    const periods = JSON.parse($('setting-schedule').value);
    if (!Array.isArray(periods)) throw Error('Lịch cần là một danh sách');
    renderSchedule(periods);
    $('settings-error').textContent = '';
  } catch (error) { $('settings-error').textContent = error.message; }
});
$('settings-form').onsubmit = async event => {
  event.preventDefault();
  $('settings-error').textContent = '';
  $('settings-message').textContent = '';
  const button = event.target.querySelector('button[type=submit]');
  button.disabled = true;
  try {
    const camera = {
      name: $('setting-name').value,
      confidence: Number($('setting-confidence').value),
      confirm_frames: Number($('setting-confirm').value),
      absence_seconds: Number($('setting-absence').value),
      roi: JSON.parse($('roi-points').value),
      schedule: JSON.parse($('setting-schedule').value),
      person_present_enabled: $('setting-person').checked,
      v2: { enabled: $('setting-v2').checked, fall_enabled: $('setting-fall').checked,
        inactivity_enabled: $('setting-inactivity').checked, source_freshness_waived: $('setting-source-waiver').checked,
        inactivity_seconds: Number($('setting-inactivity-seconds').value) }
    };
    const data = await api(`${apiRoot}/settings`, { method: 'PUT', body: JSON.stringify({ revision, camera }) });
    revision = data.revision;
    roi = camera.roi;
    drawRoi();
    $('settings-message').textContent = data.message;
  } catch (error) { $('settings-error').textContent = error.message; }
  finally { button.disabled = false; }
};
$('test-telegram').onclick = async () => {
  const button = $('test-telegram');
  button.disabled = true;
  $('test-result').textContent = 'Đang gửi…';
  try { $('test-result').textContent = (await api(`${apiRoot}/notifications/telegram/test`, { method: 'POST' })).message; }
  catch (error) { $('test-result').textContent = error.message; }
  finally { button.disabled = false; }
};

if (demo) {
  $('demo-zoom-out').onclick = () => setDemoZoom(demoZoom - 25);
  $('demo-zoom-in').onclick = () => setDemoZoom(demoZoom + 25);
  $('demo-zoom-reset').onclick = () => setDemoZoom(100);
}

if (demo) $('demo-upload').onsubmit = async event => {
  event.preventDefault();
  const file = $('demo-file').files[0];
  const result = $('demo-upload-result');
  if (!file || !/\.mp4$/i.test(file.name)) {
    result.textContent = 'Hãy chọn tệp MP4.';
    return;
  }
  if (file.size > 100 * 1024 * 1024) {
    result.textContent = 'Video vượt quá giới hạn 100 MB.';
    return;
  }
  demoUploadBusy = true;
  $('demo-play').disabled = $('demo-file').disabled = $('demo-upload-button').disabled = true;
  result.textContent = 'Đang tải video…';
  try {
    await api(`${playbackRoot}/video`, { method: 'PUT', headers: { 'Content-Type': 'video/mp4' }, body: file });
    event.target.reset();
    result.textContent = `Đã tải ${file.name}. Bấm Phát video để phân tích.`;
    await loadPreview();
  } catch (error) {
    result.textContent = error.message;
  } finally {
    demoUploadBusy = false;
    await loadStatus();
  }
};

if (demo) $('demo-play').onclick = async () => {
  $('demo-play').disabled = true;
  $('demo-message').textContent = 'Đang chuẩn bị video…';
  try {
    await api(`${playbackRoot}/play`, { method: 'POST' });
    await loadStatus();
  } catch (error) {
    $('demo-message').textContent = error.message;
  }
};

if (!document.body.dataset.demoError) {
  loadStatus();
  loadPreview();
  loadRecent();
  setInterval(loadStatus, demo ? 750 : 3000);
  setInterval(loadPreview, demo ? 250 : 1000);
  setInterval(loadEvents, 10000);
  setInterval(loadRecent, demo ? 1000 : 10000);
}
