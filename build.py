#!/usr/bin/env python3
"""把某一天的文章 JSON 渲染成自包含的 HTML 页面，并更新 index.html 跳转到最新一篇。

用法：
    python build.py articles/2026-06-13.json
    python build.py                      # 不带参数则取 articles/ 下日期最新的一篇
"""
import json, sys, glob, os, html
from pathlib import Path
import envload
envload.load()
from article_validation import prepare_article

ROOT = Path(__file__).parent
SITE = ROOT / "docs"     # GitHub Pages「从分支部署」支持 /docs
TEMPLATE = ROOT / "template.html"


def _json_for_script(value):
    return (json.dumps(value, ensure_ascii=False)
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("&", "\\u0026")
            .replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029"))

# 历史目录页（index.html）——自包含、支持夜间模式，风格与阅读页一致
ARCHIVE_TMPL = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="color-scheme" content="light dark">
<title>每日英语 · 历史目录</title>
<meta name="description" content="每日英语阅读历史目录：每天一篇 CET-4 难度短文，双语对照、重点词音标、理解自测，每日 8:40 更新。">
<meta name="theme-color" content="#3370ff">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%233370ff'/%3E%3Ctext x='32' y='46' font-size='40' font-family='Arial' font-weight='700' text-anchor='middle' fill='%23fff'%3EE%3C/text%3E%3C/svg%3E">
<script>
/* 云接口只放行官方域名（CORS），GitHub Pages 旧地址直接跳到官方阅读站 */
(function(){var O='english-daily-38353.app.workbuddy.host',SC='__SHARE_CODE__',h=location.hostname;
if(h===O||!/\\.github\\.io$/i.test(h))return;
var p=location.pathname.replace(/^\\/english-daily(\\/|$)/,'/');
if(p==='')p='/';
var q=new URLSearchParams(location.search);if(SC&&!q.get('sharecode'))q.set('sharecode',SC);
var s=q.toString();location.replace('https://'+O+p+(s?'?'+s:'')+location.hash);})();
</script>
<script async src="https://cdn.jsdelivr.net/npm/@tencent-ai/workbuddy-analytics@latest/lib/analytics.global.js"></script>
<script>
(function(){try{var t=localStorage.getItem('theme');
  if(t!=='light'&&t!=='dark') t=matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light';
  document.documentElement.setAttribute('data-theme',t);}catch(e){}})();
</script>
<style>
  :root{--bg:#f6f7f9;--card:#fff;--ink:#1f2329;--sub:#646a73;--line:#e5e6eb;
    --accent:#3370ff;--kw:#1456f0;--zh:#8a5a00;--hover:#f0f4ff;}
  html[data-theme="dark"]{--bg:#15171a;--card:#22262b;--ink:#e6e8eb;--sub:#9aa0a6;
    --line:#343a42;--accent:#6b97ff;--kw:#86a9ff;--zh:#e3b877;--hover:#262d39;}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
    font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",Segoe UI,Roboto,sans-serif;
    line-height:1.5;-webkit-font-smoothing:antialiased}
  .wrap{max-width:720px;margin:0 auto;padding:20px 16px 60px}
  header{display:flex;align-items:center;justify-content:space-between;gap:10px;
    padding:4px 2px 14px;border-bottom:1px solid var(--line);margin-bottom:6px}
  h1{font-size:22px;margin:0}
  h1 .sub{font-size:13px;color:var(--sub);font-weight:400;margin-left:8px}
  .tg{border:1px solid var(--line);background:var(--card);color:var(--ink);
    border-radius:20px;padding:6px 13px;font-size:13px;cursor:pointer}
  .list{margin-top:6px}
  .search{margin:14px 0 2px}
  .search input{width:100%;padding:10px 12px;font-size:14px;border:1px solid var(--line);
    border-radius:10px;background:var(--card);color:var(--ink)}
  .search input:focus{outline:2px solid var(--accent);outline-offset:1px}
  .month{margin-top:16px}
  .month .mh{font-size:13px;color:var(--sub);margin:0 0 2px;padding:4px 12px;font-weight:700;
    display:flex;align-items:baseline;gap:8px}
  .month .mh .mcnt{font-size:12px;font-weight:400}
  .empty{color:var(--sub);font-size:14px;text-align:center;padding:20px 0}
  a.row{display:flex;align-items:baseline;gap:12px;text-decoration:none;color:inherit;
    padding:13px 12px;border-bottom:1px solid var(--line);border-radius:8px}
  a.row:hover{background:var(--hover)}
  .row .d{font-size:12.5px;color:var(--sub);font-variant-numeric:tabular-nums;min-width:86px;flex-shrink:0}
  .row .t{display:flex;flex-direction:column;gap:2px}
  .row .en{font-size:15.5px;font-weight:600;color:var(--kw)}
  .row .zh{font-size:13px;color:var(--sub)}
  .row.today .d::after{content:"今天";display:inline-block;margin-left:6px;font-size:11px;
    color:#fff;background:var(--accent);border-radius:6px;padding:1px 6px}
  .done{margin-left:auto;color:#fff;background:#2ea043;border-radius:10px;padding:2px 7px;font-size:11px}
  footer{text-align:center;color:var(--sub);font-size:12px;margin-top:26px}
  @media(max-width:480px){.row .d{min-width:0;flex-basis:100%}.row{flex-wrap:wrap;gap:4px 12px}}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>📚 每日英语 · 历史目录<span class="sub">共 __COUNT__ 篇</span></h1>
    <button class="tg" id="tg" onclick="(function(){var d=document.documentElement.getAttribute('data-theme')==='dark';var n=d?'light':'dark';document.documentElement.setAttribute('data-theme',n);try{localStorage.setItem('theme',n);}catch(e){}document.getElementById('tg').textContent=n==='dark'?'☀️ 日间':'🌙 夜间';})()">🌙 夜间</button>
  </header>
  <div class="search"><input id="q" type="search" placeholder="搜索标题 / 中文标题 / 日期…" aria-label="搜索历史文章" autocomplete="off"></div>
  <div class="list" id="list">
__ROWS__
  </div>
  <p class="empty" id="empty" hidden>没有匹配的文章</p>
  <footer>每天早上 8:40 左右自动更新 · 双语对照 / 系统默认选词翻译 / 一键存墨墨</footer>
</div>
<script>
  (function(){var d=document.documentElement.getAttribute('data-theme')==='dark';
    document.getElementById('tg').textContent=d?'☀️ 日间':'🌙 夜间';})();
  document.querySelectorAll('.row[data-date]').forEach(function(row){
    try{var p=JSON.parse(localStorage.getItem('englishDaily:progress:'+row.dataset.date)||'null');
      if(p&&p.completed){var b=document.createElement('span');b.className='done';b.textContent='已读';row.appendChild(b);}}
    catch(e){}
  });
  (function(){
    var input=document.getElementById('q'), empty=document.getElementById('empty');
    function apply(){
      var kw=(input.value||'').trim().toLowerCase(), shown=0;
      document.querySelectorAll('.month').forEach(function(sec){
        var n=0;
        sec.querySelectorAll('a.row').forEach(function(row){
          var hit=!kw||row.textContent.toLowerCase().indexOf(kw)!==-1;
          row.style.display=hit?'':'none'; if(hit)n++;
        });
        sec.style.display=n?'':'none'; shown+=n;
        var c=sec.querySelector('.mcnt'); if(c)c.textContent=n+' 篇';
      });
      empty.hidden=shown>0;
    }
    input.addEventListener('input',apply);
  })();
</script>
</body>
</html>"""


def _share_code():
    """官方阅读站（WorkBuddy 托管）强制要求 sharecode，旧站跳转时自动带上。"""
    return os.environ.get("SITE_SHARECODE", "DNK5EAWV66")


def _write_archive():
    """扫描 articles/ 下全部文章，生成历史目录 index.html（按月份分组、日期倒序）。"""
    files = sorted(glob.glob(str(ROOT / "articles" / "*.json")), reverse=True)
    today = ""
    try:
        import datetime
        today = datetime.date.today().isoformat()
    except Exception:
        pass
    groups, order = {}, []
    total = 0
    for f in files:
        try:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
        except Exception:
            continue
        date = d.get("date") or Path(f).stem
        title = html.escape(d.get("title", "") or "")
        title_zh = html.escape(d.get("title_zh", "") or "")
        cls = "row today" if date == today else "row"
        month = date[:7] if len(date) >= 7 else date
        if month not in groups:
            groups[month] = []
            order.append(month)
        groups[month].append(
            f'    <a class="{cls}" data-date="{date}" href="./{date}.html">'
            f'<span class="d">{date}</span>'
            f'<span class="t"><span class="en">{title}</span>'
            f'<span class="zh">{title_zh}</span></span></a>')
        total += 1
    sections = []
    for month in order:
        y, _, m = month.partition("-")
        label = f"{y} 年 {int(m)} 月" if m.isdigit() else month
        items = groups[month]
        sections.append(
            f'  <section class="month" data-month="{month}">\n'
            f'    <h2 class="mh">{label}<span class="mcnt">{len(items)} 篇</span></h2>\n'
            + "\n".join(items) + "\n  </section>")
    page = (ARCHIVE_TMPL
            .replace("__ROWS__", "\n".join(sections) or '    <p style="color:var(--sub)">还没有文章</p>')
            .replace("__COUNT__", str(total))
            .replace("__SHARE_CODE__", _share_code()))
    (SITE / "index.html").write_text(page, encoding="utf-8")


def pick_latest():
    files = sorted(glob.glob(str(ROOT / "articles" / "*.json")))
    if not files:
        sys.exit("articles/ 下没有任何文章 JSON")
    return files[-1]


def build(json_path: str) -> str:
    data = prepare_article(json.loads(Path(json_path).read_text(encoding="utf-8")))
    # WorkBuddy 云服务公开配置：endpoint / publishableKey / oauthRelayBaseUrl
    # 由 publicConfig 提供，写在 secret.env（gitignore），注入前端初始化。
    cloud_cfg = {
        "endpoint": os.environ.get("CLOUD_ENDPOINT", ""),
        "oauthRelayBaseUrl": os.environ.get("CLOUD_OAUTH_RELAY", ""),
        "publishableKey": os.environ.get("CLOUD_PUBLISHABLE_KEY", ""),
    }
    desc = (data.get("intro_zh") or data.get("title_zh") or "").strip()
    tpl = TEMPLATE.read_text(encoding="utf-8")
    page = (tpl
            .replace("__ARTICLE_DATA__", _json_for_script(data))
            .replace("__TITLE__", html.escape(data.get("title", "每日英语")))
            .replace("__DESC__", html.escape(desc, quote=True))
            .replace("__CLOUD_CONFIG__", _json_for_script(cloud_cfg))
            .replace("__SHARE_CODE__", _share_code()))
    SITE.mkdir(exist_ok=True)
    out = SITE / f"{data['date']}.html"
    out.write_text(page, encoding="utf-8")

    # index.html 改为「历史目录」页（列出全部文章）
    _write_archive()
    print("已生成", out)
    return str(out)


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else pick_latest()
    build(src)
