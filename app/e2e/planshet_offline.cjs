// Планшет отдела продаж без сети (HEAD 04.12 «КП и всё, что нужно, — офлайн»; «своё КП»).
// МОП на планшете: «Скачать для работы без сети» → сеть пропала → приложение, Расчёт, конструктор КП и каталоги открываются,
// «Своё КП» собирается из своих позиций (без «под ключ», техники, материалов, сроков, которых не вписали) и PDF сохраняется на устройстве.
// Нужен API с местом МОП (ARTGAME_CONTENT_KEY) и сборка `vite build` + `vite preview` (service worker работает только в сборке).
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
const VP = { width: 1180, height: 820 }   // iPad Air горизонтально
const tab = async (p, name) => { const b = p.locator('nav').getByRole('button', { name: new RegExp('^' + name) }); await b.scrollIntoViewIfNeeded(); await b.click() }
const kp = p => p.frames().find(f => f.url().includes('/api/p/mop/'))

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6400, '/register', { full_name: 'Ануар', phone: '+7 701 111 22 40' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })

  const ctx = await b.newContext({ viewport: VP, deviceScaleFactor: 2, acceptDownloads: true })
  // CDN_LIBS=<папка с node_modules html2canvas, jspdf, jszip> — для среды без доступа к cdnjs (облако); на test не нужно.
  // Нужен PW_EXPERIMENTAL_SERVICE_WORKER_NETWORK_EVENTS=1, чтобы подмена видела запросы service worker.
  if (process.env.CDN_LIBS) {
    const L = { 'jspdf.umd.min.js': 'jspdf/dist/jspdf.umd.min.js', 'html2canvas.min.js': 'html2canvas/dist/html2canvas.min.js', 'jszip.min.js': 'jszip/dist/jszip.min.js' }
    await ctx.route('https://cdnjs.cloudflare.com/**', r => {
      const f = L[r.request().url().split('/').pop()]
      return f ? r.fulfill({ path: `${process.env.CDN_LIBS}/node_modules/${f}`, contentType: 'text/javascript', headers: { 'Access-Control-Allow-Origin': '*' } }) : r.abort()
    })
    await ctx.route(/fonts\.(googleapis|gstatic)\.com|telegram\.org/, r => r.fulfill({ body: '', contentType: 'text/css' }))
  }
  const p = await ctx.newPage()
  const d = sign(6400)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.goto('http://127.0.0.1:4173/')
  await p.waitForFunction(() => navigator.serviceWorker?.controller, null, { timeout: 15000 }).catch(async () => { await p.reload(); await p.waitForFunction(() => navigator.serviceWorker?.controller) })

  // 1. «Расчёт и документы»: плашка «Для встречи без интернета» → скачать → «Без сети работает · цены от …»
  await tab(p, 'Расчёт и документы')
  const box = p.locator('.offbox')
  await box.waitFor()
  assert.match(await box.innerText(), /Для встречи без интернета/)
  await p.screenshot({ path: `${shots}/pl-1-skachat.png` })
  await box.getByRole('button', { name: 'Скачать для работы без сети' }).click()
  await p.locator('.offbox.ready').waitFor({ timeout: 90000 })
  const t = await box.innerText()
  assert.match(t, /Без сети работает · сохранено \d\d\.\d\d \d\d:\d\d/, t)
  assert.ok(!/Не скачалось/.test(t), t)
  await p.screenshot({ path: `${shots}/pl-2-gotovo.png` })

  // 2. Сети нет: приложение открывается заново, полоса «Нет сети», Расчёт и КП — из копии
  await ctx.setOffline(true)
  await p.reload()
  await p.locator('.netbar').waitFor({ timeout: 15000 }).catch(async e => { await p.screenshot({ path: `${shots}/pl-fail.png` }); console.log(await p.locator('body').innerText()); throw e })
  assert.match(await p.locator('.netbar').innerText(), /Нет сети\. Работают Расчёт, КП и каталоги/)
  await tab(p, 'Расчёт и документы')
  await p.waitForFunction(() => [...document.querySelectorAll('iframe')].some(f => f.contentDocument?.getElementById('kpgen')), null, { timeout: 20000 })
  const f = kp(p)
  await f.evaluate(() => { location.hash = '#kp' })
  await f.waitForSelector('#agMode')
  assert.ok(await f.locator('#agNet.on').isVisible(), 'в КП видно «Нет сети»')

  // 3. «Своё КП»: заготовка «Художественная роспись стен» убрана, свои позиции и единицы
  await f.click('#agMode button[data-m="own"]')
  assert.strictEqual(await f.inputValue('#items [data-f="name"]'), '')
  await f.fill('#client', 'ТОО «Кофейня Юг»')
  await f.fill('#object', 'Шымкент, кофейня')
  await f.fill('#items [data-f="name"]', 'Картина 100 × 150 см')
  await f.fill('#items [data-f="qty"]', '2')
  await f.fill('#items [data-f="price"]', '240000')
  await f.selectOption('#items select.agunit', 'шт.')
  await f.click('#addItem')
  await f.locator('#items .item').nth(1).locator('[data-f="name"]').fill('Роспись карниза')
  await f.locator('#items .item').nth(1).locator('[data-f="qty"]').fill('27')
  await f.locator('#items .item').nth(1).locator('[data-f="price"]').fill('30000')
  await f.locator('#items .item').nth(1).locator('select.agunit').selectOption('пог. м')
  await f.waitForTimeout(400)
  const p1 = await f.locator('#pages .pagewrap').first().textContent()   // textContent: заголовки на листе в верхнем регистре стилем
  for (const no of ['Под ключ', 'КОЛ-ВО, М²', 'ЦЕНА ЗА М²', 'площадь', 'срок работ', 'согласуем до старта', 'В стоимость входит', 'Краски и расходные материалы'])
    assert.ok(!p1.includes(no), 'в своём КП нет «' + no + '»')
  assert.match(p1, /2 шт\./); assert.match(p1, /27 пог\. м/); assert.match(p1, /КОЛ-ВО\s*ЦЕНА, ₸/); assert.match(p1, /1\s290\s000/)
  assert.strictEqual(await f.locator('#pages .pagewrap[data-agskip]').count(), 1, 'лист «Эскиз» без картинок и концепции не нужен')
  assert.match(await f.locator('#pages .pagewrap').last().innerText(), /02 \/ 02/)
  // «Что входит» — только вписанное
  await f.fill('#agInc', 'Доставка и монтаж')
  await f.waitForTimeout(300)
  assert.match(await f.locator('#pages .pagewrap').first().textContent(), /В стоимость входит\s*Доставка и монтаж/)
  await p.screenshot({ path: `${shots}/pl-3-svoe-kp.png` })

  // 4. PDF без сети — сохраняется на устройстве
  const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 60000 }).catch(async e => { console.log('СТАТУС', await f.locator('#pdfStatus').innerText()); throw e }), f.click('#pdfBtn')])
  assert.match(dl.suggestedFilename(), /^KP-ARTGAME-TOO-KOFEYNYA-YUG-04\.12\.2026\.pdf$/, dl.suggestedFilename())
  const path = await dl.path()
  require('fs').copyFileSync(path, `${shots}/pl-kp.pdf`)
  const head = require('fs').readFileSync(path).subarray(0, 5).toString()
  assert.strictEqual(head, '%PDF-')
  await f.locator('#pdfStatus.ok').waitFor()

  // 5. Шаблон «Из расчёта» — как был (обратно переключается)
  await f.click('#agMode button[data-m="tpl"]')
  await f.waitForTimeout(400)
  assert.match(await f.locator('#pages .pagewrap').first().innerText(), /КОЛ-ВО, М²/)
  await f.click('#agMode button[data-m="own"]')

  // 6. Каталоги без сети — открываются в приложении
  await tab(p, 'Каталоги')
  await p.locator('.skat').first().waitFor()
  await p.locator('.skat').first().getByRole('link', { name: 'Открыть' }).click()
  await p.locator('.pdfview canvas.pdfpg').first().waitFor({ timeout: 20000 })
  await p.screenshot({ path: `${shots}/pl-4-katalog.png` })
  await p.locator('.pdfview').getByRole('button', { name: 'Закрыть' }).click()

  // 7. Портрет планшета: без прокрутки вбок
  await p.setViewportSize({ width: 820, height: 1180 })
  await tab(p, 'Расчёт и документы')
  await p.waitForTimeout(1500)
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'нет прокрутки вбок')
  await p.screenshot({ path: `${shots}/pl-5-portret.png` })

  await ctx.setOffline(false)
  await b.close()
  console.log('OK planshet_offline')
})().catch(e => { console.error(e); process.exit(1) })
