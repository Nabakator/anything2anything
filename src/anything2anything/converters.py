"""
Backend conversion functions for each category.

This module contains the actual conversion logic that invokes external tools
(FFmpeg, ImageMagick, LibreOffice) to perform file conversions.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path


class ConversionError(Exception):
    """Base exception for conversion errors."""

    pass


class ToolNotFoundError(ConversionError):
    """Raised when a required external tool is not found in PATH."""

    pass


def check_tool_available(tool_name: str) -> bool:
    """
    Check if an external tool is available in PATH.

    Args:
        tool_name: Name of the tool to check (e.g., "ffmpeg", "magick", "soffice").

    Returns:
        True if the tool is available, False otherwise.
    """
    return shutil.which(tool_name) is not None


def run_command(
    cmd: list[str],
    verbose: bool = False,
    tool_name: str = "external tool",
) -> None:
    """
    Run a shell command and handle errors.

    Args:
        cmd: Command and arguments as a list.
        verbose: If True, print the command and its output.
        tool_name: Name of the tool for error messages.

    Raises:
        ToolNotFoundError: If the tool is not found in PATH.
        ConversionError: If the command fails.
    """
    if verbose:
        print(f"Running: {' '.join(cmd)}")

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        raise ToolNotFoundError(
            f"{tool_name} not found in PATH. Please install it and ensure it's available."
        )

    if result.returncode != 0:
        error_msg = f"{tool_name} failed with exit code {result.returncode}"
        if verbose or result.stderr:
            error_msg += f"\nError output:\n{result.stderr}"
        if verbose and result.stdout:
            error_msg += f"\nStandard output:\n{result.stdout}"
        raise ConversionError(error_msg)


def _ffmpeg_base_cmd(input_path: Path) -> list[str]:
    """Common FFmpeg prefix: no stdin prompts, overwrite (existence is checked by the CLI)."""
    return ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(input_path)]


def convert_audio(
    input_path: Path,
    output_path: Path,
    verbose: bool = False,
) -> None:
    """
    Convert audio files using FFmpeg.

    Supports: mp3, wav, m4a, opus, ogg

    Args:
        input_path: Path to input audio file.
        output_path: Path to output audio file.
        verbose: If True, print the command being executed.

    Raises:
        ToolNotFoundError: If FFmpeg is not found.
        ConversionError: If conversion fails.
    """
    if not check_tool_available("ffmpeg"):
        raise ToolNotFoundError(
            "FFmpeg is required for audio conversion. Please install it."
        )

    ext = output_path.suffix.lower().lstrip(".")
    cmd = _ffmpeg_base_cmd(input_path) + ["-vn"]  # drop cover art / video streams

    # Configure codec and quality based on target format
    if ext == "mp3":
        # High quality VBR MP3
        cmd.extend(["-codec:a", "libmp3lame", "-q:a", "2"])
    elif ext == "wav":
        # Uncompressed PCM, 16-bit
        cmd.extend(["-codec:a", "pcm_s16le"])
    elif ext == "m4a":
        # AAC at 192 kbps
        cmd.extend(["-codec:a", "aac", "-b:a", "192k"])
    elif ext in ("opus", "ogg"):
        # Opus in an Ogg container (same as WhatsApp voice notes)
        cmd.extend(["-codec:a", "libopus", "-b:a", "96k"])
    else:
        raise ConversionError(f"Unsupported audio output format: {ext}")

    cmd.append(str(output_path))
    run_command(cmd, verbose=verbose, tool_name="FFmpeg")


def convert_video(
    input_path: Path,
    output_path: Path,
    verbose: bool = False,
) -> None:
    """
    Convert video files using FFmpeg.

    Supports: mov, mp4

    Args:
        input_path: Path to input video file.
        output_path: Path to output video file.
        verbose: If True, print the command being executed.

    Raises:
        ToolNotFoundError: If FFmpeg is not found.
        ConversionError: If conversion fails.
    """
    if not check_tool_available("ffmpeg"):
        raise ToolNotFoundError(
            "FFmpeg is required for video conversion. Please install it."
        )

    ext = output_path.suffix.lower().lstrip(".")
    if ext not in ("mp4", "mov"):
        raise ConversionError(f"Unsupported video output format: {ext}")

    cmd = _ffmpeg_base_cmd(input_path)
    # H.264 video + AAC audio; yuv420p keeps it playable everywhere
    cmd.extend(["-codec:v", "libx264", "-pix_fmt", "yuv420p", "-codec:a", "aac"])
    if ext == "mp4":
        # faststart for web streaming
        cmd.extend(["-movflags", "+faststart"])

    cmd.append(str(output_path))
    run_command(cmd, verbose=verbose, tool_name="FFmpeg")


def _probe_duration(path: Path) -> float:
    """Return the duration of a media file in seconds, using ffprobe."""
    if not check_tool_available("ffprobe"):
        raise ToolNotFoundError(
            "ffprobe (part of FFmpeg) is required for audio to video conversion. "
            "Please install FFmpeg."
        )
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        return float(result.stdout.strip())
    except ValueError as e:
        raise ConversionError(
            f"Could not read the audio duration.\n{result.stderr}"
        ) from e


def convert_audio_to_video(
    input_path: Path,
    output_path: Path,
    image_path: Path | None = None,
    verbose: bool = False,
) -> None:
    """
    Convert an audio file to a video showing a still image, using FFmpeg.

    Supports: mov, mp4

    Args:
        input_path: Path to input audio file.
        output_path: Path to output video file.
        image_path: Image shown for the whole audio. Defaults to a black screen.
        verbose: If True, print the commands being executed.

    Raises:
        ToolNotFoundError: If FFmpeg (or ImageMagick, for an image) is not found.
        ConversionError: If conversion fails.
    """
    if not check_tool_available("ffmpeg"):
        raise ToolNotFoundError(
            "FFmpeg is required for video conversion. Please install it."
        )

    ext = output_path.suffix.lower().lstrip(".")
    if ext not in ("mp4", "mov"):
        raise ConversionError(f"Unsupported video output format: {ext}")

    with tempfile.TemporaryDirectory(prefix="anything2anything-") as tmp_dir:
        # Encode the audio first to know its exact length: FFmpeg's -shortest
        # leaves several extra seconds of video when the picture never changes.
        audio = Path(tmp_dir) / "audio.m4a"
        convert_audio(input_path, audio, verbose=verbose)
        duration = f"{_probe_duration(audio):.3f}"

        if image_path is None:
            # A normal 720p size costs almost nothing in solid black, while
            # tiny sizes (1x1, 2x2) cannot be encoded or decoded reliably.
            picture = ["-f", "lavfi", "-t", duration, "-i", "color=black:s=1280x720:r=10"]
        else:
            # ImageMagick reads every supported image format and applies the
            # photo's rotation. H.264 needs even dimensions, hence the rounding.
            if not check_tool_available("magick"):
                raise ToolNotFoundError(
                    "ImageMagick is required to use --image. Please install it."
                )
            frame = Path(tmp_dir) / "frame.png"
            run_command(
                [
                    "magick", f"{image_path}[0]", "-auto-orient",
                    "-background", "black", "-flatten",
                    "-resize", "1280x1280", str(frame),
                ],
                verbose=verbose,
                tool_name="ImageMagick",
            )
            picture = [
                "-loop", "1", "-framerate", "10", "-t", duration, "-i", str(frame),
                "-vf", "scale=ceil(iw/2)*2:ceil(ih/2)*2",
            ]

        cmd = _ffmpeg_base_cmd(audio) + picture
        cmd.extend(["-map", "1:v", "-map", "0:a", "-codec:v", "libx264"])
        cmd.extend(["-tune", "stillimage", "-pix_fmt", "yuv420p", "-codec:a", "copy"])
        if ext == "mp4":
            # faststart for web streaming
            cmd.extend(["-movflags", "+faststart"])
        cmd.append(str(output_path))
        run_command(cmd, verbose=verbose, tool_name="FFmpeg")


def convert_image(
    input_path: Path,
    output_path: Path,
    verbose: bool = False,
) -> None:
    """
    Convert image files using ImageMagick.

    Supports: heic, jpg/jpeg, gif, icns, webp, avif, svg, png

    Args:
        input_path: Path to input image file.
        output_path: Path to output image file.
        verbose: If True, print the command being executed.

    Raises:
        ToolNotFoundError: If ImageMagick is not found.
        ConversionError: If conversion fails.
    """
    if not check_tool_available("magick"):
        raise ToolNotFoundError(
            "ImageMagick is required for image conversion. Please install it."
        )

    cmd = ["magick", str(input_path), str(output_path)]
    run_command(cmd, verbose=verbose, tool_name="ImageMagick")


def convert_document(
    input_path: Path,
    output_path: Path,
    verbose: bool = False,
) -> None:
    """
    Convert office documents using LibreOffice.

    Supports documents, spreadsheets, and presentations.

    Args:
        input_path: Path to input office file.
        output_path: Path to output office file.
        verbose: If True, print the command being executed.

    Raises:
        ToolNotFoundError: If LibreOffice is not found.
        ConversionError: If conversion fails.
    """
    if not check_tool_available("soffice"):
        raise ToolNotFoundError(
            "LibreOffice is required for office document conversion. Please install it."
        )

    # LibreOffice expects the target extension without the dot
    target_ext = output_path.suffix.lstrip(".")

    # LibreOffice always names its output after the input file, so convert into
    # a private temporary directory: this never clobbers an unrelated file (or
    # the input itself) in the destination folder, then move the result in place.
    with tempfile.TemporaryDirectory(prefix="anything2anything-") as tmp_dir:
        cmd = [
            "soffice",
            "--headless",
            "--convert-to",
            target_ext,
            "--outdir",
            tmp_dir,
            str(input_path),
        ]
        run_command(cmd, verbose=verbose, tool_name="LibreOffice")

        produced = Path(tmp_dir) / f"{input_path.stem}.{target_ext}"
        if not produced.exists():
            raise ConversionError(
                f"LibreOffice did not produce the expected output file ({produced.name})."
            )

        if verbose:
            print(f"Moving {produced} to {output_path}")
        shutil.move(str(produced), str(output_path))
