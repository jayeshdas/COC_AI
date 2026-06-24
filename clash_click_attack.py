import argparse
import ctypes
import json
import os
import re
import shutil
import time
from ctypes import wintypes
from ollama_utils import check_ollama_connection, extract_text_from_image_ollama


user32 = ctypes.WinDLL("user32", use_last_error=True)

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

SW_RESTORE = 9
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
INPUT_KEYBOARD = 1
MAPVK_VK_TO_VSC = 0


ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class INPUTUNION(ctypes.Union):
    _fields_ = [
        ("ki", KEYBDINPUT),
        ("mi", MOUSEINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", INPUTUNION),
    ]


def _check_bool(result, function, args):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return args


user32.GetWindowRect.errcheck = _check_bool
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.SetCursorPos.errcheck = _check_bool
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT


def find_window(title_part):
    title_part = title_part.lower()
    matches = []

    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True

        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True

        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value

        if title_part in title.lower():
            matches.append((hwnd, title))

        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    if not matches:
        raise RuntimeError(f"No visible window found containing title: {title_part!r}")

    return matches[0]


def get_window_rect(hwnd):
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect


def click_screen(x, y, dry_run=False):
    if dry_run:
        return

    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def virtual_key_code(key):
    if len(key) != 1:
        raise ValueError(f"Only single-character keys are supported: {key!r}")
    return ord(key.upper())


def send_keyboard_input(vk_code, key_up=False, mode="scancode"):
    flags = KEYEVENTF_KEYUP if key_up else 0
    scan_code = 0
    send_vk = vk_code

    if mode == "scancode":
        scan_code = user32.MapVirtualKeyW(vk_code, MAPVK_VK_TO_VSC)
        send_vk = 0
        flags |= KEYEVENTF_SCANCODE

    input_event = INPUT(
        type=INPUT_KEYBOARD,
        union=INPUTUNION(
            ki=KEYBDINPUT(
                wVk=send_vk,
                wScan=scan_code,
                dwFlags=flags,
                time=0,
                dwExtraInfo=0,
            )
        ),
    )
    sent = user32.SendInput(1, ctypes.byref(input_event), ctypes.sizeof(INPUT))
    if sent != 1:
        raise ctypes.WinError(ctypes.get_last_error())


def press_key(key, dry_run=False, mode="scancode"):
    if dry_run:
        return

    vk_code = virtual_key_code(key)
    send_keyboard_input(vk_code, key_up=False, mode=mode)
    time.sleep(0.05)
    send_keyboard_input(vk_code, key_up=True, mode=mode)


def double_click_and_hold_screen(x, y, hold_seconds, dry_run=False):
    if dry_run:
        return

    user32.SetCursorPos(int(x), int(y))
    for _ in range(2):
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.05)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.08)

    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(hold_seconds)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def tap_screen(x, y, taps=1, delay=0.1, dry_run=False):
    if dry_run:
        return

    user32.SetCursorPos(int(x), int(y))
    for _ in range(taps):
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.05)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(delay)


def window_relative_point(rect, rel_x=None, rel_y=None, ratio_x=None, ratio_y=None):
    width = rect.right - rect.left
    height = rect.bottom - rect.top

    if rel_x is None or rel_y is None:
        rel_x = int(width * ratio_x)
        rel_y = int(height * ratio_y)

    return rect.left + rel_x, rect.top + rel_y, rel_x, rel_y


def click_labeled_point(label, rect, rel_x, rel_y, ratio_x, ratio_y, dry_run):
    screen_x, screen_y, used_rel_x, used_rel_y = window_relative_point(
        rect,
        rel_x=rel_x,
        rel_y=rel_y,
        ratio_x=ratio_x,
        ratio_y=ratio_y,
    )

    # print(
    #     f"Clicking {label} at screen=({screen_x}, {screen_y}), "
    #     f"window-relative=({used_rel_x}, {used_rel_y})"
    # )
    click_screen(screen_x, screen_y, dry_run=dry_run)


