#!/usr/bin/env bash
# Установка AI Screen Agent: системные пакеты (Arch) + виртуальное окружение .venv
set -e
cd "$(dirname "$0")"

if command -v pacman >/dev/null 2>&1; then
    echo "==> Системные пакеты (Arch Linux)"
    # python-evdev — нужен pynput (иначе pip собирает его из исходников); tk — для pyautogui;
    # xcb-util-cursor — Qt на X11; grim/slurp — захват на Wayland (Hyprland/Sway);
    # xdg-desktop-portal — захват на KDE/GNOME Wayland; xdotool/xorg-xprop — заголовок окна на X11;
    # ydotool — ввод на нативном Wayland; noto-fonts-emoji — значки на кнопках.
    sudo pacman -S --needed --noconfirm python python-pip python-evdev tk xcb-util-cursor \
        grim slurp xdg-desktop-portal xdotool xorg-xprop ydotool noto-fonts noto-fonts-emoji || \
        echo "!! Часть пакетов не установилась — приложение всё равно запустится, но без некоторых функций"
fi

echo "==> Виртуальное окружение .venv"
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install --upgrade pip -q
.venv/bin/python -m pip install -r requirements.txt

echo
echo "Готово. Запуск:  ./run.sh"
echo "В приложении: Настройки ИИ → Gemini или Qwen → API-ключ → Проверить API."
