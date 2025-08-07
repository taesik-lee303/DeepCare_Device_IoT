#!/usr/bin/env python3
"""
대화 매니저 시스템
STT -> 서버 통신 -> TTS의 전체 플로우를 관리하는 메인 시스템
"""

import time
import logging
import threading
import json
from typing import Optional, Dict, Any, Callable
from dataclasses import dataclass
from enum import Enum

from stt_voice_recorder import STTVoiceRecorder, STTConfig
from ai_server_client import AIServerClient, ServerConfig, RequestType
from tts_response_player import TTSResponsePlayer, TTSConfig

class ConversationState(Enum):
    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    ERROR = "error"

@dataclass
class ConversationConfig:
    """대화 시스템 설정"""
    # STT 설정
    stt_timeout: int = 10
    stt_language: str = "ko-KR"
    
    # 서버 설정
    server_url: str = "http://localhost:8000/api"
    server_timeout: int = 30
    api_key: Optional[str] = None
    
    # TTS 설정
    tts_rate: int = 150
    tts_volume: float = 0.8
    
    # 대화 설정
    auto_continue: bool = True  # 대화 자동 지속
    max_conversation_turns: int = 10  # 최대 대화 턴
    conversation_timeout: int = 300  # 대화 세션 타임아웃 (5분)