def tap_border_locations(rect, num_taps=11, border_inset_ratio=0.15, tap_delay=0.1, 
                         game_area_left_ratio=0.0, game_area_right_ratio=0.0,
                         game_area_top_ratio=0.08, game_area_bottom_ratio=0.12, dry_run=False):
    """
    Tap multiple locations around the border of the game area.
    
    Args:
        rect: Window rectangle (RECT object)
        num_taps: Number of tap locations to generate (default 11)
        border_inset_ratio: How far inset from the game area edge to tap (0.0 = edge, 0.15 = 15% inset)
        tap_delay: Delay between taps in seconds
        game_area_left_ratio: Fraction of window width for left UI (default 0.0 = no left margin)
        game_area_right_ratio: Fraction of window width for right UI (default 0.0 = no right margin)
        game_area_top_ratio: Fraction of window height for top UI (default 0.08 = 8%)
        game_area_bottom_ratio: Fraction of window height for bottom UI (default 0.12 = 12%)
        dry_run: If True, don't actually tap
    """
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    
    # Define the game area (exclude UI on all sides)
    game_left = rect.left + int(width * game_area_left_ratio)
    game_right = rect.right - int(width * game_area_right_ratio)
    game_top = rect.top + int(height * game_area_top_ratio)
    game_bottom = rect.bottom - int(height * game_area_bottom_ratio)
    
    game_width = game_right - game_left
    game_height = game_bottom - game_top
    
    # Calculate inset distance from the game area border
    inset_x = int(game_width * border_inset_ratio)
    inset_y = int(game_height * border_inset_ratio)
    
    # Define the border rectangle (inset from game area edges)
    border_left = game_left + inset_x
    border_right = game_right - inset_x
    border_top = game_top + inset_y
    border_bottom = game_bottom - inset_y
    
    # Calculate perimeter and distribute points evenly
    border_width = border_right - border_left
    border_height = border_bottom - border_top
    perimeter = 2 * (border_width + border_height)
    segment = perimeter / num_taps
    
    # Generate tap points around the border
    tap_points = []
    current_distance = 0
    
    for _ in range(num_taps):
        # Determine which side and position on that side
        if current_distance < border_width:
            # Top edge
            x = border_left + current_distance
            y = border_top
        elif current_distance < border_width + border_height:
            # Right edge
            x = border_right
            y = border_top + (current_distance - border_width)
        elif current_distance < 2 * border_width + border_height:
            # Bottom edge
            x = border_right - (current_distance - border_width - border_height)
            y = border_bottom
        else:
            # Left edge
            x = border_left
            y = border_bottom - (current_distance - 2 * border_width - border_height)
        
        tap_points.append((int(x), int(y)))
        current_distance += segment
    
    # Tap each location
    for tap_x, tap_y in tap_points:
        tap_screen(tap_x, tap_y, taps=2, delay=0.05, dry_run=dry_run)
        time.sleep(tap_delay)


def parse_deploy_keys(keys_text):
    keys = [key.strip() for key in keys_text.split(",") if key.strip()]
    if not keys:
        raise ValueError("At least one deploy key is required.")

    for key in keys:
        if len(key) != 1 or not key.isalnum():
            raise ValueError(f"Deploy key must be one letter or digit: {key!r}")

    return keys


def auto_play_attack(hwnd, args):
    if args.manual_play:
        print("Loot condition matched. Stopping automation so you can play manually.")
        return

    rect = get_window_rect(hwnd)
    deploy_keys = parse_deploy_keys(args.deploy_keys)

    print(f"Loot condition matched. Auto-playing with keys {deploy_keys}.")

    user32.SetForegroundWindow(hwnd)
    time.sleep(args.deploy_start_delay)

    for key in deploy_keys:
        print(f"Deploying slot {key}")
        # compute position per-key: 'a' uses center, others use configured deploy position
        if key == "a":
            screen_x, screen_y, rel_x, rel_y = window_relative_point(
                rect, ratio_x=0.5, ratio_y=0.5
            )
        else:
            screen_x, screen_y, rel_x, rel_y = window_relative_point(
                rect,
                rel_x=args.deploy_x,
                rel_y=args.deploy_y,
                ratio_x=args.deploy_ratio_x,
                ratio_y=args.deploy_ratio_y,
            )

        press_key(key, dry_run=args.dry_run)
        time.sleep(args.deploy_key_delay)

        if key == "1":
            # Slot 1: tap 11 times around the border
            tap_border_locations(
                rect,
                num_taps=11,
                border_inset_ratio=args.slot1_border_inset,
                tap_delay=args.slot1_tap_delay,
                game_area_left_ratio=args.game_area_left_ratio,
                game_area_right_ratio=args.game_area_right_ratio,
                game_area_top_ratio=args.game_area_top_ratio,
                game_area_bottom_ratio=args.game_area_bottom_ratio,
                dry_run=args.dry_run,
            )
        elif key == "2":
            hold_seconds = args.deploy_hold_seconds
            double_click_and_hold_screen(
                screen_x,
                screen_y,
                hold_seconds,
                dry_run=args.dry_run,
            )
        elif key == "a":
            tap_screen(
                screen_x,
                screen_y,
                taps=11,
                delay=0.1,
                dry_run=args.dry_run,
            )
        else:
            hold_seconds = args.deploy_hold_seconds_other
            double_click_and_hold_screen(
                screen_x,
                screen_y,
                hold_seconds,
                dry_run=args.dry_run,
            )
        time.sleep(args.deploy_between_delay)

    # Optional second-wave: wait second-wave interval, deploy second-wave keys, then wait post-deploy
    second_wave_keys = parse_deploy_keys(args.second_wave_keys) if args.second_wave_keys else []

    if second_wave_keys:
        print(f"Waiting {args.second_wave_wait} seconds before second-wave deploy.")
        if not args.dry_run:
            time.sleep(args.second_wave_wait)

        for key in second_wave_keys:
            print(f"Deploying slot {key}")
            rect = get_window_rect(hwnd)
            # compute position per-key: 'a' uses center, others use configured deploy position
            if key == "a":
                screen_x, screen_y, rel_x, rel_y = window_relative_point(rect, ratio_x=0.5, ratio_y=0.5)
            else:
                screen_x, screen_y, rel_x, rel_y = window_relative_point(
                    rect,
                    rel_x=args.deploy_x,
                    rel_y=args.deploy_y,
                    ratio_x=args.deploy_ratio_x,
                    ratio_y=args.deploy_ratio_y,
                )

            press_key(key, dry_run=args.dry_run)
            time.sleep(args.deploy_key_delay)

            if key == "1":
                tap_border_locations(
                    rect,
                    num_taps=11,
                    border_inset_ratio=args.slot1_border_inset,
                    tap_delay=args.slot1_tap_delay,
                    game_area_left_ratio=args.game_area_left_ratio,
                    game_area_right_ratio=args.game_area_right_ratio,
                    game_area_top_ratio=args.game_area_top_ratio,
                    game_area_bottom_ratio=args.game_area_bottom_ratio,
                    dry_run=args.dry_run,
                )
            elif key == "a":
                tap_screen(
                    screen_x,
                    screen_y,
                    taps=11,
                    delay=0.1,
                    dry_run=args.dry_run,
                )
            else:
                hold_seconds = args.deploy_hold_seconds_other
                double_click_and_hold_screen(
                    screen_x,
                    screen_y,
                    hold_seconds,
                    dry_run=args.dry_run,
                )
            time.sleep(args.deploy_between_delay)

    print(f"Waiting {args.post_deploy_wait} seconds")
    if not args.dry_run:
        time.sleep(args.post_deploy_wait)

    rect = get_window_rect(hwnd)
    click_labeled_point(
        "Surrender/End Battle",
        rect,
        args.end_battle_x,
        args.end_battle_y,
        args.end_battle_ratio_x,
        args.end_battle_ratio_y,
        args.dry_run,
    )

    if not args.dry_run:
        time.sleep(args.okay_delay)

    rect = get_window_rect(hwnd)
    click_labeled_point(
        "Okay",
        rect,
        args.okay_x,
        args.okay_y,
        args.okay_ratio_x,
        args.okay_ratio_y,
        args.dry_run,
    )

    if not args.dry_run:
        time.sleep(args.return_home_delay)

    rect = get_window_rect(hwnd)
    click_labeled_point(
        "Return Home",
        rect,
        args.return_home_x,
        args.return_home_y,
        args.return_home_ratio_x,
        args.return_home_ratio_y,
        args.dry_run,
    )


