import zlib from 'node:zlib';
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

function crc32(buf: Buffer): number {
  let c = 0xffffffff;
  for (const byte of buf) {
    c ^= byte;
    for (let k = 0; k < 8; k++) {
      c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
    }
  }
  return (c ^ 0xffffffff) >>> 0;
}

function pngChunk(type: string, data: Buffer): Buffer {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const typeAndData = Buffer.concat([Buffer.from(type, 'ascii'), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(typeAndData), 0);
  return Buffer.concat([len, typeAndData, crc]);
}

// Valid 16x16 RGB PNG generated cleanly for upload tests
function createTestPngBuffer(): Buffer {
  const width = 16;
  const height = 16;
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 2; // RGB
  const rawRows = Buffer.alloc(height * (1 + width * 3), 24);
  for (let y = 0; y < height; y++) rawRows[y * (1 + width * 3)] = 0; // filter byte
  const idat = zlib.deflateSync(rawRows);
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk('IHDR', ihdr),
    pngChunk('IDAT', idat),
    pngChunk('IEND', Buffer.alloc(0)),
  ]);
}

test.describe('FindIt Detective Live Browser E2E & Accessibility', () => {
  test('full Lost -> Analyze -> Match -> Claim -> Staff Approve -> QR Pickup -> Replay Rejection + failures', async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const pageErrors: string[] = [];
    const unexpectedHttpErrors: string[] = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));
    page.on('response', (res) => {
      const status = res.status();
      if (status < 400) return;
      const url = res.url();
      const expectedNegative =
        (status === 403 && url.endsWith('/api/auth/demo-login')) ||
        (status === 400 && url.endsWith('/api/reports')) ||
        (status === 400 && url.endsWith('/api/claims')) ||
        (status === 409 && url.includes('/api/pickups/') && url.endsWith('/redeem'));
      if (!expectedNegative) {
        unexpectedHttpErrors.push(`${status} ${url}`);
      }
    });
    await page.goto('/');

    // Clear Demo Mode banner visible
    await expect(page.getByText(/DEMO MODE:/i)).toBeVisible();

    // Failure case 1: student cannot escalate to Campus staff
    await page.getByRole('button', { name: 'Student 1' }).click();
    await page.locator('fieldset').getByText('Campus staff', { exact: true }).click();
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('alert')).toContainText(/cannot sign in with staff/i);

    // Proper student sign in
    await page.getByRole('button', { name: 'Student 1' }).click();
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('heading', { name: /Where your item stands/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /Staff queue/i })).toHaveCount(0);
    await expect(page.getByText(/Firebase Authentication: Demo adapter/i)).toBeVisible();

    // Navigate to Report
    await page.getByRole('button', { name: /^Report$/i }).click();
    await expect(page.getByRole('heading', { name: /Tell us what happened/i })).toBeVisible();

    // Failure case 2: invalid SVG disguised as JPEG rejected by backend signature check
    await page
      .getByLabel(/Describe it in your own words/i)
      .fill('Black leather wallet with worn left corner, call 9988776655');
    await page.getByLabel(/Photo \(optional/i).setInputFiles({
      name: 'bad.jpg',
      mimeType: 'image/jpeg',
      buffer: Buffer.from('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'),
    });
    await page.getByRole('button', { name: 'Submit report' }).click();
    await expect(page.getByRole('alert')).toContainText(/signature/i);

    // Valid PNG upload
    await page.getByLabel(/Photo \(optional/i).setInputFiles({
      name: 'wallet.png',
      mimeType: 'image/png',
      buffer: createTestPngBuffer(),
    });
    await page.getByRole('button', { name: 'Submit report' }).click();
    await expect(page.getByRole('heading', { name: /What we picked up/i })).toBeVisible();
    await page.getByRole('button', { name: 'Confirm and find matches' }).click();

    // Matches view: check photo & abuse reporting + dismissal branches cleanly
    await expect(page.getByRole('heading', { name: /Leads worth checking/i })).toBeVisible();
    await expect(page.getByText(/similarity score is only a lead/i)).toBeVisible();
    await expect(page.getByText(/F-102/).first()).toBeVisible();

    // Report suspicious content on F-140 (or first lead if present), verify toast, then claim F-102
    await page.getByRole('button', { name: 'Report suspicious content' }).first().click();
    await page.getByLabel(/Why are you flagging this/i).fill('Test suspicious listing check');
    await page.getByRole('button', { name: 'Submit flag' }).click();
    await expect(page.locator('[aria-live="polite"]')).toContainText(/Abuse report filed/i);

    // Claim dialog: test wrong attempt first, then correct answers
    await page.getByRole('button', { name: 'Claim this item' }).first().click();
    const dialog = page.locator('dialog[open]');
    await expect(dialog).toBeVisible();
    await dialog.getByLabel(/Which small item/i).fill('wrong');
    await dialog.getByLabel(/Which side/i).fill('wrong');
    await dialog.getByRole('button', { name: 'Send claim' }).click();
    await expect(dialog.getByRole('alert')).toContainText(/do not match/i);

    await dialog.getByLabel(/Which small item/i).fill('ticket');
    await dialog.getByLabel(/Which side/i).fill('left');
    await dialog.getByRole('button', { name: 'Send claim' }).click();

    await expect(page.getByRole('heading', { name: /Where your item stands/i })).toBeVisible();

    // Staff sign-in and approval
    await page.getByRole('button', { name: 'Sign out' }).click();
    await page.getByRole('button', { name: 'Campus Staff' }).click();
    await page.getByRole('button', { name: 'Sign in' }).click();
    await page.getByRole('button', { name: 'Staff queue', exact: true }).click();

    // Verify Staff view axe-core compliance with active claims
    const staffQueueAxe = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag22aa'])
      .analyze();
    expect(staffQueueAxe.violations).toEqual([]);
    await expect(page.getByText(/2 of 2 private answers matched/i).first()).toBeVisible();
    await page.getByRole('button', { name: 'Approve handoff' }).first().click();

    // Student views scannable QR code and confirms receipt
    await page.getByRole('button', { name: 'Sign out' }).click();
    await page.getByRole('button', { name: 'Student 1' }).click();
    await page.getByRole('button', { name: 'Sign in' }).click();
    // Pickup view + live browser axe scan
    await page.getByRole('button', { name: /^Pickup$/i }).click();

    const qrCanvas = page.locator('canvas.qr-canvas').first();
    await expect(qrCanvas).toBeVisible();
    const pickupAxe = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag22aa'])
      .analyze();
    expect(pickupAxe.violations).toEqual([]);
    const hasDrawnQr = await qrCanvas.evaluate((c: HTMLCanvasElement) => {
      const ctx = c.getContext('2d');
      if (!ctx) return false;
      const data = ctx.getImageData(0, 0, c.width, c.height).data;
      return data.some((v, idx) => idx % 4 === 0 && v < 50);
    });
    expect(hasDrawnQr).toBe(true);

    const pickupHeader = await page.locator('article p.mono').first().innerText();
    const pickupIdMatch = pickupHeader.match(/PK-[A-Z0-9]+/);
    expect(pickupIdMatch).not.toBeNull();
    const pickupId = pickupIdMatch![0];

    const tokenText = (await page.locator('p.code').first().innerText()).trim();
    expect(tokenText.startsWith('FD-')).toBe(true);

    await page.getByLabel(/I have the item in hand/i).first().check();
    await page.getByRole('button', { name: /I received it \(claimant\)/i }).first().click();
    await expect(page.getByText(/Claimant confirmed: yes/i).first()).toBeVisible();

    // Staff redeems token at desk, then replay attempt is rejected with 409
    await page.getByRole('button', { name: 'Sign out' }).click();
    await page.getByRole('button', { name: 'Campus Staff' }).click();
    await page.getByRole('button', { name: 'Sign in' }).click();
    await page.getByRole('button', { name: 'Staff queue', exact: true }).click();

    // Verify Staff view axe-core compliance on desk verification
    const staffDeskAxe = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag22aa'])
      .analyze();
    expect(staffDeskAxe.violations).toEqual([]);

    await page.getByLabel('Pickup ID').fill(pickupId);
    await page.getByLabel('Presented token').fill(tokenText);
    await page.getByRole('button', { name: /Verify & redeem token/i }).click();
    await expect(page.getByText(/Pickup token verified and retired/i).first()).toBeVisible();

    // Replay same token
    await page.getByLabel('Pickup ID').fill(pickupId);
    await page.getByLabel('Presented token').fill(tokenText);
    await page.getByRole('button', { name: /Verify & redeem token/i }).click();
    await expect(page.getByRole('alert')).toContainText(/replay rejected/i);
    expect(pageErrors).toEqual([]);
    expect(unexpectedHttpErrors).toEqual([]);
  });

  test('live browser axe-core WCAG 2.2 AA, keyboard nav, 320px mobile, and 200% zoom checks', async ({
    page,
  }) => {
    // 1. Login screen axe & 320px viewport
    await page.setViewportSize({ width: 320, height: 640 });
    await page.goto('/');
    await expect(page.getByRole('heading', { name: /Find It Detective/i })).toBeVisible();
    const loginOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(loginOverflow).toBe(false);

    const loginAxe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag22aa']).analyze();
    expect(loginAxe.violations).toEqual([]);

    // Verify 3D-perspective canvas tunnel draws visible frames when motion is allowed
    const hasDrawnTunnel = await page.locator('#gl').evaluate((c: HTMLCanvasElement) => {
      const ctx = c.getContext('2d');
      if (!ctx || c.width === 0 || c.height === 0) return false;
      const data = ctx.getImageData(0, 0, c.width, c.height).data;
      return data.some((v, idx) => idx % 4 === 3 && v > 0);
    });
    expect(hasDrawnTunnel).toBe(true);

    // Keyboard focus & visible focus ring + live region update check
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.getByRole('button', { name: 'Student 1' }).focus();
    const outlineWidth = await page.evaluate(() => {
      const el = document.activeElement;
      return el ? getComputedStyle(el).outlineWidth : '0px';
    });
    expect(outlineWidth).not.toBe('0px');
    await page.keyboard.press('Enter');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('heading', { name: /Where your item stands/i })).toBeVisible();
    await expect(page.locator('[aria-live="polite"]')).toContainText(/Signed in as/i);

    // Check Overview at 200% zoom equivalence (640x400 CSS pixels)
    await page.setViewportSize({ width: 640, height: 400 });
    const zoomOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(zoomOverflow).toBe(false);

    const overviewAxe = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag22aa'])
      .analyze();
    expect(overviewAxe.violations).toEqual([]);

    // Check Report & Matches at 320px width + axe
    await page.setViewportSize({ width: 320, height: 640 });
    await page.getByRole('button', { name: /^Report$/i }).click();
    await expect(page.getByRole('heading', { name: /Tell us what happened/i })).toBeVisible();
    const reportOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(reportOverflow).toBe(false);
    const reportAxe = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag22aa'])
      .analyze();
    expect(reportAxe.violations).toEqual([]);

    // Check Matches view axe
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.getByLabel(/Describe it in your own words/i).fill('Black leather wallet lost near library');
    await page.getByRole('button', { name: 'Submit report' }).click();
    await page.getByRole('button', { name: 'Confirm and find matches' }).click();
    await expect(page.getByRole('heading', { name: /Leads worth checking/i })).toBeVisible();
    const matchesAxe = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag22aa'])
      .analyze();
    expect(matchesAxe.violations).toEqual([]);

    // Keyboard Escape closes dialog and restores focus to triggering button
    const claimBtn = page.getByRole('button', { name: 'Claim this item' }).first();
    await claimBtn.focus();
    await claimBtn.click();
    await expect(page.locator('dialog[open]')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('dialog[open]')).toHaveCount(0);
    await expect(claimBtn).toBeFocused();
  });
});
