# مراقب محافظ FOMO على GitHub Actions (مجاني)

يراقب قائمة أفضل 100 متداول (الملف `fomo_top100_wallets.csv`) ويرسل رسالة تلجرام عندما تشتري **محفظتان أو أكثر نفس العملة** خلال 30 دقيقة (شراء فقط).

## الخطوات (مرة واحدة)

1. أنشئ حسابًا على GitHub (إن لم يكن لديك)، ثم **New repository**:
   - الاسم مثلًا `fomo-watch`
   - اختر **Public** (دقائق Actions مجانية بلا حد) أو Private (2000 دقيقة/شهر تكفي)
   - اضغط Create repository.

2. في صفحة المستودع: **Add file → Upload files**، واسحب **كل محتويات هذا المجلد**:
   - `fomo_watch.py`
   - `fomo_top100_wallets.csv`
   - `state.json`
   - مجلد `.github` (معه ملف `workflows/watch.yml`)
   ثم **Commit changes**.
   > إن لم يظهر مجلد `.github` عند السحب، أنشئ الملف يدويًا: Add file → Create new file واكتب المسار `.github/workflows/watch.yml` والصق محتواه.

3. أضف الأسرار: **Settings → Secrets and variables → Actions → New repository secret**، وأضف ثلاثة:
   - `FOMO_API_KEY` = مفتاح fomoapi
   - `TELEGRAM_BOT_TOKEN` = توكن البوت
   - `TELEGRAM_CHAT_ID` = `-1005889589294`

4. افتح تبويب **Actions** وفعّل سير العمل إن طُلب (Enable workflow / Allow all workflows). لتجربة فورية: اختر «FOMO wallet watcher» ثم **Run workflow**.

5. بعدها يعمل تلقائيًا كل 30 دقيقة ويرسل التنبيه للمجموعة. نقطة التقدم (`state.json`) تُحدَّث في المستودع تلقائيًا.
   - كل تنبيه يحتوي زر **«📋 نسخ عنوان العقد»** وأزرار روابط **GMGN** و**FOMO** و**Axiom** لصفحة العملة، مع العنوان بصيغة قابلة للنسخ بالضغط عليه.

## ملاحظات مهمة
- التنبيه يعتمد على موجز FOMO (app feed) الذي يعرض **الصفقات الكبيرة** فقط (تقريبًا 3000$ فأكثر) — فالتنبيهات للشراء الكبير فقط وليست كل صفقة.
- الخطة المجانية لمفتاح fomoapi تعطي 250,000 رصيد شهريًا؛ الفحص كل 30 دقيقة يستهلك ~180,000 كحد أقصى، والفحص الذي لا يجد جديدًا مجاني.
- إذا توقفت المراقبة تلقائيًا: GitHub يوقف الجداول بعد 60 يومًا من عدم وجود أي نشاط في المستودع — يكفي تعديل بسيط/commit لإعادة التفعيل.
- لتغيير الشرط: عدّل `MIN_WALLETS` أو `WINDOW_MINUTES` في ملف `.github/workflows/watch.yml`.
- الأسرار محفوظة في GitHub Secrets ولا تظهر في الكود.
