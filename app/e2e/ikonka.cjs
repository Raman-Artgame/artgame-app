// Иконка ARTGAME на экран (HEAD 07.12): манифест с иконками, подсказка iPhone, кнопка «Установить» на компьютере.
const { chromium, devices } = require('playwright')
const assert = require('assert')
const shots = process.env.SHOTS || '/var/tmp'
const U = 'http://127.0.0.1:4173/'
const quiet = async p => {
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
}
;(async () => {
  const b = await chromium.launch()
  // манифест и иконки отдаются
  const c0 = await b.newContext(); const p0 = await c0.newPage(); await quiet(p0)
  const m = await (await p0.request.get(U + 'manifest.webmanifest')).json()
  assert.equal(m.display, 'standalone')
  for (const i of m.icons) assert.equal((await p0.request.get(U + i.src.slice(1))).status(), 200, i.src)
  assert.ok(m.icons.some(i => i.purpose === 'maskable'))
  assert.equal((await p0.request.get(U + 'apple-touch-icon.png')).status(), 200)
  // iPhone: подсказка «Поделиться → На экран „Домой“» над входом
  const c1 = await b.newContext({ ...devices['iPhone 13'], deviceScaleFactor: 1 }); const p1 = await c1.newPage(); await quiet(p1)
  await p1.goto(U)
  await p1.getByText('Иконка на экран iPhone').waitFor()
  await p1.getByText('На экран „Домой“', { exact: false }).waitFor()
  await p1.getByRole('button', { name: 'Получить код' }).waitFor()
  await p1.screenshot({ path: shots + '/ikonka-iphone.png' })
  // компьютер: браузер предлагает установку → кнопка «Установить»
  const c2 = await b.newContext({ viewport: { width: 1280, height: 800 } }); const p2 = await c2.newPage(); await quiet(p2)
  await p2.addInitScript(() => { window.__asked = 0
    addEventListener('load', () => setTimeout(() => { const e = new Event('beforeinstallprompt'); e.prompt = async () => { window.__asked++ }; dispatchEvent(e) }, 50)) })
  await p2.goto(U)
  const btn = p2.getByRole('button', { name: 'Установить' })
  await btn.waitFor()
  await p2.screenshot({ path: shots + '/ikonka-pk.png' })
  await btn.click()
  assert.equal(await p2.evaluate(() => window.__asked), 1)
  await btn.waitFor({ state: 'detached' })
  // уже установлено (окно приложения) — подсказки нет
  const c3 = await b.newContext({ viewport: { width: 390, height: 800 } }); const p3 = await c3.newPage(); await quiet(p3)
  await p3.addInitScript(() => { const mm = window.matchMedia; window.matchMedia = q => q.includes('standalone') ? { matches: true, addEventListener() {}, removeEventListener() {} } : mm(q) })
  await p3.goto(U)
  await p3.getByRole('button', { name: 'Получить код' }).waitFor()
  assert.equal(await p3.getByText('Иконку на рабочий стол').count(), 0)
  assert.equal(await p3.locator('.installhint').count(), 0)
  await b.close()
  console.log('ikonka ok')
})().catch(e => { console.error(e); process.exit(1) })
