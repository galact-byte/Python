// 只保存表单快照，不复制源文件，也不把草稿写回项目目录。
window.fillingRecords = (() => {
  const $ = id => document.getElementById(id);
  const uid = () => crypto.randomUUID().replaceAll('-', '');
  const writer = uid();
  const endpoint = '/api/records';
  const fields = [...document.querySelectorAll('#panel-0 input[id]')];
  let active, rows = [], sequence = 0, pending, loadedSource;

  function capture() {
    return {
      ui: collectUiState(), paths: Object.fromEntries(fields.map(el => [el.id, el.value])),
      project: getCurrentProject()?.project_dir || '', system: getCurrentSystem()?.system_id || '',
      step: currentStep, tab: [...document.querySelectorAll('.tab-item')].findIndex(t => t.classList.contains('active')),
      mode: document.querySelector('.mode-tab.active')?.dataset.modeTab,
    };
  }

  function source() {
    return JSON.stringify(['old_beian', 'old_report', 'survey'].map(id => $(id).value));
  }

  async function api(id = '', body) {
    const response = await fetch(endpoint + (id ? '/' + id : ''), body ? {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
    } : {cache: 'no-store'});
    if (!response.ok) throw Error(response.status === 409 ? '记录已在其他窗口更改，请重新打开记录' : '填写记录读写失败，请检查本机服务和磁盘');
    return response.json();
  }

  function message(text, error = false) {
    $('record-state').textContent = text;
    $('record-state').classList.toggle('error', error);
  }

  function fail(e) {
    message(e.message, true);
    console.error(e);
    return false;
  }

  function controls() {
    const status = active?.status;
    $('record-new').hidden = !status;
    $('record-finish').hidden = !status || status === '已完成';
    $('record-discard').hidden = !active?.can_discard;
    const last = rows.find(r => r.status !== '已完成');
    $('record-resume').hidden = !!status || !last;
    if (last) {
      $('record-resume').textContent = '继续填写：' + label(last);
      $('record-resume').onclick = () => open(last.id);
    }
  }

  function start(record = {}) {
    active = {id: uid(), revision: 0, ...record, saved: JSON.stringify(capture())};
    loadedSource = currentStep > 0 || record.data?.edited ? source() : null;
    message(active.status || '');
    controls();
  }

  function changed(data) {
    const prev = JSON.parse(active.saved);
    // 入口选择不代表开始填写；尤其不能为批量总目录建一条单项目草稿。
    const content = item => {
      const {batch_root_dir, manifest_file, ...paths} = item.paths;
      return JSON.stringify([item.ui, paths]);
    };
    if (content(prev) !== content(data)) return true;
    return active.status && active.status !== '已完成' &&
      (prev.step !== data.step || prev.tab !== data.tab || prev.edited !== data.edited);
  }

  function snapshot() {
    const data = capture();
    if (currentStep > 0) loadedSource = source();
    if (loadedSource === source()) data.edited = true;
    return data;
  }

  function payload(item, action, data) {
    return {writer, seq: ++sequence, revision: item.revision, action, data};
  }

  async function write(item, action, data) {
    const result = await api(item.id, payload(item, action, data));
    if (action === 'delete') return;
    Object.assign(item, result, {saved: JSON.stringify(data)});
    if (active === item) {
      controls();
      message(`${item.status} · 已保存 ${new Date().toLocaleTimeString('zh-CN', {hour12:false})}`);
    }
  }

  async function save(action = 'save', data, force = false) {
    if (!active) return true;
    const item = active;
    while (pending) {
      if (!await pending) return false;
    }
    if (active !== item) return false;
    data ??= snapshot();
    if (!force && action === 'save' && !changed(data)) return true;
    pending = write(active, action, data).then(() => true).catch(fail);
    const ok = await pending;
    pending = null;
    return ok;
  }

  function flush() {
    if (!active) return;
    const data = snapshot();
    if (!changed(data)) return;
    navigator.sendBeacon(`${endpoint}/${active.id}`, new Blob([JSON.stringify(payload(active, 'save', data))], {type:'application/json'}));
  }

  async function leave() {
    if (!await save()) return false;
    active = null;
    return true;
  }

  function label(row) {
    return [row.unit, row.name].filter(Boolean).join(' · ') || '未命名项目';
  }

  async function refresh() {
    rows = await api();
    controls();
  }

  async function open(id) {
    if (!await leave()) return;
    location.replace(location.pathname + '?record=' + id);
  }

  function render() {
    const query = $('record-search').value.trim().toLowerCase();
    const filter = $('record-filter').value;
    const list = $('record-rows');
    list.replaceChildren();
    for (const row of rows) {
      if ((filter && row.status !== filter) || !label(row).toLowerCase().includes(query)) continue;
      const line = document.createElement('div');
      line.className = 'record-row';
      const title = document.createElement('span');
      title.textContent = `${label(row)}\n${row.status}　${row.updated.slice(0, 16)}`;
      const edit = document.createElement('button');
      edit.textContent = row.status === '已完成' ? '重新编辑' : '继续填写';
      edit.onclick = () => open(row.id);
      const del = document.createElement('button');
      del.textContent = '删除';
      del.onclick = async () => {
        if (!confirm(`确认删除“${label(row)}”的填写记录（含完成版）？不会删除文档。`)) return;
        try {
          await write(row, 'delete');
          if (active?.id === row.id) { active = null; location.reload(); return; }
          await refresh();
          render();
        } catch (e) { $('records').close(); fail(e); }
      };
      line.append(title, edit, del);
      list.append(line);
    }
    if (!list.childElementCount) list.textContent = rows.length ? '没有匹配的填写记录' : '暂无填写记录';
  }

  function restore(id, record, project, system, step = record.status === '已完成' && record.data.step === 2 ? 1 : record.data.step) {
    const data = record.data;
    if (system) {
      Object.assign(system, {loaded:true, ui_state:data.ui, form_data:data.form, report_data:data.report});
      applySystemSnapshot(project, system);
    } else applyUiState(data.ui);
    fields.forEach(el => { if (el.id in data.paths) el.value = data.paths[el.id]; });
    switchEntryMode(data.mode || 'single');
    const tab = document.querySelectorAll('.tab-item')[data.tab];
    if (tab) switchTab(tab, data.tab);
    showStep(step);
    start({id, ...record});
    active.saved = JSON.stringify(snapshot());
  }

  async function resumeBatch(project, system) {
    try {
      await refresh();
      const row = rows.find(r => r.project === project.project_dir && r.system === system.system_id);
      if (!row) return false;
      const record = await api(row.id);
      restore(row.id, record, project, system, currentStep);
      return true;
    } catch (e) { fail(e); return true; }
  }

  async function batchComplete(results) {
    try {
      if (!await save()) return;
      await refresh();
      for (const result of results.filter(r => r.status === 'generated')) {
        const row = rows.find(r => r.project === result.project_dir && r.system === result.system_id);
        if (!row) {
          const project = findProject(result.project_dir);
          const system = project?.systems.find(s => s.system_id === result.system_id);
          if (!system) continue;
          const item = system === getCurrentSystem() ? active : {id:uid(), revision:0};
          const data = system === getCurrentSystem() ? snapshot() : {
            project:project.project_dir, system:system.system_id, mode:'batch', step:1, tab:0,
            ui:result.ui_state, form:result.form_data, report:result.report_data,
            paths:{...capture().paths, project_dir:project.project_dir, project_name:project.project_name,
              old_beian:system.old_beian || '', old_report:system.old_report || '', survey:system.survey || '',
              output_dir:system.output_dir || project.output_dir || project.project_dir},
          };
          await write(item, 'complete', data);
          continue;
        }
        const item = active?.id === row.id ? active : row;
        const {data} = await api(row.id);
        // 批量生成使用的是项目文件里的数据，不能把尚未写入项目的修改也标成完成。
        if (Object.keys(data.ui).every(k => JSON.stringify(data.ui[k]) === JSON.stringify(result.ui_state[k]))) {
          await write(item, 'complete', data);
          if (item === active) active.saved = JSON.stringify(snapshot());
        }
      }
    } catch (e) { fail(e); }
  }

  async function init() {
    const id = new URLSearchParams(location.search).get('record');
    history.replaceState(null, '', location.pathname);
    if (id) {
      const record = await api(id);
      const data = record.data;
      if (data.system) {
        const root = data.paths.batch_root_dir;
        const res = await fetch('/api/scan_batch_root', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({root_dir:root})});
        const scan = await res.json();
        Object.assign(batchState, {mode:'batch', rootDir:root, projects:scan.projects || [], currentProjectDir:data.project, currentSystemId:data.system});
        if (!getCurrentSystem() && getCurrentProject() && data.system.startsWith('manual_')) {
          getCurrentProject().systems.push({system_id:data.system, system_name:data.ui.target_name,
            source_dir:data.project, output_dir:data.paths.output_dir, manual:true, needs_update:true});
        }
        if (!getCurrentSystem()) throw Error('未找到原批量项目或系统，请恢复原目录后重试');
        renderBatchProjectList();
        renderSystemSelector();
      }
      restore(id, record, getCurrentProject(), getCurrentSystem());
    } else start();
    await refresh();
  }

  $('record-list').onclick = async () => {
    if (!await save()) return;
    try { await refresh(); render(); $('records').showModal(); } catch (e) { fail(e); }
  };
  $('record-close').onclick = () => $('records').close();
  $('record-search').oninput = $('record-filter').onchange = render;
  $('record-new').onclick = async () => { if (await leave()) location.reload(); };
  $('record-finish').onclick = () => save('complete');
  $('record-discard').onclick = async () => {
    if (!confirm('放弃当前修改并恢复上次完成的内容？')) return;
    const id = active.id;
    if (await save('discard')) { active = null; location.replace('?record=' + id); }
  };
  document.addEventListener('DOMContentLoaded', () => {
    init().catch(fail);
    setInterval(() => { if (!pending && active && !$('records').open) save(); }, 1000);
    window.addEventListener('pagehide', flush);
  });
  return {capture:() => ({item:active, data:snapshot()}),
    complete:({item, data}) => item === active ? save('complete', data) : write(item, 'complete', data).catch(fail),
    leave, resumeBatch, batchComplete,
    startBatch:() => start(), saveNew:() => save('save', snapshot(), true),
    canContinue:() => loadedSource === source()};
})();
