// «Пригласить» (HEAD 08.12 «из базы полноценно пригласить… ссылки для разных категорий… удобно»): в «Базе» — ссылки по категориям
// с готовым текстом (WhatsApp / Telegram / скопировать), «Знакомого — сразу в команду»; в «Подрядчиках» — анкета подрядчика по ссылке → каталог «проверь».
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL || 'postgresql://postgres@/artgame?host=/tmp'}" -qc "${q}"`)
const shots = process.env.SHOTS || '/var/tmp'
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)
const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10)
// маленький jpeg (селфи)
const JPG = Buffer.from('/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAAA//EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AN//Z', 'base64')

async function open(b, id, path = '/') {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.route('https://wa.me/**', r => r.fulfill({ body: 'ok' }))
  await p.route('https://t.me/**', r => r.fulfill({ body: 'ok' }))
  await p.goto('http://127.0.0.1:4173' + path)
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav'); await nav.locator('button').first().waitFor()
  const re = new RegExp(`^${name}\\s*\\d*$`)
  if (await nav.getByRole('button', { name: re }).count()) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

const shots2 = shots
;(async () => {
  await call(1000, '/register', { full_name: 'HEAD' })
  psql("INSERT INTO talent (kind, sheet, name, phone, city, status, key) VALUES ('person', 'Художники', 'Рауан Ахметов', '87015556677', 'Астана', 'Пригласить', 'Рауан Ахметов')")
  const b = await chromium.launch()
  const h = await open(b, 1000)
  await tab(h, 'Команда')
  await h.locator('.hrtabs button', { hasText: 'База' }).click()
  // свёрнуто: одна строка с категориями
  await h.locator('.ivhub.fold').waitFor()
  assert.deepStrictEqual(await h.locator('.ivwho button').allTextContents(), ['Саппорт', 'Художник', 'Печать', 'Продажи', 'Дизайнер', 'Видеограф'])
  await fits(h, 'База: пригласить свёрнуто'); await h.screenshot({ path: `${shots2}/priglasit-1-baza.png` })
  await h.locator('.ivwho button', { hasText: 'Саппорт' }).click()
  let t = await h.locator('.ivtext').textContent()
  assert.ok(t.includes('саппортов') && t.includes('/?job=art&src=friend'), t)
  await h.locator('.ivfrom button', { hasText: 'Instagram' }).click()
  t = await h.locator('.ivtext').textContent()
  assert.ok(t.includes('src=instagram'), t)
  const wa = decodeURIComponent(await h.locator('.ivbtns a', { hasText: 'WhatsApp' }).getAttribute('href'))
  assert.ok(wa.startsWith('https://wa.me/?text=') && wa.includes('/?job=art&src=instagram'), wa)
  const tg = decodeURIComponent(await h.locator('.ivbtns a', { hasText: 'Telegram' }).getAttribute('href'))
  assert.ok(tg.startsWith('https://t.me/share/url?url=') && tg.includes('job=art'), tg)
  await h.locator('.ivwho button', { hasText: 'Продажи' }).click()
  assert.ok((await h.locator('.ivtext').textContent()).includes('/?job=mop&src=instagram'))
  await fits(h, 'пригласить'); await h.locator('.ivhub').screenshot({ path: `${shots2}/priglasit-2-ssylka.png` })
  // знакомого — сразу в команду, роль Саппорт уже выбрана
  await h.locator('.ivwho button', { hasText: 'Саппорт' }).click()
  await h.getByRole('button', { name: 'Знакомого — сразу в команду, без анкеты' }).click()
  await h.locator('.ivknown .hrinv').waitFor()
  assert.strictEqual(await h.locator('.ivknown .hrinv select').first().inputValue(), 'support', 'роль Саппорт выбрана')
  await h.locator('.ivknown .hrinv input').nth(0).fill('Тимур Саппортов')
  await h.locator('.ivknown .hrinv input').nth(1).fill('87071230000')
  await h.locator('.ivknown .hrinv > button', { hasText: 'Пригласить' }).click()
  await h.locator('.ivknown').getByText('Отправь ему вход').waitFor()
  await h.locator('.ivknown').screenshot({ path: `${shots2}/priglasit-3-znakomyi.png` })
  // строка базы: в WhatsApp — анкета с подставленными именем и телефоном
  const ra = h.locator('.tbrow', { hasText: 'Рауан' })
  const rw = decodeURIComponent(await ra.locator('.tbquick a', { hasText: 'WhatsApp' }).getAttribute('href'))
  assert.ok(rw.includes('/?job=art&src=base') && rw.includes('ph=87015556677'), rw)

  // подрядчик заполняет анкету по ссылке
  await h.locator('.hrtabs button', { hasText: 'Подрядчики' }).click()
  await h.locator('.ivhub.fold').waitFor()
  await h.locator('.ivwho button', { hasText: 'Подрядчик' }).click()
  assert.ok((await h.locator('.ivtext').textContent()).includes('/?job=co&src=friend'))
  const c = await open(b, 0, '/?job=co&src=olx')
  await c.getByRole('heading', { name: 'Анкета подрядчика' }).waitFor()
  await c.locator('.hjchips button', { hasText: 'Леса, вышки, автовышки' }).click()
  const inp = c.locator('.hjin')
  await inp.nth(0).fill('ВышкаПро'); await inp.nth(1).fill('8 701 999 00 11'); await inp.nth(2).fill('Астана')
  await inp.nth(3).fill('вышки-туры, автовышка 18 м'); await inp.nth(4).fill('от 15 000 в день')
  await fits(c, 'анкета подрядчика'); await c.screenshot({ path: `${shots2}/priglasit-4-anketa-podryadchika.png`, fullPage: true })
  await c.getByRole('button', { name: 'Отправить' }).click()
  await c.getByText('Вы в нашем каталоге').waitFor()
  await h.reload(); if (!(await h.locator('.hrtabs').waitFor({ timeout: 4000 }).then(() => 1, () => 0))) await tab(h, 'Команда'); await h.locator('.hrtabs button', { hasText: 'Подрядчики' }).click()
  await h.locator('.tbnewco').waitFor()
  assert.match(await h.locator('.tbnewco').textContent(), /1 новый подрядчик ждёт/)
  const vy = h.locator('.tbrow', { hasText: 'ВышкаПро' })
  await vy.locator('.tbmain').click()
  await vy.getByText('Пришёл по анкете').waitFor()
  assert.ok((await vy.textContent()).includes('от 15 000 в день'), 'цены в комментарии')
  await h.screenshot({ path: `${shots2}/priglasit-5-novyi-podryadchik.png` })
  await vy.getByRole('button', { name: '✓ Подтвердить' }).click()
  await h.locator('.tbnewco').waitFor({ state: 'detached' })

  // «Кандидаты» → «Ссылки для приглашения» — тот же блок
  await h.locator('.hrtabs button', { hasText: 'Кандидаты' }).click()
  await h.getByRole('button', { name: 'Ссылки для приглашения' }).click()
  await h.locator('.hrhead .ivhub .ivtext').waitFor()
  console.log('OK priglasit')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