class ConversationManager:
    def __init__(self, config: ConversationConfig = None):
        """대화 매니저 초기화"""
        self.logger = logging.getLogger("ConversationManager")
        self.config = config or ConversationConfig()
        
        # 상태 관리
        self.state = ConversationState.IDLE
        self.is_running = False
        self.conversation_active = False
        
        # 대화 세션 정보
        self.current_session = {
            "start_time": None,
            "turn_count": 0,
            "context": {}
        }
        
        # 컴포넌트 초기화
        self._initialize_components()
        
        # 콜백 함수들
        self.on_conversation_start: Optional[Callable[[], None]] = None
        self.on_conversation_end: Optional[Callable[[Dict[str, Any]], None]] = None
        self.on_user_speech: Optional[Callable[[str], None]] = None
        self.on_ai_response: Optional[Callable[[str], None]] = None
        self.on_error: Optional[Callable[[str], None]] = None
        
        # 통계
        self.stats = {
            "total_conversations": 0,
            "total_turns": 0,
            "successful_turns": 0,
            "failed_turns": 0,
            "avg_response_time": 0.0
        }
        
        self.logger.info("대화 매니저 초기화 완료")
    
    def _initialize_components(self):
        """하위 컴포넌트들 초기화"""
        try:
            # STT 설정
            stt_config = STTConfig(
                language=self.config.stt_language,
                timeout=self.config.stt_timeout
            )
            self.stt_recorder = STTVoiceRecorder(stt_config)
            
            # 서버 클라이언트 설정
            server_config = ServerConfig(
                base_url=self.config.server_url,
                timeout=self.config.server_timeout,
                api_key=self.config.api_key
            )
            self.server_client = AIServerClient(server_config)
            
            # TTS 설정
            tts_config = TTSConfig(
                rate=self.config.tts_rate,
                volume=self.config.tts_volume
            )
            self.tts_player = TTSResponsePlayer(tts_config)
            
            # 콜백 설정
            self._setup_callbacks()
            
            self.logger.info("✅ 모든 컴포넌트 초기화 완료")
            
        except Exception as e:
            self.logger.error(f"❌ 컴포넌트 초기화 실패: {e}")
            raise
    
    def _setup_callbacks(self):
        """컴포넌트 콜백 설정"""
        # STT 콜백
        self.stt_recorder.set_callbacks(
            on_text_recognized=self._on_stt_success,
            on_recording_start=self._on_recording_start,
            on_recording_end=self._on_recording_end,
            on_error=self._on_stt_error
        )
        
        # TTS 콜백
        self.tts_player.set_callbacks(
            on_speech_start=self._on_tts_start,
            on_speech_end=self._on_tts_end,
            on_error=self._on_tts_error
        )
    
    def start_conversation(self, initial_greeting: str = "안녕하세요! 무엇을 도와드릴까요?") -> bool:
        """대화 세션 시작"""
        try:
            if self.conversation_active:
                self.logger.warning("⚠️ 대화가 이미 진행 중입니다")
                return False
            
            self.logger.info("🚀 대화 세션 시작")
            
            # 서버 연결 테스트
            if not self.server_client.test_connection():
                self.logger.error("❌ 서버 연결 실패")
                return False
            
            # TTS 큐 처리 시작
            self.tts_player.start_queue_processing()
            
            # 세션 초기화
            self.conversation_active = True
            self.current_session = {
                "start_time": time.time(),
                "turn_count": 0,
                "context": {}
            }
            self.stats["total_conversations"] += 1
            
            # 시작 콜백
            if self.on_conversation_start:
                self.on_conversation_start()
            
            # 초기 인사말
            self.tts_player.speak_text(initial_greeting, priority=1)
            
            # 첫 번째 음성 인식 시작
            self._start_listening()
            
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 대화 시작 실패: {e}")
            if self.on_error:
                self.on_error(str(e))
            return False
    
    def stop_conversation(self):
        """대화 세션 종료"""
        if not self.conversation_active:
            return
        
        self.logger.info("🛑 대화 세션 종료")
        
        self.conversation_active = False
        self.state = ConversationState.IDLE
        
        # TTS 큐 처리 중지
        self.tts_player.stop_queue_processing()
        
        # 세션 정보
        session_info = {
            "duration": time.time() - self.current_session["start_time"],
            "turns": self.current_session["turn_count"]
        }
        
        # 종료 콜백
        if self.on_conversation_end:
            self.on_conversation_end(session_info)
        
        self.logger.info(f"📊 대화 완료: {session_info['turns']}턴, {session_info['duration']:.1f}초")
    
    def _start_listening(self):
        """음성 인식 시작 (비동기)"""
        if not self.conversation_active:
            return
        
        self.state = ConversationState.LISTENING
        
        # 비동기로 음성 인식 실행
        def listen_task():
            self.stt_recorder.record_and_recognize(timeout=self.config.stt_timeout)
        
        thread = threading.Thread(target=listen_task)
        thread.daemon = True
        thread.start()
    
    def _on_recording_start(self):
        """음성 녹음 시작"""
        self.logger.info("🎤 음성 녹음 시작")
    
    def _on_recording_end(self):
        """음성 녹음 종료"""
        self.logger.info("⏸️ 음성 녹음 종료")
    
    def _on_stt_success(self, user_text: str, confidence: float):
        """STT 성공 콜백"""
        if not self.conversation_active:
            return
        
        self.logger.info(f"📝 사용자 음성: '{user_text}' (신뢰도: {confidence:.2f})")
        
        # 사용자 음성 콜백
        if self.on_user_speech:
            self.on_user_speech(user_text)
        
        # 서버로 전송
        self._process_user_input(user_text)
    
    def _on_stt_error(self, error: str):
        """STT 오류 콜백"""
        self.logger.warning(f"⚠️ STT 오류: {error}")
        
        if self.conversation_active:
            # 오류 메시지 출력 후 다시 시도
            self.tts_player.speak_text("죄송합니다. 다시 말씀해 주세요.", priority=1)
            time.sleep(1)
            self._start_listening()
    
    def _process_user_input(self, user_text: str):
        """사용자 입력 처리"""
        try:
            self.state = ConversationState.PROCESSING
            self.current_session["turn_count"] += 1
            self.stats["total_turns"] += 1
            
            # 대화 종료 명령 체크
            if self._is_exit_command(user_text):
                self.tts_player.speak_text("대화를 종료합니다. 감사합니다!", priority=1)
                threading.Timer(3.0, self.stop_conversation).start()
                return
            
            # 서버로 전송
            start_time = time.time()
            response = self.server_client.send_chat_request(
                user_text=user_text,
                request_type=RequestType.CHAT,
                context=self.current_session["context"]
            )
            processing_time = time.time() - start_time
            
            if response and not response.error:
                # 성공적인 응답
                ai_text = response.ai_response
                
                self.logger.info(f"🤖 AI 응답: '{ai_text}'")
                
                # AI 응답 콜백
                if self.on_ai_response:
                    self.on_ai_response(ai_text)
                
                # 컨텍스트 업데이트
                if response.context:
                    self.current_session["context"].update(response.context)
                
                # TTS로 응답
                self.tts_player.speak_text(ai_text, priority=1, callback=self._on_ai_speech_complete)
                
                # 통계 업데이트
                self.stats["successful_turns"] += 1
                self._update_response_time_stats(processing_time)
                
            else:
                # 오류 응답
                error_msg = response.error if response else "서버 응답 없음"
                self.logger.error(f"❌ 서버 오류: {error_msg}")
                
                self.tts_player.speak_text("죄송합니다. 서버 오류가 발생했습니다.", priority=1)
                self.stats["failed_turns"] += 1
                
                # 잠시 후 다시 시도
                threading.Timer(2.0, self._start_listening).start()
            
        except Exception as e:
            self.logger.error(f"❌ 사용자 입력 처리 실패: {e}")
            self.stats["failed_turns"] += 1
            if self.on_error:
                self.on_error(str(e))
    
    def _on_tts_start(self, text: str):
        """TTS 시작"""
        self.state = ConversationState.SPEAKING
        self.logger.debug(f"🔊 AI 음성 출력 시작: '{text}'")
    
    def _on_tts_end(self, text: str):
        """TTS 완료"""
        self.logger.debug(f"✅ AI 음성 출력 완료: '{text}'")
    
    def _on_tts_error(self, error: str):
        """TTS 오류"""
        self.logger.error(f"❌ TTS 오류: {error}")
        if self.on_error:
            self.on_error(f"TTS 오류: {error}")
    
    def _on_ai_speech_complete(self):
        """AI 음성 출력 완료 후 처리"""
        if not self.conversation_active:
            return
        
        # 대화 지속 여부 확인
        if self._should_continue_conversation():
            # 다음 음성 인식 시작
            time.sleep(0.5)  # 잠깐 대기
            self._start_listening()
        else:
            self.stop_conversation()
    
    def _is_exit_command(self, text: str) -> bool:
        """대화 종료 명령 체크"""
        exit_keywords = ["종료", "끝", "그만", "나가기", "bye", "exit", "quit"]
        text_lower = text.lower()
        return any(keyword in text_lower for keyword in exit_keywords)
    
    def _should_continue_conversation(self) -> bool:
        """대화 지속 여부 판단"""
        if not self.config.auto_continue:
            return False
        
        # 최대 턴 수 체크
        if self.current_session["turn_count"] >= self.config.max_conversation_turns:
            self.logger.info("📈 최대 대화 턴 수 도달")
            return False
        
        # 타임아웃 체크
        session_time = time.time() - self.current_session["start_time"]
        if session_time >= self.config.conversation_timeout:
            self.logger.info("⏰ 대화 세션 타임아웃")
            return False
        
        return True
    
    def _update_response_time_stats(self, response_time: float):
        """응답 시간 통계 업데이트"""
        successful = self.stats["successful_turns"]
        current_avg = self.stats["avg_response_time"]
        self.stats["avg_response_time"] = (
            (current_avg * (successful - 1) + response_time) / successful
        )
    
    def get_stats(self) -> Dict[str, Any]:
        """통계 정보 반환"""
        total_turns = self.stats["total_turns"]
        success_rate = (self.stats["successful_turns"] / total_turns * 100) if total_turns > 0 else 0
        
        return {
            **self.stats,
            "success_rate": success_rate,
            "current_state": self.state.value,
            "conversation_active": self.conversation_active,
            "current_session": self.current_session if self.conversation_active else None
        }
    
    def cleanup(self):
        """리소스 정리"""
        self.stop_conversation()
        
        if self.server_client:
            self.server_client.close()
        
        self.logger.info("🧹 대화 매니저 리소스 정리 완료")

