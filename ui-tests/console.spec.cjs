const { test, expect } = require('@playwright/test');

for (const viewport of [{width: 1300, height: 800}, {width: 640, height: 500}]) {
  test(`operator flow ${viewport.width}`, async ({page}) => {
    await page.setViewportSize(viewport);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('/?demo=1');
    await expect(page.getByText('Демонстрационный режим', {exact:true}).first()).toBeVisible();
    const connection = page.locator('#connection');
    await expect(connection).toBeVisible();
    await page.getByRole('button', {name:'Подключить', exact:true}).click();
    await expect(page.getByRole('alert')).toContainText('Выберите повязку и машинку');
    await page.getByRole('button', {name:'Закрыть уведомление'}).click();
    await expect(page.getByRole('alert')).toBeHidden();
    await page.getByRole('button', {name:'Найти устройства'}).click();
    await page.locator('#band').selectOption('821733');
    await page.locator('#car').selectOption('red');
    await page.getByRole('button', {name:'Подключить', exact:true}).click();
    await expect(connection).toBeHidden();
    await expect(page.locator('#footer-band')).toBeVisible();
    const connectionToggle = page.getByRole('button', {name:'Подключение', exact:true});
    await connectionToggle.focus();
    await page.keyboard.press('Enter');
    await expect(connection).toBeVisible();
    await expect(connectionToggle).toHaveAttribute('aria-expanded', 'true');
    await page.getByRole('button', {name:'Подключение', exact:true}).click();
    await expect(connection).toBeHidden();
    await page.getByRole('button', {name:'Калибровка', exact:true}).click();
    for (let i=0; i<6; i++) await page.getByRole('button', {name:'Начать блок'}).click();
    await expect(page.getByText('Калибровка завершена', {exact:true})).toBeVisible();
    await page.getByRole('button', {name:'Включить синхронизацию'}).click();
    await expect(page.getByRole('heading', {name:'Глаза открыты'})).toBeVisible();
    await expect(page.locator('#command')).toHaveText('вперед');
    await page.getByRole('button', {name:'Остановить', exact:true}).click();
    await expect(page.locator('#command')).toHaveText('стоп');
    await expect(page).toHaveScreenshot(`console-${viewport.width}.png`, {fullPage:true, animations:'disabled'});
    await page.getByRole('button', {name:'Датчики', exact:true}).click();
    for (const ch of ['O1', 'O2', 'T3', 'T4']) await expect(page.locator(`#metric-${ch}`)).toBeVisible();
    await expect(page).toHaveScreenshot(`sensors-${viewport.width}.png`, {fullPage:true, animations:'disabled'});
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    expect(errors).toEqual([]);
  });
}

test('closed eyes, missing signal and controller error are distinct', async ({page}) => {
  await page.goto('/?demo=1');
  await page.evaluate(() => {
    bridge = null;
    update({bands: [], cars: [], sensors: {}, band_connected: true, car_status: 'ready',
      calibrated: true, sync: true, label: 1, command: 'B,100', message: 'Готово'});
  });
  await expect(page.getByRole('heading', {name:'Глаза закрыты'})).toBeVisible();
  await expect(page.locator('#command')).toHaveText('назад');
  await page.evaluate(() => update({bands: [], cars: [], sensors: {}, band_connected: true,
    car_status: 'ready', label: null, command: 'S', message: 'Ожидаем свежий сигнал и связь'}));
  await expect(page.getByRole('heading', {name:'Ожидаем сигнал'})).toBeVisible();
  await page.evaluate(() => update({error:true, message:'Ошибка контроллера'}));
  await expect(page.getByRole('alert')).toContainText('Ошибка контроллера');
  await expect(page.locator('#connection')).toBeVisible();
  await expect(page.locator('#command')).toHaveText('неизвестно');
  await page.getByRole('button', {name:'Закрыть уведомление'}).click();
  await page.evaluate(() => update({error:true, message:'Ошибка контроллера'}));
  await expect(page.getByRole('alert')).toBeHidden();
});
