#!/usr/bin/env python3
"""
anything2anything: A minimalist CLI tool for converting files between formats.

This module provides a command-line interface for converting files within the same
category using external tools (FFmpeg, ImageMagick, LibreOffice).
"""

import traceback
from pathlib import Path

import typer
from rich.console import Console
from rich.markup import escape

from anything2anything.converters import ConversionError
from anything2anything.dispatcher import convert_file

app = typer.Typer(
    name="anything2anything",
    help="Convert files between formats within the same category (audio, video, image, document, spreadsheet, presentation).",
    add_completion=False,
)
console = Console()
err_console = Console(stderr=True)


@app.command()
def main(
    input_path: str = typer.Argument(..., help="Path to input file"),
    output_path: str = typer.Argument(..., help="Path to output file"),
    image: str | None = typer.Option(
        None,
        "--image",
        "-i",
        help="Image to show when converting audio to video (default: black screen)",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        "-f",
        help="Overwrite output file if it already exists",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Print detailed information about the conversion process",
    ),
) -> None:
    """
    Convert a file from one format to another.

    Only conversions within the same category are supported
    (plus audio to mp4/mov, shown over a black screen or your --image):
    - Audio: mp3, wav, m4a, opus, ogg
    - Video: mov, mp4
    - Image: heic, jpg/jpeg, gif, icns, webp, avif, svg, png
    - Spreadsheet: csv, ods, xlsx, xls, xlsm
    - Presentation: odp, ppt, pptx
    - Document: docx, doc, odt, txt, rtf, pdf

    Examples:
        # Convert HEIC image to JPG
        anything2anything photo.heic photo.jpg

        # Convert M4A audio to MP3
        anything2anything audio.m4a audio.mp3

        # Convert DOCX document to ODT
        anything2anything document.docx document.odt --verbose

        # Convert a WhatsApp voice note to MP4 (black screen)
        anything2anything "WhatsApp Audio.opus" voice.mp4

        # Same, with your own image
        anything2anything "WhatsApp Audio.opus" voice.mp4 --image photo.jpg

        # Convert with force overwrite
        anything2anything input.mp4 output.mov --force
    """
    input_file = Path(input_path).resolve()
    output_file = Path(output_path).resolve()

    # Check if output file already exists
    if output_file.exists() and not force:
        err_console.print(
            f"[red]Error:[/red] Output file already exists: {escape(str(output_file))}\n"
            f"Use --force to overwrite it."
        )
        raise typer.Exit(code=1)

    try:
        convert_file(
            input_file,
            output_file,
            verbose=verbose,
            image_path=Path(image).resolve() if image else None,
        )
    except (FileNotFoundError, ValueError, ConversionError) as e:
        # ConversionError also covers ToolNotFoundError and CategoryMismatchError
        err_console.print(f"[red]Error:[/red] {escape(str(e))}", highlight=False)
        raise typer.Exit(code=1)
    except Exception as e:
        err_console.print(f"[red]Unexpected error:[/red] {escape(str(e))}", highlight=False)
        if verbose:
            err_console.print(traceback.format_exc(), markup=False)
        raise typer.Exit(code=1)

    console.print(f"[green]Success:[/green] Converted {escape(input_file.name)} -> {escape(output_file.name)}")


def cli() -> None:
    """Entry point for the console script."""
    app()


if __name__ == "__main__":
    cli()
