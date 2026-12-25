// Сквозной тест «Замер на объекте» (HEAD 18.12, идея Ануара — «анкета для встречи»): МОП в карточке сделки заполняет
// стены с размерами и фото, поверхность, услугу и пожелания → площадь считается сама → замер виден дизайнеру.
// API — e2e/fake_api.py (Битрикс и Диск подменены); экран — vite preview :4173.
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

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, timezoneId: 'Asia/Almaty' })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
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
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64')

;(async () => {
  const b = await chromium.launch()
  try {
    await call(1000, '/register', { full_name: 'HEAD' })
    const ids = {}
    for (const [tg, name, role, zones, bxu] of [[6000, 'Ануар', 'mop', ['sales'], 4565], [7100, 'Малика', 'designer_asst', ['design'], 4693]]) {
      ids[tg] = (await call(tg, '/register', { full_name: name })).id
      await call(1000, `/people/${ids[tg]}`, { role_code: role, zones, bitrix_user_id: bxu })
    }
    const m = await open(b, 6000)
    await tab(m, 'Сделки')
    await m.locator('.card input[placeholder^="Номер"]').fill('1601')
    await m.locator('.kc', { hasText: '№ 1601' }).first().click()
    await m.locator('.steps div', { hasText: 'Клиент' }).click()
    await m.getByRole('button', { name: '📐 Замер на объекте' }).click()
    const s = m.locator('.sheetbox')
    await s.getByText('2. Помещения и стены').waitFor()
    await s.getByPlaceholder('Детский сад, кофейня').fill('Кофейня, сеть из трёх точек')
    await s.getByPlaceholder('Имя, должность').fill('Бауыржан, завхоз')
    // стена 1: 4,5 × 3, минус дверь 1,5 → 12 м²; фото из галереи
    const w1 = s.locator('.mswall').nth(0)
    await w1.getByPlaceholder('Например: холл').fill('Зал')
    await w1.getByPlaceholder('4,5').fill('4,5'); await w1.getByPlaceholder('3', { exact: true }).fill('3'); await w1.getByPlaceholder('окна').fill('1,5')
    await w1.locator('input[type=file]').last().setInputFiles({ name: 'zal.png', mimeType: 'image/png', buffer: PNG })
    await w1.locator('.pics img').waitFor()
    // стена 2: та же зона подставилась, две одинаковые 6 × 2,8 → 33,6 м²
    await s.getByRole('button', { name: '+ Стена' }).click()
    const w2 = s.locator('.mswall').nth(1)
    assert.strictEqual(await w2.getByPlaceholder('Например: холл').inputValue(), 'Зал', 'помещение прошлой стены подставилось')
    await w2.getByPlaceholder('4,5').fill('6'); await w2.getByPlaceholder('3', { exact: true }).fill('2,8'); await w2.getByPlaceholder('1', { exact: true }).fill('2')
    assert.match(await s.locator('.mstotal').textContent(), /45,6 м²/)
    for (const x of ['Гипсокартон', 'Нужна шпаклёвка / грунт', '3–5 м: стремянка / вышка', 'Розетки, выключатели', 'Только ночью / после закрытия', 'Роспись', 'Логотип в векторе', '1–3 млн'])
      await s.getByRole('button', { name: x, exact: true }).click()
    await s.getByPlaceholder('Сюжет, стиль').fill('Кофейные зёрна и город, тёплые цвета, логотип на главной стене')
    await fits(m, 'окно замера')
    await s.locator('.mswall').nth(0).scrollIntoViewIfNeeded()
    await m.screenshot({ path: `${shots}/zamer-1-steny.png` })
    await s.locator('.mssave').scrollIntoViewIfNeeded()
    await m.screenshot({ path: `${shots}/zamer-2-usloviya.png` })
    assert.ok(await s.getByRole('button', { name: /Площадь в сделку · 45,6 м²/ }).count(), 'кнопка площади в сделку (в сделке 120 м²)')
    await s.getByRole('button', { name: 'Сохранить замер' }).click()
    await m.locator('.toast', { hasText: 'Замер сохранён: 45,6 м²' }).waitFor()
    const view = m.locator('.msview')
    await view.waitFor()
    assert.match(await view.textContent(), /Замер · Ануар.*Зал.*Итого.*45,6 м².*Гипсокартон.*Кофейные зёрна/)
    await view.scrollIntoViewIfNeeded()
    await fits(m, 'замер в карточке сделки')
    await m.screenshot({ path: `${shots}/zamer-3-v-sdelke.png` })

    // сервер: стены, площадь, фото стены 1 в материалах дизайна
    let g
    for (let i = 0; i < 20; i++) { g = await call(7100, '/objects/1601/measure'); if (g.photos.length) break; await new Promise(r => setTimeout(r, 300)) }
    assert.strictEqual(g.area, 45.6)
    assert.deepStrictEqual(g.data.walls.map(w => w.area), [12, 33.6])
    assert.deepStrictEqual(g.photos.map(p => p.wall), [1], 'фото стены 1 ушло')
    assert.ok((await call(7100, '/objects/1601/files?kind=brief')).some(f => /Замер стена 1/.test(f.name)), 'фото — в материалах дизайна')
    console.log('OK: замер в сделке → стены, площадь 45,6 м², фото, условия → виден дизайнеру')
  } catch (e) { console.error('FAIL', e.message); process.exitCode = 1 } finally { await b.close() }
})()
