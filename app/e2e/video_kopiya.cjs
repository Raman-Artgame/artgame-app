// Лёгкая копия тяжёлого видео (HEAD 27.12: «вообще не загружается»): «На утверждение» — «Готовим лёгкую копию», потом копия открывается сама;
// просмотр файла — тоже копия; «Скачать» — оригинал. Нужны ARTGAME_THUMB_DIR (общий с fake_api) и ffmpeg. Chromium без H.264 — копию подменяем WebM.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const fs = require('fs')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qAtc "${q}"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'
;(async () => {
  const d = sign(1000)
  const head = (await (await fetch(API + '/register', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': d }, body: JSON.stringify({ full_name: 'Раман Холопов' }) })).json()).id
  const f = sql(`INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type) VALUES (gen_random_uuid(), 0, 'pub', 'Reels 1ARTGAME.mp4', 'video/mp4', 257731642, 'drvREEL', ${head}, 'ready', 'reels') RETURNING id`)
  sql(`INSERT INTO mkt_posts (title, channel, kind, plan_date, caption, status, author_id, file_ids) VALUES ('Рилс корпоратив', 'instagram', 'reels', current_date, 'За 10 лет мы расписали немало стен', 'pending', ${head}, '{${f}}')`)
  const webm = `${shots}/kopiya.webm`
  execSync(`ffmpeg -v error -y -f lavfi -i testsrc2=size=360x640:rate=15:duration=2 -c:v libvpx -b:v 500k ${webm}`)
  const b = await chromium.launch()
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  const market = async () => {   // у HEAD «Маркетинг» бывает в «Ещё»
    const nav = p.locator('nav'), btn = nav.getByRole('button', { name: 'Маркетинг' })
    await nav.waitFor()
    if (await btn.waitFor({ timeout: 2000 }).then(() => 1, () => 0)) await btn.click()
    else { await nav.locator('button').last().click(); await p.locator('.sheetbox').getByRole('button', { name: 'Маркетинг' }).click() }
    await p.getByRole('button', { name: /На утверждение/ }).first().click()
  }
  const got = []
  await p.route(/\/api\/files\/\d+\/(content|preview)\?/, r => { got.push(/preview/.test(r.request().url()) ? 'preview' : 'content'); return r.fulfill({ contentType: 'video/webm', body: fs.readFileSync(webm) }) })
  await p.goto('http://127.0.0.1:4173/')
  await market()
  const w = p.locator('.vidwait')
  await w.waitFor()
  assert.match(await w.textContent(), /Готовим лёгкую копию.*246 МБ/)
  assert.deepStrictEqual(got, [], 'оригинал сам не качается')
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'горизонтальная прокрутка')
  await w.scrollIntoViewIfNeeded(); await p.waitForTimeout(400); await p.screenshot({ path: `${shots}/kopiya-1-gotovim.png` })
  assert.ok(sql(`SELECT preview_want_at FROM files WHERE id=${f}`), 'поставлено в очередь')
  // «сервер сделал копию» — экран открывает её сам, без обновления
  const dir = require('path').join(process.env.ARTGAME_THUMB_DIR || require('os').tmpdir() + '/artgame-thumbs', '..', 'previews'); fs.mkdirSync(dir, { recursive: true }); fs.copyFileSync(webm, `${dir}/${f}.mp4`)
  sql(`UPDATE files SET preview='ready' WHERE id=${f}`)
  const v = p.locator('.mktstage video')
  await v.waitFor({ timeout: 20000 })
  await p.waitForFunction(() => document.querySelector('.mktstage video')?.readyState >= 1)
  assert.match(await v.getAttribute('src'), /\/preview\?/)
  assert.ok(!got.includes('content'))
  await v.evaluate(x => { x.muted = true; x.loop = true; return x.play() })
  await p.waitForFunction(() => document.querySelector('.mktstage video').currentTime > 0.3)   // играет
  await p.waitForTimeout(500); await p.screenshot({ path: `${shots}/kopiya-2-otkrylos.png` })
  // «Открыть оригинал», пока копии нет
  sql(`UPDATE files SET preview=NULL WHERE id=${f}`)
  await p.evaluate(() => sessionStorage.clear()); await p.reload()
  await market()
  await p.getByRole('button', { name: 'Открыть оригинал' }).click()
  assert.match(await v.getAttribute('src'), /\/content\?/)
  await b.close(); console.log('OK video_kopiya')
})().catch(e => { console.error(e); process.exit(1) })
