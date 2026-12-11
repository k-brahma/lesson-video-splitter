"""
AWS Transcribeを使用したテキスト起こしサービス
"""

import os
import re
import time
import json
import logging
import tempfile
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from datetime import datetime

import boto3
from botocore.exceptions import ClientError, NoCredentialsError

logger = logging.getLogger(__name__)

ProgressCallback = Optional[Callable[[str], None]]


def _emit_progress(callback: ProgressCallback, message: str) -> None:
    """Emit a human-readable progress message when a callback is provided."""
    if callback:
        callback(message)


class TranscribeService:
    """AWS Transcribeを使用してmp4ファイルからテキスト起こしを行うサービス"""
    
    def __init__(self):
        """サービスの初期化"""
        try:
            self.s3_client = boto3.client(
                's3',
                region_name=os.getenv('AWS_REGION_NAME', 'ap-northeast-1'),
                aws_access_key_id=os.getenv('AWS_ACCESS_KEY_ID'),
                aws_secret_access_key=os.getenv('AWS_SECRET_ACCESS_KEY')
            )
            
            self.transcribe_client = boto3.client(
                'transcribe',
                region_name=os.getenv('AWS_REGION_NAME', 'ap-northeast-1'),
                aws_access_key_id=os.getenv('AWS_ACCESS_KEY_ID'),
                aws_secret_access_key=os.getenv('AWS_SECRET_ACCESS_KEY')
            )
            
            self.bucket_name = os.getenv('AWS_TRANSCRIBE_OUTPUT_BUCKET')
            if not self.bucket_name:
                raise ValueError("AWS_TRANSCRIBE_OUTPUT_BUCKET環境変数が設定されていません")
                
        except NoCredentialsError:
            raise ValueError("AWS認証情報が設定されていません。.envファイルを確認してください")
    
    def convert_to_mp3(self, source_path: str, progress_callback: ProgressCallback = None) -> str:
        """
        メディアファイルをMP3に変換

        Args:
            source_path: 変換元ファイルのパス（MP4, M4A, WAV等）

        Returns:
            作成されたMP3ファイルのパス
        """
        source_path = Path(source_path)
        mp3_path = source_path.with_suffix('.mp3')

        # 既にMP3が存在し、元ファイルより新しい場合はスキップ
        if mp3_path.exists() and mp3_path.stat().st_mtime > source_path.stat().st_mtime:
            logger.info(f"既存のMP3ファイルを使用: {mp3_path}")
            _emit_progress(progress_callback, f"既存のMP3を利用します: {mp3_path.name}")
            return str(mp3_path)

        logger.info(f"MP3に変換中: {source_path} -> {mp3_path}")
        _emit_progress(progress_callback, f"MP3を生成しています: {source_path.name} -> {mp3_path.name}")
        
        try:
            # ffmpegコマンドを構築
            cmd = [
                'ffmpeg',
                '-i', str(source_path),
                '-vn',  # ビデオストリームを無効化
                '-acodec', 'libmp3lame',  # MP3コーデック
                '-ab', '192k',  # ビットレート
                '-ar', '44100',  # サンプリングレート
                '-y',  # 既存ファイルを上書き
                str(mp3_path)
            ]
            
            # ffmpegを実行
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False
            )
            
            if result.returncode != 0:
                logger.error(f"ffmpeg変換エラー: {result.stderr}")
                raise Exception(f"MP3への変換に失敗しました: {result.stderr}")
            
            logger.info(f"MP3変換完了: {mp3_path}")
            _emit_progress(progress_callback, f"MP3を生成しました: {mp3_path.name}")
            return str(mp3_path)
            
        except FileNotFoundError:
            logger.error("ffmpegが見つかりません。ffmpegをインストールしてください。")
            raise Exception("ffmpegが見つかりません。システムにffmpegをインストールしてください。")
        except Exception as e:
            logger.error(f"MP3変換中にエラーが発生: {e}")
            raise
    
    def upload_to_s3(self, local_file_path: str, progress_callback: ProgressCallback = None) -> str:
        """
        ローカルファイルをS3にアップロード
        
        Args:
            local_file_path: アップロードするファイルのパス
            
        Returns:
            S3のURI
        """
        file_name = Path(local_file_path).name
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        s3_key = f"transcribe-input/{timestamp}_{file_name}"
        
        try:
            logger.info(f"S3へファイルをアップロード中: {local_file_path} -> s3://{self.bucket_name}/{s3_key}")
            _emit_progress(progress_callback, f"AWS S3へアップロードしています: {file_name}")
            self.s3_client.upload_file(local_file_path, self.bucket_name, s3_key)
            s3_uri = f"s3://{self.bucket_name}/{s3_key}"
            logger.info(f"アップロード完了: {s3_uri}")
            _emit_progress(progress_callback, f"S3アップロードが完了しました: {s3_uri}")
            return s3_uri
        except Exception as e:
            logger.error(f"S3へのアップロードに失敗: {e}")
            raise
    
    def start_transcription_job(
        self,
        s3_uri: str,
        job_name: str,
        language_code: str = 'ja-JP',
        progress_callback: ProgressCallback = None,
    ) -> str:
        """
        Transcribeジョブを開始
        
        Args:
            s3_uri: S3上のメディアファイルのURI
            job_name: ジョブ名
            language_code: 言語コード
            
        Returns:
            ジョブ名
        """
        try:
            # メディアフォーマットを判定
            s3_lower = s3_uri.lower()
            format_map = {'.mp3': 'mp3', '.mp4': 'mp4', '.m4a': 'mp4', '.wav': 'wav'}
            media_format = next(
                (fmt for ext, fmt in format_map.items() if s3_lower.endswith(ext)),
                'mp4'
            )
            
            response = self.transcribe_client.start_transcription_job(
                TranscriptionJobName=job_name,
                Media={'MediaFileUri': s3_uri},
                MediaFormat=media_format,
                LanguageCode=language_code,
                OutputBucketName=self.bucket_name,
                OutputKey=f'transcripts/{job_name}.json',
                Settings={
                    'ShowSpeakerLabels': True,
                    'MaxSpeakerLabels': 10
                },
                Subtitles={
                    'Formats': ['srt']
                }
            )
            logger.info(f"Transcribeジョブを開始しました: {job_name}")
            _emit_progress(progress_callback, f"AWS Transcribeジョブを開始しました: {job_name}")
            return job_name
        except ClientError as e:
            if e.response['Error']['Code'] == 'ConflictException':
                logger.warning(f"ジョブ名が既に存在します: {job_name}")
                # 既存のジョブを削除して再試行
                try:
                    self.transcribe_client.delete_transcription_job(TranscriptionJobName=job_name)
                    return self.start_transcription_job(
                        s3_uri,
                        job_name,
                        language_code,
                        progress_callback=progress_callback,
                    )
                except:
                    # 新しいジョブ名で再試行
                    new_job_name = f"{job_name}_{int(time.time())}"
                    return self.start_transcription_job(
                        s3_uri,
                        new_job_name,
                        language_code,
                        progress_callback=progress_callback,
                    )
            else:
                logger.error(f"Transcribeジョブの開始に失敗: {e}")
                raise
    
    def wait_for_completion(
        self,
        job_name: str,
        max_wait_time: int = None,
        progress_callback: ProgressCallback = None,
    ) -> Dict:
        """
        ジョブの完了を待機
        
        Args:
            job_name: ジョブ名
            max_wait_time: 最大待機時間（秒）
            
        Returns:
            完了したジョブの情報
        """
        if max_wait_time is None:
            max_wait_time = int(os.getenv('TRANSCRIBE_MAX_WAIT_TIME', 3600))
            
        start_time = time.time()
        poll_interval = max(1, int(os.getenv('TRANSCRIBE_POLL_INTERVAL', 10)))
        
        while time.time() - start_time < max_wait_time:
            try:
                response = self.transcribe_client.get_transcription_job(
                    TranscriptionJobName=job_name
                )
                job = response['TranscriptionJob']
                status = job['TranscriptionJobStatus']
                
                if status == 'COMPLETED':
                    logger.info(f"Transcribeジョブが完了しました: {job_name}")
                    _emit_progress(progress_callback, f"文字起こしが完了しました: {job_name}")
                    return job
                elif status == 'FAILED':
                    failure_reason = job.get('FailureReason', '不明なエラー')
                    _emit_progress(progress_callback, f"文字起こしが失敗しました: {failure_reason}")
                    raise Exception(f"Transcribeジョブが失敗しました: {failure_reason}")
                
                logger.info(f"ジョブ実行中... ステータス: {status}")
                elapsed_seconds = int(time.time() - start_time)
                if status == 'QUEUED':
                    _emit_progress(progress_callback, f"AWS Transcribeの開始待ちです... ({elapsed_seconds}秒経過)")
                elif status == 'IN_PROGRESS':
                    _emit_progress(progress_callback, f"AWS Transcribeで文字起こし中です... ({elapsed_seconds}秒経過)")
                else:
                    _emit_progress(progress_callback, f"文字起こしジョブの状態を確認中です: {status} ({elapsed_seconds}秒経過)")

                remaining_time = max_wait_time - (time.time() - start_time)
                if remaining_time <= 0:
                    break
                time.sleep(min(poll_interval, max(0.1, remaining_time)))
                
            except ClientError as e:
                logger.error(f"ジョブステータスの取得に失敗: {e}")
                raise
        
        _emit_progress(progress_callback, f"文字起こしがタイムアウトしました: {job_name}")
        raise TimeoutError(f"Transcribeジョブがタイムアウトしました（{max_wait_time}秒）")
    
    def get_transcript_result(self, job_name: str) -> Dict:
        """
        テキスト起こし結果を取得
        
        Args:
            job_name: ジョブ名
            
        Returns:
            テキスト起こし結果
        """
        try:
            response = self.s3_client.get_object(
                Bucket=self.bucket_name,
                Key=f'transcripts/{job_name}.json'
            )
            
            transcript_data = json.loads(response['Body'].read())
            return transcript_data
            
        except ClientError as e:
            logger.error(f"テキスト起こし結果の取得に失敗: {e}")
            raise
    
    def get_srt_content(self, job_name: str) -> str:
        """
        SRT形式の字幕を取得
        
        Args:
            job_name: ジョブ名
            
        Returns:
            SRT形式の字幕テキスト
        """
        try:
            response = self.s3_client.get_object(
                Bucket=self.bucket_name,
                Key=f'transcripts/{job_name}.srt'
            )
            
            srt_content = response['Body'].read().decode('utf-8')
            return srt_content
            
        except ClientError as e:
            logger.warning(f"SRTファイルの取得に失敗。JSONから生成します: {e}")
            # JSONからSRTを生成
            return self.generate_srt_from_json(job_name)
    
    def generate_srt_from_json(self, job_name: str) -> str:
        """
        JSONテキスト起こし結果からSRT形式を生成
        
        Args:
            job_name: ジョブ名
            
        Returns:
            SRT形式の字幕テキスト
        """
        transcript_data = self.get_transcript_result(job_name)
        results = transcript_data.get('results') or {}
        items = results.get('items') or []
        
        srt_lines = []
        segment_num = 1
        current_text = []
        start_time = None
        
        for item in items:
            if item['type'] == 'pronunciation':
                if start_time is None:
                    start_time = float(item.get('start_time', 0))
                
                current_text.append(item['alternatives'][0]['content'])
                end_time = float(item.get('end_time', 0))
                
                # 30文字または3秒ごとに区切る
                if len(' '.join(current_text)) > 30 or (end_time - start_time) > 3:
                    srt_lines.append(str(segment_num))
                    srt_lines.append(f"{self._format_srt_time(start_time)} --> {self._format_srt_time(end_time)}")
                    srt_lines.append(' '.join(current_text))
                    srt_lines.append('')
                    
                    segment_num += 1
                    current_text = []
                    start_time = None
                    
            elif item['type'] == 'punctuation' and current_text:
                current_text.append(item['alternatives'][0]['content'])
        
        # 残りのテキストを追加
        if current_text and start_time is not None:
            srt_lines.append(str(segment_num))
            srt_lines.append(f"{self._format_srt_time(start_time)} --> {self._format_srt_time(end_time)}")
            srt_lines.append(' '.join(current_text))
            srt_lines.append('')
        
        return '\n'.join(srt_lines)
    
    def _format_srt_time(self, seconds: float) -> str:
        """
        秒数をSRT形式の時刻文字列に変換
        
        Args:
            seconds: 秒数
            
        Returns:
            SRT形式の時刻文字列 (HH:MM:SS,mmm)
        """
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds % 1) * 1000)
        
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"
    
    def extract_timestamped_segments(self, transcript_data: Dict) -> List[Dict]:
        """
        テキスト起こし結果からタイムスタンプ付きセグメントを抽出
        
        Args:
            transcript_data: Transcribeの結果データ
            
        Returns:
            タイムスタンプ付きセグメントのリスト
        """
        segments = []
        results = transcript_data.get('results') or {}
        items = results.get('items') or []
        
        current_segment = {
            'start_time': None,
            'end_time': None,
            'text': [],
            'speaker': None
        }
        
        for item in items:
            if not isinstance(item, dict):
                continue

            item_type = item.get('type')
            alternatives = item.get('alternatives') or []
            if not alternatives:
                continue
            content = (alternatives[0].get('content') or '').strip()
            if not content:
                continue

            if item_type == 'pronunciation':
                start_time = float(item.get('start_time', 0))
                end_time = float(item.get('end_time', 0))
                
                # 新しいセグメントの開始条件
                if current_segment['start_time'] is None:
                    current_segment['start_time'] = start_time
                
                current_segment['text'].append(content)
                current_segment['end_time'] = end_time
                
                # セグメントの区切り（30秒または文の終わり）
                if end_time - current_segment['start_time'] > 30:
                    segments.append({
                        'start_time': current_segment['start_time'],
                        'end_time': current_segment['end_time'],
                        'text': ' '.join(current_segment['text']),
                        'speaker': current_segment.get('speaker')
                    })
                    current_segment = {
                        'start_time': None,
                        'end_time': None,
                        'text': [],
                            'speaker': None
                        }
                    
            elif item_type == 'punctuation':
                if current_segment['text']:
                    current_segment['text'].append(content)
                    
                    # 文の終わりで区切る
                    if content in ['.', '?', '!', '。', '？', '！']:
                        segments.append({
                            'start_time': current_segment['start_time'],
                            'end_time': current_segment['end_time'],
                            'text': ' '.join(current_segment['text']),
                            'speaker': current_segment.get('speaker')
                        })
                        current_segment = {
                            'start_time': None,
                            'end_time': None,
                            'text': [],
                            'speaker': None
                        }
        
        # 残りのセグメントを追加
        if current_segment['text'] and current_segment['start_time'] is not None:
            segments.append({
                'start_time': current_segment['start_time'],
                'end_time': current_segment['end_time'],
                'text': ' '.join(current_segment['text']),
                'speaker': current_segment.get('speaker')
            })
        
        return segments
    
    def transcribe_file(
        self,
        file_path: str,
        output_dir: str = None,
        keep_mp3: bool = True,
        progress_callback: ProgressCallback = None,
    ) -> Tuple[str, List[Dict]]:
        """
        ファイルをテキスト起こしして結果を返す
        
        Args:
            file_path: テキスト起こしするファイルのパス（MP4またはMP3）
            output_dir: 出力ディレクトリ（SRTファイルを保存）
            keep_mp3: MP4から変換したMP3ファイルを保持するか
            
        Returns:
            (SRTファイルパス, タイムスタンプ付きセグメント)
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"ファイルが見つかりません: {file_path}")
        _emit_progress(progress_callback, f"入力ファイルを確認しました: {file_path.name}")

        # ファイル名にASCII以外の文字が含まれていないかチェック
        if not re.match(r'^[0-9a-zA-Z._-]+$', file_path.stem):
            raise ValueError(
                f"ファイル名に使用できない文字が含まれています: {file_path.stem}\n"
                "AWS Transcribeの制約により、ファイル名には半角英数字・ハイフン・アンダースコア・ピリオドのみ使用できます。\n"
                "ファイル名を変更してから再度実行してください。"
            )

        # MP3以外の場合はMP3に変換
        audio_file_path = file_path
        mp3_created = False
        if file_path.suffix.lower() != '.mp3':
            try:
                if progress_callback:
                    audio_file_path = Path(
                        self.convert_to_mp3(
                            str(file_path),
                            progress_callback=progress_callback,
                        )
                    )
                else:
                    audio_file_path = Path(self.convert_to_mp3(str(file_path)))
                mp3_created = True
            except Exception as e:
                logger.error(f"MP3変換に失敗しました: {e}")
                raise
        else:
            _emit_progress(progress_callback, f"入力音声をそのまま使用します: {audio_file_path.name}")
        
        # ジョブ名を生成（元のファイル名を使用）
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        job_name = f"transcribe_{file_path.stem}_{timestamp}"
        
        try:
            # S3にアップロード（音声ファイルを使用）
            _emit_progress(progress_callback, "AWS Transcribeを使用して文字起こしを開始します...")
            if progress_callback:
                s3_uri = self.upload_to_s3(str(audio_file_path), progress_callback=progress_callback)
            else:
                s3_uri = self.upload_to_s3(str(audio_file_path))
            
            # Transcribeジョブを開始
            if progress_callback:
                self.start_transcription_job(
                    s3_uri,
                    job_name,
                    progress_callback=progress_callback,
                )
            else:
                self.start_transcription_job(s3_uri, job_name)
            
            # 完了を待機
            if progress_callback:
                self.wait_for_completion(job_name, progress_callback=progress_callback)
            else:
                self.wait_for_completion(job_name)
            
            # 結果を取得
            _emit_progress(progress_callback, "文字起こし結果を取得しています...")
            transcript_data = self.get_transcript_result(job_name)
            srt_content = self.get_srt_content(job_name)
            segments = self.extract_timestamped_segments(transcript_data)
            
            # SRTファイルを保存（元のファイル名を基準に）
            if output_dir:
                output_dir = Path(output_dir)
                output_dir.mkdir(parents=True, exist_ok=True)
                srt_path = output_dir / f"{file_path.stem}.srt"
            else:
                srt_path = file_path.parent / f"{file_path.stem}.srt"
            
            with open(srt_path, 'w', encoding='utf-8') as f:
                f.write(srt_content)
            
            logger.info(f"SRTファイルを保存しました: {srt_path}")
            _emit_progress(progress_callback, f"SRTを保存しました: {srt_path.name}")
            
            # クリーンアップ
            self.cleanup_s3_files(job_name, s3_uri)
            _emit_progress(progress_callback, "AWS上の一時ファイルをクリーンアップしました。")
            
            # MP3ファイルの処理
            if mp3_created and not keep_mp3:
                try:
                    audio_file_path.unlink()
                    logger.info(f"一時MP3ファイルを削除しました: {audio_file_path}")
                    _emit_progress(progress_callback, f"一時MP3を削除しました: {audio_file_path.name}")
                except Exception as e:
                    logger.warning(f"MP3ファイルの削除に失敗: {e}")
            
            return str(srt_path), segments
            
        except Exception as e:
            logger.error(f"テキスト起こしに失敗しました: {e}")
            # エラー時もクリーンアップを試みる
            try:
                self.cleanup_s3_files(job_name, s3_uri if 's3_uri' in locals() else None)
            except:
                pass
            
            # エラー時はMP3ファイルも削除を試みる
            if mp3_created and not keep_mp3:
                try:
                    audio_file_path.unlink()
                except:
                    pass
            
            raise
    
    def cleanup_s3_files(self, job_name: str, s3_uri: str = None):
        """
        S3の一時ファイルをクリーンアップ
        
        Args:
            job_name: ジョブ名
            s3_uri: S3のURI
        """
        try:
            # Transcribeジョブを削除
            self.transcribe_client.delete_transcription_job(TranscriptionJobName=job_name)
            logger.info(f"Transcribeジョブを削除しました: {job_name}")
        except:
            pass
        
        try:
            # S3の入力ファイルを削除
            if s3_uri and s3_uri.startswith('s3://'):
                parts = s3_uri[5:].split('/', 1)
                if len(parts) == 2:
                    bucket, key = parts
                    self.s3_client.delete_object(Bucket=bucket, Key=key)
                    logger.info(f"S3ファイルを削除しました: {s3_uri}")
        except:
            pass
        
        try:
            # 出力ファイルも削除
            self.s3_client.delete_object(
                Bucket=self.bucket_name,
                Key=f'transcripts/{job_name}.json'
            )
            self.s3_client.delete_object(
                Bucket=self.bucket_name,
                Key=f'transcripts/{job_name}.srt'
            )
        except:
            pass
