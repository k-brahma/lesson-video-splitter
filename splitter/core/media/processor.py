"""
音声/動画処理モジュール

このモジュールは、FFmpegを使用して音声/動画ファイルの処理を行う機能を提供します。
"""

import logging
import os
import subprocess
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2

from .commands import (
    build_metadata_command,
    build_split_command,
    convert_runtime_path_for_ffmpeg,
    get_ffmpeg_command,
    resolve_ffmpeg_executable,
)
logger = logging.getLogger(__name__)


def generate_thumbnails_by_opencv(
    output_dir, filename, output_mp4_name, thumbnail_interval, overwrite_thumbnails
):
    """動画からサムネイルを生成する関数, OpenCVを使用

    :param output_dir: 出力ディレクトリ
    :param filename: ファイル名
    :param output_mp4_name: 出力動画ファイル名
    :param thumbnail_interval: サムネイル生成の間隔（秒） 0 の場合はサムネイルを生成しない
    :param overwrite_thumbnails: 既存のものがある場合に上書きするかどうか
    """
    if thumbnail_interval == 0:
        return

    try:
        # サムネイルを保存するディレクトリを作成
        base_name = os.path.splitext(filename)[0]  # 拡張子を除外
        output_sub_dir = Path(f"{output_dir}/{base_name}/candidates")
        output_sub_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"サムネイルを保存するディレクトリ: {output_sub_dir}")

        # 動画ファイルを読み込み、基本情報を収集
        cap = cv2.VideoCapture(output_mp4_name)  # VideoCaptureクラスのインスタンスを生成
        
        if not cap.isOpened():
            logger.error(f"動画ファイルを開けませんでした: {output_mp4_name}")
            return
            
        fps = cap.get(cv2.CAP_PROP_FPS)  # 1秒あたりのフレーム数を取得
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))  # 動画の総フレーム数を取得

        logger.info(f"動画情報 - FPS: {fps}, 総フレーム数: {total_frames}, サムネイル間隔: {thumbnail_interval}秒")

        n = len(str(total_frames))  # total_framesの桁数を取得

        if not (int(fps * thumbnail_interval) + 2):
            raise ValueError("thumbnail_interval is too small")

        generated_count = 0
        frames_to_generate = total_frames // int(fps * thumbnail_interval) + 2
        logger.info(f"サムネイル生成予定: {frames_to_generate}枚")
        
        for i in range(0, frames_to_generate):
            frame_num = i * int(fps * thumbnail_interval)
            output_path = output_sub_dir / f"{base_name}_{frame_num:0{n}d}.png"
            logger.debug(f"サムネイル{i+1}/{frames_to_generate}: frame={frame_num}, path={output_path}")
            
            if overwrite_thumbnails or not os.path.exists(output_path):
                frame_num = (i - 1) * int(fps * thumbnail_interval)
                logger.debug(f"フレーム {frame_num} からサムネイル生成を開始...")
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_num)
                ret, frame = cap.read()
                if ret:
                    logger.debug(f"フレーム読み取り成功、画像保存中...")
                    success = cv2.imwrite(str(output_path), frame)
                    if success:
                        generated_count += 1
                        logger.debug(f"サムネイル保存成功: {output_path}")
                    else:
                        logger.error(f"サムネイル保存失敗: {output_path}")
                else:
                    logger.error(f"フレーム読み取り失敗: フレーム番号 {frame_num}")
            else:
                logger.debug(f"サムネイル既存のためスキップ: {output_path}")

        cap.release()
        logger.info(f"サムネイル生成完了: {generated_count}個のサムネイルを生成しました")
        
    except Exception as e:
        logger.error(f"サムネイル生成中にエラーが発生しました: {e}")
        logger.error(traceback.format_exc())
        raise


