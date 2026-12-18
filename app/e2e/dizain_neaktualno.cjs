// HEAD 30.11 (пожелания дизайнеров): «Неактуально» в задании → колонка/группа «Неактуально», строка у МОП в «Сегодня», «Понял»;
// в карточке проекта — дизайнер проекта и второй дизайнер, единицы пополам. API — e2e/fake_api.py, экран — vite preview :4173.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/var/tmp'
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)

async function open(b, id, width = 390) {
  const ctx = await b.newContext({ viewport: { width, height: width > 1000 ? 900 : 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage(); p.setDefaultTimeout(20000)
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav button').first().waitFor()
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const re = new RegExp(`^${name}\\s*\\d*$`)
  if (await nav.getByRole('button', { name: re }).waitFor({ timeout: 1500 }).then(() => true, () => false)) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const noScroll = async p => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'горизонтальная прокрутка')

;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const ids = {}
  for (const [tg, name, role, zones, bxu] of [[6000, 'Ануар', 'mop', ['sales'], 4565], [7100, 'Малика', 'designer_asst', ['design'], 4693],
    [7000, 'Глеб', 'lead_designer', ['design'], 4694]]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones, bitrix_user_id: bxu })
  }
  await fetch(API + '/_e2e/consts', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ 'design.unit.xs': 0.5, 'design.unit.s': 1, 'design.unit.m': 2, 'design.unit.l': 4, 'design.unit.xl': 8 }) })
  const a = await call(6000, '/bx/deals/1601/design-tasks', { title: 'Столовая', note: 'Стена 6×3', deadline: '2027-01-20' })
  await call(6000, '/bx/deals/1601/design-tasks', { title: 'Спортзал', deadline: '2027-01-22' })
  await call(7100, `/design/tasks/${a.id}`, { stage: 'work', size: 'm' })
  const sp = (await call(6000, '/bx/deals/1601/design-tasks')).items.find(x => x.title === 'Спортзал')
  await call(7100, `/design/tasks/${sp.id}`, { stage: 'wait', note: 'Две стены' })
  sql(`UPDATE design_tasks SET updated_at = now() - interval '5 days' WHERE id=${sp.id}`)
  const b = await chromium.launch()

  // 0. «Кому написать»: клиент молчит 5 дней — готовый текст и переписка
  const d0 = await open(b, 7100)
  await tab(d0, 'Дизайн')
  const nd = d0.locator('.dtnudge .dtnrow', { hasText: 'Спортзал' })
  await nd.waitFor()
  assert.match(await nd.textContent(), /клиент молчит 5 дней.*удалось посмотреть эскиз/)
  await d0.locator('.dtnudge').scrollIntoViewIfNeeded(); await d0.waitForTimeout(300)
  await noScroll(d0)
  await d0.screenshot({ path: `${shots}/dz30-0-komu-napisat.png` })
  await d0.context().close()

  // 1. Дизайнер (телефон): карточка задания → «Неактуально» → причина
  const d = await open(b, 7100)
  await tab(d, 'Дизайн')
  await d.locator('.dtrow', { hasText: 'Столовая' }).first().click()
  await d.locator('.sheetbox').getByRole('button', { name: 'Неактуально' }).click()
  const ds = d.locator('.sheetbox', { hasText: 'Почему' })
  await ds.getByRole('button', { name: 'Клиент слился' }).click()
  await ds.locator('textarea').fill('Не отвечает неделю')
  await d.waitForTimeout(300)
  await d.screenshot({ path: `${shots}/dz30-1-neaktualno.png` })
  await ds.getByRole('button', { name: 'Снять задание' }).click()
  await d.locator('.dtstage.drop').waitFor()
  assert.match(await d.locator('.dtstage.drop').textContent(), /Неактуально · 1/)
  await d.locator('.dtstage.drop .dtfold').click()
  await d.locator('.dtstage.drop .dtrow', { hasText: 'Столовая' }).waitFor()
  await d.locator('.dtstage.drop').scrollIntoViewIfNeeded()
  await noScroll(d)
  await d.screenshot({ path: `${shots}/dz30-2-doska-telefon.png` })

  // 2. МОП: строка в «Сегодня» → карточка сделки → «Понял»
  const m = await open(b, 6000)
  const q = m.locator('.qrow', { hasText: 'дизайн снят' })
  await q.waitFor()
  assert.match(await q.textContent(), /№ 1601.*дизайн снят \(Столовая\): клиент слился — Малика/)
  await m.screenshot({ path: `${shots}/dz30-3-mop-segodnya.png` })
  await q.locator('.qmain').click()
  const box = m.locator('.dtdeal .dtdrop')
  await box.waitFor()
  assert.match(await box.textContent(), /Клиент слился · Не отвечает неделю/)
  await box.scrollIntoViewIfNeeded(); await m.waitForTimeout(300)
  await m.screenshot({ path: `${shots}/dz30-4-mop-sdelka.png` })
  await box.getByRole('button', { name: 'Понял' }).click()
  await box.getByText('Отмечено').waitFor()
  const t = (await call(6000, '/bx/deals/1601/design-tasks')).items.find(x => x.id === a.id)
  assert.ok(t.drop.seen)

  // 3. Компьютер: канбан с колонкой «Неактуально»
  const g = await open(b, 7000, 1440)
  await tab(g, 'Дизайн')
  await g.locator('.dtcol.drop').waitFor()
  assert.match(await g.locator('.dtcol.drop .khead').textContent(), /Неактуально\s*1/)
  await g.locator('.dtcol.drop .dtfold').click()
  await g.locator('.dtcol.drop .kc', { hasText: 'Столовая' }).waitFor()
  await g.screenshot({ path: `${shots}/dz30-5-kanban.png` })

  // 4. Карточка проекта: дизайнер проекта + второй, 2 единицы пополам
  sql(`INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1700, '1700 · ШКОЛА — ШЫМКЕНТ', 'Шымкент', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING`)
  sql(`INSERT INTO design_sizes (deal_id, size) VALUES (1700, 'm') ON CONFLICT (deal_id) DO UPDATE SET size='m'`)
  const h = await open(b, 7000)
  await h.locator('nav button', { hasText: 'Проекты' }).click()
  await h.locator('.pcard', { hasText: '1700' }).first().click()
  const dz = h.locator('.dzdes')
  await dz.waitFor()
  await dz.getByRole('button', { name: 'Назначить' }).click()
  await dz.locator('select').first().selectOption({ label: 'Малика' })
  await dz.locator('select').nth(1).selectOption({ label: 'Глеб' })
  assert.match(await dz.locator('.dzsplit').textContent(), /Малика 1 ед\. · Глеб 1 ед\./)
  await dz.scrollIntoViewIfNeeded(); await h.waitForTimeout(300)
  await noScroll(h)
  await h.screenshot({ path: `${shots}/dz30-6-proekt-dva.png` })
  await dz.getByRole('button', { name: 'Сохранить' }).click()
  await dz.getByText('Второй дизайнер:').waitFor()
  assert.match(await dz.textContent(), /Малика · 1 ед\..*Второй дизайнер: Глеб · 1 ед\..*За проект 2 ед\./)
  await h.waitForTimeout(300)
  await h.screenshot({ path: `${shots}/dz30-7-proekt-sohraneno.png` })
  const o = await call(7000, '/design/object/1700')
  assert.deepStrictEqual(o.designers.map(x => [x.full_name, x.share, x.lead]), [['Малика', 0.5, true], ['Глеб', 0.5, false]])
  await b.close()
  console.log('OK: «Неактуально» → МОП видит и отмечает; канбан с колонкой; дизайнер проекта и второй дизайнер пополам')
})().catch(e => { console.error('FAIL', e.message); process.exit(1) })
