// Помощник КП: правки словами (HEAD 04.12 «чтобы можно было словами что-то написать, чтобы добавилось или убралось из КП,
// например не только 3 фотографии»). Планшет 1180×820: МОП пишет просьбу → поля КП меняются, выдумка ИИ не проходит,
// лист «О нас» убирается, места под фото добавляются (лист «Фото работ»), PDF собирается, «Вернуть как было» откатывает,
// без сети помощник честно недоступен.
// Нужен API с местом МОП и подменённым ответом ИИ (без ключа Claude помощник отвечает 503) и сборка `vite build` + `vite preview`.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const fs = require('fs')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/var/tmp'
const tab = async (p, name) => { const b = p.locator('nav').getByRole('button', { name: new RegExp('^' + name) }); await b.scrollIntoViewIfNeeded(); await b.click() }
// картинка для фото работ: PNG 2×2 (своя, без файлов)
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGP4z8DAwMDAxMDAwMDAAAANHQEDasKb6QAAAABJRU5ErkJggg==', 'base64')

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6410, '/register', { full_name: 'Ануар', phone: '+7 701 111 22 41' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'] })
  const ctx = await b.newContext({ viewport: { width: 1180, height: 820 }, deviceScaleFactor: 2, acceptDownloads: true })
  if (process.env.CDN_LIBS) {   // облако без cdnjs — как в planshet_offline.cjs
    const L = { 'jspdf.umd.min.js': 'jspdf/dist/jspdf.umd.min.js', 'html2canvas.min.js': 'html2canvas/dist/html2canvas.min.js', 'jszip.min.js': 'jszip/dist/jszip.min.js' }
    await ctx.route('https://cdnjs.cloudflare.com/**', r => {
      const f = L[r.request().url().split('/').pop()]
      return f ? r.fulfill({ path: `${process.env.CDN_LIBS}/node_modules/${f}`, contentType: 'text/javascript', headers: { 'Access-Control-Allow-Origin': '*' } }) : r.abort()
    })
    await ctx.route(/fonts\.(googleapis|gstatic)\.com|telegram\.org/, r => r.fulfill({ body: '', contentType: 'text/css' }))
  }
  const p = await ctx.newPage()
  const d = sign(6410)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.goto('http://127.0.0.1:4173/')
  await tab(p, 'Расчёт и документы')
  await p.waitForFunction(() => [...document.querySelectorAll('iframe')].some(f => f.contentDocument?.getElementById('kpgen')), null, { timeout: 30000 })
  const f = p.frames().find(x => x.url().includes('/api/p/mop/'))
  await f.evaluate(() => { location.hash = '#kp' })
  await f.waitForSelector('#agAsk')
  await f.click('#agMode button[data-m="own"]')
  await f.fill('#client', 'ТОО «Кофейня Юг»')
  const pages = () => f.locator('#pages .pagewrap:visible, #agPhotoPages .pagewrap:visible')

  // 1. Просьба словами → поля и листы КП меняются; гарантию ИИ «додумал» — не вписана
  await f.fill('#agAskText', 'добавь позицию «Роспись колонн» 4 шт. по 50 000, срок 10 дней, убери лист «О нас», ещё 2 фото')
  await f.click('#agAskBtn')
  await f.locator('#agAskDone:not([hidden])').waitFor()
  assert.strictEqual(await f.inputValue('#items [data-f="name"]'), 'Роспись колонн')
  assert.strictEqual(await f.inputValue('#items [data-f="qty"]'), '4')
  assert.strictEqual(await f.inputValue('#items [data-f="price"]'), '50000')
  assert.strictEqual(await f.inputValue('#days'), '10')
  assert.strictEqual(await f.inputValue('#warranty'), '', 'гарантию никто не называл')
  const done = await f.locator('#agAskDone').innerText()
  assert.match(done, /Не вписал — гарантия/, done)
  assert.match(done, /убран лист «О нас»/, done)
  assert.strictEqual(await f.locator('#agPhotoSlots label').count(), 2)
  await f.waitForTimeout(400)
  assert.strictEqual(await pages().count(), 1, 'остался только лист расчёта')
  const p1 = await f.locator('#pages .pagewrap').first().textContent()
  assert.match(p1, /Роспись колонн/); assert.match(p1, /4 шт\./); assert.match(p1, /200\s000/); assert.match(p1, /01 \/ 01/)

  // 2. Фото загружены → лист «Фото работ», нумерация 01/02, 02/02
  await f.locator('#agPhotoSlots input').nth(0).setInputFiles({ name: 'a.png', mimeType: 'image/png', buffer: PNG })
  await f.waitForTimeout(500)
  await f.locator('#agPhotoSlots input').nth(1).setInputFiles({ name: 'b.png', mimeType: 'image/png', buffer: PNG })
  await f.locator('#agPhotoPages .pagewrap').waitFor()
  await f.waitForTimeout(500)
  assert.strictEqual(await f.locator('#agPhotoPages img[style*="contain"]').count(), 2)
  const ph = await f.locator('#agPhotoPages .pagewrap').first().textContent()
  assert.match(ph, /Фото работ/); assert.match(ph, /02 \/ 02/); assert.ok(!/О нас/.test(ph))
  assert.match(await f.locator('#pages .pagewrap').first().textContent(), /01 \/ 02/)
  await f.locator('#agAsk').scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/kpa-1-pomoshnik.png` })
  await f.locator('#agPhotoPages .pagewrap').scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/kpa-2-foto-list.png` })

  // 3. PDF: два листа (расчёт + фото), без «О нас»
  const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 60000 }), f.click('#pdfBtn')])
  const pdf = fs.readFileSync(await dl.path())
  fs.copyFileSync(await dl.path(), `${shots}/kpa-kp.pdf`)
  assert.strictEqual((pdf.toString('latin1').match(/\/Type\s*\/Page[^s]/g) || []).length, 2, 'в PDF два листа')

  // 4. «Вернуть как было»
  await f.click('#agUndo')
  await f.waitForTimeout(500)
  assert.strictEqual(await f.inputValue('#days'), '')
  assert.strictEqual(await f.inputValue('#items [data-f="name"]'), '')
  assert.strictEqual(await f.locator('#agPhotoSlots label').count(), 0)
  assert.ok(await f.locator('#pages .pagewrap[data-agkind="about"]').isVisible(), 'лист «О нас» вернулся')

  // 5. Без сети помощник недоступен, и это видно
  await ctx.setOffline(true)
  await f.locator('#agAsk.off').waitFor()
  assert.ok(await f.locator('#agAskBtn').isDisabled())
  assert.match(await f.locator('#agAskOff').innerText(), /Нет сети — помощник недоступен/)
  await f.locator('#agAsk').scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/kpa-3-bez-seti.png` })
  await ctx.setOffline(false)

  await b.close()
  console.log('OK kp_assist')
})().catch(e => { console.error(e); process.exit(1) })
