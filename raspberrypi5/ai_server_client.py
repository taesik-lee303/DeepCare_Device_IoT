#!/usr/bin/env python3
"""
AI 서버 통신 클라이언트
STT 텍스트를 서버로 전송하고 AI 응답을 받아오는 모듈
"""

import time
import logging
import requests
import json
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, asdict
from enum import Enum

class RequestType(Enum):
    CHAT = "chat"
    QA = "question_answer"
    COMMAND = "command"

@dataclass
class ServerConfig:
    """서버 설정"""
    base_url: str = "http://your-server.com/api"
    timeout: int = 30
    max_retries: int = 3
    retry_delay: int = 1
    api_key: Optional[str] = None

@dataclass
class ChatRequest:
    """채팅 요청 데이터"""
    user_text: str
    request_type: RequestType = RequestType.CHAT
    context: Optional[Dict[str, Any]] = None
    user_id: str = "raspberry_pi"
    timestamp: float = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = time.time()

@dataclass
class ChatResponse:
    """채팅 응답 데이터"""
    ai_response: str
    confidence: float
    processing_time: float
    context: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

class AIServerClient:
    def __init__(self, config: ServerConfig):
        """AI 서버 클라이언트 초기화"""
        self.logger = logging.getLogger("AIServerClient")
        self.config = config
        
        # HTTP 세션 설정
        self.session = requests.Session()
        if config.api_key:
            self.session.headers.update({
                'Authorization': f'Bearer {config.api_key}',
                'Content-Type': 'application/json'
            })
        
        # 통계
        self.stats = {
            "total_requests": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "avg_response_time": 0.0
        }
        
        self.logger.info(f"AI 서버 클라이언트 초기화: {config.base_url}")
    
    def send_chat_request(self, user_text: str, 
                         request_type: RequestType = RequestType.CHAT,
                         context: Dict[str, Any] = None) -> Optional[ChatResponse]:
        """채팅 요청을 서버로 전송"""
        try:
            # 요청 데이터 생성
            chat_request = ChatRequest(
                user_text=user_text,
                request_type=request_type,
                context=context
            )
            
            self.logger.info(f"📤 서버로 텍스트 전송: '{user_text}'")
            
            # 서버 요청
            start_time = time.time()
            response = self._make_request("/chat", asdict(chat_request))
            processing_time = time.time() - start_time
            
            if response:
                chat_response = ChatResponse(
                    ai_response=response.get("ai_response", ""),
                    confidence=response.get("confidence", 0.0),
                    processing_time=processing_time,
                    context=response.get("context")
                )
                
                self.logger.info(f"📥 AI 응답 수신: '{chat_response.ai_response}'")
                self._update_stats(True, processing_time)
                return chat_response
            else:
                self._update_stats(False, processing_time)
                return None
                
        except Exception as e:
            self.logger.error(f"❌ 채팅 요청 실패: {e}")
            self._update_stats(False, 0)
            return ChatResponse(
                ai_response="",
                confidence=0.0,
                processing_time=0.0,
                error=str(e)
            )
    
    def _make_request(self, endpoint: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """HTTP 요청 실행 (재시도 포함)"""
        url = f"{self.config.base_url}{endpoint}"
        
        for attempt in range(self.config.max_retries):
            try:
                self.logger.debug(f"서버 요청 시도 {attempt + 1}/{self.config.max_retries}: {url}")
                
                response = self.session.post(
                    url,
                    json=data,
                    timeout=self.config.timeout
                )
                
                if response.status_code == 200:
                    return response.json()
                elif response.status_code == 429:  # Rate limit
                    self.logger.warning("⏳ 서버 요청 제한, 잠시 대기...")
                    time.sleep(self.config.retry_delay * 2)
                else:
                    self.logger.warning(f"⚠️ 서버 응답 오류: {response.status_code}")
                    
            except requests.exceptions.Timeout:
                self.logger.warning(f"⏰ 요청 시간 초과 (시도 {attempt + 1})")
            except requests.exceptions.ConnectionError:
                self.logger.warning(f"🔌 서버 연결 실패 (시도 {attempt + 1})")
            except Exception as e:
                self.logger.error(f"❌ 요청 오류: {e}")
            
            if attempt < self.config.max_retries - 1:
                time.sleep(self.config.retry_delay)
        
        self.logger.error("❌ 모든 재시도 실패")
        return None
    
    def test_connection(self) -> bool:
        """서버 연결 테스트"""
        try:
            self.logger.info("🔍 서버 연결 테스트...")
            
            test_data = {
                "user_text": "연결 테스트",
                "request_type": "test"
            }
            
            response = self._make_request("/health", test_data)
            
            if response:
                self.logger.info("✅ 서버 연결 성공")
                return True
            else:
                self.logger.error("❌ 서버 연결 실패")
                return False
                
        except Exception as e:
            self.logger.error(f"❌ 연결 테스트 실패: {e}")
            return False
    
    def _update_stats(self, success: bool, response_time: float):
        """통계 업데이트"""
        self.stats["total_requests"] += 1
        
        if success:
            self.stats["successful_requests"] += 1
            # 평균 응답 시간 계산
            total_successful = self.stats["successful_requests"]
            current_avg = self.stats["avg_response_time"]
            self.stats["avg_response_time"] = (
                (current_avg * (total_successful - 1) + response_time) / total_successful
            )
        else:
            self.stats["failed_requests"] += 1
    
    def get_stats(self) -> Dict[str, Any]:
        """통계 정보 반환"""
        total = self.stats["total_requests"]
        success_rate = (self.stats["successful_requests"] / total * 100) if total > 0 else 0
        
        return {
            **self.stats,
            "success_rate": success_rate
        }
    
    def close(self):
        """세션 종료"""
        if self.session:
            self.session.close()
        self.logger.info("서버 클라이언트 세션 종료")

def main():
    """테스트용 메인 함수"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    # 서버 설정 (실제 서버 URL로 변경 필요)
    config = ServerConfig(
        base_url="http://localhost:8000/api",
        timeout=10,
        max_retries=2
    )
    
    client = AIServerClient(config)
    
    try:
        # 연결 테스트
        if client.test_connection():
            print("✅ 서버 연결 성공")
            
            # 채팅 테스트
            test_messages = [
                "안녕하세요",
                "오늘 날씨는 어때요?",
                "라즈베리파이에 대해 알려주세요"
            ]
            
            for message in test_messages:
                print(f"\n📤 전송: {message}")
                response = client.send_chat_request(message)
                
                if response and not response.error:
                    print(f"📥 응답: {response.ai_response}")
                    print(f"신뢰도: {response.confidence:.2f}")
                else:
                    print(f"❌ 오류: {response.error if response else '응답 없음'}")
                
                time.sleep(1)
        else:
            print("❌ 서버 연결 실패")
    
    except KeyboardInterrupt:
        print("\n프로그램 종료")
    finally:
        print("📊 통계:", client.get_stats())
        client.close()

if __name__ == "__main__":
    main()