def require_ocr_dependencies(tesseract_cmd=None):
    try:
        from PIL import ImageGrab, ImageOps
        import pytesseract
    except ImportError as exc:
        raise RuntimeError(
            "Loot reading needs OCR dependencies. Install them with:\n"
            "  python -m pip install pillow pytesseract\n"
            "You also need the Tesseract OCR app installed and available on PATH."
        ) from exc

    if tesseract_cmd:
        if not os.path.exists(tesseract_cmd):
            raise RuntimeError(f"Tesseract path does not exist: {tesseract_cmd}")
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    elif not shutil.which("tesseract"):
        for path in (
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ):
            if os.path.exists(path):
                pytesseract.pytesseract.tesseract_cmd = path
                break
        else:
            raise RuntimeError(
                "Python OCR packages are installed, but the Tesseract OCR app "
                "was not found. Install Tesseract for Windows, or add "
                r"C:\Program Files\Tesseract-OCR to PATH."
            )

    return ImageGrab, ImageOps, pytesseract


def parse_loot_numbers(ocr_text):
    values = []

    for line in ocr_text.splitlines():
        digits = re.sub(r"\D", "", line)
        if len(digits) >= 4:
            values.append(int(digits))

    if len(values) < 2:
        raise RuntimeError(f"Could not read gold and elixir from OCR text: {ocr_text!r}")

    return values[0], values[1]


def build_loot_ocr_images(image, ImageOps):
    grayscale = ImageOps.grayscale(image)
    contrast = ImageOps.autocontrast(grayscale)
    large = contrast.resize((contrast.width * 8, contrast.height * 8))
    inverted = ImageOps.invert(large)
    threshold = large.point(lambda pixel: 255 if pixel > 135 else 0)
    inverted_threshold = ImageOps.invert(threshold)
    rgb = image.convert("RGB")
    white_mask = ImageOps.grayscale(rgb)
    white_mask.putdata(
        [
            0 if red > 145 and green > 145 and blue > 145 else 255
            for red, green, blue in rgb.getdata()
        ]
    )
    white_mask = white_mask.resize((white_mask.width * 8, white_mask.height * 8))
    white_mask = white_mask.point(lambda pixel: 0 if pixel < 220 else 255)

    return [
        ("white_mask", white_mask),
        ("contrast", large),
        ("inverted", inverted),
        ("threshold", threshold),
        ("inverted_threshold", inverted_threshold),
    ]


def ocr_number_image(image, ImageOps, pytesseract):
    errors = []
    for name, ocr_image in build_loot_ocr_images(image, ImageOps):
        for psm in (7, 8, 13):
            config = f"--psm {psm} -c tessedit_char_whitelist=0123456789"
            ocr_text = pytesseract.image_to_string(ocr_image, config=config)
            digits = re.sub(r"\D", "", ocr_text)
            if len(digits) >= 4:
                return int(digits), f"{name}/psm{psm}: {ocr_text}"
            errors.append(f"{name}/psm{psm}: {ocr_text!r}")

    raise RuntimeError("Could not OCR number row: " + " | ".join(errors))


