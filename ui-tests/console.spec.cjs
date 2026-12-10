const { test, expect } = require('@playwright/test');

for (const viewport of [{width: 1300, height: 800}, {width: 640, height: 500}]) {
  test(`initial layout ${viewport.width}`, async ({page}) => {
    await page.setViewportSize(viewport);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('/');
    await expect(page.getByRole('heading', {name:'Подключите устройства'})).toBeVisible();
    await expect(page.locator('#connection')).toBeVisible();
    await page.getByRole('button', {name:'Датчики', exact:true}).click();
    await expect(page.getByRole('heading', {name:'Датчики повязки'})).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    expect(errors).toEqual([]);
  });
}


test('shows a new eye prediction on the next 100 ms poll', async ({page}) => {
  const start = new Date('2026-01-01T00:00:00Z');
  await page.clock.install({time: start});
  await page.clock.pauseAt(new Date(start.getTime() + 1000));
  await page.addInitScript(() => {
    window.prediction = 0;
    window.pywebview = {api: {get_state: async () => ({
      band_connected: true,
      car_status: 'ready',
      calibrated: true,
      label: window.prediction,
    })}};
  });
  await page.goto('/');
  await expect(page.locator('#eyes')).toHaveText('По модели глаза открыты');
  await page.evaluate(() => { window.prediction = 1; });
  await page.clock.runFor(100);
  await expect(page.locator('#eyes')).toHaveText('По модели глаза закрыты');
});

test('offers another calibration when the model fails the check', async ({page}) => {
  await page.addInitScript(() => {
    window.actions = [];
    window.pywebview = {api: {
      get_state: async () => ({band_connected: true, car_status: 'ready', calibrated: true, ready_for_pilot: false}),
      action: async name => { window.actions.push(name); return {ok: true}; },
    }};
  });
  await page.goto('/');
  await page.getByRole('button', {name: 'Повторить калибровку', exact: true}).first().click();
  await expect.poll(() => page.evaluate(() => window.actions)).toEqual(['calibrate']);
});
