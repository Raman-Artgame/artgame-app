// Сквозной тест (HEAD 08.12): «Перенести на другой проект» у расхода — в «Проверке» (Расходы и Правки); в истории проекта — та же кнопка.
// Случай Маликова: расход 3 640 ₸ записан на «КАЛЛИГРАФИЯ ДОРАБОТКА», а был на «ШКОЛА КОСШЫ»; запись отклонена, подано обращение.
// API — e2e/fake_api.py. Ширина iPhone.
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
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "${q}"`).toString().trim()
const RECEIPT = 'data:image/png;base64,' + require('fs').readFileSync(__dirname + '/chek.png').toString('base64')
const uid = () => require('crypto').randomUUID()

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  p.on('dialog', dl => dl.accept('не тот объект'))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav').waitFor()
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.locator('button', { hasText: new RegExp(`^${name}\\d*$`) })
  if (await btn.waitFor({ timeout: 2000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()   // «Ещё»
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман HEAD' })
  const m = (await call(6600, '/register', { full_name: 'Владимир Маликов' })).id
  await call(1000, `/people/${m}`, { role_code: 'artist', zones: ['mural'] })
  psql("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (1690, 'КАЛЛИГРАФИЯ ДОРАБОТКА', 'Астана', 'UC_AV00QK', 'active') ON CONFLICT (id) DO NOTHING")
  psql("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (1711, 'ШКОЛА КОСШЫ', 'Косшы', 'UC_AV00QK', 'active') ON CONFLICT (id) DO NOTHING")
  // 1) расход на проверке: HEAD переносит из «Проверка → Расходы»
  const e1 = await call(6600, '/expenses', { client_uid: uid(), object_id: 1690, zone_code: 'mural', category: 'paint', amount: 2100, paid_by: 'own', receipt: RECEIPT, note: 'кисти Косшы' })
  // 2) случай Маликова: отклонён + обращение «ошибка в расходе»
  const e2 = await call(6600, '/expenses', { client_uid: uid(), object_id: 1690, zone_code: 'mural', category: 'paint', amount: 3640, paid_by: 'own', receipt: RECEIPT, note: 'краска' })
  await call(1000, `/expense/${e2.id}/review`, { approve: false, reason: 'не тот объект' })
  const ap = await call(6600, '/appeals', { client_uid: uid(), kind: 'expense_fix', target_id: e2.id, why: 'Не заметил что выбралась ильинка, расход на косшы' })
  assert(ap.id, JSON.stringify(ap))

  const h = await open(b, 1000)
  await tab(h, 'Проверка')
  await h.locator('.revsec button', { hasText: 'Расходы' }).click()
  let row = h.locator('.expcard', { hasText: 'кисти Косшы' }).first(); await row.waitFor()
  // HEAD 08.12: дата траты и чек крупной кнопкой
  await row.locator('a.receiptbtn', { hasText: 'Открыть чек' }).waitFor()
  assert.match(await row.locator('.expday').textContent(), /\d+ [а-я]+/)
  await row.scrollIntoViewIfNeeded(); await h.screenshot({ path: `${shots}/rashod-data-chek.png` })
  await row.getByText('Перенести на другой проект').click()
  await row.locator('.objsearch input').fill('косшы')
  await row.locator('.movelist button', { hasText: '№1711' }).click()
  await row.scrollIntoViewIfNeeded(); await h.screenshot({ path: `${shots}/rashod-perenos-1-vybor.png` })
  await row.getByRole('button', { name: 'Перенести расход' }).click()
  await h.getByText(/Перенесено: №1711/).waitFor()
  row = h.locator('.expcard', { hasText: 'кисти Косшы' }).first()
  await row.getByText(/↪ перенесён: №1690 · КАЛЛИГРАФИЯ ДОРАБОТКА → №1711 · ШКОЛА КОСШЫ · Раман HEAD/).waitFor()
  assert.match(await row.textContent(), /ШКОЛА КОСШЫ/)
  await row.scrollIntoViewIfNeeded(); await h.screenshot({ path: `${shots}/rashod-perenos-2-gotovo.png` })
  assert.equal(psql(`SELECT object_id FROM expenses WHERE id=${e1.id}`), '1711')

  // HEAD 08.12: «утвердить пачкой всё, что проверил бот» — только ✓ бота, траты с ⚠ остаются
  const e3 = await call(6600, '/expenses', { client_uid: uid(), object_id: 1711, zone_code: 'mural', category: 'paint', amount: 1500, paid_by: 'own', receipt: RECEIPT, note: 'валик' })
  const e4 = await call(6600, '/expenses', { client_uid: uid(), object_id: 1711, zone_code: 'mural', category: 'paint', amount: 900, paid_by: 'own', receipt: RECEIPT, note: 'скотч' })
  psql(`INSERT INTO expense_receipt_checks (expense_id, status, checked_at) VALUES (${e1.id}, 'ok', now()), (${e3.id}, 'ok', now())`)
  psql(`INSERT INTO expense_receipt_checks (expense_id, status, flags, checked_at) VALUES (${e4.id}, 'warn', jsonb_build_array(jsonb_build_object('code', 'amount', 'text', 'На чеке 600 ₸, вписано 900 ₸')), now())`)
  await tab(h, 'Пульт'); await tab(h, 'Проверка')
  await h.locator('.revsec button', { hasText: 'Расходы' }).click()
  const bulk = h.locator('button.bulkexp'); await bulk.waitFor()
  assert.match(await bulk.textContent(), /2 на 3\s600/)
  await h.locator('.expcard', { hasText: 'скотч' }).getByText(/На чеке 600/).waitFor()
  await h.screenshot({ path: `${shots}/rashod-kartochki.png`, fullPage: true })
  await bulk.click()
  await h.locator('.expcard', { hasText: 'валик' }).waitFor({ state: 'detached' })
  assert.equal(psql(`SELECT string_agg(status, ',' ORDER BY id) FROM expenses WHERE id IN (${e1.id}, ${e3.id}, ${e4.id})`), 'approved,approved,submitted')
  await h.screenshot({ path: `${shots}/rashod-posle-pachki.png` })

  // Правки: обращение Маликова — перенос прямо в карточке, потом ✓
  await h.locator('.revsec button', { hasText: 'Правки' }).click()
  row = h.locator('.row', { hasText: 'Владимир Маликов' }).first(); await row.waitFor()
  await row.getByText('Перенести на другой проект').click()
  await row.locator('.objsearch input').fill('косшы')
  await row.locator('.movelist button', { hasText: '№1711' }).click()
  await row.getByRole('button', { name: 'Перенести расход' }).click()
  await h.getByText(/Перенесено: №1711/).waitFor()
  row = h.locator('.row', { hasText: 'Владимир Маликов' }).first()
  await row.getByText(/↪ перенесён: №1690/).waitFor()
  await row.scrollIntoViewIfNeeded(); await h.screenshot({ path: `${shots}/rashod-perenos-3-obrashchenie.png` })
  await row.locator('.seg button').first().click()
  await h.getByText('Владимир Маликов').waitFor({ state: 'detached' })
  assert.equal(psql(`SELECT object_id||'/'||status FROM expenses WHERE id=${e2.id}`), '1711/approved')
  assert.equal(psql("SELECT count(*) FROM audit_log WHERE action='expense_move'"), '2')

  // история проекта: перенос и кнопка — pytest test_move_expense (/objects/{id}/history)
  const noSide = await h.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)
  assert.ok(noSide, 'нет прокрутки вбок')
  console.log('OK expense move: review, appeal')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
