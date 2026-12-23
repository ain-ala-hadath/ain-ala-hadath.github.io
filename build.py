#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build «عين على الحدث»: base site + fresh headlines from free Arabic RSS feeds.

The base site (site/index.html) carries the 779 original articles inside the
ARTICLES array. This script fetches the current RSS items from the free Arabic
feeds below, downloads their images, and inserts them into the array right after
the pinned editorial (index 0), newest first, together with any original
editorial articles kept in site/editorial.json.

New items carry only a headline, a short lead, the source name and a link to the
source. Full articles are never copied. New content is placed at the top of the
list, so the hero (index 0) is the day's editorial brief.

The build also refreshes two things that would otherwise go stale inside the
page: the weather snapshot for the 27 governorates (Open-Meteo, at build time)
and the site URL used by the share buttons.
"""
import hashlib
import html as htmllib
import json
import os
import re
import shutil
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(ROOT, 'site')
DIST = os.path.join(ROOT, 'dist')

UA = 'Mozilla/5.0 (compatible; AinAlaHadathBot/1.0; +https://ain-ala-hadath.github.io/)'

SOURCES = [
    {'name': 'بي بي سي عربي', 'url': 'https://feeds.bbci.co.uk/arabic/rss.xml', 'limit': 24},
    {'name': 'سكاي نيوز عربية', 'url': 'https://www.skynewsarabia.com/rss', 'limit': 24},
    {'name': 'الجزيرة نت', 'url': 'https://www.aljazeera.net/aljazeerarss/a7c186be-1baa-4bd4-9d80-a84db769f779/73d0e1b4-532f-45ef-b135-bfdff8b8cab9', 'limit': 10},
    {'name': 'فرانس 24 عربي', 'url': 'https://www.france24.com/ar/rss', 'limit': 10},
]

# The site is published from this repo; the share buttons must point here and not
# at the old Muse preview link the page was exported with.
LIVE_URL = 'https://ain-ala-hadath.github.io/'

# Weather is refreshed from Open-Meteo at build time (free, no key) for the same
# 27 governorates the page already lists.
GOVS = [
    ('القاهرة', 30.0444, 31.2357), ('الجيزة', 30.0131, 31.2089), ('الإسكندرية', 31.2001, 29.9187),
    ('المنصورة (الدقهلية)', 31.0409, 31.3785), ('الغردقة (البحر الأحمر)', 27.2579, 33.8116),
    ('دمنهور (البحيرة)', 31.0341, 30.4682), ('الفيوم', 29.3084, 30.8428), ('طنطا (الغربية)', 30.7865, 31.0004),
    ('الإسماعيلية', 30.6043, 32.2715), ('شبين الكوم (المنوفية)', 30.5586, 31.0100), ('المنيا', 28.1099, 30.7503),
    ('بنها (القليوبية)', 30.4660, 31.1848), ('الخارجة (الوادي الجديد)', 25.4514, 30.5463),
    ('السويس', 29.9668, 32.5498), ('أسوان', 24.0889, 32.8998), ('أسيوط', 27.1809, 31.1837),
    ('بني سويف', 29.0661, 31.0994), ('بورسعيد', 31.2653, 32.3019), ('دمياط', 31.4165, 31.8133),
    ('الزقازيق (الشرقية)', 30.5877, 31.5020), ('الطور (جنوب سيناء)', 28.2410, 33.6222),
    ('كفر الشيخ', 31.1107, 30.9388), ('مرسى مطروح (مطروح)', 31.3543, 27.2373), ('الأقصر', 25.6872, 32.6396),
    ('قنا', 26.1551, 32.7160), ('العريش (شمال سيناء)', 31.1316, 33.7984), ('سوهاج', 26.5591, 31.6957),
]

WMO = {
    0: 'صافي', 1: 'صافي غالبًا', 2: 'غائم جزئيًا', 3: 'غائم',
    45: 'شبورة', 48: 'شبورة كثيفة',
    51: 'رذاذ خفيف', 53: 'رذاذ', 55: 'رذاذ كثيف', 56: 'رذاذ متجمد', 57: 'رذاذ متجمد',
    61: 'مطر خفيف', 63: 'مطر متوسط', 65: 'مطر غزير', 66: 'مطر متجمد', 67: 'مطر متجمد',
    71: 'ثلج خفيف', 73: 'ثلج متوسط', 75: 'ثلج كثيف', 77: 'حبيبات ثلج',
    80: 'زخات مطر خفيفة', 81: 'زخات مطر', 82: 'زخات مطر غزيرة', 85: 'زخات ثلج', 86: 'زخات ثلج',
    95: 'عواصف رعدية', 96: 'عواصف رعدية مع برَد', 99: 'عواصف رعدية مع برَد',
}

EDITORIAL = os.path.join(SITE, 'editorial.json')

# Sky News Arabia section in the URL path -> site category
SKY_CATS = {
    'middle-east': 'عالم', 'arab-world': 'عالم', 'world': 'عالم', 'international': 'عالم',
    'economy': 'اقتصاد', 'business': 'اقتصاد', 'markets': 'اقتصاد',
    'sport': 'رياضة', 'sports': 'رياضة',
    'technology': 'تكنولوجيا', 'tech': 'تكنولوجيا',
    'culture': 'ثقافة', 'art': 'ثقافة', 'arts': 'ثقافة', 'entertainment': 'ثقافة',
    'health': 'صحة', 'education': 'تعليم', 'egypt': 'مصر', 'variety': 'ثقافة',
}

# light keyword fallback, used when the feed gives no section
KEYWORD_CATS = [
    ('رياضة', ['مباراة', 'الدوري', 'منتخب', 'هدف', 'لاعب', 'الأهلي', 'الزمالك', 'كأس', 'أولمبياد']),
    ('اقتصاد', ['الدولار', 'الجنيه', 'البورصة', 'التضخم', 'اقتصاد', 'استثمار', 'النفط', 'الذهب', 'البنك']),
    ('تكنولوجيا', ['تكنولوجيا', 'ذكاء اصطناعي', 'هاتف', 'إنترنت', 'جوجل', 'أبل', 'تطبيق', 'سيبراني']),
    ('صحة', ['صحة', 'مرض', 'فيروس', 'لقاح', 'مستشفى', 'علاج', 'إيبولا']),
    ('تعليم', ['تعليم', 'مدرسة', 'جامعة', 'طلاب', 'امتحان']),
    ('ثقافة', ['ثقافة', 'فيلم', 'مهرجان', 'كتاب', 'مسرح', 'فن', 'موسيقى']),
    ('سياسة', ['الرئيس', 'الحكومة', 'البرلمان', 'وزير', 'انتخابات', 'سياسي', 'السيسي']),
]

NS = {'media': 'http://search.yahoo.com/mrss/', 'dc': 'http://purl.org/dc/elements/1.1/'}


def log(msg):
    print(msg, flush=True)


def fetch(url, timeout=45):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def clean_text(raw, limit=230):
    if not raw:
        return ''
    s = re.sub(r'<[^>]+>', ' ', raw)
    s = htmllib.unescape(s)
    s = re.sub(r'\s+', ' ', s).strip()
    if len(s) > limit:
        cut = s[:limit]
        sp = cut.rfind(' ')
        s = (cut[:sp] if sp > limit * 0.6 else cut).rstrip('،,. ') + '…'
    return s


def pick_cat(sky_path, title, lead):
    if sky_path:
        for key, cat in SKY_CATS.items():
            if key in sky_path:
                return cat
    blob = (title or '') + ' ' + (lead or '')
    for cat, words in KEYWORD_CATS:
        for w in words:
            if w in blob:
                return cat
    return 'عالم'


def parse_feed(xml_bytes, source):
    items = []
    root = ET.fromstring(xml_bytes)
    for it in root.iter('item'):
        def txt(tag):
            el = it.find(tag)
            return (el.text or '') if el is not None else ''
        title = clean_text(txt('title'), 300)
        lead = clean_text(txt('description'))
        link = txt('link').strip()
        if not title or not link.startswith('http'):
            continue
        img = ''
        th = it.find('media:thumbnail', NS)
        if th is not None and th.get('url'):
            img = th.get('url')
        if not img:
            enc = it.find('enclosure')
            if enc is not None and (enc.get('type') or '').startswith('image'):
                img = enc.get('url') or ''
        if not img:
            mc = it.find('media:content', NS)
            if mc is not None and (mc.get('type') or '').startswith('image'):
                img = mc.get('url') or ''
        # BBC thumbnails come at 240px; ask for a card-sized one
        img = img.replace('/ws/240/', '/ws/800/')
        # Sky serves a 95x53 thumbnail; the same path accepts a bigger crop
        img = re.sub(r'/(\d{2,4})/(\d{2,4})/([^/]+\.(?:jpg|jpeg|png|webp))$', r'/800/450/\3', img)
        pub = txt('pubDate')
        ts = 0
        if pub:
            try:
                ts = parsedate_to_datetime(pub).timestamp()
            except Exception:
                ts = 0
        path = ''
        m = re.match(r'https?://[^/]+/([^/]+)/', link)
        if m:
            path = m.group(1)
        items.append({
            'source': source['name'],
            'title': title,
            'lead': lead,
            'link': link,
            'img': img,
            'cat': pick_cat(path, title, lead),
            'ts': ts,
        })
    return items


def norm_title(s):
    s = re.sub('[\u064B-\u0652\u0640]', '', s or '')
    s = s.replace('إ', 'ا').replace('أ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return re.sub(r'[^\w\u0600-\u06FF]+', ' ', s).strip()


def find_close(text, start, open_ch, close_ch):
    """Index of the bracket that closes the one at `start` (string aware)."""
    depth = 0
    instr = None
    esc = False
    for k in range(start, len(text)):
        c = text[k]
        if instr:
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == instr:
                instr = None
            continue
        if c in '"\'':
            instr = c
        elif c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return k
    raise ValueError('unbalanced brackets')


def existing_titles(page):
    """Titles already inside the base ARTICLES array (old news stays untouched)."""
    i = page.index('var ARTICLES = [')
    j = page.index('[', i)
    end = find_close(page, j, '[', ']')
    arr = page[j:end + 1]
    out = set()
    for m in re.finditer(r'\n\s*title\s*:\s*("(?:[^"\\]|\\.)*")', arr):
        try:
            out.add(norm_title(json.loads(m.group(1))))
        except Exception:
            pass
    return out


def download_images(items, assets_dir):
    for it in items:
        if not it['img']:
            continue
        h = hashlib.md5(it['img'].encode('utf-8')).hexdigest()[:12]
        ext = '.jpg'
        low = it['img'].lower().split('?')[0]
        for cand in ('.jpg', '.jpeg', '.png', '.webp'):
            if low.endswith(cand):
                ext = '.jpg' if cand == '.jpeg' else cand
                break
        name = 'news-%s%s' % (h, ext)
        dest = os.path.join(assets_dir, name)
        if not os.path.exists(dest):
            try:
                data = fetch(it['img'], timeout=30)
                if len(data) < 1200:
                    raise ValueError('tiny image')
                with open(dest, 'wb') as fh:
                    fh.write(data)
            except Exception as e:
                log('  image failed: %s (%s)' % (it['img'][:70], e))
                it['img'] = ''
                continue
        it['local'] = 'assets/' + name


def to_article(it):
    lead = it['lead'] or it['title']
    body = [
        htmllib.escape(lead),
        '<a class="txt src-link" href="%s" target="_blank" rel="noopener nofollow">اقرأ الخبر كاملًا من %s</a>'
        % (htmllib.escape(it['link'], quote=True), htmllib.escape(it['source'])),
    ]
    return {
        'cat': it['cat'],
        'img': it.get('local', ''),
        'alt': it['title'],
        'title': it['title'],
        'lead': lead,
        'time': 'قراءة دقيقة',
        'author': it['source'],
        'body': body,
        'src': it['link'],
        'srcName': it['source'],
        'live': 1,
    }


def ar_num(n):
    return str(n).translate(str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩'))


AR_WEEKDAYS = {0: 'الاثنين', 1: 'الثلاثاء', 2: 'الأربعاء', 3: 'الخميس', 4: 'الجمعة', 5: 'السبت', 6: 'الأحد'}
AR_MONTHS = {1: 'يناير', 2: 'فبراير', 3: 'مارس', 4: 'أبريل', 5: 'مايو', 6: 'يونيو',
             7: 'يوليو', 8: 'أغسطس', 9: 'سبتمبر', 10: 'أكتوبر', 11: 'نوفمبر', 12: 'ديسمبر'}


def page_fixups(page):
    """Keep the published copy pointing at the real site instead of the old preview link."""
    page = re.sub(r"var SITE_URL = '[^']*';", "var SITE_URL = '%s';" % LIVE_URL, page, count=1)
    page = page.replace("// Hero is pinned to the first story: Ahmed Mohamed's article stays on top",
                        '// The hero is pinned to the editorial at index 0')
    # The static date line (crawlers and readers without JS see this one) follows the build date.
    now = datetime.now(ZoneInfo('Africa/Cairo'))
    line = '%s، %s %s %s — القاهرة' % (AR_WEEKDAYS[now.weekday()], ar_num(now.day),
                                       AR_MONTHS[now.month], ar_num(now.year))
    page = re.sub(r'(<span id="todayLine">)[^<]*(</span>)',
                  lambda m: m.group(1) + line + m.group(2), page, count=1)
    # The static note under the weather strip carried the old snapshot date and credited
    # a source we do not read; the numbers now come from Open-Meteo on every build.
    page = re.sub(r'درجات الحرارة كما رُصدت[^<]*',
                  'درجات الحرارة محدَّثة عند كل بناء للموقع بتوقيت القاهرة. المصدر: Open-Meteo.',
                  page, count=1)
    return page


def refresh_weather(page):
    """Replace the frozen weather snapshot with a current reading for every governorate."""
    lats = ','.join('%.4f' % g[1] for g in GOVS)
    lons = ','.join('%.4f' % g[2] for g in GOVS)
    url = ('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s'
           '&current=temperature_2m,weather_code,wind_speed_10m&timezone=Africa%%2FCairo'
           % (lats, lons))
    try:
        data = json.loads(fetch(url, timeout=30).decode('utf-8'))
    except Exception as e:
        log('weather skipped: %s' % e)
        return page
    rows = data if isinstance(data, list) else [data]
    if len(rows) != len(GOVS):
        log('weather skipped: %d rows for %d governorates' % (len(rows), len(GOVS)))
        return page
    lines = []
    for gov, row in zip(GOVS, rows):
        cur = row.get('current') or {}
        temp = cur.get('temperature_2m')
        if temp is None:
            log('weather skipped: no reading for %s' % gov[0])
            return page
        cond = WMO.get(int(cur.get('weather_code') or 0), 'غائم جزئيًا')
        wind = float(cur.get('wind_speed_10m') or 0)
        lines.append('  {gov:"%s", temp:%.1f, cond:"%s", wind:%.1f}' % (gov[0], float(temp), cond, wind))
    new_arr = 'var WEATHER = [\n' + ',\n'.join(lines) + '\n];'
    try:
        i = page.index('var WEATHER = [')
        j = page.index('[', i)
        end = find_close(page, j, '[', ']')
    except ValueError:
        log('weather skipped: WEATHER array not found')
        return page
    page = page[:i] + new_arr + page[end + 1:]
    stamp = datetime.now(ZoneInfo('Africa/Cairo')).strftime('%Y-%m-%d %H:%M')
    page = re.sub(r'/\* Weather snapshot[^*]*\*/',
                  '/* Weather snapshot for all 27 governorates of Egypt — refreshed at build time '
                  '(%s Cairo). Source: Open-Meteo. */' % stamp,
                  page, count=1)
    log('weather refreshed: %d governorates (%s Cairo)' % (len(lines), stamp))
    return page


def load_editorial():
    """Original editorial articles kept in site/editorial.json, newest first."""
    if not os.path.exists(EDITORIAL):
        return []
    try:
        with open(EDITORIAL, encoding='utf-8') as fh:
            raw = json.load(fh)
    except Exception as e:
        log('editorial.json skipped: %s' % e)
        return []
    out = []
    for it in raw:
        if not it.get('title') or not it.get('body'):
            continue
        out.append({
            'cat': it.get('cat', 'رأي'),
            'img': it.get('img', ''),
            'alt': it.get('alt', it['title']),
            'caption': it.get('caption', ''),
            'title': it['title'],
            'lead': it.get('lead', ''),
            'time': it.get('time', 'قراءة ٢ دقائق'),
            'author': it.get('author', 'هيئة التحرير'),
            'body': it['body'],
        })
    log('editorial articles: %d' % len(out))
    return out


def build():
    base_html = os.path.join(SITE, 'index.html')
    page = open(base_html, encoding='utf-8').read()
    page = page_fixups(page)
    page = refresh_weather(page)
    have = existing_titles(page)
    log('base articles: %d unique titles' % len(have))
    editorial = load_editorial()

    collected = []
    seen = set(have) | set(norm_title(a['title']) for a in editorial)
    for src in SOURCES:
        try:
            raw = fetch(src['url'])
            items = parse_feed(raw, src)
        except Exception as e:
            log('feed failed: %s (%s)' % (src['name'], e))
            continue
        items = [i for i in items if i['title']]
        items.sort(key=lambda x: x['ts'], reverse=True)
        kept = 0
        for it in items:
            key = norm_title(it['title'])
            if not key or key in seen:
                continue
            seen.add(key)
            collected.append(it)
            kept += 1
            if kept >= src['limit']:
                break
        log('%s: %d items, %d new' % (src['name'], len(items), kept))

    collected.sort(key=lambda x: x['ts'], reverse=True)

    if os.path.isdir(DIST):
        shutil.rmtree(DIST)
    os.makedirs(DIST)
    shutil.copytree(os.path.join(SITE, 'assets'), os.path.join(DIST, 'assets'))
    for extra in ('robots.txt', 'sitemap.xml'):
        p = os.path.join(SITE, extra)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(DIST, extra))

    download_images(collected, os.path.join(DIST, 'assets'))
    new_articles = editorial + [to_article(it) for it in collected]
    n = len(new_articles)
    log('new articles: %d (%d editorial + %d from feeds)' % (n, len(editorial), n - len(editorial)))

    if n:
        js_items = json.dumps(new_articles, ensure_ascii=False).replace('</', '<\\/')
        # new content goes first, so index 0 (the hero) is today's editorial brief
        # and the older base stories move down the list.
        i = page.index('var ARTICLES = [')
        j = page.index('[', i)
        first_obj = page.index('{', j)
        page = page[:first_obj] + js_items[1:-1] + ',\n' + page[first_obj:]

        # keep the pinned/featured picks pointing at the same old stories
        def shift(nums):
            return '[' + ','.join(str(int(x) + n) for x in nums.split(',')) + ']'
        page = re.sub(r'var FEATURED = \[([0-9,]+)\];',
                      lambda m: 'var FEATURED = %s;' % shift(m.group(1)), page, count=1)
        page = re.sub(r'var picks = \[([0-9,]+)\];',
                      lambda m: 'var picks = %s;' % shift(m.group(1)), page, count=1)
        page = re.sub(r'var most = \[([0-9,]+)\];',
                      lambda m: 'var most = %s;' % shift(m.group(1)), page, count=1)

    with open(os.path.join(DIST, 'index.html'), 'w', encoding='utf-8') as fh:
        fh.write(page)

    # sanity: total count + no duplicate headline
    i = page.index('var ARTICLES = [')
    j = page.index('[', i)
    end = find_close(page, j, '[', ']')
    total = len(re.findall(r'(?:"title"\s*:\s*|\n\s*title\s*:\s*)"', page[j:end]))
    log('ARTICLES now holds %d entries' % total)
    if total < 779:
        raise SystemExit('article count dropped below the original 779')
    log('built dist/ (%d files, %.1f MB)' % (
        sum(len(f) for _, _, f in os.walk(DIST)),
        sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(DIST) for f in fs) / 1048576.0))


if __name__ == '__main__':
    build()
