'use strict';
// Окно «Моды Hvoya»: моды нашей студии из репозитория mods (использует хелперы из app.js).

function openStudio() {
  let data = null, target = null;
  const body = h('div', { class: 'modal-b' });
  const onTask = ev => { if (ev.done) load(); };
  listeners.task.add(onTask);
  const m = modal({ title: 'Моды Hvoya', cls: 'mid', body, onclose: () => listeners.task.delete(onTask) });

  const draw = () => {
    body.innerHTML = '';
    const fits = S.instances.filter(i => data.mods.some(mod => i.id in mod.instances));
    if (target === null || (target && !fits.some(i => i.id === target))) {
      target = (fits.find(i => i.id === S.selected) || fits[0] || { id: '' }).id;
    }
    const sel = h('select', { class: 'input', onchange: e => { target = e.target.value; draw(); } },
      fits.map(i => h('option', { value: i.id }, `${i.name} — ${i.mc} ${LOADER_NAMES[i.loader]}`)),
      h('option', { value: '' }, 'Новая сборка под мод'));
    sel.value = target;
    body.append(h('div', { class: 'field' }, h('label', null, 'Куда ставить'), sel));
    if (!data.mods.length) body.append(h('div', { class: 'muted' }, 'Модов пока нет.'));
    data.mods.forEach(mod => body.append(card(mod)));
  };

  const card = mod => {
    const state = target ? mod.instances[target] : null;
    const fitsTarget = !target || target in mod.instances;
    const busy = [...S.tasks.values()].some(t => t.title === `Установка ${mod.name}`);
    const label = busy ? 'Устанавливается…' : !fitsTarget ? 'Не для этой версии' : state === 'installed' ? 'Установлен'
      : state === 'update' ? 'Обновить' : 'Установить';
    return h('div', { class: 'card studio-mod' },
      h('div', { class: 'cic', style: mod.icon ? { backgroundImage: `url(${mod.icon})` } : null }, mod.icon ? null : icon('box')),
      h('div', { class: 'cmain' },
        h('h4', null, mod.name, h('span', { class: 'muted' }, mod.version)),
        h('div', null, mod.description),
        mod.howto ? h('div', { class: 'hint' }, mod.howto) : null,
        h('div', { class: 'chips' }, mod.minecraft.map(v => h('span', { class: 'chip' }, v)),
          h('span', { class: 'chip ld-' + mod.loader }, LOADER_NAMES[mod.loader]))),
      h('button', { class: 'btn' + (state === 'installed' ? '' : ' primary'), disabled: busy || !fitsTarget || state === 'installed',
        onclick: async e => {
          e.currentTarget.disabled = true;
          await safe(call('studio_install', mod.id, mod.name, target || null));
          if (!target) m.close();
        } }, icon(state === 'installed' ? 'check' : 'download'), label));
  };

  const load = async () => {
    try { data = await call('studio_mods'); draw(); } catch (e) {
      body.innerHTML = '';
      body.append(h('div', { class: 'list-empty' }, icon('alert', 'lg'), e.message,
        h('button', { class: 'btn', onclick: () => { body.innerHTML = ''; body.append(spinner()); load(); } }, icon('refresh'), 'Повторить')));
    }
  };
  body.append(spinner());
  load();
}
