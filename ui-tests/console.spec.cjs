const { test, expect } = require('@playwright/test');

for (const viewport of [{width: 1300, height: 800}, {width: 640, height: 500}]) {
  test(`initial layout ${viewport.width}`, async ({page}) => {
    await page.setViewportSize(viewport);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('/');
    await expect(page.getByRole('heading', {name:'Подключите повязку'})).toBeVisible();
    await expect(page.locator('#connection')).toBeVisible();
    await page.getByRole('button', {name:'Датчики', exact:true}).click();
    await expect(page.getByRole('heading', {name:'Датчики повязки'})).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    expect(errors).toEqual([]);
  });
}


test('shows a new eye prediction without a car on the next 100 ms poll', async ({page}) => {
  const start = new Date('2026-01-01T00:00:00Z');
  await page.clock.install({time: start});
  await page.clock.pauseAt(new Date(start.getTime() + 1000));
  await page.addInitScript(() => {
    window.prediction = 0;
    window.pywebview = {api: {get_state: async () => ({
      band_connected: true,
      car_status: 'не подключена',
      calibrated: true,
      label: window.prediction,
    })}};
  });
  await page.goto('/');
  await expect(page.locator('#eyes')).toHaveText('По модели глаза открыты');
  await expect(page.getByRole('button', {name:'Откалибровать заново'})).toBeVisible();
  await expect(page.getByRole('button', {name:'Подключить машинку'})).toBeVisible();
  await page.evaluate(() => { window.prediction = 1; });
  await page.clock.runFor(100);
  await expect(page.locator('#eyes')).toHaveText('По модели глаза закрыты');
});

test('starts calibration with just the headband and enables sync after the car connects', async ({page}) => {
  await page.addInitScript(() => {
    const state = {
      band_connected: true,
      car_status: 'не подключена',
      signal_good: true,
      cars: [{id:'car-1', name:'neuro_car_test'}],
      motor_power: 30,
    };
    window.pywebview = {api: {
      get_state: async () => ({...state}),
      action: async (name, value) => {
        if (name === 'calibrate') state.calibration_active = true;
        if (name === 'begin_block') state.calibration_running = true;
        if (name === 'select_car') state.selected_car = value;
        if (name === 'connect' && state.selected_car) state.car_status = 'подключаем';
        if (name === 'set_motor_power') state.motor_power = value;
        return {ok: true};
      },
    }};
    window.finishCalibration = () => Object.assign(state, {
      calibrated: true, calibration_active: false, calibration_running: false,
    });
    window.connectCar = () => { state.car_status = 'ready'; };
    window.getMotorPower = () => state.motor_power;
  });
  await page.goto('/');
  await page.getByRole('button', {name:'Начать калибровку'}).click();
  await page.getByRole('button', {name:'Начать блок'}).click();
  await expect(page.getByRole('button', {name:'Идет запись'})).toBeDisabled();
  await page.evaluate(() => window.finishCalibration());
  const connectCar = page.getByRole('button', {name:'Подключить машинку'});
  await connectCar.click();
  await expect(page.locator('#car')).toBeFocused();
  await page.locator('#car').selectOption('car-1');
  await expect(connectCar).toHaveAttribute('data-action', 'connect');
  await connectCar.click();
  await expect(page.getByRole('button', {name:'Подключаем машинку…'})).toBeDisabled();
  const power = page.getByRole('slider', {name:/Мощность моторов/});
  await expect(power).toHaveValue('30');
  await power.press('ArrowLeft');
  await expect(page.locator('#motor-power-value')).toHaveText('29 %');
  await expect.poll(() => page.evaluate(() => window.getMotorPower())).toBe(29);
  const sync = page.getByRole('button', {name:'Включить синхронизацию'});
  await expect(sync).toBeDisabled();
  await expect(page.locator('#command-line')).toBeHidden();
  await page.evaluate(() => window.connectCar());
  await expect(sync).toBeEnabled();
  await expect(connectCar).toBeHidden();
});
