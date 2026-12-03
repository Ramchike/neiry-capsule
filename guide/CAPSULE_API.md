# Capsule API и Python SDK

Capsule API — нативный интерфейс Neiry для поиска и подключения, приема сигналов и метрик. `CapsuleSDK` оборачивает его для Python. Chimera — отдельное приложение для просмотра тех же сигналов. Связь между Mac и ESP32 в третьем занятии идет через `bleak`. Она не проходит через Capsule.

## Версия, с которой работаем

Учебный комплект использует Capsule **2.0.98**. На Apple Silicon проект загружает `CapsuleSDK/libCapsuleClient.dylib`. В учебной копии также есть `CapsuleClient.dll` для Windows. Для изменения кода проверяй Python-обертку из зафиксированной версии курса и соответствующую нативную библиотеку. [Python SDK в учебном комплекте](https://github.com/GribanovDS/BSc-Neuroscience-and-Neurointerfaces-autumn-2026/tree/71e7e90ba77ccbfab99d116e8eee7750bf689c70/CapsuleSDK)

## Как идут события

1. `Capsule(path)` загружает библиотеку. `DeviceLocator(capsule.get_lib())` создает поиск.
2. Подпишись через `set_on_devices_list`, затем вызови `request_devices(DeviceType.Band, seconds)` для повязки или `DeviceType.Noise` для генератора. Из списка выбери устройство по серийному номеру, если он задан. Создай `Device(locator, serial, lib)`.
3. Зарегистрируй обработчик состояния, вызови `device.connect(bipolarChannels=False)` и дождись события подключения. В этой обертке статус может прийти как целое число, поэтому код использует `getattr(status, "value", status)` или эквивалент. Имена каналов и частоту считай с подключенного устройства.
4. Назначь нужные обработчики до `device.start()`. Регулярно вызывай `locator.update()` во время поиска, подключения и стрима из того же потока, в котором работаешь с SDK. В графиках это делает таймер Matplotlib. Долгое ожидание без `update()` останавливает доставку событий.
5. При завершении останови активный поток, отключи устройство и вызови `device.release()` до уничтожения локатора. Python-обертка этой версии хранит ссылки на обработчики на уровне модулей. Для экрана посадки проект выделяет отдельный процесс. [Код подключения](../lesson_2/eeg_progressbar_control.py), [экран посадки](../lesson_2/fit.py)

## Потоки и проверка

| Что нужно | Python API | Что проверить |
| --- | --- | --- |
| Статус и параметры | `set_on_connection_status_changed`, `get_channel_names`, `get_eeg_sample_rate` | Событие подключения, список каналов от устройства, частота в Гц. |
| ЭЭГ | `set_on_eeg`, `get_samples_count()`, `get_raw_value(ch, i)`, `get_processed_value(ch, i)`, `get_timestamp(i)` | Один пакет может содержать много отсчетов. Сохраняй время каждого отсчета в миллисекундах SDK. Для сравнения захватов фиксируй, какой сигнал использовался, сырой или обработанный. |
| PSD | `set_on_psd`, `get_frequencies_count()`, `get_frequency(i)`, `get_psd(ch, i)`, `get_timestamp()` | Спектр приходит на собственной сетке частот в Гц и с собственной меткой в миллисекундах SDK. Наше упражнение интегрирует PSD в полосе 8–13 Гц по каждому каналу. |
| Сопротивление | `set_on_resistances`, `get_channel_name(i)`, `get_value(i)` | SDK отдает омы. `fit` отображает кОм, показывает `∞` для свежего неконечного значения. Свежесть и сырой сигнал проверяй отдельно. |
| Движение | `MEMS(device, lib).set_on_update`, `get_accelerometer(i)`, `get_gyroscope(i)`, `get_timestamp(i)` | Проверяй фактические пакеты с физической повязки. Записывай движение отдельно от ЭЭГ, чтобы сравнить распознавание по двум источникам. |
| ФПГ | `Cardio(device, lib).set_on_ppg`, `PPGTimedData.get_value(i)`, `get_timestamp(i)` | Проверь приход пакетов на конкретной модели. Урок 2 не использует ФПГ. |

В записях урока `device_ms` и `events.csv:elapsed_s` принадлежат разным шкалам времени. Для точной синхронизации экспериментов понадобится привязка времени устройства к времени событий. Сейчас скрипт присваивает пакету метку текущего блока при обработке.

## Оригиналы

- Описание Python-обертки и полный пример: [README SDK](https://github.com/GribanovDS/BSc-Neuroscience-and-Neurointerfaces-autumn-2026/blob/71e7e90ba77ccbfab99d116e8eee7750bf689c70/CapsuleSDK/README.md), [examples/main.py](https://github.com/GribanovDS/BSc-Neuroscience-and-Neurointerfaces-autumn-2026/blob/71e7e90ba77ccbfab99d116e8eee7750bf689c70/CapsuleSDK/examples/main.py).
- В архиве проекта есть копии руководства производителя `capsule-api.md` и C-справочника `docs/html/index.html`. В C-справочнике начни с `clCDeviceLocator_Update`, `clCDevice_SetOnEEGDataEvent`, `clCEEGTimedData_GetTimestampMilli` и `clCPSDData_GetTimestampMilli`. [Релиз Capsule 2.0.98 от Neiry](https://t.me/neurocapsule/145)
- Для посадки электрода и признаков включения устройства используй [инструкцию Neiry Headband](https://neiry.ru/support/headband).
