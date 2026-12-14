// HEAD 14.12: «в продакшн должны попадать только готовые фото, "до" не должны; нужна кнопка "Оставить в отчётах";
// открывалось проектом — фото и видео на проекте может быть очень много». «Проверка» → «В Продакшн»: список проектов,
// внутри файлы; «до» и процесс не показываются; «Оставить в отчётах» по одному и всем проектом.
// API — e2e/fake_api.py (Диск подменён), см. app/README.md.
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
const shots = process.env.SHOTS || '/var/tmp'
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)
const img = fs.readFileSync(__dirname + '/chek.png')

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav').waitFor()
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name, exact: true })
  if (await btn.waitFor({ timeout: 2000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

;(async () => {
  const b = await chromium.launch()
  const head = (await call(1000, '/register', { full_name: 'HEAD' })).id
  // два проекта: в 1767 — 3 готовых, «до» (автометка), процесс и «до» по имени; в 1445 — 2 готовых
  psql("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1767, 'Кофейня Арбат', 'Астана', 'WON'), (1445, 'Школа №12', 'Шымкент', 'WON') ON CONFLICT (id) DO NOTHING")
  const files = [[1767, 'фасад.jpg', 'после'], [1767, 'вход.jpg', 'готово'], [1767, 'зал.jpg', 'после'], [1767, 'стена.jpg', 'до'],
    [1767, 'работа.jpg', 'процесс'], [1767, 'до работ.jpg', null], [1445, 'холл.jpg', 'после'], [1445, 'лестница.jpg', 'после']]
  for (const [i, [oid, name, st]] of files.entries()) {
    const fid = 'drvGOT' + String(i).padStart(5, '0')
    await fetch(`${API}/_e2e/store/${fid}`, { method: 'POST', headers: { 'Content-Type': 'image/png' }, body: img })
    psql(`INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, review, review_note, ai_tags)
          VALUES (gen_random_uuid(), ${oid}, 'photo', '${name}', 'image/png', 10, '${fid}', ${head}, 'ready', 'pending', 'Предложил Claude',
          ${st ? `'{\\"stage\\": \\"${st}\\", \\"desc\\": \\"${name}\\"}'` : 'NULL'})`)
  }
  const h = await open(b, 1000)
  await tab(h, 'Проверка')
  const fold = h.getByRole('button', { name: 'Свернуть' })   // баннер праздника — свернуть, чтобы не мешал снимкам
  if (await fold.isVisible().catch(() => false)) await fold.click()
  await h.getByRole('button', { name: /В Продакшн/ }).first().click()
  // 1. сначала список проектов, «до» и процесс не считаются
  const row = n => h.locator('.rvobjrow', { hasText: '№' + n })
  await row(1767).waitFor()
  assert.strictEqual((await row(1767).locator('.rvn').textContent()).trim(), '3')
  assert.strictEqual((await row(1445).locator('.rvn').textContent()).trim(), '2')
  await h.getByText('Фото «до» и процесс сюда не попадают').waitFor()
  await h.screenshot({ path: `${shots}/prod-gotovoe-1-proekty.png`, fullPage: true })
  // 2. внутри проекта — только готовое, у каждого файла «Оставить в отчётах»
  await row(1767).click()
  const grp = h.locator('.rvgroup', { hasText: '№1767' }); await grp.locator('.rvtile').first().waitFor()
  assert.strictEqual(await grp.locator('.rvtile').count(), 3)
  for (const n of ['стена.jpg', 'работа.jpg', 'до работ.jpg']) assert.strictEqual(await grp.locator('.rvtile', { hasText: n }).count(), 0)
  await h.screenshot({ path: `${shots}/prod-gotovoe-2-proekt.png`, fullPage: true })
  await grp.locator('.rvtile', { hasText: 'зал.jpg' }).getByRole('button', { name: 'Оставить в отчётах' }).click()
  await grp.locator('.rvtile', { hasText: 'зал.jpg' }).waitFor({ state: 'detached' })
  await grp.locator('.rvtile', { hasText: 'фасад.jpg' }).getByRole('button', { name: '✓ В Продакшн' }).click()
  await grp.locator('.rvtile', { hasText: 'фасад.jpg' }).waitFor({ state: 'detached' })
  // последний файл проекта решён — назад к списку
  await grp.locator('.rvtile', { hasText: 'вход.jpg' }).getByRole('button', { name: 'Оставить в отчётах' }).click()
  await row(1445).waitFor()
  assert.strictEqual(await row(1767).count(), 0)
  // 3. «Оставить все в отчётах» проектом — вторым нажатием
  await row(1445).click()
  const g2 = h.locator('.rvgroup', { hasText: '№1445' }); await g2.locator('.rvtile').first().waitFor()
  await g2.getByRole('button', { name: 'Оставить все 2 в отчётах' }).click()
  await h.screenshot({ path: `${shots}/prod-gotovoe-3-vse.png`, fullPage: true })
  await g2.getByRole('button', { name: 'Точно все 2 оставить в отчётах?' }).click()
  await h.getByText('Всё разобрано.').waitFor()
  // в базе: оставленное — rejected с пометкой, файл на месте; утверждённое — в Продакшн; «до» не тронуто лентой
  const st = JSON.parse(execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "SELECT json_object_agg(name, review || '|' || coalesce(review_note, '')) FROM files WHERE drive_id LIKE 'drvGOT%'"`).toString())
  assert.strictEqual(st['зал.jpg'], 'rejected|Оставить в отчётах')
  assert.strictEqual(st['холл.jpg'], 'rejected|Оставить в отчётах')
  assert.strictEqual(st['фасад.jpg'].split('|')[0], 'approved')
  assert.strictEqual((await call(1000, '/media/review/objects')).total, 0)
  await b.close()
  console.log('prod_gotovoe: OK')
})().catch(e => { console.error(e); process.exit(1) })
