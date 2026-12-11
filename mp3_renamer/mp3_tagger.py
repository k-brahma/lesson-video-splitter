"""
MP3タグ編集モジュール

このモジュールは、MP3ファイルのID3タグ情報を編集するための機能を提供します。
主な機能:
1. MP3ファイルからID3タグ情報を読み取る
2. ID3タグ情報を編集・更新する
3. 複数のMP3ファイルに一括で情報を設定する

注意:
- このモジュールはmutagenライブラリに依存しています
- MP3/M4Aファイルに対応しています
- MP3の場合はID3v2.3タグ、M4Aの場合はAAC/MP4タグを使用します
"""

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mutagen.id3 import ID3, TALB, TCOM, TCON, TDRC, TIT2, TPE1, TPE2, TRCK
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover

# ロギングの設定
logger = logging.getLogger(__name__)


def read_mp3_tags(file_path):
    """MP3ファイルからID3タグ情報を読み取る

    :param file_path: MP3ファイルのパス
    :return: タグ情報を含む辞書
        {
            'title': タイトル,
            'artist': アーティスト名,
            'album': アルバム名,
            'track_number': トラック番号,
            'album_artist': アルバムアーティスト,
            'composer': 作曲者,
            'genre': ジャンル,
            'year': 年,
            'length': 長さ（秒）
        }
    """
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"ファイルが見つかりません: {file_path}")

    # 拡張子に基づいて適切な処理を行う
    extension = file_path.suffix.lower()

    tags = {
        "title": "",
        "artist": "",
        "album": "",
        "track_number": "",
        "album_artist": "",
        "composer": "",
        "genre": "",
        "year": "",
        "length": 0,
    }

    try:
        if extension == ".mp3":
            # MP3ファイルの処理
            audio = MP3(file_path)
            id3 = ID3(file_path)

            # 長さを取得
            tags["length"] = int(audio.info.length)

            # タグを取得
            if "TIT2" in id3:  # タイトル
                tags["title"] = str(id3["TIT2"])
            if "TPE1" in id3:  # アーティスト
                tags["artist"] = str(id3["TPE1"])
            if "TALB" in id3:  # アルバム
                tags["album"] = str(id3["TALB"])
            if "TRCK" in id3:  # トラック番号
                tags["track_number"] = str(id3["TRCK"])
            if "TPE2" in id3:  # アルバムアーティスト
                tags["album_artist"] = str(id3["TPE2"])
            if "TCOM" in id3:  # 作曲者
                tags["composer"] = str(id3["TCOM"])
            if "TCON" in id3:  # ジャンル
                tags["genre"] = str(id3["TCON"])
            if "TDRC" in id3:  # リリース年
                tags["year"] = str(id3["TDRC"])

        elif extension in [".m4a", ".mp4", ".aac"]:
            # M4A/MP4/AACファイルの処理
            audio = MP4(file_path)

            # 長さを取得
            tags["length"] = int(audio.info.length)

            # タグを取得
            if "©nam" in audio:  # タイトル
                tags["title"] = audio["©nam"][0]
            if "©ART" in audio:  # アーティスト
                tags["artist"] = audio["©ART"][0]
            if "©alb" in audio:  # アルバム
                tags["album"] = audio["©alb"][0]
            if "trkn" in audio:  # トラック番号
                track_tuple = audio["trkn"][0]
                tags["track_number"] = (
                    f"{track_tuple[0]}/{track_tuple[1]}" if track_tuple[1] else str(track_tuple[0])
                )
            if "aART" in audio:  # アルバムアーティスト
                tags["album_artist"] = audio["aART"][0]
            if "©wrt" in audio:  # 作曲者
                tags["composer"] = audio["©wrt"][0]
            if "©gen" in audio:  # ジャンル
                tags["genre"] = audio["©gen"][0]
            if "©day" in audio:  # リリース年
                tags["year"] = audio["©day"][0]
        else:
            raise ValueError(f"サポートされていないファイル形式です: {extension}")

    except Exception as e:
        logger.error(f"タグの読み取り中にエラーが発生しました: {e}")
        # 空のタグ情報を返す

    return tags


