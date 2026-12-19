"""
Conversion dispatcher that routes files to the appropriate converter.

This module handles the high-level logic of determining categories,
validating same-category conversions, and dispatching to the correct backend.
"""

from pathlib import Path

from anything2anything.categories import ALLOWED_CROSS_CATEGORY, Category, get_category
from anything2anything.converters import (
    ConversionError,
    convert_audio,
    convert_audio_to_video,
    convert_image,
    convert_document,
    convert_video,
)


class CategoryMismatchError(ConversionError):
    """Raised when attempting to convert between different categories."""

    pass


def convert_file(
    input_path: Path,
    output_path: Path,
    verbose: bool = False,
    image_path: Path | None = None,
) -> None:
    """
    Convert a file from one format to another within the same category.

    Audio may also be converted to a video container (still image or
    black screen for the length of the audio).

    Args:
        input_path: Path to the input file.
        output_path: Path to the output file.
        verbose: If True, print diagnostic information.
        image_path: Image to show when converting audio to video (default: black).

    Raises:
        FileNotFoundError: If the input file does not exist.
        CategoryMismatchError: If input and output categories differ.
        ConversionError: If conversion fails.
        ValueError: If file format is unsupported.
    """
    if not input_path.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    if input_path.resolve() == output_path.resolve():
        raise ValueError("Input and output paths are the same file.")

    # Determine categories
    try:
        input_category = get_category(input_path)
    except ValueError as e:
        raise ValueError(f"Input {input_path.name}: {e}") from e

    try:
        output_category = get_category(output_path)
    except ValueError as e:
        raise ValueError(f"Output {output_path.name}: {e}") from e

    # Enforce same-category conversion (plus a few explicit exceptions)
    if (
        input_category != output_category
        and (input_category, output_category) not in ALLOWED_CROSS_CATEGORY
    ):
        raise CategoryMismatchError(
            f"Cannot convert between different categories.\n"
            f"Input category: {input_category.value}\n"
            f"Output category: {output_category.value}\n"
            f"Only conversions within the same category are supported."
        )

    audio_to_video = (input_category, output_category) == (Category.AUDIO, Category.VIDEO)

    if image_path is not None:
        if not audio_to_video:
            raise ValueError("--image only applies when converting audio to video.")
        if not image_path.is_file():
            raise FileNotFoundError(f"Image file not found: {image_path}")
        if get_category(image_path) != Category.IMAGE:
            raise ValueError(f"--image is not an image file: {image_path.name}")

    if verbose:
        print(f"Converting {input_category.value} -> {output_category.value}: "
              f"{input_path.name} -> {output_path.name}")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Dispatch to appropriate converter (chosen by the output category)
    if audio_to_video:
        convert_audio_to_video(
            input_path, output_path, image_path=image_path, verbose=verbose
        )
    elif output_category == Category.AUDIO:
        convert_audio(input_path, output_path, verbose=verbose)
    elif output_category == Category.VIDEO:
        convert_video(input_path, output_path, verbose=verbose)
    elif output_category == Category.IMAGE:
        convert_image(input_path, output_path, verbose=verbose)
    elif output_category in (Category.DOCUMENT, Category.SPREADSHEET, Category.PRESENTATION):
        convert_document(input_path, output_path, verbose=verbose)
    else:
        raise ConversionError(f"No converter available for category: {output_category.value}")
