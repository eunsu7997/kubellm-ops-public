const { chromium } = require('playwright');

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH, headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1024, height: 980 } });
    await page.goto('http://127.0.0.1:18004/', { waitUntil: 'networkidle' });
    await page.waitForFunction(() => document.querySelector('#status').textContent.includes('mock-model'));
    await page.locator('#prompt').fill('How does the Gateway relay an SSE response?');
    await page.locator('#send').click();
    await page.waitForFunction(() => document.querySelector('#timing').textContent.includes('완료'));
    if (!(await page.locator('#messages').innerText()).includes('[mock response]')) {
      throw new Error('The mock backend response was not visible');
    }
    await page.screenshot({ path: '.runtime/v2-mock/mock-chat-demo.png', fullPage: true });
    console.log('MOCK_DEMO_SCREENSHOT .runtime/v2-mock/mock-chat-demo.png');
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