def read_loot_rows(image, ImageOps, pytesseract, args, save_prefix=None):
    width, height = image.size
    number_left = int(width * args.loot_number_left)
    number_right = int(width * args.loot_number_right)

    row_specs = [
        ("gold", args.gold_row_top, args.gold_row_bottom),
        ("elixir", args.elixir_row_top, args.elixir_row_bottom),
    ]
    values = []
    debug_text = []

    for label, top_ratio, bottom_ratio in row_specs:
        row = image.crop(
            (
                number_left,
                int(height * top_ratio),
                number_right,
                int(height * bottom_ratio),
            )
        )
        if save_prefix:
            row.save(f"{save_prefix}_{label}.png")
        value, text = ocr_number_image(row, ImageOps, pytesseract)
        values.append(value)
        debug_text.append(f"{label} {text}")

    return tuple(values), " | ".join(debug_text)


def parse_json_object(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text, flags=re.IGNORECASE).strip()
        text = re.sub(r"```$", "", text).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def read_loot_with_ollama(image_path, args):
    if not check_ollama_connection():
        raise RuntimeError("Ollama service is unavailable.")

    text = extract_text_from_image_ollama(image_path, model=args.ollama_model)
    result = parse_json_object(text)
    return {
        "gold": int(result.get("gold", 0) or 0),
        "elixir": int(result.get("elixir", 0) or 0),
        "dark_elixir": int(result.get("dark_elixir", 0) or 0),
    }


def save_loot_crop(window_image, args):
    crop = window_image.crop(
        (
            args.ollama_crop_left,
            args.ollama_crop_top,
            args.ollama_crop_right,
            args.ollama_crop_bottom,
        )
    )
    crop_path = os.path.abspath(args.ollama_image_path)
    crop.save(crop_path)
    return crop_path


def read_available_loot(rect, args):
    try:
        from PIL import ImageGrab, ImageOps
    except ImportError as exc:
        raise RuntimeError(
            "Screenshot capture needs Pillow. Install it with: python -m pip install pillow"
        ) from exc
    time.sleep(3)
    screenshot_path = os.path.abspath(args.loot_screenshot_path)
    window_image = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom))
    window_image.save(screenshot_path)

    use_ollama = args.loot_reader in ("ollama", "auto")
    ocr_only = args.loot_reader == "ocr"
    ollama_error = None

    if use_ollama:
        try:
            crop_image_path = save_loot_crop(window_image, args)
            result = read_loot_with_ollama(crop_image_path, args)
            gold = int(result.get("gold", 0))
            elixir = int(result.get("elixir", 0))
            dark_elixir = int(result.get("dark_elixir", 0))

            if args.print_ocr:
                print(f"Ollama loot JSON: {result}")

            if gold > 0 or elixir > 0 or dark_elixir > 0:
                return (gold, elixir), f"ollama: {result}"

            raise RuntimeError(f"Ollama returned zero loot values: {result}")
        except Exception as exc:
            ollama_error = exc
            if args.loot_reader == "ollama":
                raise RuntimeError(f"Ollama loot reader failed: {exc}") from exc
            print(f"Ollama loot reader failed; falling back to OCR. {exc}")

    if ocr_only:
        pass

    ImageGrab, ImageOps, pytesseract = require_ocr_dependencies(args.tesseract_cmd)

    try:
        import read_image_text
    except ImportError as exc:
        raise RuntimeError("Could not import read_image_text.py for OCR.") from exc

    if args.tesseract_cmd:
        read_image_text.pytesseract.pytesseract.tesseract_cmd = args.tesseract_cmd

    result = read_image_text.extract_loot(screenshot_path)
    gold = int(result.get("gold", 0))
    elixir = int(result.get("elixir", 0))
    dark_elixir = int(result.get("dark_elixir", 0))

    if args.print_ocr:
        print(f"OCR JSON: {result}")

    if gold > 0 and elixir > 0:
        return (gold, elixir), f"read_image_text: {result}"

    width = rect.right - rect.left
    height = rect.bottom - rect.top
    bbox = (
        rect.left + int(width * args.loot_crop_left),
        rect.top + int(height * args.loot_crop_top),
        rect.left + int(width * args.loot_crop_right),
        rect.top + int(height * args.loot_crop_bottom),
    )

    image = ImageGrab.grab(bbox=bbox)
    if args.save_loot_crop:
        image.save(args.save_loot_crop)

    try:
        return read_loot_rows(image, ImageOps, pytesseract, args, args.save_loot_rows)
    except RuntimeError as row_error:
        row_error_text = str(row_error)

    errors = []
    for name, ocr_image in build_loot_ocr_images(image, ImageOps):
        config = "--psm 6 -c tessedit_char_whitelist=0123456789"
        ocr_text = pytesseract.image_to_string(ocr_image, config=config)
        try:
            return parse_loot_numbers(ocr_text), f"{name}: {ocr_text}"
        except RuntimeError as exc:
            errors.append(f"{name}: {ocr_text!r}")

    raise RuntimeError(
        "Could not read gold and elixir from OCR text: "
        + (f"Ollama reader failed first: {ollama_error}. " if ollama_error else "")
        + f"read_image_text returned gold={gold}, elixir={elixir}, dark_elixir={dark_elixir}. "
        + row_error_text
        + " | "
        + " | ".join(errors)
    )


