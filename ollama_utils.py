import base64
import sys
from pathlib import Path
import time

try:
    from ollama import chat
    OLLAMA_AVAILABLE = True
except ImportError:
    OLLAMA_AVAILABLE = False


def check_ollama_connection():
    """Check if Ollama service is running."""
    if not OLLAMA_AVAILABLE:
        return False
    
    try:
        from ollama import list as list_models
        models = list_models()
        return True
    except Exception:
        return False


def extract_text_from_image_ollama(image_path: str, model: str = "minimax-m3:cloud") -> str:
    """Extract text using Ollama's vision model."""
    if not OLLAMA_AVAILABLE:
        raise RuntimeError("Ollama package not installed")
    
    # Encode image to base64
    with open(image_path, "rb") as image_file:
        image_data = base64.b64encode(image_file.read()).decode("utf-8")
    
    response = chat(
        model=model,
        messages=[
            {
                "role": "user",
                "content": (
        "Read the Clash of Clans Available Loot numbers in this image. "
        "Return JSON only with integer fields exactly: "
        '{"gold": 0, "elixir": 0, "dark_elixir": 0}. '
        "The font is stylized and numbers may contain spaces; concatenate digit groups. "
        "Read gold from the gold row, elixir from the pink elixir row, and dark_elixir "
        "from the dark elixir row. If a value is not visible, use 0."
    ),
                "images": [image_data],
            }
        ],
        stream=False,
    )

    return response["message"]["content"]   


def main():
    image_path = "_loot_openai_crop.png" if len(sys.argv) < 2 else sys.argv[1]
    
    # Check if file exists
    if not Path(image_path).exists():
        sys.exit(1)
    
    if not check_ollama_connection():
        sys.exit(1)
    
    extracted_text = extract_text_from_image_ollama(image_path)
    
    output_file = Path(image_path).stem + "_extracted.txt"
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(extracted_text)
    
    sys.stdout.write(extracted_text)


if __name__ == "__main__":
    main()
