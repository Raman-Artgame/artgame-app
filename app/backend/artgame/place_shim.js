/* ARTGAME: замена window.claude для рабочих мест внутри приложения.
   db → /api/p/<место>/<ссылка>/_db, downloads → файл через сервер (в Telegram — downloadFile),
   user.canEdit → редактор места. mcp → сделки Битрикса через сервер (только чтение, только свои сделки; места МОП и Калькулятор).
   sample (ИИ) и permissions пока нет — страница сама прячет эти кнопки. */
(function () {
  var P = window.ARTGAME_PLACE || {}
  var m = location.pathname.match(/^(\/api\/p\/[^/]+\/[^/]+)\//)
  var BASE = m ? m[1] : ''
  var POLL = 15000

  // Без сети (HEAD 04.12, планшет продаж): чтение отдаёт копия планшета (sw.js), запись ждёт сети в очереди и уходит сама.
  var QKEY = 'artgame.placeq.' + (P.code || '')
  function queue() { try { return JSON.parse(localStorage.getItem(QKEY) || '{}') } catch (e) { return {} } }
  function keep(path, data) { var q = queue(); q[path] = data; try { localStorage.setItem(QKEY, JSON.stringify(q)) } catch (e) {} }
  function flush() {
    var q = queue(), keys = Object.keys(q)
    keys.forEach(function (k) {
      fetch(BASE + '/_db/' + k, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(q[k]) }).then(function (r) {
        if (r.ok || (r.status >= 400 && r.status < 500 && r.status !== 408)) { var n = queue(); delete n[k]; try { localStorage.setItem(QKEY, JSON.stringify(n)) } catch (e) {} }
      }, function () {})
    })
  }
  window.addEventListener('online', flush)
  setTimeout(flush, 2000)
  function req(u, o) {
    return fetch(BASE + u, o).catch(function () { var e = new Error('offline'); e.code = 'offline'; throw e }).then(function (r) {
      return r.json().catch(function () { return {} }).then(function (d) {
        if (!r.ok) { var e = new Error(d.detail || String(r.status)); e.code = r.status === 403 ? 'permission_denied' : 'unavailable'; throw e }
        return d
      })
    })
  }
  function snap(d) { return { id: d.id, exists: !!d.exists, data: function () { return d.data || undefined } } }
  function watch(load, cb, err) {
    var last = null, stop = false
    function tick() {
      if (stop) return
      load().then(function (d) { var s = JSON.stringify(d); if (s !== last) { last = s; cb(d) } }, function (e) { err && err(e) })
    }
    tick()
    var t = setInterval(tick, POLL)
    return function () { stop = true; clearInterval(t) }
  }
  function docRef(path) {
    var get = function () { return req('/_db/' + path) }
    return {
      id: path.split('/').pop(), path: path,
      get: function () { return get().then(snap) },
      set: function (data) {
        return req('/_db/' + path, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
          .catch(function (e) { if (e.code !== 'offline') throw e; keep(path, data); return { ok: true, queued: true } })
      },
      update: function (data) {
        return get().then(function (d) { return docRef(path).set(Object.assign({}, d.data || {}, data)) })
      },
      onSnapshot: function (cb, err) { return watch(get, function (d) { cb(snap(d)) }, err) },
    }
  }
  function colRef(name) {
    var list = function () { return req('/_db/' + name) }
    return {
      doc: function (id) { return docRef(name + '/' + (id || Math.random().toString(36).slice(2, 12))) },
      get: function () { return list().then(qs) },
      onSnapshot: function (cb, err) { return watch(list, function (d) { cb(qs(d)) }, err) },
    }
    function qs(d) {
      var docs = (d.docs || []).map(function (x) { return { id: x.id, exists: true, data: function () { return x.data } } })
      return { empty: !docs.length, size: docs.length, docs: docs, forEach: function (f) { docs.forEach(f) } }
    }
  }
  var db = { doc: docRef, collection: colRef }

  var downloads = {
    save: function (o) {
      var name = o.filename || 'file'
      var blob = o.data instanceof Blob ? o.data : new Blob([o.data])
      // без сети файл (КП в PDF, договор) сохраняется прямо на планшете, без сервера
      // имя латиницей (правило HEAD: кириллица в именах ломается в Windows; браузеры без сети её тоже теряют)
      var latin = function (t) {
        var m = { а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'e', ж: 'zh', з: 'z', и: 'i', й: 'y', к: 'k', л: 'l', м: 'm', н: 'n', о: 'o', п: 'p', р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'h', ц: 'ts', ч: 'ch', ш: 'sh', щ: 'sch', ъ: '', ы: 'y', ь: '', э: 'e', ю: 'yu', я: 'ya', қ: 'q', ғ: 'g', ұ: 'u', ү: 'u', ң: 'n', ө: 'o', һ: 'h', і: 'i', ә: 'a' }
        var ext = (t.match(/\.[A-Za-z0-9]{2,5}$/) || [''])[0], base = t.slice(0, t.length - ext.length)
        base = base.split('').map(function (c) { var l = c.toLowerCase(), r = m[l]; return r === undefined ? c : (c !== l ? r.toUpperCase() : r) }).join('')
        return (base.replace(/[^A-Za-z0-9.\-]+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '').toUpperCase() || 'FILE') + ext.toLowerCase()
      }
      var local = function () {
        var u = URL.createObjectURL(blob), a = document.createElement('a'); a.href = u; a.download = latin(name)
        document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(u) }, 60000)
        return { status: 'saved' }
      }
      if (navigator.onLine === false) return Promise.resolve(local())
      return fetch(BASE + '/_dl?name=' + encodeURIComponent(name), { method: 'POST', headers: { 'Content-Type': blob.type || 'application/octet-stream' }, body: blob })
        .then(function (r) {   // 503 от sw.js или обрыв — сети нет, сохраняем на планшете
          if (r.status === 503) return { local: true }
          if (!r.ok) throw Object.assign(new Error('download'), { code: 'unavailable' })
          return r.json()
        }, function () { return { local: true } })
        .then(function (d) {
          if (d && d.local) return local()
          try { if (window.ARTGAME_ON_DOWNLOAD) window.ARTGAME_ON_DOWNLOAD({ name: name, fid: d.url.split('/').pop() }) } catch (e) {}
          var url = location.origin + d.url
          var tg = null
          try { tg = window.parent && window.parent.Telegram && window.parent.Telegram.WebApp } catch (e) {}
          if (tg && tg.downloadFile && tg.isVersionAtLeast && tg.isVersionAtLeast('8.0')) {
            tg.downloadFile({ url: url, file_name: name })
            return { status: 'delivered' }
          }
          var a = document.createElement('a'); a.href = url; a.download = name
          document.body.appendChild(a); a.click(); a.remove()
          return { status: 'saved' }
        })
    },
  }
  var user = { canEdit: function () { return Promise.resolve(!!P.editor) } }
  // Битрикс: страница КП зовёт callTool(сервер, 'crm_get' | 'crm_fields', args) — отвечает наш сервер через шлюз ARTGAME.
  function bx(tool, args) {
    return fetch(BASE + '/_bx/' + tool, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(args || {}) })
      .then(function (r) {
        return r.json().catch(function () { return {} }).then(function (d) {
          if (!r.ok) { var e = new Error(d.detail || String(r.status)); e.code = r.status >= 500 ? 'upstream_error' : 'tool_error'; throw e }
          return d
        })
      })
  }
  var mcp = { callTool: function (server, tool, args) { return bx(tool, args).then(function (d) { return { structuredContent: d } }) } }
  window.ARTGAME_BX = bx
  var caps = { db: db, downloads: downloads, user: user }
  if (P.bx) caps.mcp = mcp
  window.claude = { use: function (n) { return Promise.resolve(caps[n] || null) } }

  // «Учёба» (HEAD 07.11): приложение открывает место с ?hide=pay,grow — эти разделы скрыты (вкладки, плитки, ссылки),
  // переход на скрытый раздел ведёт на ?home= (по умолчанию первый видимый). Страницу места не перепаковываем.
  var qp = new URLSearchParams(location.search)
  var HIDE = (qp.get('hide') || '').split(',').filter(function (x) { return /^[a-z]+$/.test(x) })
  if (HIDE.length) {
    var css = HIDE.map(function (h) { return 'a[href="#' + h + '"],a[href^="#' + h + '-"],[data-v="' + h + '"]' }).join(',') + '{display:none!important}'
    var st = document.createElement('style'); st.textContent = css
    document.head ? document.head.appendChild(st) : document.documentElement.appendChild(st)
    var HOME = /^[a-z]+$/.test(qp.get('home') || '') ? qp.get('home') : ''
    var guard = function () {
      var h = decodeURIComponent(location.hash.slice(1)).split(/[-=/]/)[0]
      if (h && HIDE.indexOf(h) >= 0) location.replace('#' + (HOME || ''))
    }
    guard()
    window.addEventListener('hashchange', guard, true)
  }

  // Саппорту калькулятор «Карточки объекта» в «Выезде» не нужен (HEAD 08.11): ?nocalc=1 прячет его, чек-листы остаются.
  if (qp.get('nocalc') === '1') {
    var st2 = document.createElement('style'); st2.textContent = '.calc{display:none!important}'
    document.head ? document.head.appendChild(st2) : document.documentElement.appendChild(st2)
  }

  // Разделы места — чипами приложения (HEAD 08.11): ?notabs=1 прячет свои вкладки места, поиск остаётся.
  if (qp.get('notabs') === '1') {
    var st4 = document.createElement('style'); st4.textContent = '#tabs{display:none!important}'
    document.head ? document.head.appendChild(st4) : document.documentElement.appendChild(st4)
  }

  // Тёмный стиль приложения (HEAD 08.11): ?dark=1 — палитра места в тон приложению. Страницы мест не перепаковываем.
  if (qp.get('dark') === '1') {
    var st3 = document.createElement('style')
    // текст светлый (--ink), а «чернильные» блоки (герои, карточки, таблицы), что красились тем же --ink, — графитовые
    var INKBG = '.hero,.mhero,.btn.dark,.mcard,th,.call .bx,.chip,.kinds button.on,.card,.dots i.c,.steps a,.qs button,.alert,.calc .out,.uhero,.ucim,' +
      '.rcpt,.seg button[aria-pressed="true"]'   // 26.11: итог расчёта и выбранные кнопки калькулятора были белыми с белым текстом
    st3.textContent = ':root{--paper:#0B0B0D!important;--card:#151418!important;--alt:#1C1A20!important;--ink:#F1F0EC!important;' +
      '--ink2:#2A2530!important;--mut:#A9A3AE!important;--line:#2C2832!important;--on-ink:#F1F0EC!important;--on-ink-mut:#A9A3AE!important;' +
      '--ok:#3DDC97!important;--okbg:#12301F!important;--nobg:#3A1020!important;color-scheme:dark!important}' +
      INKBG + '{background-color:#1E1B22!important}.top img{filter:invert(1) hue-rotate(180deg)}' +
      'input,select,textarea{background:#1C1A20;color:#F1F0EC;border-color:#2C2832}' +
      // HEAD 14.11: учебник и бланк договора/КП — тоже тёмные; сам лист документа (как бумага) остаётся белым
      'body{background:var(--paper)!important;color:var(--ink)!important}.dpaste,.dprev{background:#1C1A20!important}' +
      '.dnote,.beta{background:#2E2510!important;border-color:#5A4512!important;color:#F0D9A0!important}' +
      'label.f input.dempty{background:#3A1020!important;border-color:#7A2A44!important}'
    document.head ? document.head.appendChild(st3) : document.documentElement.appendChild(st3)
    document.documentElement.setAttribute('data-theme', 'dark')   // у генератора документов (#kpgen) своя тёмная палитра
  }

  // Ссылки на другие артефакты → открыть место в приложении.
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href]')
    if (!a) return
    var mm = a.getAttribute('href').match(/claude\.ai\/artifact\/([A-Za-z0-9]+)(#.*)?/)
    if (!mm) {
      // HEAD 04.12: ссылка на другой сайт (Битрикс, Диск…) — новой вкладкой, а не внутри места: иначе приложение уходит и надо перезаходить
      var u; try { u = new URL(a.getAttribute('href'), location.href) } catch (x) { return }
      if (!/^https?:$/.test(u.protocol) || u.origin === location.origin || a.hasAttribute('download') || e.button > 0 || e.ctrlKey || e.metaKey || e.shiftKey) return
      e.preventDefault()
      var tg = null
      try { tg = window.parent && window.parent.Telegram && window.parent.Telegram.WebApp } catch (x) {}
      if (tg && tg.openLink && tg.initData) { try { tg.openLink(u.href); return } catch (x) {} }
      window.open(u.href, '_blank', 'noopener')
      return
    }
    var code = (P.artifacts || {})[mm[1]]
    e.preventDefault()
    if (code && window.parent !== window) window.parent.postMessage({ type: 'artgame:place', code: code, hash: mm[2] || '' }, location.origin)
  }, true)
})()
