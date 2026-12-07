// 힐스테이트 광주곤지암역 조명 옵션 단가표 → A4 PDF + 카톡용 JPG
// 사용: node render.js <출력폴더> <파일이름(확장자 제외)>
const { chromium } = require('../../tools/scraper/node_modules/playwright');
const path = require('path');
const fs = require('fs');

const outDir = path.resolve(process.argv[2] || path.join(__dirname, 'out'));
const base = process.argv[3] || '조명옵션단가표';
const src = 'file:///' + path.join(__dirname, '조명옵션단가표.html').replace(/\\/g, '/');

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const browser = await chromium.launch({ channel: 'chrome', headless: true });

  // A4 = 794 x 1123 CSS px. 카톡용은 A4 200dpi(1654 x 2339)에 맞춰 배율 지정
  const page = await browser.newPage({ viewport: { width: 794, height: 1123 }, deviceScaleFactor: 1654 / 794 });
  await page.goto(src, { waitUntil: 'networkidle' });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(500);

  // 넘침 검사: .page 안 내용이 A4 높이를 넘으면 경고
  const m = await page.evaluate(() => {
    const pg = document.querySelector('.page');
    const foot = document.querySelector('footer').getBoundingClientRect();
    const bottom = document.querySelector('.bottom').getBoundingClientRect();
    return { pageH: pg.getBoundingClientRect().height, scrollH: pg.scrollHeight, footTop: foot.top, bottomEnd: bottom.bottom, gap: foot.top - bottom.bottom };
  });
  console.log('measure', JSON.stringify(m));

  await page.screenshot({ path: path.join(outDir, base + '.jpg'), type: 'jpeg', quality: 92, clip: { x: 0, y: 0, width: 794, height: 1123 } });
  await page.emulateMedia({ media: 'print' });
  await page.pdf({ path: path.join(outDir, base + '.pdf'), format: 'A4', printBackground: true, margin: { top: 0, bottom: 0, left: 0, right: 0 } });
  console.log('saved', path.join(outDir, base + '.pdf'));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
