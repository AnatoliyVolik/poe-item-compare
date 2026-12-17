# PoE Item Compare

Оверлей для Path of Exile 1 і Path of Exile 2: наводиш курсор на предмет у грі, тиснеш клавішу
і бачиш, як він змінить DPS і виживаність (EHP) твого білду. Розрахунок робить
[Path of Building Community](https://github.com/PathOfBuildingCommunity), запущений без вікна.

- **F8**: коротка картка (вердикт, DPS, EHP для кожного слота, куди річ підходить, включно з обома сетами зброї).
- **F9**: розширена картка (швидкість, резисти, ефекти флаконів тощо).
- **F10**: додати вдягнуту річ у панель «Спорядження», де можна повернути все як у PoB.
- Гра англійською або російською (переклад словниками Awakened PoE Trade і Exiled Exchange 2, MIT).
- Сама перемикається між PoE 1 і PoE 2 за активним вікном гри.
- При запуску один раз перевіряє на GitHub, чи вийшла нова версія. Нічого не завантажує сама.

## Встановлення

Завантаж `PoE Item Compare Setup.exe` зі сторінки [Releases](https://github.com/AnatoliyVolik/poe-item-compare/releases/latest)
і запусти. Після встановлення відкрий Path of Building з меню програми в треї, імпортуй персонажа і збережи білд.

## Правила GGG

Програма не автоматизує гру: одне натискання клавіші дає один Ctrl+C і одне читання буфера обміну.
`Client.txt` читається лише для нагадування, що білд застарів. Недокументовані API не використовуються.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Збірка

Потрібні Python 3, .NET Framework 4 (`csc.exe`) і портативні копії Path of Building у `vendor/pob` та `vendor/pob2`.

```
python installer/build_installer.py
```

Тести: `python tests/test_compare.py` (і решта файлів у `tests/`).
Версія задається в `installer/Version.cs`; реліз на GitHub має тег `v<версія>`.
