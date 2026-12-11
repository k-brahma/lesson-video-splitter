"""
Media processing core functionality.
"""

from .processor import (
    process_mp4_files,
    process_mp3_files,
    generate_thumbnails_by_opencv
)
from .file_processor import (
    process_files,
    get_file_path,
    split_media_file,
    process_media_files_parallel
)
from .thumbnail import (
    get_video_info,
    generate_thumbnails,
    generate_single_thumbnail
)
from .commands import (
    get_ffmpeg_command,
    convert_path_for_ffmpeg,
    build_split_command,
    build_metadata_command
)

__all__ = [
    # processor
    'process_mp4_files',
    'process_mp3_files',
    'generate_thumbnails_by_opencv',
    # file_processor
    'process_files',
    'get_file_path',
    'split_media_file',
    'process_media_files_parallel',
    # thumbnail
    'get_video_info',
    'generate_thumbnails',
    'generate_single_thumbnail',
    # commands
    'get_ffmpeg_command',
    'convert_path_for_ffmpeg',
    'build_split_command',
    'build_metadata_command',
]