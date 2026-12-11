"""
Course API functionality for retrieving course information.
"""
import requests
import logging
import socket
from typing import Optional, Tuple
from urllib.parse import urlparse

from ..data.models import CourseInfo, ConnectionTestResult
from ..upload_service import build_request_headers, get_request_timeout

logger = logging.getLogger(__name__)


def resolve_domain_ip(domain: str) -> Tuple[Optional[str], Optional[str]]:
    """Resolve the hostname and first IP address from a domain string."""
    if not domain:
        return None, None

    hostname = urlparse(domain).hostname
    if not hostname:
        return None, None

    try:
        addr_info = socket.getaddrinfo(hostname, None)
    except (socket.gaierror, OSError):
        return hostname, None

    if not addr_info:
        return hostname, None

    return hostname, addr_info[0][4][0]


class CourseAPI:
    """Handles API communication for course information."""
    
    def __init__(self, domain: str, session_id: str, session_value: str):
        """Initialize API client with authentication details."""
        self.domain = domain.rstrip("/")
        self.session_id = session_id
        self.session_value = session_value
    
    def build_url(self, endpoint_type: str = "upload") -> str:
        """Build URL for different endpoint types."""
        if endpoint_type == "upload":
            return f"{self.domain}/lesson/movie/upload/{self.session_id}/"
        elif endpoint_type == "course_info":
            return f"{self.domain}/lesson/api/course/"
        else:
            return self.domain
    
    def test_connection(self) -> ConnectionTestResult:
        """Test connection to the upload API."""
        logger.info("Starting connection test")
        
        if not self.domain:
            return ConnectionTestResult(False, "URLが設定されていません")
        
        if not self.session_value:
            return ConnectionTestResult(False, "セッション値が設定されていません")
        
        try:
            upload_url = self.build_url("upload")
            headers = build_request_headers({"Cookie": f"session={self.session_value}"})
            timeout = get_request_timeout()
            
            logger.debug(f"Testing connection to: {upload_url}")
            response = requests.get(
                upload_url,
                headers=headers,
                allow_redirects=False,
                timeout=timeout,
            )
            
            logger.debug(f"Response status: {response.status_code}")
            
            if response.status_code == 200:
                logger.info("Connection test successful")
                return ConnectionTestResult(
                    True, 
                    "接続テスト成功 (ステータス 200)",
                    response.status_code
                )
            else:
                try:
                    error_data = response.json()
                    error_message = error_data.get("errors", ["不明なエラー"])[0]
                except:
                    error_message = "レスポンスの解析に失敗"
                
                logger.warning(f"Connection test failed: {response.status_code}")
                return ConnectionTestResult(
                    False,
                    f"接続テスト失敗 (ステータス {response.status_code}): {error_message}",
                    response.status_code
                )
                
        except requests.RequestException as e:
            logger.error(f"Connection test error: {e}", exc_info=True)
            return ConnectionTestResult(False, f"接続エラー: {str(e)}")
    
    def get_course_info(self, course_id: str) -> Tuple[bool, Optional[CourseInfo], str]:
        """
        Get course information from API.
        
        Returns:
            Tuple of (success, CourseInfo object or None, error message)
        """
        try:
            # Build API URL
            base_url = self.build_url("course_info")
            url = f"{base_url}{course_id}/max_page/{self.session_id}/"
            
            logger.debug(f"Getting course info from: {url}")
            
            # Make API request
            headers = build_request_headers({"X-Session-Value": self.session_value})
            response = requests.get(url, headers=headers, timeout=get_request_timeout())
            
            if response.status_code == 200:
                data = response.json()
                
                course_info = CourseInfo(
                    course_id=course_id,
                    course_title=data.get("course_title", ""),
                    max_page_view_order=int(data.get("max_page_view_order") or 0),
                    max_page_title=data.get("max_page_title", "")
                )
                
                logger.info(
                    f"Course info retrieved: {course_info.course_title}, "
                    f"max page: {course_info.max_page_title} "
                    f"(view_order: {course_info.max_page_view_order})"
                )
                
                return True, course_info, ""
            else:
                error_msg = f"APIエラー ({response.status_code}): {response.text}"
                logger.error(error_msg)
                return False, None, error_msg
                
        except Exception as e:
            error_msg = f"コース情報取得エラー: {str(e)}"
            logger.error(error_msg, exc_info=True)
            return False, None, error_msg
