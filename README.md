# عين على الحدث — الموقع والنشر التلقائي

الموقع: **https://ain-ala-hadath.github.io**

هذا الريبو هو مصدر الموقع. كل ٣٠ دقيقة يشتغل GitHub Actions، يسحب آخر الأخبار من
مصادر RSS مجانية، يبني الصفحة بنفس التصميم، وينشرها على Surge.

## إيه اللي بيحصل في كل تشغيل

1. `build.py` يقرأ `site/index.html` (النسخة الأساسية: ٧٧٩ خبر أصلي + ٤٥٩ صورة).
2. يسحب آخر الأخبار من:
   - بي بي سي عربي — https://feeds.bbci.co.uk/arabic/rss.xml
   - سكاي نيوز عربية — https://www.skynewsarabia.com/rss
3. ينزّل صورة كل خبر جديد في `dist/assets/` (بي بي سي بمقاس 800px، سكاي بمقاس 800×450).
4. يدخل الأخبار الجديدة في مصفوفة `ARTICLES` بعد المقال الرئيسي مباشرة (الأحدث الأول)،
   ويظبط مؤشرات `FEATURED` / `picks` / `most` عشان مفيش عنوان يتكرر.
5. ينشر `dist/` على Surge بالتوكن الموجود في `SURGE_TOKEN`.

كل خبر جديد = **عنوان + مقدمة قصيرة + لينك المصدر باسم المصدر**. مفيش نسخ لمقالات كاملة.

## الملفات

- `build.py` — البناء (Python قياسي، بدون أي مكتبات خارجية).
- `site/` — النسخة الأساسية: `index.html` (٧٧٩ خبر) و`assets/` (٤٥٩ صورة).
- `.github/workflows/publish.yml` — الجدولة والنشر.
- `dist/` — ناتج البناء (مش مرفوع على git).

## تشغيل يدوي

من GitHub: تبويب Actions → publish-news → Run workflow.

محليًا:

```bash
python3 build.py
npx surge dist ain-ala-hadath.surge.sh --token "$SURGE_TOKEN"
```

## ملاحظات

- الحساب على GitHub: `ain-ala-hadath` (إيميل mon.2000ata@gmail.com).
- حساب Surge: mon.2000ata@gmail.com.
- لو الريبو قعد فترة بدون أي نشاط، GitHub بيوقف الجدولة بعد ٦٠ يوم؛ إعادة تشغيل
  يدوية واحدة بترجعها.
- الأخبار الأصلية الـ٧٧٩ عمرها ما بتتغير من السكربت.