def split_video(base_video_path, output_file_name, start_time, end_time):
    """動画ファイルを指定された時間範囲で分割する関数。

    この関数は、FFmpegを使用して動画ファイルを分割します。分割された動画ファイルは
    元の動画と同じコーデックを使用します。

    :param base_video_path: str
        分割する元の動画ファイルのパス
    :param output_file_name: str
        出力する分割後の動画ファイルのパス
    :param start_time: float
        分割開始時間（秒）
    :param end_time: float
        分割終了時間（秒）

    :raises subprocess.CalledProcessError:
        FFmpegの実行に失敗した場合に発生します。

    :return: None

    .. note::
        - この関数は、FFmpegがシステムにインストールされていることを前提としています。
        - '-c copy'オプションを使用しているため、動画のエンコードは行われません。
        - 既存の出力ファイルがある場合、'-y'オプションにより上書きされます。
    """
    cmd = build_split_command(base_video_path, output_file_name, start_time, end_time)
    cmd[0] = resolve_ffmpeg_executable(cmd[0])
    cmd[3] = convert_runtime_path_for_ffmpeg(base_video_path, cmd[0])
    cmd[-1] = convert_runtime_path_for_ffmpeg(output_file_name, cmd[0])
    subprocess.call(cmd)


def process_single_video(
    file_name_base,
    end_time,
    base_video_path,
    output_dir,
    start_time,
    thumbnail_interval,
    overwrite_thumbnails,
):
    """単一の動画に対する分割とサムネイル生成を行う関数

    :param file_name_base: ファイル名の拡張子を除いた部分
    :param end_time: 終了時刻
    :param base_video_path: 基本動画ファイルのパス
    :param output_dir: 出力ディレクトリ
    :param start_time: 開始時刻
    :param thumbnail_interval: サムネイル生成の間隔（秒）
    """
    output_file_name = f"{output_dir}/{file_name_base}.mp4"
    logger.info(f"process_single_video開始: {file_name_base}, {start_time}秒-{end_time}秒")
    logger.info(f"  出力: {output_file_name}")
    logger.info(f"  サムネイル間隔: {thumbnail_interval}秒")

    # 動画の分割
    split_start = time.monotonic()
    logger.info(f"動画分割開始: {file_name_base}")
    split_video(base_video_path, output_file_name, start_time, end_time)
    split_elapsed = time.monotonic() - split_start
    logger.info(f"動画分割完了: {file_name_base} ({split_elapsed:.2f}秒)")

    if thumbnail_interval > 0:
        # 分割した動画を読み込んでの thumbnails 生成
        thumb_start = time.monotonic()
        logger.info(f"サムネイル生成開始: {file_name_base}, interval={thumbnail_interval}")
        generate_thumbnails_by_opencv(
            output_dir, file_name_base, output_file_name, thumbnail_interval, overwrite_thumbnails
        )
        thumb_elapsed = time.monotonic() - thumb_start
        logger.info(f"サムネイル生成完了: {file_name_base} ({thumb_elapsed:.2f}秒)")
    else:
        logger.info(f"サムネイル生成スキップ: {file_name_base} (interval=0)")
    
    logger.info(f"process_single_video完了: {file_name_base}")


