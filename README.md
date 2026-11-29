<div align="center">
  <img src="assets/brand/oculus-icon-256.png" alt="Oculus Logo" width="112" height="112" />
  <h1>Oculus</h1>
  <p><strong>ИИ-помощник для компьютера, который видит ваш экран, помнит контекст и защищает в реальном времени.</strong></p>

  <p>
    <a href="https://github.com/usershadrug/Oculus/stargazers">
      <img src="https://img.shields.io/github/stars/usershadrug/Oculus?style=for-the-badge&color=fbbf24&labelColor=11141c" alt="Stars" />
    </a>
    <img src="https://img.shields.io/badge/Python-3.10+-5ac8fa?style=for-the-badge&logo=python&logoColor=white&labelColor=11141c" alt="Python" />
    <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-6ee7b7?style=for-the-badge&labelColor=11141c" alt="Platform" />
    <img src="https://img.shields.io/badge/UI-PySide6-a78bfa?style=for-the-badge&labelColor=11141c" alt="PySide6" />
  </p>

  <p>
    <a href="#-возможности">Возможности</a> •
    <a href="#-установка">Установка</a> •
    <a href="#-поддерживаемые-модели">Модели ИИ</a> •
    <a href="#-приватность">Приватность</a> •
    <a href="#-архитектура">Архитектура</a>
  </p>
</div>

---

## ✨ Зачем нужен Oculus?

Забудьте про бесконечный цикл **«Скриншот → Копировать → Вставить → Объяснить контекст»**.  
**Oculus** работает локально на вашем ПК, понимает, что именно происходит на экране прямо сейчас, и помогает непосредственно в рабочем процессе — от отладки кода до защиты от подозрительных сайтов.

---

## 🚀 Возможности

| Функция | Описание |
| :--- | :--- |
| 👁️ **Зрение экрана (15 FPS)** | Понимает контекст любой открытой программы без ручных скриншотов. |
| 🪟 **Мини-виджет поверх окон** | Компактный плавающий чат в стиле liquid glass — всегда под рукой, не мешает работе. |
| 🧠 **Память сессий** | Хранит историю задач и формирует итоговые отчёты в локальной базе **SQLite**. |
| 🎯 **Ведение к цели** | Задайте цель, и Oculus подскажет следующий шаг, если вы застряли. |
| 🛡️ **Защита от угроз** | Предупреждает о подозрительных загрузках и опасных сайтах до нажатия кнопки. |
| 🔒 **Privacy Guard** | Автоматическая пауза на личных окнах (банки, менеджеры паролей) и мгновенная остановка по `Ctrl + Shift + Q`. |

---

## 🤖 Поддерживаемые модели

Подключите любимую облачную нейросеть по одному API-ключу или работайте **полностью офлайн** с локальной моделью:

- **Google Gemini** — быстрый мультимодальный анализ экрана
- **Qwen / Qwen-VL** — облачный режим или полностью локальный запуск
- **DeepSeek** — мощная помощь с кодом и логикой
- **Anthropic Claude** — глубокий разбор сложных задач

---

## 📦 Установка

### Windows (в один клик)
Скачайте проект и запустите установщик:
```powershell
.\Install_Oculus.bat
```
Или через PowerShell:
```powershell
.\install.ps1
.\run.ps1
```

### Linux
```bash
chmod +x install.sh run.sh
./install.sh
./run.sh
```

### Ручной запуск (Python 3.10+)
```bash
pip install -r requirements.txt
python main.py
```

---

## 🔒 Приватность

Вся первичная обработка кадров и хранение истории происходят **локально на вашем устройстве**:
- **Privacy Guard** автоматически ставит захват на паузу при открытии чувствительных приложений.
- Горячая клавиша **`Ctrl + Shift + Q`** мгновенно останавливает запись и работу ассистента.
- Для максимальной автономности можно использовать локальную модель `qwen_vl.py` без отправки данных в облако.

---

## 🧩 Архитектура

Локальный конвейер обработки данных:

```text
[ Захват экрана 15 FPS ] ──▶ [ Privacy Guard ] ──▶ [ Локальная память SQLite ] ──▶ [ Выбор ИИ-модели ]
      recorder.py               Фильтрация                 db_manager.py              providers.py
```

<details>
<summary><b>Структура проекта</b></summary>

```text
Oculus/
├── main.py               # Точка входа
├── ui_main.py            # Основной интерфейс и мини-виджет (PySide6)
├── recorder.py           # Захват экрана 15 FPS и Privacy Guard
├── live_assistant.py     # Помощь в реальном времени и ведение к цели
├── chat_engine.py        # Логика диалога и контекста
├── providers.py          # Интеграция с Gemini, Qwen, DeepSeek, Claude
├── qwen_vl.py            # Локальная офлайн-модель
├── db_manager.py         # Локальная база сессий (SQLite)
├── session_report.py     # Генерация отчётов по сессиям
├── assets/               # Иконки и графика
└── installer/            # Скрипты установки для Windows
```

</details>

---

<div align="center">
  <p>Если проект оказался полезным — поддержите его звёздочкой ⭐</p>
  <a href="https://github.com/usershadrug/Oculus">
    <img src="https://img.shields.io/badge/Star%20Oculus%20on%20GitHub-181717?style=for-the-badge&logo=github&logoColor=white" alt="Star on GitHub" />
  </a>
</div>
