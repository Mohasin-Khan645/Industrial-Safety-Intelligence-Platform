import unicodedata

from fastapi import HTTPException

ALLOWED_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".pdf": "application/pdf",
}


def normalized_filename(filename: str) -> str:
    display_name = unicodedata.normalize("NFKC", filename)
    if (
        display_name != display_name.strip()
        or len(display_name) > 255
        or display_name in {".", ".."}
        or any(character in display_name for character in ("/", "\\", "\x00"))
        or any(ord(character) < 32 or ord(character) == 127 for character in display_name)
    ):
        raise HTTPException(422, "Filename is invalid.")
    return display_name


def validate_upload_metadata(filename: str, content_type: str) -> tuple[str, str]:
    display_name = normalized_filename(filename)
    extension = "." + display_name.rsplit(".", 1)[-1].lower() if "." in display_name else ""
    expected_type = ALLOWED_TYPES.get(extension)
    if expected_type is None or content_type != expected_type:
        raise HTTPException(422, "File type and content type are not supported.")
    return display_name, expected_type