def update_mp3_tags(file_path, tag_info):
    """MP3ファイルのID3タグ情報を更新する

    :param file_path: MP3ファイルのパス
    :param tag_info: 更新するタグ情報の辞書
        {
            'title': タイトル,
            'artist': アーティスト名,
            'album': アルバム名,
            'track_number': トラック番号,
            'album_artist': アルバムアーティスト,
            'composer': 作曲者,
            'genre': ジャンル,
            'year': 年
        }
    :return: 成功した場合はTrue、失敗した場合はFalse
    """
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"ファイルが見つかりません: {file_path}")

    # 拡張子に基づいて適切な処理を行う
    extension = file_path.suffix.lower()

    try:
        if extension == ".mp3":
            # MP3ファイルの処理
            audio = ID3(file_path)

            # タグを更新
            if "title" in tag_info and tag_info["title"]:
                audio["TIT2"] = TIT2(encoding=3, text=tag_info["title"])
            if "artist" in tag_info and tag_info["artist"]:
                audio["TPE1"] = TPE1(encoding=3, text=tag_info["artist"])
            if "album" in tag_info and tag_info["album"]:
                audio["TALB"] = TALB(encoding=3, text=tag_info["album"])
            if "track_number" in tag_info and tag_info["track_number"]:
                audio["TRCK"] = TRCK(encoding=3, text=tag_info["track_number"])
            if "album_artist" in tag_info and tag_info["album_artist"]:
                audio["TPE2"] = TPE2(encoding=3, text=tag_info["album_artist"])
            if "composer" in tag_info and tag_info["composer"]:
                audio["TCOM"] = TCOM(encoding=3, text=tag_info["composer"])
            if "genre" in tag_info and tag_info["genre"]:
                audio["TCON"] = TCON(encoding=3, text=tag_info["genre"])
            if "year" in tag_info and tag_info["year"]:
                audio["TDRC"] = TDRC(encoding=3, text=tag_info["year"])

            # 変更を保存
            audio.save()

        elif extension in [".m4a", ".mp4", ".aac"]:
            # M4A/MP4/AACファイルの処理
            audio = MP4(file_path)

            # タグを更新
            if "title" in tag_info and tag_info["title"]:
                audio["©nam"] = [tag_info["title"]]
            if "artist" in tag_info and tag_info["artist"]:
                audio["©ART"] = [tag_info["artist"]]
            if "album" in tag_info and tag_info["album"]:
                audio["©alb"] = [tag_info["album"]]
            if "track_number" in tag_info and tag_info["track_number"]:
                # "1/10" 形式のトラック番号を分解
                if "/" in tag_info["track_number"]:
                    track, total = map(int, tag_info["track_number"].split("/"))
                    audio["trkn"] = [(track, total)]
                else:
                    # 単独のトラック番号
                    try:
                        track = int(tag_info["track_number"])
                        audio["trkn"] = [(track, 0)]
                    except ValueError:
                        # 数値に変換できない場合はスキップ
                        pass
            if "album_artist" in tag_info and tag_info["album_artist"]:
                audio["aART"] = [tag_info["album_artist"]]
            if "composer" in tag_info and tag_info["composer"]:
                audio["©wrt"] = [tag_info["composer"]]
            if "genre" in tag_info and tag_info["genre"]:
                audio["©gen"] = [tag_info["genre"]]
            if "year" in tag_info and tag_info["year"]:
                audio["©day"] = [tag_info["year"]]

            # 変更を保存
            audio.save()

        else:
            raise ValueError(f"サポートされていないファイル形式です: {extension}")

        return True

    except Exception as e:
        logger.error(f"タグの更新中にエラーが発生しました: {e}")
        return False


def batch_update_tags(file_list, common_tags=None, individual_tags=None, max_workers=4):
    """複数のMP3ファイルに一括でタグ情報を設定する

    :param file_list: MP3ファイルのパスのリスト
    :param common_tags: すべてのファイルに共通して設定するタグ情報の辞書
    :param individual_tags: 各ファイル固有のタグ情報を含む辞書のリスト（file_listと同じ順序で）
    :param max_workers: 並列処理の最大ワーカー数
    :return: 成功したファイル数
    """
    if not file_list:
        return 0

    start_time = time.monotonic()
    success_count = 0

    # 動的にワーカー数を決定
    optimal_workers = min(max_workers, len(file_list))

    with ThreadPoolExecutor(max_workers=optimal_workers) as executor:
        futures = []

        for i, file_path in enumerate(file_list):
            # 共通タグと個別タグをマージ
            tags = {}
            if common_tags:
                tags.update(common_tags)
            if individual_tags and i < len(individual_tags):
                tags.update(individual_tags[i])

            # タグ更新をスケジュール
            future = executor.submit(update_mp3_tags, file_path, tags)
            futures.append(future)

        # 結果を収集
        for future in futures:
            if future.result():
                success_count += 1

    end_time = time.monotonic()
    total_time = end_time - start_time
    logger.info(
        f"タグ更新が完了しました。成功: {success_count}/{len(file_list)} ファイル、所要時間: {total_time:.2f}秒"
    )

    return success_count


if __name__ == "__main__":
    # 単体テスト用のコード
    logging.basicConfig(level=logging.INFO)

    # テスト用のファイルパス
    test_file = "path/to/your/test.mp3"

    if os.path.exists(test_file):
        # タグの読み取りテスト
        print("現在のタグ情報:")
        tags = read_mp3_tags(test_file)
        for key, value in tags.items():
            print(f"{key}: {value}")

        # タグの更新テスト
        print("\nタグの更新テスト:")
        new_tags = {
            "title": "テストタイトル",
            "artist": "テストアーティスト",
            "album": "テストアルバム",
            "track_number": "1/10",
        }
        if update_mp3_tags(test_file, new_tags):
            print("タグ更新成功!")

            # 更新後のタグ確認
            print("\n更新後のタグ情報:")
            updated_tags = read_mp3_tags(test_file)
            for key, value in updated_tags.items():
                print(f"{key}: {value}")
        else:
            print("タグ更新失敗")
    else:
        print(f"テストファイルが見つかりません: {test_file}")