def search_until_loot_matches(hwnd, args):
    if args.skip_loot_search or args.dry_run:
        return

    time.sleep(args.loot_initial_delay)

    for attempt in range(1, args.max_next_attempts + 1):
        time.sleep(3)
        rect = get_window_rect(hwnd)
        try:
            (gold, elixir), ocr_text = read_available_loot(rect, args)
        except RuntimeError as exc:
            print(f"Attempt {attempt}: could not read loot, skipping base.")

            if args.check_loot_once:
                print("Checked loot once. Stopping without clicking Next.")
                return

            click_labeled_point(
                "Next",
                rect,
                args.next_x,
                args.next_y,
                args.next_ratio_x,
                args.next_ratio_y,
                args.dry_run,
            )
            time.sleep(args.next_delay+0.5)
            continue

        print(f"Attempt {attempt}: gold={gold:,}, elixir={elixir:,}")

        if args.print_ocr:
            print(f"OCR text: {ocr_text!r}")

        if args.check_loot_once:
            print("Checked loot once. Stopping without clicking Next.")
            return

        should_attack = False
        if args.gold:
            should_attack = gold > args.loot_threshold
        elif args.elixir:
            should_attack = elixir > args.loot_threshold
        else:
            should_attack = gold > args.loot_threshold or elixir > args.loot_threshold

        if should_attack:
            auto_play_attack(hwnd, args)
            return

        click_labeled_point(
            "Next",
            rect,
            args.next_x,
            args.next_y,
            args.next_ratio_x,
            args.next_ratio_y,
            args.dry_run,
        )
        time.sleep(args.next_delay)

    raise RuntimeError(
        f"Loot condition was not found after {args.max_next_attempts} Next clicks."
    )


