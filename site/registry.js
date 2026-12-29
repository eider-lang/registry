// The package list, from the same index that eider-pkg reads. Records come from other people's repositories: their
// text is only ever set as text, and a link has to be https.
const $ = (id) => document.getElementById(id)
const el = (tag, cls, ...kids) => {
  const e = document.createElement(tag)
  if (cls) e.className = cls
  e.append(...kids)
  return e
}
const newer = (a, b) => {
  const [x, y] = [a, b].map((v) => v.version.split(/[-+]/)[0].split('.').map(Number))
  return x[0] - y[0] || x[1] - y[1] || x[2] - y[2]
}

// One entry per repository: its newest version that is not withdrawn, or its newest if all are.
function newest(records) {
  const by = new Map()
  for (const r of records) {
    const old = by.get(r.source)
    if (!old || (!!old.yanked === !!r.yanked ? newer(r, old) > 0 : !r.yanked)) by.set(r.source, r)
  }
  return [...by.values()].sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))
}

function item(p, shared) {
  const link = el('a', '', p.name)
  if (p.source.startsWith('https://')) link.href = p.source.replace(/\.git$/, '')
  const uses = p.uses.length ? 'Uses ' + p.uses.join(', ') : 'Uses no capabilities'
  const about = el('div', '', el('p', '', p.description), el('p', 'uses', uses))
  if (shared) about.append(el('p', 'uses', p.source))
  const li = el('li', '', el('div', '', el('h3', '', link), el('p', 'version', p.version)), about)
  if (p.yanked) about.append(el('p', 'yanked', 'Withdrawn: ' + (p.yanked.reason ?? p.yanked)))
  else {
    // A name that two repositories have does not say which one is meant; the address does.
    const command = 'eider add ' + p.name + (shared ? ` --git ${p.source} --version ${p.version}` : '')
    const add = el('button', 'add', shared ? 'Copy eider add' : command)
    add.type = 'button'
    add.title = 'Copy the command'
    add.addEventListener('click', async () => {
      const text = add.textContent
      try { await navigator.clipboard.writeText(command); add.textContent = 'Copied' } catch { add.textContent = 'Copy failed' }
      setTimeout(() => { add.textContent = text }, 1500)
    })
    li.append(add)
  }
  li.dataset.text = [p.name, p.description, p.source, ...p.uses].join(' ').toLowerCase()
  return li
}

function filter() {
  const words = $('q').value.toLowerCase().split(/\s+/).filter(Boolean)
  let n = 0
  for (const li of $('list').children) {
    li.hidden = !words.every((w) => li.dataset.text.includes(w))
    if (!li.hidden) n++
  }
  $('count').textContent = n ? `${n} ${n === 1 ? 'package' : 'packages'}` : 'No package matches. Try fewer or shorter words.'
}

try {
  const r = await fetch('v1/index.jsonl')
  if (!r.ok) throw new Error('HTTP ' + r.status)
  const packages = newest((await r.text()).split('\n').filter(Boolean).map((l) => JSON.parse(l)).filter((p) => p.v === 1))
  const same = (p) => packages.filter((q) => q.name === p.name).length > 1
  $('list').append(...packages.map((p) => item(p, same(p))))
  $('q').value ||= new URLSearchParams(location.search).get('q') ?? ''
  $('q').addEventListener('input', filter)
  filter()
} catch (e) {
  $('count').textContent = `The list did not load (${e.message}). Reload the page, or run eider search.`
}
