// Контент-план (HEAD 03.12): календарь месяца, недели, советы по плану. Скриншоты — iPhone (390) и ПК (1440).
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -Atc "${q}"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'
async function open(b, w) {
  const ctx = await b.newContext({ viewport: { width: w, height: w > 600 ? 900 : 844 }, deviceScaleFactor: w > 600 ? 1 : 2 })
  const p = await ctx.newPage(), d = sign(1000)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/'); await p.locator('nav, aside').first().waitFor()
  await p.locator('nav, aside').getByRole('button', { name: 'Маркетинг' }).first().click({ timeout: 3000 }).catch(async () => {
    await p.getByRole('button', { name: 'Ещё' }).click(); await p.getByRole('button', { name: 'Маркетинг', exact: true }).click() })
  await p.locator('.segf').getByRole('button', { name: 'Контент-план', exact: true }).click()
  await p.locator('.cal, .weeks').first().waitFor()
  return p
}
const noScroll = async p => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'горизонтальная прокрутка')

;(async () => {
  const head = (await call(1000, '/register', { full_name: 'Раман Холопов' })).id
  const t = new Date(), ym = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}`, D = n => `${ym}-${String(n).padStart(2, '0')}`
  const today = t.getDate()
  // [день, заголовок, канал, вид, рубрика, статус]
  const plan = [[1, 'Колледж: до/после', 'instagram', 'reels', 10, 'published'], [2, 'Как выбрать стиль', 'instagram', 'carousel', 7, 'published'],
    [today - 1, 'Белый ветер: процесс', 'instagram', 'reels', 1, 'approved'], [today, 'Команда на объекте', 'instagram', 'stories', 4, 'approved'],
    [today + 1, 'Сколько стоит роспись', 'instagram', 'reels', 5, 'pending'], [today + 2, 'Киберклуб Cyborg: кейс', 'instagram', 'carousel', 10, 'draft'],
    [today + 6, 'Скидка до конца года', 'instagram', 'post', 9, 'approved'], [today + 7, 'Отсъём ночью', 'tiktok', 'reels', 13, 'draft'],
    [today + 9, 'Мнение основателя о трендах', 'instagram', 'reels', 5, 'draft'], [today + 13, 'Фотосессия у стены', 'instagram', 'post', 14, 'draft'],
    [today + 14, 'Обучение: кисти', 'threads', 'post', 6, 'draft'], [today + 20, 'Итоги года ARTGAME', 'instagram', 'reels', 4, 'draft']]
    .filter(x => x[0] >= 1 && x[0] <= 28)
  for (const [n, title, ch, kind, rb, st] of plan)
    sql(`INSERT INTO mkt_posts (title, channel, kind, plan_date, rubric_id, status, author_id) VALUES ('${title}', '${ch}', '${kind}', '${D(n)}', ${rb}, '${st}', ${head})`)
  const an = (await call(2100, '/register', { full_name: 'Ангелина Вдовина' })).id
  sql(`UPDATE mkt_posts SET person_id=${head} WHERE title IN ('Сколько стоит роспись', 'Мнение основателя о трендах')`)
  sql(`UPDATE mkt_posts SET person_id=${an} WHERE title IN ('Команда на объекте', 'Итоги года ARTGAME', 'Скидка до конца года')`)
  const d = await call(1000, `/mkt/posts?ym=${ym}`)
  assert.ok(d.recs.length >= 2 && d.recs.some(r => /Пробел|договору/.test(r.text)), JSON.stringify(d.recs))
  const b = await chromium.launch()
  const p = await open(b, 390)
  await noScroll(p)
  await p.locator('.mktplan').evaluate(e => window.scrollBy(0, e.getBoundingClientRect().top - 8)); await p.waitForTimeout(500)
  await p.screenshot({ path: `${shots}/plan-1-mesyac.png` })
  await p.locator('.calday', { has: p.locator('.calit') }).nth(2).click()
  await p.locator('.calday-panel .mktrow').first().waitFor()
  await p.locator('.calday-panel').evaluate(e => window.scrollBy(0, e.getBoundingClientRect().top - 420)); await p.waitForTimeout(400)
  await p.screenshot({ path: `${shots}/plan-2-den.png` })
  await p.locator('.planrecs').evaluate(e => window.scrollBy(0, e.getBoundingClientRect().top - 8)); await p.waitForTimeout(400)
  await p.screenshot({ path: `${shots}/plan-3-sovety.png` })
  await p.locator('.planview').getByRole('button', { name: 'Недели' }).click()
  await p.locator('.week.now').waitFor(); await noScroll(p)
  assert.ok(await p.locator('.week.now .wit', { hasText: '🎥 Раман Холопов' }).count() > 0, 'нет «кто в кадре» в неделе')
  await p.locator('.week.now').evaluate(e => window.scrollBy(0, e.getBoundingClientRect().top - 8)); await p.waitForTimeout(400)
  await p.screenshot({ path: `${shots}/plan-4-nedeli.png` })
  await p.locator('.planview').getByRole('button', { name: 'Месяц' }).click()
  // HEAD 07.12: «+ Уже вышло» — сторис задним числом, сразу «Вышло»; фильтр «✓ Вышло»
  await p.locator('.mktplan').getByRole('button', { name: '+ Уже вышло', exact: true }).click()
  await p.locator('.sheetbox').getByPlaceholder('Например: рилс «Кафе до/после»').fill('Сторис: процесс у Абая')
  await p.locator('.sheetbox .chips').getByRole('button', { name: 'Сторис', exact: true }).click()
  await p.locator('.sheetbox input[type=date]').fill(new Date().toLocaleDateString('sv-SE'))
  await p.locator('.sheetbox').getByPlaceholder('https://www.instagram.com/…').fill('https://www.instagram.com/stories/artgame.kz/123/')
  await p.screenshot({ path: `${shots}/plan-5-uzhe-vyshlo.png` })
  await p.locator('.sheetbox').getByRole('button', { name: /Сохранить/ }).first().click()
  if (sql("SELECT status || '|' || review_note FROM mkt_posts WHERE title='Сторис: процесс у Абая'") !== 'published|внесено задним числом') throw new Error('«Уже вышло» не встало «Вышло»')
  await p.goto('about:blank'); await p.close()
  const pc = await open(b, 1440)
  await pc.waitForTimeout(600)
  await pc.screenshot({ path: `${shots}/plan-pk-mesyac.png`, fullPage: true })
  await pc.locator('.planview').getByRole('button', { name: 'Недели' }).click(); await pc.locator('.week').first().waitFor(); await pc.waitForTimeout(400)
  await pc.screenshot({ path: `${shots}/plan-pk-nedeli.png`, fullPage: true })
  console.log('kontent_plan: ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