def process_mp4_files(
    split_info_list,
    base_video_path,
    output_dir,
    thumbnail_interval,
    overwrite_thumbnails,
    max_workers,
):
    """動画ファイルを分割し、必要に応じてサムネイルを生成する関数

    :param split_info_list: filename, end_time のリスト
    :param base_video_path:
    :param output_dir:
    :param thumbnail_interval:
    :param overwrite_thumbnails:
    :param max_workers:
    """
    logger.info(f"process_mp4_files開始: split_info_list={split_info_list}")
    logger.info(f"  base_video_path={base_video_path}")
    logger.info(f"  output_dir={output_dir}")
    logger.info(f"  thumbnail_interval={thumbnail_interval}")
    logger.info(f"  max_workers={max_workers}")
    
    batch_start = time.monotonic()

    # 動的にワーカー数を決定
    optimal_workers = min(max_workers, len(split_info_list))
    logger.info(f"最適ワーカー数: {optimal_workers}")

    with ThreadPoolExecutor(max_workers=optimal_workers) as executor:
        futures = []
        segment_start = 0
        for file_name_base, end_time in split_info_list:
            logger.info(f"タスク追加: {file_name_base}, start={segment_start}, end={end_time}")
            future = executor.submit(
                process_single_video,
                file_name_base,
                end_time,
                base_video_path,
                output_dir,
                segment_start,
                thumbnail_interval,
                overwrite_thumbnails,
            )
            futures.append(future)
            segment_start = end_time

        # すべてのタスクが完了するのを待つ
        logger.info(f"全{len(futures)}個のタスクの完了を待機中...")
        for i, future in enumerate(futures):
            logger.info(f"タスク{i+1}/{len(futures)}の完了を待機中...")
            result = future.result()
            logger.info(f"タスク{i+1}/{len(futures)}完了")

    batch_end = time.monotonic()
    total_time = batch_end - batch_start

    logger.info(f"process_mp4_files完了。総所要時間: {total_time:.2f}秒")
    print(f"すべての処理が完了しました。総所要時間: {total_time:.2f}秒")
    print(f"使用したワーカー数: {optimal_workers}")


def process_mp3_files(
    split_info_list, base_audio_path, output_dir, max_workers, update_track_numbers=False, artist="",
    album="", album_artist="", composer="", genre="", year="", comment=""
):
    """音声ファイルを分割する関数

    :param split_info_list: [(ファイル名, 終了時刻), ...]
    :param base_audio_path: 音声ファイルのパス
    :param output_dir: 出力ディレクトリ
    :param max_workers: 最大ワーカー数
    :param update_track_numbers: トラック番号を追加するかどうか
    :param artist: アーティスト名（メタデータに追加）
    """
    batch_start = time.monotonic()

    # 動的にワーカー数を決定
    optimal_workers = min(max_workers, len(split_info_list))

    with ThreadPoolExecutor(max_workers=optimal_workers) as executor:
        futures = []
        segment_start = 0
        for i, split_info in enumerate(split_info_list, start=1):
            if len(split_info) == 3:
                filename, title, end_time = split_info
            else:
                filename, end_time = split_info
                title = ""
            output_file_name = f"{output_dir}/{filename}.mp3"
            track_number = i if update_track_numbers else None
            future = executor.submit(
                split_audio,
                base_audio_path,
                output_file_name,
                segment_start,
                end_time,
                title,
                track_number,
                artist,
                album,
                album_artist,
                composer,
                genre,
                year,
                comment,
            )
            futures.append(future)
            segment_start = end_time

        for future in futures:
            future.result()

    batch_end = time.monotonic()
    total_time = batch_end - batch_start
    print(f"すべての処理が完了しました。総所要時間: {total_time:.2f}秒")
    print(f"使用したワーカー数: {optimal_workers}")

