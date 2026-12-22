// Глеб (HEAD 05.12): «оклад 300 остаётся + сверхурочные 1500, единицы убираем; после 9 ч за день».
// HEAD 22.12: смены у дизайнеров нет. В «Правилах игры» — схема оплаты с примером.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const fs = require('fs')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/mnt/project-files/app-core/screens/2026-12-05-gleb-rabochiy-den'
fs.mkdirSync(shots, { recursive: true })
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -q`, { input: q })
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)
// ключи «Значений» как в таблице на 05.12 (с датой «Изменено»)
const V = { 'shift.hours': 10, 'pay.design.lead.month': 300000, 'pay.design.norm_units': 15, 'pay.design.unit_over': 10000, 'pay.design.catalog': 5000,
  'pay.design.ext_pct': 30, 'pay.design.ext_own_pct': 40, 'design.unit.xs': '0,5', 'design.unit.s': 1, 'design.unit.m': 2, 'design.unit.l': 4, 'design.unit.xl': 8,
  'pay.final_day': 5, 'pay.design.lead.day_hours': 9, 'pay.design.lead.overtime_hour': 1500, 'pay.artist.shift': 15000, 'pay.artist.hour': 1500 }

async function open(b, id, width = 390) {
  const ctx = await b.newContext({ viewport: { width, height: width > 500 ? 900 : 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.addInitScript(() => { try { sessionStorage.setItem('artgame.team.v', 'people') } catch { /* */ } })
  await p.goto('http://127.0.0.1:4173/')
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const re = new RegExp(`^${name}\\s*\\d*$`)
  await nav.locator('button').first().waitFor()
  if (await nav.getByRole('button', { name: re }).waitFor({ timeout: 1500 }).then(() => true, () => false)) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

;(async () => {
  const vals = Object.fromEntries(Object.entries(V).map(([k, v]) => [k, { value: String(v), status: 'Утверждено', who: 'head', changed: '05.12.2026' }]))
  psql(`INSERT INTO constants_versions (checksum, values) VALUES (md5(random()::text), '${JSON.stringify(vals)}');`)
  await call(1000, '/register', { full_name: 'HEAD' })
  const g = await call(7302, '/register', { full_name: 'Глеб Тестов' })
  psql(`UPDATE shifts SET status='cancelled' WHERE status='open' AND person_id=${g.id};`)   // повторный прогон
  await call(1000, `/people/${g.id}`, { role_code: 'lead_designer', zones: ['design'] })
  const b = await chromium.launch()
  const me = await open(b, 7302)
  // HEAD 22.12: «у дизайнера смену убираем» — вкладки «Смена» нет, в «Не внёс вовремя» только расход
  await me.locator('nav').getByRole('button', { name: 'Дизайн' }).waitFor()
  assert.strictEqual(await me.getByRole('button', { name: 'Смена', exact: true }).count(), 0)
  await me.screenshot({ path: `${shots}/1-dizainer-bez-smeny.png` })
  await tab(me, 'Кабинет')
  await me.getByRole('button', { name: 'Не внёс вовремя' }).click()
  await me.getByText('Почему не внёс вовремя').waitFor()
  assert.strictEqual(await me.getByRole('button', { name: 'Смену', exact: true }).count(), 0)
  assert.strictEqual(await me.getByText('Сделано, м²').count(), 0)
  // день, начатый до правки, можно закончить: вкладка появляется, пока он открыт
  psql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, status, kind, task, role_code)
        VALUES (gen_random_uuid(), ${g.id}, 0, 'design', now() - interval '3 hours', 'open', 'workshop', 'Рабочий день', 'lead_designer');`)
  await me.reload(); await tab(me, 'Смена')
  await me.locator('.dzrep').waitFor()
  psql(`UPDATE shifts SET status='cancelled' WHERE status='open' AND person_id=${g.id};`)
  await me.reload()
  await tab(me, 'Кабинет')
  await me.locator('.dutyfold .head').first().click()
  const pay = me.locator('.dutyfold .card.duty.payrules')
  await pay.locator('.payex-total').waitFor()
  const t = (await pay.innerText()).replace(/\u00a0/g, ' ')
  assert.ok(t.includes('324 000 ₸') && t.includes('сверхурочные') && !t.includes('сверх нормы'), t)
  await pay.screenshot({ path: `${shots}/3-gleb-pravila-oplata.png` })
  // Доп. задания (HEAD 05.12): Глеб сам описал → HEAD ставит сумму → «Готово» → «Принять»
  await call(1000, `/people/${g.id}`, { extra_tasks: true })
  await me.reload(); await tab(me, 'Задачи от HEAD')
  const xt = me.locator('.card.xtasks')
  await xt.getByRole('button', { name: '+ Новая задача' }).click()
  await xt.locator('input').first().fill('Вывеска для шоурума')
  await xt.locator('textarea').fill('Макет вывески 3×1 м, как HEAD объяснил устно: логотип и неон')
  await xt.locator('input[type=date]').fill('2026-12-20')
  await fits(me, 'Глеб, доп. задание')
  await xt.screenshot({ path: `${shots}/4-gleb-predlozhit.png` })
  await xt.getByRole('button', { name: 'Отправить HEAD' }).click()
  await xt.getByText('ждёт HEAD').waitFor()
  const h = await open(b, 1000)
  const hx = h.locator('.card.xtasks')
  await hx.getByText('Вывеска для шоурума').waitFor()
  await hx.locator('input[type=number]').fill('30000')
  await fits(h, 'HEAD, Пульт')
  await hx.screenshot({ path: `${shots}/5-head-summa.png` })
  await hx.getByRole('button', { name: 'Беру в работу' }).click()
  await hx.getByText('в работе').waitFor()
  await me.reload(); await tab(me, 'Задачи от HEAD')
  await xt.getByRole('button', { name: 'Готово' }).click()
  await xt.locator('textarea').fill('Макет готов, файлы в печать на Диске')
  await xt.getByRole('button', { name: 'Отправить на приёмку' }).click()
  await xt.getByText('на приёмке').waitFor()
  await h.reload()
  await hx.getByRole('button', { name: /Принять/ }).waitFor()
  await hx.screenshot({ path: `${shots}/6-head-priemka.png` })
  await hx.getByRole('button', { name: /Принять/ }).click()
  await me.reload(); await tab(me, 'Задачи от HEAD')
  await xt.getByText('принято').first().waitFor()
  assert.ok((await xt.innerText()).replace(/\u00a0/g, ' ').includes('30 000 ₸'))
  await xt.screenshot({ path: `${shots}/7-gleb-prinyato.png` })
  await b.close()
  console.log('rabochiy_den ok')
})().catch(e => { console.error(e); process.exit(1) })
