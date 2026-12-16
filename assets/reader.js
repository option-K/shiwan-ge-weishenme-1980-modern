/* 《十万个为什么》1980 年版 · 现代离线阅读器逻辑
 * 支持：全14册无缝切换、逐字拼音、少儿版、注记分层、跨学科互链与返回、1980 原页扫描对照、书签与阅读进度
 */
(function () {
  'use strict';

  var MANIFEST = window.SWHY_MANIFEST;
  var CATALOG = window.SWHY_CATALOG || {};
  var SEARCH = window.SWHY_SEARCH || [];
  var VOL_CACHE = window.SWHY_VOL || {};

  var $ = function (id) { return document.getElementById(id); };
  var HAN_RE = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;

  var STORAGE_PREFS = 'swhy1980_prefs_v1';
  var STORAGE_MARKS = 'swhy1980_bookmarks_v1';
  var STORAGE_READ = 'swhy1980_read_v1';

  var NOTE_MODES = [
    { id: 'layered', label: '注记:分层' },
    { id: 'minimal', label: '注记:精简' },
    { id: 'off', label: '纯正文' }
  ];
  var THEMES = [
    { id: 'paper', label: '纸感' },
    { id: 'white', label: '纯白' },
    { id: 'dark', label: '夜间' }
  ];

  var state = {
    vol: MANIFEST ? MANIFEST.default_vol : '动物_1',
    n: MANIFEST ? MANIFEST.default_article : 22,
    pinyin: false,
    size: 'md',
    noteMode: 'layered',
    kids: false,
    tocOpen: window.innerWidth > 980,
    scanOpen: false,
    scanPage: 1,
    theme: 'paper',
    searchScope: 'vol',
    searchQuery: '',
    filter: 'all',
    historyStack: []
  };

  var bookmarks = loadJson(STORAGE_MARKS, {});
  var readSet = loadJson(STORAGE_READ, {});

  function loadJson(key, fallback) {
    try {
      var raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (e) {
      return fallback;
    }
  }
  function saveJson(key, val) {
    try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) {}
  }

  function loadPrefs() {
    var p = loadJson(STORAGE_PREFS, null);
    if (!p) return;
    if (typeof p.pinyin === 'boolean') state.pinyin = p.pinyin;
    if (p.size) state.size = p.size;
    if (p.noteMode) state.noteMode = p.noteMode;
    if (typeof p.kids === 'boolean') state.kids = p.kids;
    if (p.theme) state.theme = p.theme;
  }
  function savePrefs() {
    saveJson(STORAGE_PREFS, {
      pinyin: state.pinyin,
      size: state.size,
      noteMode: state.noteMode,
      kids: state.kids,
      theme: state.theme
    });
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function toast(msg) {
    var el = $('toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { el.classList.remove('show'); }, 2100);
  }

  function renderRuby(text, pyStr) {
    if (!state.pinyin || !pyStr) return esc(text);
    var syls = pyStr.split(' ');
    var idx = 0;
    var out = '';
    for (var i = 0; i < text.length; i++) {
      var ch = text.charAt(i);
      if (HAN_RE.test(ch)) {
        var py = idx < syls.length ? syls[idx++] : '';
        out += '<ruby>' + esc(ch) + '<rt>' + esc(py) + '</rt></ruby>';
      } else {
        out += esc(ch);
      }
    }
    return out;
  }

  function loadVolScript(volCode) {
    if (VOL_CACHE[volCode]) return Promise.resolve(VOL_CACHE[volCode]);
    return new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = 'data/vols/' + encodeURIComponent(volCode) + '.js';
      s.onload = function () {
        VOL_CACHE = window.SWHY_VOL || {};
        if (VOL_CACHE[volCode]) resolve(VOL_CACHE[volCode]);
        else reject(new Error('分册数据为空：' + volCode));
      };
      s.onerror = function () { reject(new Error('无法加载分册：' + volCode)); };
      document.head.appendChild(s);
    });
  }

  function getVolMeta(volCode) {
    return (MANIFEST.volumes || []).find(function (v) { return v.vol_code === volCode; }) || null;
  }

  function keyOf(vol, n) { return vol + '#' + n; }

  function parseHash() {
    var h = decodeURIComponent(location.hash.replace(/^#/, ''));
    if (!h) return;
    var parts = h.split('/');
    if (parts.length >= 2 && CATALOG[parts[0]]) {
      state.vol = parts[0];
      var num = parseInt(parts[1], 10);
      if (!isNaN(num) && num >= 1) state.n = num;
    }
  }

  function updateHash() {
    var target = '#' + encodeURIComponent(state.vol) + '/' + state.n;
    if (location.hash !== target) {
      try { history.replaceState(null, '', target); } catch (e) { location.hash = target; }
    }
  }

  function syncControlsUI() {
    document.documentElement.dataset.theme = state.theme;
    document.documentElement.dataset.size = state.size;

    var ws = $('workspace');
    ws.classList.toggle('toc-closed', !state.tocOpen);
    $('btn-toc').setAttribute('aria-pressed', String(state.tocOpen));

    var btnPy = $('btn-pinyin');
    btnPy.classList.toggle('active', state.pinyin);
    btnPy.setAttribute('aria-pressed', String(state.pinyin));

    document.querySelectorAll('.seg-btn').forEach(function (b) {
      b.classList.toggle('active', b.dataset.size === state.size);
    });

    var nm = NOTE_MODES.find(function (m) { return m.id === state.noteMode; }) || NOTE_MODES[0];
    var btnNotes = $('btn-notes');
    btnNotes.textContent = nm.label;
    btnNotes.classList.toggle('active', state.noteMode !== 'off');

    var btnKids = $('btn-kids');
    btnKids.classList.toggle('kids-active', state.kids);
    btnKids.setAttribute('aria-pressed', String(state.kids));

    var btnScan = $('btn-scan');
    var hasAnyScans = scansAvailable();
    if (!hasAnyScans) {
      state.scanOpen = false;
    }
    btnScan.classList.toggle('hidden', !hasAnyScans);
    btnScan.classList.toggle('active', state.scanOpen);
    btnScan.setAttribute('aria-pressed', String(state.scanOpen));
    $('scan-pane').classList.toggle('hidden', !state.scanOpen);

    var th = THEMES.find(function (t) { return t.id === state.theme; }) || THEMES[0];
    $('btn-theme').textContent = th.label;

    $('vol-select').value = state.vol;

    var crumb = $('return-crumb');
    if (state.historyStack.length > 0) {
      var prev = state.historyStack[state.historyStack.length - 1];
      $('btn-return-prev').textContent = '← 返回《' + prev.volName + '》第 ' + prev.n + ' 篇：' + prev.title;
      crumb.classList.remove('hidden');
    } else {
      crumb.classList.add('hidden');
    }
  }

  function populateVolSelect() {
    var sel = $('vol-select');
    sel.innerHTML = '';
    (MANIFEST.volumes || []).forEach(function (v) {
      var opt = document.createElement('option');
      opt.value = v.vol_code;
      opt.textContent = v.vol_name + (v.enriched ? ' ★精编' : '（基础）');
      sel.appendChild(opt);
    });
  }

  function renderShelf() {
    var grid = $('shelf-grid');
    grid.innerHTML = '';
    (MANIFEST.volumes || []).forEach(function (v) {
      var btn = document.createElement('button');
      btn.className = 'book-tile' + (v.vol_code === state.vol ? ' current' : '');
      btn.innerHTML =
        '<div class="book-cover-wrap">' +
          '<img src="' + esc(v.cover) + '" alt="' + esc(v.vol_name) + '封面" loading="lazy">' +
          '<span class="book-ribbon' + (v.enriched ? '' : ' base') + '">' +
            (v.enriched ? 'AI 精编全册' : '基础电子版') +
          '</span>' +
        '</div>' +
        '<div class="book-tile-name">' + esc(v.vol_name) + '</div>' +
        '<div class="book-tile-meta">' + v.article_count + ' 篇 · ' + v.total_pages + ' 页</div>';
      btn.onclick = function () {
        $('shelf-modal').classList.add('hidden');
        if (v.vol_code !== state.vol) {
          navigateTo(v.vol_code, 1, false);
        }
      };
      grid.appendChild(btn);
    });
  }

  function renderToc() {
    var listEl = $('toc-list');
    var q = state.searchQuery.trim().toLowerCase();
    var items = [];

    if (state.searchScope === 'all' && q) {
      items = SEARCH.filter(function (e) {
        return (e.t + ' ' + e.c + ' ' + e.s + ' ' + e.b + ' ' + e.vn).toLowerCase().indexOf(q) !== -1;
      }).slice(0, 200);
      $('toc-count').textContent = '命中 ' + items.length + ' 篇（全套）';
    } else if (state.searchScope === 'all' && !q) {
      items = SEARCH.filter(function (e) {
        if (state.filter === 'kid') return e.lvl === '低龄友好';
        if (state.filter === 'revised') return e.ms === 'revised';
        if (state.filter === 'bookmark') return !!bookmarks[keyOf(e.v, e.n)];
        return true;
      }).slice(0, 250);
      $('toc-count').textContent = '全套显示 ' + items.length + ' / ' + SEARCH.length + ' 篇';
    } else {
      var cat = CATALOG[state.vol];
      var toc = (cat && cat.toc) || [];
      var volSearchMap = {};
      if (q) {
        SEARCH.forEach(function (e) {
          if (e.v === state.vol) volSearchMap[e.n] = (e.t + ' ' + e.c + ' ' + e.s + ' ' + e.b).toLowerCase();
        });
      }
      items = toc.filter(function (row) {
        var n = row[0], title = row[1], lvl = row[4], ms = row[5];
        if (state.filter === 'kid' && lvl !== '低龄友好') return false;
        if (state.filter === 'revised' && ms !== 'revised') return false;
        if (state.filter === 'bookmark' && !bookmarks[keyOf(state.vol, n)]) return false;
        if (q) {
          var hay = volSearchMap[n] || title.toLowerCase();
          if (hay.indexOf(q) === -1) return false;
        }
        return true;
      }).map(function (row) {
        return { v: state.vol, vn: cat.vol_name, n: row[0], t: row[1], p: row[2], e: row[3], lvl: row[4], ms: row[5] };
      });
      $('toc-count').textContent = items.length + ' 篇';
    }

    listEl.innerHTML = '';
    if (!items.length) {
      listEl.innerHTML = '<div style="padding:24px 16px;text-align:center;color:var(--ink-mute);font-size:13px;">没有匹配的篇目</div>';
      updateProgress();
      return;
    }

    var frag = document.createDocumentFragment();
    items.forEach(function (it) {
      var btn = document.createElement('button');
      var isAct = it.v === state.vol && it.n === state.n;
      btn.className = 'toc-item' + (isAct ? ' active' : '');
      btn.dataset.vol = it.v;
      btn.dataset.n = String(it.n);

      var dots = '';
      if (bookmarks[keyOf(it.v, it.n)]) dots += '<span class="dot-star" title="已收藏">★</span>';
      if (it.ms === 'revised') dots += '<span class="dot-rev" title="当代认知有更新"></span>';
      else if (readSet[keyOf(it.v, it.n)]) dots += '<span class="dot-read" title="已读"></span>';

      btn.innerHTML =
        '<span class="toc-item-main">' + esc(it.t) +
          (state.searchScope === 'all' ? '<span class="toc-item-sub">' + esc(it.vn) + ' · 第 ' + it.n + ' 篇</span>' : '') +
        '</span>' +
        '<span class="toc-item-right">' +
          '<span class="toc-page">' + it.p + '</span>' +
          (dots ? '<span class="toc-dot-row">' + dots + '</span>' : '') +
        '</span>';

      btn.onclick = function () {
        navigateTo(it.v, it.n, false);
        if (window.innerWidth <= 980) {
          state.tocOpen = false;
          syncControlsUI();
        }
      };
      frag.appendChild(btn);
    });
    listEl.appendChild(frag);
    updateProgress();
  }

  function updateProgress() {
    var cat = CATALOG[state.vol];
    var total = cat ? cat.toc.length : 0;
    var done = 0;
    if (cat) {
      cat.toc.forEach(function (r) {
        if (readSet[keyOf(state.vol, r[0])]) done++;
      });
    }
    var pct = total ? Math.round((done / total) * 100) : 0;
    $('read-progress-label').textContent = '本册已读 ' + done + ' / ' + total;
    $('read-progress-pct').textContent = pct + '%';
    $('read-progress-fill').style.width = pct + '%';
  }

  function scrollTocToActive() {
    var act = $('toc-list').querySelector('.toc-item.active');
    if (act) act.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  function statusMeta(st) {
    if (st === 'revised') return { label: '认知更新 · 1980→今', cls: 'badge-revised', cardCls: 'status-revised' };
    if (st === 'expanded') return { label: '前沿拓展 · 1980→今', cls: 'badge-expanded', cardCls: 'status-expanded' };
    return { label: '结论延续 · 1980→今', cls: 'badge-confirmed', cardCls: 'status-confirmed' };
  }

  function renderArticle(volData) {
    var arts = volData.articles || [];
    var idx = arts.findIndex(function (a) { return a.n === state.n; });
    if (idx < 0) { idx = 0; state.n = arts[0].n; }
    var art = arts[idx];

    // Mark read
    readSet[keyOf(state.vol, art.n)] = 1;
    saveJson(STORAGE_READ, readSet);
    updateHash();

    document.title = art.title + ' · ' + volData.vol_name + ' · 1980《十万个为什么》';
    $('bar-title').textContent = art.title;
    $('page-input').value = String(art.page);
    $('page-total').textContent = '/ ' + volData.total_pages;
    $('btn-prev').disabled = idx <= 0;
    $('btn-next').disabled = idx >= arts.length - 1;

    var html = '';
    var starred = !!bookmarks[keyOf(state.vol, art.n)];

    // 1. Knowledge Guide Card (知识导读 + 核心概念 + 跨学科延伸阅读)
    if (art.enriched && art.guide && state.noteMode !== 'off') {
      var sm = art.modern_science ? statusMeta(art.modern_science.status) : null;
      html += '<section class="guide-card">';
      html += '<div class="guide-head">';
      html += '<div class="guide-head-left">' +
                '<span class="guide-label">知识导读</span>' +
                '<span class="guide-sub">第 ' + art.n + ' 篇 · ' + esc(art.title) + '</span>' +
              '</div>';
      html += '<div class="guide-badges">' +
                '<span class="badge badge-kid">' + esc(art.guide.reading_level || '低龄友好') + '</span>' +
                (sm ? '<span class="badge ' + sm.cls + '">' + esc(sm.label.split(' · ')[0]) + '</span>' : '') +
                '<button class="star-btn' + (starred ? ' starred' : '') + '" id="btn-bookmark" title="收藏本篇">' + (starred ? '★' : '☆') + '</button>' +
              '</div>';
      html += '</div>';

      html += '<p class="guide-summary">' + esc(art.guide.summary) + '</p>';

      if (art.guide.concepts && art.guide.concepts.length) {
        html += '<div class="concept-row"><span class="concept-label">核心概念</span>';
        art.guide.concepts.forEach(function (c) {
          html += '<button class="concept-chip" data-concept="' + esc(c) + '">' + esc(c) + '</button>';
        });
        html += '</div>';
      }

      if (state.noteMode === 'layered' && art.cross_links && art.cross_links.length) {
        html += '<div class="ext-section"><div class="ext-label">延伸阅读 · 跨学科关联</div><div class="ext-list">';
        art.cross_links.forEach(function (lk, i) {
          html += '<button class="ext-link" data-link-idx="' + i + '">' +
                    '<div class="ext-link-top">' +
                      '<span class="ext-link-title">' + esc(lk.target_title) + '</span>' +
                      '<span class="ext-link-meta">另见《' + esc(lk.target_vol_name) + '》· 第 ' + lk.target_page + ' 页 · 关联「' + esc(lk.bridge_topic) + '」</span>' +
                    '</div>' +
                    '<div class="ext-link-reason">' + esc(lk.reason) + '</div>' +
                  '</button>';
        });
        html += '</div></div>';
      }
      html += '</section>';
    } else if (!art.enriched) {
      html += '<div class="base-notice">' +
                '<strong>基础电子版提示：</strong>《' + esc(volData.vol_name) + '》当前为 1980 扫描 OCR 基础电子版（支持逐字拼音、目录检索与原书 PDF 对照）。《动物（上）》全册 144 篇已完成 AI 精校、跨学科语义关联、当代科学进展与少儿版精编；其余 13 册可使用项目内置流水线一键扩展。' +
              '</div>';
    }

    // 2. Article Heading
    html += '<div class="art-header">';
    html += '<h1 class="art-title">' + renderRuby(art.title, art.title_py) + '</h1>';
    html += '<div class="art-meta-line">1980 年第四版《' + esc(volData.vol_name) + '》· 第 ' + art.page + (art.end_page && art.end_page !== art.page ? '–' + art.end_page : '') + ' 页' +
              (art.author ? ' · 作者：' + esc(art.author) : '') +
              ' · 约 ' + art.char_count + ' 字</div>';
    html += '</div>';

    // 3. Body Text: Kids Edition OR 1980 Original Edition
    var useKids = state.kids && art.kids_edition;
    if (state.kids && !art.kids_edition) {
      html += '<div class="kids-banner"><span>当前分册尚未生成少儿版，以下为您展示 1980 原文（可开启「拼音」辅助阅读）。</span></div>';
    }

    if (useKids) {
      html += '<div class="kids-banner">' +
                '<span>🌱 <strong>少儿精编版</strong>（适合 6–10 岁亲子共读 · 支持上方「拼音」逐字注音）</span>' +
                '<button class="text-link" id="btn-switch-orig">切换回 1980 原文 →</button>' +
              '</div>';
      html += '<div class="kids-intro' + (state.pinyin ? ' with-pinyin' : '') + '">' +
                renderRuby(art.kids_edition.intro, art.kids_edition.intro_py) +
              '</div>';
      html += '<div class="prose' + (state.pinyin ? ' with-pinyin' : '') + '">';
      art.kids_edition.paras.forEach(function (p, i) {
        var py = (art.kids_edition.paras_py || [])[i] || '';
        html += '<p>' + renderRuby(p, py) + '</p>';
      });
      html += '</div>';
    } else {
      html += '<div class="prose' + (state.pinyin ? ' with-pinyin' : '') + '">';
      art.paras.forEach(function (p, i) {
        var py = (art.paras_py || [])[i] || '';
        html += '<p>' + renderRuby(p, py) + '</p>';
      });
      html += '</div>';
      if (art.author) {
        html += '<div class="author-sign">（' + esc(art.author) + '）</div>';
      }
    }

    // 4. Original 1980 Illustrations
    if (art.illustrations && art.illustrations.length) {
      html += '<div class="illus-gallery">';
      art.illustrations.forEach(function (it, i) {
        html += '<figure class="illus-figure" data-illus-idx="' + i + '">' +
                  '<img src="' + esc(it.src) + '" alt="' + esc(it.caption || art.title) + '" loading="lazy">' +
                  (it.caption ? '<figcaption class="illus-caption">' + esc(it.caption) + '（原书第 ' + it.page + ' 页）</figcaption>' : '<figcaption class="illus-caption">原书第 ' + it.page + ' 页插图</figcaption>') +
                '</figure>';
      });
      html += '</div>';
    }

    // 5. Kids Fun Question
    if (useKids && art.kids_edition.fun_question) {
      html += '<section class="fun-question-card">' +
                '<div class="fun-q-title">💡 亲子小思考</div>' +
                '<p class="fun-q-text">' + esc(art.kids_edition.fun_question) + '</p>' +
              '</section>';
    }

    // 6. Modern Science Progress Card (当代科学进展 1980 → 今)
    if (art.enriched && art.modern_science && state.noteMode !== 'off') {
      var m = art.modern_science;
      var sm2 = statusMeta(m.status);
      html += '<section class="modern-card ' + sm2.cardCls + '">' +
                '<div class="modern-head">' +
                  '<span class="modern-eyebrow">当代科学进展（1980 → 今）</span>' +
                  '<span class="badge ' + sm2.cls + '">' + esc(sm2.label) + '</span>' +
                '</div>' +
                '<h3 class="modern-headline">' + esc(m.headline) + '</h3>' +
                '<p class="modern-text">' + esc(m.update_text) + '</p>' +
                '<div class="modern-milestone">参考学科 / 里程碑：' + esc(m.milestone) + '</div>' +
              '</section>';
    }

    // 7. Proofread Audit Trail
    if (art.enriched && (art.proof_notes && art.proof_notes.length || art.raw_title !== art.title)) {
      var cnt = (art.proof_notes ? art.proof_notes.length : 0) + (art.raw_title !== art.title ? 1 : 0);
      html += '<details class="proof-details"><summary>精校记录：已修正 ' + cnt + ' 处扫描 OCR 误差（保留 1980 原书用字习惯）</summary><ul class="proof-list">';
      if (art.raw_title !== art.title) {
        html += '<li>标题对照原书目录修订：<code>' + esc(art.raw_title) + '</code> → <code>' + esc(art.title) + '</code></li>';
      }
      (art.proof_notes || []).forEach(function (fx) {
        html += '<li><code>' + esc(fx.from) + '</code> → <code>' + esc(fx.to) + '</code>' + (fx.why ? '（' + esc(fx.why) + '）' : '') + '</li>';
      });
      html += '</ul></details>';
    }

    $('article-content').innerHTML = html;

    // Bind dynamic handlers inside article
    var bmBtn = $('btn-bookmark');
    if (bmBtn) {
      bmBtn.onclick = function () {
        var k = keyOf(state.vol, art.n);
        if (bookmarks[k]) { delete bookmarks[k]; toast('已取消收藏'); }
        else { bookmarks[k] = 1; toast('已加入书签收藏'); }
        saveJson(STORAGE_MARKS, bookmarks);
        renderArticle(volData);
        renderToc();
      };
    }

    var swOrig = $('btn-switch-orig');
    if (swOrig) {
      swOrig.onclick = function () {
        state.kids = false;
        savePrefs();
        syncControlsUI();
        renderArticle(volData);
      };
    }

    $('article-content').querySelectorAll('.concept-chip').forEach(function (chip) {
      chip.onclick = function () {
        state.searchQuery = chip.dataset.concept || '';
        state.searchScope = 'all';
        $('search-input').value = state.searchQuery;
        document.querySelectorAll('.scope-tab').forEach(function (t) {
          t.classList.toggle('active', t.dataset.scope === 'all');
        });
        state.tocOpen = true;
        syncControlsUI();
        renderToc();
      };
    });

    $('article-content').querySelectorAll('.ext-link').forEach(function (el) {
      el.onclick = function () {
        var lk = art.cross_links[parseInt(el.dataset.linkIdx, 10)];
        if (!lk) return;
        state.historyStack.push({ vol: state.vol, volName: volData.vol_name, n: art.n, title: art.title });
        navigateTo(lk.target_vol, lk.target_n, true);
      };
    });

    $('article-content').querySelectorAll('.illus-figure').forEach(function (fig) {
      fig.onclick = function () {
        var it = art.illustrations[parseInt(fig.dataset.illusIdx, 10)];
        if (!it) return;
        $('lightbox-img').src = it.src;
        $('lightbox-caption').textContent = (it.caption || art.title) + '（1980 原书第 ' + it.page + ' 页）';
        $('lightbox-modal').classList.remove('hidden');
      };
    });

    // Footer Prev / Next
    var footHtml = '';
    if (idx > 0) {
      var prevA = arts[idx - 1];
      footHtml += '<button class="foot-nav-btn" id="foot-prev">← 上一篇：' + esc(prevA.title) + '</button>';
    } else {
      footHtml += '<span></span>';
    }
    if (scansAvailable() && volData.has_scans) {
      footHtml += '<button class="nav-chip" id="foot-scan">对照 1980 原书第 ' + art.page + ' 页</button>';
    } else {
      footHtml += '<span></span>';
    }
    if (idx < arts.length - 1) {
      var nextA = arts[idx + 1];
      footHtml += '<button class="foot-nav-btn" id="foot-next">下一篇：' + esc(nextA.title) + ' →</button>';
    }
    $('sheet-footer').innerHTML = footHtml;
    if ($('foot-prev')) $('foot-prev').onclick = function () { navigateTo(state.vol, arts[idx - 1].n, false); };
    if ($('foot-next')) $('foot-next').onclick = function () { navigateTo(state.vol, arts[idx + 1].n, false); };
    if ($('foot-scan')) $('foot-scan').onclick = function () {
      state.scanOpen = true;
      state.scanPage = art.page;
      syncControlsUI();
      renderScanPane(volData);
    };

    // Update scan pane if open
    state.scanPage = art.page;
    if (state.scanOpen) renderScanPane(volData);

    // Sync active TOC item and ensure it is visible in the sidebar
    renderToc();
    var actEl = $('toc-list').querySelector('.toc-item.active');
    if (actEl) actEl.scrollIntoView({ block: 'nearest' });
    $('reader-scroll').scrollTop = 0;
  }

  function pad3(num) {
    var s = String(num);
    while (s.length < 3) s = '0' + s;
    return s;
  }

  function scansAvailable() {
    if (!MANIFEST || MANIFEST.public_web) return false;
    var vols = MANIFEST.volumes || [];
    for (var i = 0; i < vols.length; i++) {
      if (vols[i].has_scans) return true;
    }
    return false;
  }

  function renderScanFallback(body, volData, pdfPage) {
    if (MANIFEST && MANIFEST.public_web) {
      body.innerHTML =
        '<div class="scan-fallback">' +
          '<p>当前在线公开版未托管 1980 原书扫描页。</p>' +
          '<p>如需原书扫描页分屏对照，请按仓库说明在本地构建离线阅读器。</p>' +
        '</div>';
      return;
    }
    body.innerHTML =
      '<div class="scan-fallback">' +
        '<p>本册尚未检测到本地预渲染扫描图。</p>' +
        '<p>您可以直接点击上方 <strong>PDF ↗</strong> 打开本地 1980 扫描原件第 ' + pdfPage + ' 页，或运行：<br>' +
        '<code>.venv/bin/python scripts/render_scans.py --vol ' + esc(volData.vol_code) + '</code></p>' +
      '</div>';
  }

  function renderScanPane(volData) {
    var p = Math.max(1, Math.min(volData.total_pages, state.scanPage || 1));
    state.scanPage = p;
    var pdfPage = p + (volData.pdf_offset || 0);
    var pdfHref = '../source/pdfs/' + encodeURIComponent(volData.pdf_file) + '#page=' + pdfPage;
    $('scan-page-label').textContent = volData.vol_name + ' · 原书第 ' + p + ' 页（PDF 第 ' + pdfPage + ' 页）';
    var pdfBtn = $('btn-scan-pdf');
    pdfBtn.href = pdfHref;
    pdfBtn.classList.toggle('hidden', Boolean(MANIFEST && MANIFEST.public_web));
    $('btn-scan-prev').disabled = p <= 1;
    $('btn-scan-next').disabled = p >= volData.total_pages;

    var body = $('scan-body');
    if (scansAvailable() && volData.has_scans) {
      var imgSrc = 'scans/' + encodeURIComponent(volData.vol_code) + '/p' + pad3(p) + '.jpg';
      body.innerHTML = '';
      var img = document.createElement('img');
      img.src = imgSrc;
      img.alt = '1980 原书第 ' + p + ' 页扫描件';
      img.onerror = function () {
        renderScanFallback(body, volData, pdfPage);
      };
      body.appendChild(img);
    } else {
      renderScanFallback(body, volData, pdfPage);
    }
  }

  function navigateTo(volCode, articleN, keepReturnCrumb) {
    if (!keepReturnCrumb && volCode === state.vol) {
      // keep stack only when returning or jumping across links
    }
    state.vol = volCode;
    state.n = articleN;
    syncControlsUI();
    $('article-content').innerHTML = '<div class="loading-state">正在加载《' + esc((getVolMeta(volCode) || {}).vol_name || volCode) + '》…</div>';
    loadVolScript(volCode).then(function (volData) {
      renderArticle(volData);
      syncControlsUI();
    }).catch(function (err) {
      $('article-content').innerHTML = '<div class="loading-state">加载失败：' + esc(err.message) + '</div>';
    });
  }

  function bindGlobalEvents() {
    $('btn-shelf').onclick = function () {
      renderShelf();
      $('shelf-modal').classList.remove('hidden');
    };
    $('btn-open-shelf-side').onclick = $('btn-shelf').onclick;
    $('btn-shelf-close').onclick = function () { $('shelf-modal').classList.add('hidden'); };
    $('shelf-modal').onclick = function (e) { if (e.target === $('shelf-modal')) $('shelf-modal').classList.add('hidden'); };

    $('btn-lightbox-close').onclick = function () { $('lightbox-modal').classList.add('hidden'); };
    $('lightbox-modal').onclick = function (e) { if (e.target === $('lightbox-modal')) $('lightbox-modal').classList.add('hidden'); };

    $('vol-select').onchange = function () {
      state.historyStack = [];
      navigateTo(this.value, 1, false);
    };

    $('btn-toc').onclick = function () {
      state.tocOpen = !state.tocOpen;
      syncControlsUI();
    };

    $('btn-pinyin').onclick = function () {
      state.pinyin = !state.pinyin;
      savePrefs();
      syncControlsUI();
      if (VOL_CACHE[state.vol]) renderArticle(VOL_CACHE[state.vol]);
    };

    document.querySelectorAll('.seg-btn').forEach(function (b) {
      b.onclick = function () {
        state.size = b.dataset.size;
        savePrefs();
        syncControlsUI();
      };
    });

    $('btn-notes').onclick = function () {
      var i = NOTE_MODES.findIndex(function (m) { return m.id === state.noteMode; });
      state.noteMode = NOTE_MODES[(i + 1) % NOTE_MODES.length].id;
      savePrefs();
      syncControlsUI();
      if (VOL_CACHE[state.vol]) renderArticle(VOL_CACHE[state.vol]);
    };

    $('btn-kids').onclick = function () {
      state.kids = !state.kids;
      savePrefs();
      syncControlsUI();
      if (VOL_CACHE[state.vol]) renderArticle(VOL_CACHE[state.vol]);
    };

    $('btn-scan').onclick = function () {
      state.scanOpen = !state.scanOpen;
      syncControlsUI();
      if (state.scanOpen && VOL_CACHE[state.vol]) renderScanPane(VOL_CACHE[state.vol]);
    };
    $('btn-scan-close').onclick = function () {
      state.scanOpen = false;
      syncControlsUI();
    };
    $('btn-scan-prev').onclick = function () {
      state.scanPage -= 1;
      if (VOL_CACHE[state.vol]) renderScanPane(VOL_CACHE[state.vol]);
    };
    $('btn-scan-next').onclick = function () {
      state.scanPage += 1;
      if (VOL_CACHE[state.vol]) renderScanPane(VOL_CACHE[state.vol]);
    };

    $('btn-theme').onclick = function () {
      var i = THEMES.findIndex(function (t) { return t.id === state.theme; });
      state.theme = THEMES[(i + 1) % THEMES.length].id;
      savePrefs();
      syncControlsUI();
    };

    $('btn-print').onclick = function () { window.print(); };

    $('btn-share').onclick = function () {
      var url = location.href;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url).then(function () { toast('已复制当前篇目链接'); }).catch(function () { toast('当前位置：#' + state.vol + '/' + state.n); });
      } else {
        toast('当前位置：#' + state.vol + '/' + state.n);
      }
    };

    $('btn-prev').onclick = function () {
      var vd = VOL_CACHE[state.vol];
      if (!vd) return;
      var i = vd.articles.findIndex(function (a) { return a.n === state.n; });
      if (i > 0) navigateTo(state.vol, vd.articles[i - 1].n, false);
    };
    $('btn-next').onclick = function () {
      var vd = VOL_CACHE[state.vol];
      if (!vd) return;
      var i = vd.articles.findIndex(function (a) { return a.n === state.n; });
      if (i >= 0 && i < vd.articles.length - 1) navigateTo(state.vol, vd.articles[i + 1].n, false);
    };

    $('page-input').addEventListener('keydown', function (e) {
      if (e.key !== 'Enter') return;
      var targetP = parseInt(this.value, 10);
      var vd = VOL_CACHE[state.vol];
      if (isNaN(targetP) || !vd) return;
      var found = vd.articles.find(function (a) { return targetP >= a.page && targetP <= a.end_page; }) ||
                  vd.articles.reduce(function (best, a) {
                    return Math.abs(a.page - targetP) < Math.abs(best.page - targetP) ? a : best;
                  }, vd.articles[0]);
      if (found) navigateTo(state.vol, found.n, false);
    });

    $('btn-return-prev').onclick = function () {
      var prev = state.historyStack.pop();
      if (prev) navigateTo(prev.vol, prev.n, true);
    };

    $('search-input').addEventListener('input', function () {
      state.searchQuery = this.value;
      renderToc();
    });

    document.querySelectorAll('.scope-tab').forEach(function (tab) {
      tab.onclick = function () {
        state.searchScope = tab.dataset.scope;
        document.querySelectorAll('.scope-tab').forEach(function (t) {
          t.classList.toggle('active', t === tab);
        });
        renderToc();
      };
    });

    document.querySelectorAll('.pill').forEach(function (p) {
      p.onclick = function () {
        state.filter = p.dataset.filter;
        document.querySelectorAll('.pill').forEach(function (x) {
          x.classList.toggle('active', x === p);
        });
        renderToc();
      };
    });

    $('btn-jump-current').onclick = scrollTocToActive;

    window.addEventListener('hashchange', function () {
      parseHash();
      navigateTo(state.vol, state.n, true);
    });

    window.addEventListener('keydown', function (e) {
      if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT' || e.target.tagName === 'TEXTAREA')) return;
      if (e.key === 'Escape') {
        $('shelf-modal').classList.add('hidden');
        $('lightbox-modal').classList.add('hidden');
      } else if (e.key === 'ArrowLeft') {
        $('btn-prev').click();
      } else if (e.key === 'ArrowRight') {
        $('btn-next').click();
      } else if (e.key === 'p' || e.key === 'P') {
        $('btn-pinyin').click();
      } else if (e.key === 'k' || e.key === 'K') {
        $('btn-kids').click();
      } else if (e.key === 's' || e.key === 'S') {
        if (scansAvailable()) $('btn-scan').click();
      } else if (e.key === '/') {
        e.preventDefault();
        state.tocOpen = true;
        syncControlsUI();
        $('search-input').focus();
      }
    });
  }

  function init() {
    if (!MANIFEST) {
      $('article-content').innerHTML = '<div class="loading-state">缺少数据文件 web/data/manifest.js，请先运行 build_dataset.py。</div>';
      return;
    }
    if (MANIFEST.stats && MANIFEST.stats.total_articles) {
      var allTab = document.querySelector('.scope-tab[data-scope="all"]');
      if (allTab) {
        allTab.textContent = '全套' + MANIFEST.stats.volumes + '册 (' + MANIFEST.stats.total_articles + '篇)';
      }
    }
    loadPrefs();
    parseHash();
    populateVolSelect();
    bindGlobalEvents();
    syncControlsUI();
    navigateTo(state.vol, state.n, false);
  }

  init();
})();