def split_audio(
    base_audio_path,
    output_file_name,
    start_time,
    end_time,
    title=None,
    track_number=None,
    artist=None,
    album=None,
    album_artist=None,
    composer=None,
    genre=None,
    year=None,
    comment=None,
):
    """音声ファイルを指定された時間範囲で分割する関数。

    この関数は、FFmpegを使用して音声ファイルを分割します。分割された音声ファイルには
    メタデータ（タイトル、アーティスト、アルバムなど）が設定されます。

    :param base_audio_path: str
        分割する元の音声ファイルのパス
    :param output_file_name: str
        出力する分割後の音声ファイルのパス
    :param start_time: float
        分割開始時間（秒）
    :param end_time: float
        分割終了時間（秒）
    :param title: str, optional
        設定するタイトル。指定しない場合は出力ファイル名を使用します。
    :param track_number: int, optional
        設定するトラック番号。指定しない場合はトラック番号を設定しません。
    :param artist: str, optional
        設定するアーティスト名。指定しない場合はアーティスト名を設定しません。
    :param album: str, optional
        設定するアルバム名。指定しない場合はアルバム名を設定しません。
    :param album_artist: str, optional
        設定するアルバムアーティスト名。指定しない場合はアルバムアーティスト名を設定しません。
    :param composer: str, optional
        設定する作曲者名。指定しない場合は作曲者名を設定しません。
    :param genre: str, optional
        設定するジャンル。指定しない場合はジャンルを設定しません。
    :param year: str, optional
        設定するリリース年。指定しない場合はリリース年を設定しません。
    :param comment: str, optional
        設定するコメント。指定しない場合はコメントを設定しません。

    :raises subprocess.CalledProcessError:
        FFmpegの実行に失敗した場合に発生します。

    :return: bool
        成功した場合はTrue、失敗した場合はFalseを返します。

    .. note::
        - この関数は、FFmpegがシステムにインストールされていることを前提としています。
        - 出力ファイルのタイトルは、指定があればCSVのタイトル列、なければ出力ファイル名を使用します。
        - '-c copy'オプションを使用しているため、音声のエンコードは行われません。
    """
    output_path = Path(output_file_name)
    metadata_title = title.strip() if isinstance(title, str) and title.strip() else output_path.stem

    # ログ出力を追加
    logger = logging.getLogger(__name__)
    logger.debug(f"split_audio 開始:")
    logger.debug(f"  入力ファイル: {base_audio_path}")
    logger.debug(f"  出力ファイル: {output_file_name}")
    logger.debug(f"  開始時間: {start_time}秒")
    logger.debug(f"  終了時間: {end_time}秒")
    logger.debug(f"  タイトル: {metadata_title}")
    logger.debug(f"  トラック番号: {track_number}")
    logger.debug(f"  アーティスト: {artist}")
    logger.debug(f"  アルバム: {album}")
    logger.debug(f"  アルバムアーティスト: {album_artist}")
    logger.debug(f"  作曲者: {composer}")
    logger.debug(f"  ジャンル: {genre}")
    logger.debug(f"  リリース年: {year}")
    logger.debug(f"  コメント: {comment}")

    metadata = {"title": metadata_title}
    if track_number is not None:
        metadata["track"] = str(track_number)
    if artist:
        metadata["artist"] = artist
    if album:
        metadata["album"] = album
    if album_artist:
        metadata["album_artist"] = album_artist
    if composer:
        metadata["composer"] = composer
    if genre:
        metadata["genre"] = genre
    if year:
        metadata["date"] = year
    if comment:
        metadata["comment"] = comment

    command = build_metadata_command(
        base_audio_path,
        output_file_name,
        start_time,
        end_time,
        metadata,
    )
    command[0] = resolve_ffmpeg_executable(get_ffmpeg_command())
    command[3] = convert_runtime_path_for_ffmpeg(base_audio_path, command[0])
    command[-1] = convert_runtime_path_for_ffmpeg(output_file_name, command[0])

    # FFmpegコマンドのログ出力
    logger.debug(f"  実行するFFmpegコマンド: {command}")

    try:
        # コマンド実行
        print(f"FFmpeg実行: {' '.join(command)}")
        result = subprocess.call(command)
        print(f"FFmpeg結果コード: {result}")

        # ファイル作成後のログ
        if os.path.exists(output_file_name):
            file_size = os.path.getsize(output_file_name)
            logger.debug(f"  出力ファイル作成完了: {output_file_name}, サイズ: {file_size} バイト")
            if file_size == 0:
                logger.error(f"  警告: 出力ファイルのサイズが0バイトです!")
                print(f"警告: 出力ファイルのサイズが0バイトです! {output_file_name}")
                return False
        else:
            logger.error(f"  エラー: 出力ファイルが作成されていません: {output_file_name}")
            print(f"エラー: 出力ファイルが作成されていません: {output_file_name}")
            return False

        # 成功した場合のログ
        logger.debug(f"split_audio 成功")
        return True
    except Exception as e:
        logger.error(f"split_audio エラー: {e}")
        import traceback

        traceback.print_exc()
        print(f"FFmpegエラー: {e}")
        return False