def click_attack_flow(args):
    hwnd, title = find_window(args.title)
    user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    time.sleep(args.delay)

    rect = get_window_rect(hwnd)
    width = rect.right - rect.left
    height = rect.bottom - rect.top

    print(f"Window: {title}")
    print(f"Window rect: left={rect.left}, top={rect.top}, width={width}, height={height}")

    if args.loot_search_only:
        search_until_loot_matches(hwnd, args)
        return

    click_labeled_point(
        "Attack",
        rect,
        args.x,
        args.y,
        args.ratio_x,
        args.ratio_y,
        args.dry_run,
    )

    if args.skip_find_match:
        return

    time.sleep(args.find_match_delay)
    rect = get_window_rect(hwnd)
    click_labeled_point(
        "Find a Match",
        rect,
        args.find_match_x,
        args.find_match_y,
        args.find_match_ratio_x,
        args.find_match_ratio_y,
        args.dry_run,
    )

    if args.skip_confirm_attack:
        return

    time.sleep(args.confirm_attack_delay)
    rect = get_window_rect(hwnd)
    click_labeled_point(
        "Attack!",
        rect,
        args.confirm_attack_x,
        args.confirm_attack_y,
        args.confirm_attack_ratio_x,
        args.confirm_attack_ratio_y,
        args.dry_run,
    )
    search_until_loot_matches(hwnd, args)


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Click Attack, Find a Match, then Attack!, in a visible Clash "
            "of Clans Windows/emulator window. Then click Next until gold "
            "and elixir loot match the threshold."
        )
    )
    parser.add_argument(
        "--title",
        default="Clash of Clans",
        help="Part of the target window title. Default: Clash of Clans",
    )
    parser.add_argument(
        "--x",
        type=int,
        help="Window-relative X coordinate to click. Use this with --y for exact calibration.",
    )
    parser.add_argument(
        "--y",
        type=int,
        help="Window-relative Y coordinate to click. Use this with --x for exact calibration.",
    )
    parser.add_argument(
        "--ratio-x",
        type=float,
        default=0.11,
        help="Fallback X position as a fraction of the window width. Default: 0.11",
    )
    parser.add_argument(
        "--ratio-y",
        type=float,
        default=0.93,
        help="Fallback Y position as a fraction of the window height. Default: 0.93",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.4,
        help="Seconds to wait after focusing the window before clicking. Default: 0.4",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the click location without moving or clicking the mouse.",
    )
    parser.add_argument(
        "--find-match-x",
        type=int,
        help="Window-relative X coordinate for Find a Match. Use with --find-match-y.",
    )
    parser.add_argument(
        "--find-match-y",
        type=int,
        help="Window-relative Y coordinate for Find a Match. Use with --find-match-x.",
    )
    parser.add_argument(
        "--find-match-ratio-x",
        type=float,
        default=0.197,
        help="Find a Match X position as a fraction of the window width. Default: 0.197",
    )
    parser.add_argument(
        "--find-match-ratio-y",
        type=float,
        default=0.731,
        help="Find a Match Y position as a fraction of the window height. Default: 0.731",
    )
    parser.add_argument(
        "--find-match-delay",
        type=float,
        default=1.0,
        help="Seconds to wait after Attack before clicking Find a Match. Default: 1.0",
    )
    parser.add_argument(
        "--skip-find-match",
        action="store_true",
        help="Only click Attack and do not click Find a Match or Attack!.",
    )
    parser.add_argument(
        "--confirm-attack-x",
        type=int,
        help="Window-relative X coordinate for the final Attack! button. Use with --confirm-attack-y.",
    )
    parser.add_argument(
        "--confirm-attack-y",
        type=int,
        help="Window-relative Y coordinate for the final Attack! button. Use with --confirm-attack-x.",
    )
    parser.add_argument(
        "--confirm-attack-ratio-x",
        type=float,
        default=0.862,
        help="Final Attack! X position as a fraction of the window width. Default: 0.862",
    )
    parser.add_argument(
        "--confirm-attack-ratio-y",
        type=float,
        default=0.865,
        help="Final Attack! Y position as a fraction of the window height. Default: 0.865",
    )
    parser.add_argument(
        "--confirm-attack-delay",
        type=float,
        default=1.0,
        help="Seconds to wait after Find a Match before clicking Attack!. Default: 1.0",
    )
    parser.add_argument(
        "--skip-confirm-attack",
        action="store_true",
        help="Click Attack and Find a Match, but do not click the final Attack! button.",
    )
    parser.add_argument(
        "--skip-loot-search",
        action="store_true",
        help="Stop after the final Attack! click and do not search loot.",
    )
    parser.add_argument(
        "--loot-search-only",
        action="store_true",
        help="Assume the battle-search screen is already open and only check loot / click Next.",
    )
    parser.add_argument(
        "--loot-reader",
        choices=("auto", "ocr", "ollama"),
        default="auto",
        help=(
            "Loot reader to use. auto uses Ollama when available, otherwise OCR."
        ),
    )
    parser.add_argument(
        "--loot-threshold",
        type=int,
        default=150_000,
        help="Stop when the selected resource is greater than this value. Default: 150000.",
    )
    parser.add_argument(
        "--gold",
        action="store_true",
        help="Only check gold against the threshold.",
    )
    parser.add_argument(
        "--elixir",
        action="store_true",
        help="Only check elixir against the threshold.",
    )
    parser.add_argument(
        "--repeat",
        action="store_true",
        help="After a battle ends, start the attack flow again automatically.",
    )
    parser.add_argument(
        "--repeat-delay",
        type=float,
        default=5.0,
        help="Seconds to wait before starting the next attack cycle when --repeat is enabled. Default: 5.",
    )
    parser.add_argument(
        "--manual-play",
        action="store_true",
        help="Use the old behavior: stop after loot matches and do not auto-deploy troops.",
    )
    parser.add_argument(
        "--deploy-keys",
        default="1,2,a,z,q,w,e,r",
        help=(
            "Comma-separated troop/spell slot keys to deploy after loot matches. "
            "Default: 1,2,a,z,q,w,e,r (slots 1 and 2 hold longer; 'a' deploys at center)."
        ),
    )
    parser.add_argument(
        "--deploy-x",
        type=int,
        help="Window-relative X coordinate for troop deployment. Use with --deploy-y.",
    )
    parser.add_argument(
        "--deploy-y",
        type=int,
        help="Window-relative Y coordinate for troop deployment. Use with --deploy-x.",
    )
    parser.add_argument(
        "--deploy-ratio-x",
        type=float,
        default=0.27,
        help="Deployment X position as a fraction of the window width. Default: 0.27.",
    )
    parser.add_argument(
        "--deploy-ratio-y",
        type=float,
        default=0.35,
        help="Deployment Y position as a fraction of the window height. Default: 0.35.",
    )
    parser.add_argument(
        "--deploy-hold-seconds",
        type=float,
        default=5.0,
        help="Seconds to hold mouse down after each deployment double click. Default: 5.",
    )

    parser.add_argument(
        "--deploy-hold-seconds-other",
        type=float,
        default=2.0,
        help=(
            "Seconds to hold mouse down for non-1/2 deployment slots (e.g. z,q,w,e,r). "
            "Default: 2.0"
        ),
    )

    parser.add_argument(
        "--deploy-hold-seconds-a",
        type=float,
        default=10.0,
        help=(
            "Seconds to hold mouse down for the 'a' center deployment slot. Default: 3.0"
        ),
    )
    parser.add_argument(
        "--slot1-border-inset",
        type=float,
        default=0.15,
        help=(
            "How far inset from the border edge to tap for slot 1 (0.0 = edge, 0.15 = 15%% inset). "
            "Default: 0.15"
        ),
    )
    parser.add_argument(
        "--slot1-tap-delay",
        type=float,
        default=0.15,
        help="Delay in seconds between each border tap for slot 1. Default: 0.15.",
    )
    parser.add_argument(
        "--game-area-left-ratio",
        type=float,
        default=0.055,
        help=(
            "Fraction of window width occupied by left sidebar. "
            "Default: 0.055 (5.5%%). Adjust if taps on left side are wrong."
        ),
    )
    parser.add_argument(
        "--game-area-right-ratio",
        type=float,
        default=0.0,
        help=(
            "Fraction of window width occupied by right UI. "
            "Default: 0.0 (no right margin). Adjust if taps extend too far right."
        ),
    )
    parser.add_argument(
        "--game-area-top-ratio",
        type=float,
        default=0.15,
        help=(
            "Fraction of window height occupied by top UI (player info, resources, battle timer, etc.). "
            "Default: 0.15 (15%%). Adjust if taps are going to wrong locations."
        ),
    )
    parser.add_argument(
        "--game-area-bottom-ratio",
        type=float,
        default=0.15,
        help=(
            "Fraction of window height occupied by bottom UI (buttons, troop bar, etc.). "
            "Default: 0.15 (15%%). Adjust if taps are going to wrong locations."
        ),
    )
    parser.add_argument(
        "--deploy-start-delay",
        type=float,
        default=0.8,
        help="Seconds to wait before starting troop deployment. Default: 0.8.",
    )
    parser.add_argument(
        "--deploy-key-delay",
        type=float,
        default=0.25,
        help="Seconds to wait after pressing each deploy key. Default: 0.25.",
    )
    parser.add_argument(
        "--deploy-between-delay",
        type=float,
        default=0.5,
        help="Seconds to wait between deploy slots. Default: 0.5.",
    )
    parser.add_argument(
        "--post-deploy-wait",
        type=float,
        default=30.0,
        help="Seconds to wait after deployment before ending battle. Default: 30.",
    )
    parser.add_argument(
        "--second-wave-keys",
        default="q,w,e,r",
        help=(
            "Comma-separated troop/spell slot keys for the second deployment wave. "
            "Default: q,w,e,r"
        ),
    )
    parser.add_argument(
        "--second-wave-wait",
        type=float,
        default=10.0,
        help="Seconds to wait after the first deploy before performing the second wave. Default: 10.",
    )
    parser.add_argument(
        "--end-battle-x",
        type=int,
        help="Window-relative X coordinate for Surrender/End Battle. Use with --end-battle-y.",
    )
    parser.add_argument(
        "--end-battle-y",
        type=int,
        help="Window-relative Y coordinate for Surrender/End Battle. Use with --end-battle-x.",
    )
    parser.add_argument(
        "--end-battle-ratio-x",
        type=float,
        default=0.115,
        help="Surrender/End Battle X position as a fraction of window width. Default: 0.115.",
    )
    parser.add_argument(
        "--end-battle-ratio-y",
        type=float,
        default=0.805,
        help="Surrender/End Battle Y position as a fraction of window height. Default: 0.805.",
    )
    parser.add_argument(
        "--okay-x",
        type=int,
        help="Window-relative X coordinate for the Okay confirmation button. Use with --okay-y.",
    )
    parser.add_argument(
        "--okay-y",
        type=int,
        help="Window-relative Y coordinate for the Okay confirmation button. Use with --okay-x.",
    )
    parser.add_argument(
        "--okay-ratio-x",
        type=float,
        default=0.615,
        help="Okay button X position as a fraction of window width. Default: 0.615.",
    )
    parser.add_argument(
        "--okay-ratio-y",
        type=float,
        default=0.68,
        help="Okay button Y position as a fraction of window height. Default: 0.68.",
    )
    parser.add_argument(
        "--okay-delay",
        type=float,
        default=1.0,
        help="Seconds to wait after clicking Surrender/End Battle before clicking Okay. Default: 1.",
    )
    parser.add_argument(
        "--return-home-x",
        type=int,
        help="Window-relative X coordinate for the Return Home button. Use with --return-home-y.",
    )
    parser.add_argument(
        "--return-home-y",
        type=int,
        help="Window-relative Y coordinate for the Return Home button. Use with --return-home-x.",
    )
    parser.add_argument(
        "--return-home-ratio-x",
        type=float,
        default=0.52,
        help="Return Home button X position as a fraction of window width. Default: 0.52.",
    )
    parser.add_argument(
        "--return-home-ratio-y",
        type=float,
        default=0.92,
        help="Return Home button Y position as a fraction of window height. Default: 0.92.",
    )
    parser.add_argument(
        "--return-home-delay",
        type=float,
        default=1.0,
        help="Seconds to wait after clicking Okay before clicking Return Home. Default: 1.",
    )
    parser.add_argument(
        "--max-next-attempts",
        type=int,
        default=100,
        help="Maximum number of Next clicks before stopping. Default: 100.",
    )
    parser.add_argument(
        "--loot-initial-delay",
        type=float,
        default=4.0,
        help="Seconds to wait after Attack! before reading loot. Default: 4.0.",
    )
    parser.add_argument(
        "--next-delay",
        type=float,
        default=2.5,
        help="Seconds to wait after clicking Next before reading loot. Default: 2.5.",
    )
    parser.add_argument(
        "--next-x",
        type=int,
        help="Window-relative X coordinate for Next. Use with --next-y.",
    )
    parser.add_argument(
        "--next-y",
        type=int,
        help="Window-relative Y coordinate for Next. Use with --next-x.",
    )
    parser.add_argument(
        "--next-ratio-x",
        type=float,
        default=0.934,
        help="Next button X position as a fraction of the window width. Default: 0.934.",
    )
    parser.add_argument(
        "--next-ratio-y",
        type=float,
        default=0.779,
        help="Next button Y position as a fraction of the window height. Default: 0.779.",
    )
    parser.add_argument(
        "--loot-crop-left",
        type=float,
        default=0.055,
        help="Loot OCR crop left edge as a fraction of window width. Default: 0.055.",
    )
    parser.add_argument(
        "--loot-crop-top",
        type=float,
        default=0.155,
        help="Loot OCR crop top edge as a fraction of window height. Default: 0.155.",
    )
    parser.add_argument(
        "--loot-crop-right",
        type=float,
        default=0.22,
        help="Loot OCR crop right edge as a fraction of window width. Default: 0.22.",
    )
    parser.add_argument(
        "--loot-crop-bottom",
        type=float,
        default=0.34,
        help="Loot OCR crop bottom edge as a fraction of window height. Default: 0.34.",
    )
    parser.add_argument(
        "--loot-number-left",
        type=float,
        default=0.35,
        help="Inside the loot crop, left edge of the number text. Default: 0.35.",
    )
    parser.add_argument(
        "--loot-number-right",
        type=float,
        default=0.98,
        help="Inside the loot crop, right edge of the number text. Default: 0.98.",
    )
    parser.add_argument(
        "--gold-row-top",
        type=float,
        default=0.15,
        help="Inside the loot crop, top edge of the gold number row. Default: 0.15.",
    )
    parser.add_argument(
        "--gold-row-bottom",
        type=float,
        default=0.40,
        help="Inside the loot crop, bottom edge of the gold number row. Default: 0.40.",
    )
    parser.add_argument(
        "--elixir-row-top",
        type=float,
        default=0.40,
        help="Inside the loot crop, top edge of the elixir number row. Default: 0.40.",
    )
    parser.add_argument(
        "--elixir-row-bottom",
        type=float,
        default=0.67,
        help="Inside the loot crop, bottom edge of the elixir number row. Default: 0.67.",
    )
    parser.add_argument(
        "--print-ocr",
        action="store_true",
        help="Print raw OCR text while tuning the loot crop.",
    )
    parser.add_argument(
        "--tesseract-cmd",
        help=(
            "Full path to tesseract.exe if it is not on PATH. Example: "
            r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        ),
    )
    parser.add_argument(
        "--save-loot-crop",
        help="Save the current loot crop image to this path for OCR calibration.",
    )
    parser.add_argument(
        "--save-loot-rows",
        help="Save cropped gold and elixir number rows using this file prefix.",
    )
    parser.add_argument(
        "--loot-screenshot-path",
        default="_loot_screenshot.png",
        help="Path for the full Clash window screenshot passed to read_image_text.py.",
    )
    parser.add_argument(
        "--ollama-model",
        default="minimax-m3:cloud",
        help="Ollama vision model for loot reading. Default: minimax-m3:cloud.",
    )
    parser.add_argument(
        "--ollama-image-path",
        default="_loot_openai_crop.png",
        help="Path for the cropped loot image sent to Ollama.",
    )
    parser.add_argument(
        "--ollama-crop-left",
        type=int,
        default=40,
        help="Pixel left edge of the loot crop inside the Clash window screenshot used by Ollama. Default: 40.",
    )
    parser.add_argument(
        "--ollama-crop-top",
        type=int,
        default=130,
        help="Pixel top edge of the loot crop inside the Clash window screenshot used by Ollama. Default: 130.",
    )
    parser.add_argument(
        "--ollama-crop-right",
        type=int,
        default=300,
        help="Pixel right edge of the loot crop inside the Clash window screenshot used by Ollama. Default: 300.",
    )
    parser.add_argument(
        "--ollama-crop-bottom",
        type=int,
        default=250,
        help="Pixel bottom edge of the loot crop inside the Clash window screenshot used by Ollama. Default: 250.",
    )
    parser.add_argument(
        "--check-loot-once",
        action="store_true",
        help="Read current loot once and stop without clicking Next.",
    )
    args = parser.parse_args()

    if (args.x is None) != (args.y is None):
        parser.error("--x and --y must be supplied together")
    if (args.find_match_x is None) != (args.find_match_y is None):
        parser.error("--find-match-x and --find-match-y must be supplied together")
    if (args.confirm_attack_x is None) != (args.confirm_attack_y is None):
        parser.error("--confirm-attack-x and --confirm-attack-y must be supplied together")
    if (args.next_x is None) != (args.next_y is None):
        parser.error("--next-x and --next-y must be supplied together")
    if (args.deploy_x is None) != (args.deploy_y is None):
        parser.error("--deploy-x and --deploy-y must be supplied together")
    if (args.end_battle_x is None) != (args.end_battle_y is None):
        parser.error("--end-battle-x and --end-battle-y must be supplied together")
    if (args.okay_x is None) != (args.okay_y is None):
        parser.error("--okay-x and --okay-y must be supplied together")
    if (args.return_home_x is None) != (args.return_home_y is None):
        parser.error("--return-home-x and --return-home-y must be supplied together")
    if args.gold and args.elixir:
        parser.error("--gold and --elixir cannot both be supplied")
    if args.repeat_delay < 0:
        parser.error("--repeat-delay must be non-negative")
    if not 0 <= args.loot_number_left < args.loot_number_right <= 1:
        parser.error("--loot-number-left must be less than --loot-number-right")
    if not 0 <= args.gold_row_top < args.gold_row_bottom <= 1:
        parser.error("--gold-row-top must be less than --gold-row-bottom")
    if not 0 <= args.elixir_row_top < args.elixir_row_bottom <= 1:
        parser.error("--elixir-row-top must be less than --elixir-row-bottom")
    if not args.ollama_crop_left < args.ollama_crop_right:
        parser.error("--ollama-crop-left must be less than --ollama-crop-right")
    if not args.ollama_crop_top < args.ollama_crop_bottom:
        parser.error("--ollama-crop-top must be less than --ollama-crop-bottom")
    try:
        parse_deploy_keys(args.deploy_keys)
    except ValueError as exc:
        parser.error(str(exc))

    while True:
        click_attack_flow(args)
        if not args.repeat:
            break
        print(f"Battle finished. Waiting {args.repeat_delay} seconds before starting again.")
        time.sleep(args.repeat_delay)


if __name__ == "__main__":
    main()
