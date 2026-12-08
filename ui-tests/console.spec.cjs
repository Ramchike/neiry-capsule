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