def main():
    """테스트용 메인 함수"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    # 대화 설정
    config = ConversationConfig(
        server_url="http://localhost:8000/api",
        stt_timeout=10,
        tts_rate=150,
        auto_continue=True,
        max_conversation_turns=5
    )
    
    # 대화 매니저 생성
    manager = ConversationManager(config)
    
    # 콜백 설정
    def on_start():
        print("🚀 대화 시작!")
    
    def on_end(session_info):
        print(f"🏁 대화 종료: {session_info}")
    
    def on_user_speech(text):
        print(f"👤 사용자: {text}")
    
    def on_ai_response(text):
        print(f"🤖 AI: {text}")
    
    manager.on_conversation_start = on_start
    manager.on_conversation_end = on_end
    manager.on_user_speech = on_user_speech
    manager.on_ai_response = on_ai_response
    
    try:
        print("🎙️ 대화 매니저 테스트 시작")
        
        if manager.start_conversation("안녕하세요! 대화를 시작해보겠습니다."):
            print("✅ 대화 시작 성공")
            
            # 대화가 진행되는 동안 대기
            while manager.conversation_active:
                time.sleep(1)
        else:
            print("❌ 대화 시작 실패")
    
    except KeyboardInterrupt:
        print("\n프로그램 중단")
    finally:
        manager.cleanup()
        print("📊 최종 통계:", manager.get_stats())

if __name__ == "__main__":
    main()