# Clash of Clans Attack Clicker

A Windows automation script that clicks **Attack**, **Find a Match**, and **Attack!** in a visible Clash of Clans window. After the loot-search screen opens, it reads gold and elixir with OpenAI vision or local OCR, then clicks **Next** until the selected loot threshold is met.

## Requirements

- Windows with a visible Clash of Clans emulator window
- Python 3.8+ installed
- `clash_click_attack.py` and `read_image_text.py` in the same folder
- Optional for local OCR:
  - `python -m pip install pillow pytesseract`
  - Tesseract OCR app installed and available on `PATH`, or pass `--tesseract-cmd` with the full path to `tesseract.exe`
- Optional for OpenAI vision:
  - `OPENAI_API_KEY` environment variable set, or use `--openai-api-key`
- Optional for Azure OpenAI vision:
  - `azure_openai_config.json` with valid Azure deployment settings

## Quick start

Open Clash of Clans, keep the village screen visible, and run:

```powershell
python .\clash_click_attack.py
```

This uses the default `auto` loot reader and will search until gold or elixir exceeds `150000`.

## Run modes

- `--dry-run`: print clicks and positions without moving the mouse
- `--manual-play`: stop after loot matches and do not auto-deploy troops
- `--repeat`: rerun attack flow automatically after a battle finishes
- `--repeat-delay N`: wait `N` seconds before starting the next loop when `--repeat` is enabled
- `--loot-search-only`: assume the battle-search screen is already open and only check loot / click Next
- `--check-loot-once`: read current loot once and stop without clicking Next

## Loot reader options

- `--loot-reader auto`: default. Uses Azure if config exists, then public OpenAI if `OPENAI_API_KEY` is set, otherwise local OCR
- `--loot-reader openai`: use OpenAI vision API
- `--loot-reader azure`: use Azure OpenAI vision
- `--loot-reader ocr`: use local Tesseract OCR only

## Threshold options

- `--loot-threshold N`: stop when selected loot exceeds `N`
- `--gold`: only check gold against the threshold
- `--elixir`: only check elixir against the threshold

Examples:

```powershell
python .\clash_click_attack.py --gold --loot-threshold 1500000
python .\clash_click_attack.py --elixir --loot-threshold 500000
python .\clash_click_attack.py --loot-threshold 1500000
```

## Deployment options

- `--deploy-keys`: comma-separated deployment slots. Default: `1,2,a,z,q,w,e,r`
- `--deploy-x`, `--deploy-y`: exact window-relative deployment position for non-`a` slots
- `--deploy-ratio-x`, `--deploy-ratio-y`: fallback deploy position as a fraction of window width/height
- `--deploy-hold-seconds`: hold time for slots `1` and `2`
- `--deploy-hold-seconds-other`: hold time for other non-`a` slots
- `--deploy-hold-seconds-a`: not used for slot `a`; slot `a` instead taps 9 times at center
- `--deploy-start-delay`: wait before starting deployment
- `--deploy-key-delay`: wait after pressing each deploy key
- `--deploy-between-delay`: wait between deploy slots
- `--post-deploy-wait`: wait after deployment before ending the battle

Example:

```powershell
python .\clash_click_attack.py --deploy-keys 1,2,a,z,q,w,e,r --deploy-hold-seconds 5 --deploy-hold-seconds-other 2 --deploy-start-delay 0.8
```

## End-battle workflow

The script clicks:

1. `Surrender/End Battle`
2. `Okay`
3. `Return Home`

Coordinates can be tuned with:

- `--end-battle-x`, `--end-battle-y`
- `--end-battle-ratio-x`, `--end-battle-ratio-y`
- `--okay-x`, `--okay-y`
- `--okay-ratio-x`, `--okay-ratio-y`
- `--okay-delay`
- `--return-home-x`, `----return-home-y`
- `--return-home-ratio-x`, `--return-home-ratio-y`
- `--return-home-delay`

Example:

```powershell
python .\clash_click_attack.py --return-home-ratio-x 0.52 --return-home-ratio-y 0.92
```

## Next / loot search settings

- `--max-next-attempts`: maximum Next clicks before stopping
- `--loot-initial-delay`: wait after Attack! before the first loot read
- `--next-delay`: wait after clicking Next before the next loot read
- `--next-x`, `--next-y`: exact Next button position
- `--next-ratio-x`, `--next-ratio-y`: fallback Next position

Example:

```powershell
python .\clash_click_attack.py --max-next-attempts 75 --next-ratio-x 0.934 --next-ratio-y 0.779
```

## OCR tuning

If local OCR is used, tune the loot crop and row settings:

- `--loot-crop-left`, `--loot-crop-top`, `--loot-crop-right`, `--loot-crop-bottom`
- `--loot-number-left`, `--loot-number-right`
- `--gold-row-top`, `--gold-row-bottom`
- `--elixir-row-top`, `--elixir-row-bottom`
- `--print-ocr`
- `--save-loot-crop`
- `--save-loot-rows`
- `--tesseract-cmd`
- `--loot-screenshot-path`

Example:

```powershell
python .\clash_click_attack.py --loot-search-only --check-loot-once --print-ocr --save-loot-crop loot_crop.png --tesseract-cmd "C:\Program Files\Tesseract-OCR\tesseract.exe"
```

## OpenAI and Azure config

- `--openai-api-key`: public OpenAI API key
- `--openai-model`: vision-capable model name, default `gpt-5.5`
- `--openai-timeout`: request timeout in seconds
- `--openai-loot-image-path`: cropped loot image path sent to vision API
- `--azure-config-path`: path to Azure config JSON
- `--azure-deployment`: override Azure deployment name
- `--openai-crop-left`, `--openai-crop-top`, `--openai-crop-right`, `--openai-crop-bottom`: crop inside the full screenshot for OpenAI/Azure

Example:

```powershell
python .\clash_click_attack.py --loot-reader openai --openai-model gpt-5.5 --openai-api-key "YOUR_KEY"
```

## Calibration options

If the main Attack button placement is wrong:

- `--x`, `--y` for exact window-relative coordinates
- `--ratio-x`, `--ratio-y` for fallback relative position

If Find a Match or Attack! placement is wrong, use:

- `--find-match-x`, `--find-match-y`
- `--confirm-attack-x`, `--confirm-attack-y`

## Example full commands

```powershell
python .\clash_click_attack.py --dry-run
python .\clash_click_attack.py --repeat --repeat-delay 5 --gold --loot-threshold 1500000
python .\clash_click_attack.py --loot-reader ocr --print-ocr --save-loot-crop loot_crop.png
python .\clash_click_attack.py --deploy-keys 1,2,a,z,q,w,e,r --deploy-hold-seconds 5 --deploy-hold-seconds-other 2 --deploy-start-delay 0.8
```

## Notes

- `--gold` and `--elixir` are mutually exclusive.
- Slot `a` uses center screen tapping (9 taps) rather than the normal deployment hold behavior.
- `--repeat` restarts the attack flow automatically after each completed battle.
- If the window title is different, use `--title "<part of title>"`.
