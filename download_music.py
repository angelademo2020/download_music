"""Interactive CLI script to download music as M4A using yt-dlp."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

MUSIC_AUTO_ADD_DIR = Path(
    "/Users/angelawong/Music/Music/Media.localized/Automatically Add to Music.localized"
)


def is_valid_http_url(value: str) -> bool:
    """Return True if value looks like an HTTP or HTTPS URL."""
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def prompt_for_url() -> str | None:
    """Prompt the user for a URL, returning None if cancelled."""
    while True:
        try:
            url = input("Enter the music/playlist URL: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nCancelled.", file=sys.stderr)
            return None

        if not url:
            print("URL cannot be empty. Please try again.")
            continue

        if not is_valid_http_url(url):
            print("Please enter a valid http:// or https:// URL.")
            continue

        return url


def read_m4a_manifest(manifest_path: Path, output_dir: Path) -> list[Path]:
    """Read unique existing M4A file paths recorded in yt-dlp's manifest file."""
    if not manifest_path.is_file():
        return []

    seen: set[Path] = set()
    files: list[Path] = []
    for raw_line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        path = Path(line)
        if not path.is_absolute():
            path = output_dir / path
        if path in seen:
            continue
        seen.add(path)
        if path.is_file() and path.suffix.lower() == ".m4a":
            files.append(path)
    return files


def build_yt_dlp_command(
    url: str,
    output_dir: Path,
    manifest_path: Path,
    *,
    newline_progress: bool = False,
) -> list[str]:
    """Build the yt-dlp command with M4A metadata and 1:1 artwork options."""
    parse_rules = (
        "%(album,playlist_title,title)s:%(meta_album)s",
        "%(release_year,release_date>%Y,upload_date>%Y)s:%(meta_date)s",
        "%(artist,artists.0,creator,uploader)s:%(meta_album_artist)s",
        "%(track_number,playlist_index|1)s/%(n_entries|1)s:%(meta_track)s",
        "%(disc_number|1)s/1:%(meta_disc)s",
    )
    cmd = [
        "yt-dlp",
        "-x",
        "--audio-format",
        "m4a",
        "--embed-metadata",
        "--embed-thumbnail",
        "--convert-thumbnails",
        "jpg>png/jpg",
        "--ppa",
        "ThumbnailsConvertor+ffmpeg_o:-vf \"crop='min(iw,ih)':'min(iw,ih)'\"",
    ]
    if newline_progress:
        cmd.append("--newline")
    for rule in parse_rules:
        cmd.extend(["--parse-metadata", rule])
    cmd.extend([
        "--no-simulate",
        "--print-to-file",
        "after_move:filepath",
        str(manifest_path).replace("%", "%%"),
        "-P",
        str(output_dir),
        "--",
        url,
    ])
    return cmd


def _emit(message: str, on_output: Callable[[str], None] | None, *, err: bool = False) -> None:
    """Send a log line either to the callback or standard output/error."""
    if on_output is not None:
        on_output(message)
    else:
        print(message, file=sys.stderr if err else sys.stdout)


def download_audio(
    url: str,
    output_dir: Path,
    on_output: Callable[[str], None] | None = None,
) -> tuple[int, list[Path]]:
    """Run yt-dlp to download audio from url as M4A into output_dir."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        manifest_path = Path(tmp_dir) / "downloaded_files.txt"
        cmd = build_yt_dlp_command(
            url,
            output_dir,
            manifest_path,
            newline_progress=on_output is not None,
        )
        try:
            if on_output is None:
                result = subprocess.run(cmd, check=False)
                returncode = result.returncode
            else:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                )
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    line = raw_line.rstrip("\r\n")
                    if line:
                        on_output(line)
                returncode = proc.wait()
        except KeyboardInterrupt:
            _emit("\nDownload interrupted.", on_output, err=True)
            return 130, []
        return returncode, read_m4a_manifest(manifest_path, output_dir)


def move_m4a_files(
    files: list[Path],
    dest_dir: Path,
    on_output: Callable[[str], None] | None = None,
) -> int:
    """Move downloaded M4A files into dest_dir."""
    if not dest_dir.is_dir():
        _emit(
            f"Error: Destination folder does not exist: {dest_dir}",
            on_output,
            err=True,
        )
        return 1

    for src in files:
        target = dest_dir / src.name
        try:
            shutil.move(str(src), str(target))
        except OSError as exc:
            _emit(f"Error moving {src.name}: {exc}", on_output, err=True)
            return 1
        _emit(f"Moved: {src.name} -> {dest_dir}", on_output)
    return 0


def download_and_move(
    url: str,
    output_dir: Path | None = None,
    dest_dir: Path = MUSIC_AUTO_ADD_DIR,
    on_output: Callable[[str], None] | None = None,
) -> int:
    """Download M4A audio from url into output_dir and move it to dest_dir."""
    if shutil.which("yt-dlp") is None:
        _emit(
            "Error: 'yt-dlp' was not found in PATH. Please install it first.",
            on_output,
            err=True,
        )
        return 1

    work_dir = output_dir or Path.cwd()
    _emit(f"Downloading M4A audio to: {work_dir}", on_output)
    returncode, downloaded_files = download_audio(url, work_dir, on_output=on_output)
    if returncode != 0:
        return returncode

    if not downloaded_files:
        _emit("No M4A output files were found to move.", on_output)
        return 0

    return move_m4a_files(downloaded_files, dest_dir, on_output=on_output)


def main() -> int:
    """Entry point for the music downloader script."""
    if shutil.which("yt-dlp") is None:
        print(
            "Error: 'yt-dlp' was not found in PATH. Please install it first.",
            file=sys.stderr,
        )
        return 1

    url = prompt_for_url()
    if url is None:
        return 1

    return download_and_move(url, output_dir=Path.cwd(), dest_dir=MUSIC_AUTO_ADD_DIR)


if __name__ == "__main__":
    raise SystemExit(main())
