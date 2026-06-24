import json
import re

import cv2
import pytesseract

pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

def extract_loot(img_path):
    img = cv2.imread(img_path)

    # Available Loot region
    roi = img[80:250, 40:300]

    # Upscale
    roi = cv2.resize(roi, None, fx=4, fy=4)

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

    _, thresh = cv2.threshold(
        gray,
        180,
        255,
        cv2.THRESH_BINARY
    )

    config = (
        "--oem 3 "
        "--psm 6 "
        "-c tessedit_char_whitelist=0123456789 "
    )

    text = pytesseract.image_to_string(
        thresh,
        config=config
    )

    nums = re.findall(r'\d+', text)

    result = {
        "gold": int(nums[0]) if len(nums) > 0 else 0,
        "elixir": int(nums[1]) if len(nums) > 1 else 0,
        "dark_elixir": int(nums[2]) if len(nums) > 2 else 0
    }

    return result

if __name__ == "__main__":
    print(json.dumps(extract_loot("image.png"), indent=4))
