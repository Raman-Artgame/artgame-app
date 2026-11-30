// Сквозной тест «Учёба» дизайнера (HEAD 30.11): учебник дизайнера с тестами — первым чипом, разделы места (Этапы, Проверка,
// Файлы, Каталог XS, Бренд) — чипами рядом; «Обучение» и старый «Тест» места спрятаны. У HEAD — чип «Учебник дизайнера».
// Нужен API с ARTGAME_CONTENT_KEY (fake_api.py) и `npx vite preview --port 4173`. Скриншоты — в SHOTS (по умолчанию /var/tmp).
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

async function open(b, id, vp, scale = 1) {
  const ctx = await b.newContext({ viewport: vp, deviceScaleFactor: scale })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } }
    localStorage.removeItem('artgame.study.dz'); localStorage.removeItem('artgame.place') }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav').getByRole('button', { name: 'Учёба', exact: true }).click()
  return { p, ctx }
}
const settle = p => p.waitForFunction(() => [...document.images].every(i => i.complete || i.loading === 'lazy'), null, { timeout: 15000 }).then(() => p.waitForTimeout(400))

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const g = await call(2500, '/register', { full_name: 'Глеб Фокин' })
  await call(1000, `/people/${g.id}`, { role_code: 'lead_designer', zones: ['design'] })
  const m = await call(2501, '/register', { full_name: 'Малика' })
  await call(1000, `/people/${m.id}`, { role_code: 'designer_asst', zones: ['design'] })

  const book = await call(2501, '/study/dz')
  assert.deepStrictEqual(book.levels, ['Дизайнер', 'Главный дизайнер'])
  assert.strictEqual(book.mods.length, 9)
  const total = Object.values(book.qcount).reduce((a, x) => a + x, 0)
  assert.ok(total >= 150, 'вопросов ' + total)
  assert.ok(!JSON.stringify(book).includes('оплачен на 100%'))
  assert.ok(JSON.stringify(book).includes('по константам от 30.11.2026'))
  assert.strictEqual((await call(2501, '/study/dz/me')).rank, 1)
  assert.strictEqual((await call(2500, '/study/dz/me')).rank, 2)
  const r = await call(2501, '/study/dz/round?ch=03')
  assert.strictEqual(r.q.length, 10)

  for (const [vp, tag, scale] of [[{ width: 390, height: 844 }, 'tel', 2], [{ width: 1600, height: 1000 }, 'pk', 1]]) {
    const { p, ctx } = await open(b, 2501, vp, scale)
    // учебник — первый и открыт сразу
    await p.locator('.placechips button').first().filter({ hasText: 'Учебник и тесты' }).waitFor()
    await p.locator('.stu-hero h1', { hasText: 'Учебник дизайнера' }).waitFor()
    const chips = await p.locator('.placechips button').allInnerTexts()
    assert.deepStrictEqual(chips, ['Учебник и тесты', 'Этапы', 'Проверка', 'Файлы', 'Каталог XS', 'Бренд'])
    await settle(p)
    await p.screenshot({ path: `${shots}/dzu-${tag}-1-oblozhka.png` })
    // глава 2 — задание от МОП
    await p.locator('.stu-card', { hasText: 'Задание от МОП' }).click()
    await p.locator('.stu-hero h1', { hasText: 'Задание от МОП' }).waitFor()
    await settle(p)
    await p.screenshot({ path: `${shots}/dzu-${tag}-2-glava02.png` })
    // глава 3 — единицы, пример расчёта
    await p.evaluate(() => window.scrollTo(0, 0))
    if (tag === 'pk') await p.locator('.stu-toc a', { hasText: 'Категории и единицы' }).click()
    else await p.locator('.stu-chips button', { hasText: '03' }).click()
    await p.locator('.stu-hero h1', { hasText: 'Категории' }).waitFor()
    await p.locator('#stu-p3-2').scrollIntoViewIfNeeded()
    await p.evaluate(() => window.scrollBy(0, -80))
    await p.waitForTimeout(300)
    await p.screenshot({ path: `${shots}/dzu-${tag}-3-edinicy.png` })
    const rd = p.locator('.stu-end button', { hasText: 'Глава прочитана' })
    if (await rd.count()) await rd.click()
    await p.locator('.stu-end .ok').waitFor()
    // тест главы 3
    await p.locator('.stu-end button', { hasText: 'Пройти тест' }).click()
    await p.locator('.stu-qcard h3').waitFor()
    await p.screenshot({ path: `${shots}/dzu-${tag}-4-vopros.png` })
    for (let i = 0; i < 10; i++) {
      await p.locator('.stu-opt').nth(i % 2).click()
      await p.locator('.stu-why').waitFor()
      if (i === 0) await p.screenshot({ path: `${shots}/dzu-${tag}-5-razbor.png` })
      await p.locator('.stu-qbot button').click()
    }
    await p.locator('.stu-qcard.sum').waitFor()
    await p.locator('.stu-qcard.sum button', { hasText: 'К списку тестов' }).click()
    await p.locator('.stu-qgrid').waitFor()
    await p.waitForTimeout(300)
    await p.screenshot({ path: `${shots}/dzu-${tag}-6-testy.png` })
    // словарь — глава 9
    await p.locator('.stu-tabs button', { hasText: 'Словарь' }).click()
    await p.locator('.stu-dict').waitFor()
    // раздел места «Этапы»: оплаты дизайна на входе нет
    await p.locator('.placechips button', { hasText: 'Этапы' }).click()
    const fr = p.frameLocator('iframe.placeframe')
    await fr.locator('text=01 · Бриф').first().waitFor()
    const txt = await fr.locator('body').innerText()
    assert.ok(!txt.includes('оплачен на 100%') && !txt.includes('после договора и оплаты'), 'в «Этапах» осталась оплата дизайна')
    assert.ok(txt.includes('в 2026 дизайн входит в стоимость'))
    await p.waitForTimeout(500)
    await p.screenshot({ path: `${shots}/dzu-${tag}-7-etapy.png` })
    await ctx.close()
  }
  const me = await call(2501, '/study/dz/me')
  assert.ok(me.read.includes('03') && me.answers >= 20, JSON.stringify(me))
  assert.strictEqual((await call(2501, '/study/mop')).detail !== undefined, true)   // учебник МОП дизайнеру закрыт
  const team = await call(1000, '/study/dz/team')
  assert.ok(team.people.some(x => x.name === 'Малика' && x.read >= 1))
  // HEAD: чип «Учебник дизайнера» рядом с «Учебником МОП»
  const { p, ctx } = await open(b, 1000, { width: 1440, height: 900 })
  await p.locator('.placechips button', { hasText: 'Учебник дизайнера' }).click()
  await p.locator('.stu-hero h1', { hasText: 'Учебник дизайнера' }).waitFor()
  await p.locator('.stu-tabs button', { hasText: 'Команда' }).click()
  await p.locator('.stu-team', { hasText: 'Малика' }).waitFor()
  await p.screenshot({ path: `${shots}/dzu-head-komanda.png` })
  await ctx.close()
  await b.close()
  console.log('uchebnik_dizain ok')
})().catch(e => { console.error(e); process.exit(1) })
