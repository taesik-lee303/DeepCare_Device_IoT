#!/usr/bin/env python3
"""
TTS 응답 처리 모듈
서버에서 받은 텍스트를 음성으로 변환하여 출력하는 시스템
"""

import time
import logging
import threading
import queue
from typing import Optional, Dict, Any, List, Callable
from dataclasses import dataclass
from enum import Enum

try:
    import pyttsx3
    TTS_AVAILABLE = True
except ImportError:
    print("⚠️ TTS 라이브러리 설치 필요: pip install pyttsx3")
    TTS_AVAILABLE = False

class TTSState(Enum):
    IDLE = "idle"
    SPEAKING = "speaking"
    QUEUE_PROCESSING = "queue_processing"
    ERROR = "error"

@dataclass
class TTSConfig:
    """TTS 설정"""
    rate: int = 150  # 말하기 속도 (words per minute)
    volume: float = 0.8  # 볼륨 (0.0 ~ 1.0)
    voice_id: Optional[str] = None  # 음성 ID (None이면 기본값)
    language: str = "ko"  # 언어

@dataclass
class TTSMessage:
    """TTS 메시지"""
    text: str
    priority: int = 1  # 1=높음, 2=보통, 3=낮음
    callback: Optional[Callable[[], None]] = None
    timestamp: float = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = time.time()

class TTSResponsePlayer:
    def __init__(self, config: TTSConfig = None):
        """TTS 응답 플레이어 초기화"""
        self.logger = logging.getLogger("TTSResponsePlayer")
        self.config = config or TTSConfig()
        
        # TTS 엔진 초기화
        self.tts_engine = None
        self.state = TTSState.IDLE
        
        # 메시지 큐 (우선순위 큐)
        self.message_queue = queue.PriorityQueue()
        self.is_running = False
        self.worker_thread = None
        
        # 현재 재생 중인 메시지
        self.current_message = None
        
        # 콜백 함수
        self.on_speech_start: Optional[Callable[[str], None]] = None
        self.on_speech_end: Optional[Callable[[str], None]] = None
        self.on_error: Optional[Callable[[str], None]] = None
        
        # 통계
        self.stats = {
            "total_messages": 0,
            "successful_speeches": 0,
            "failed_speeches": 0,
            "queue_size": 0,
            "avg_speech_time": 0.0
        }
        
        self.initialize_tts()
    
    def initialize_tts(self) -> bool:
        """TTS 엔진 초기화"""
        try:
            if not TTS_AVAILABLE:
                self.logger.error("TTS 라이브러리가 설치되지 않음")
                return False
            
            # TTS 엔진 생성
            self.tts_engine = pyttsx3.init()
            
            # 음성 설정
            self.tts_engine.setProperty('rate', self.config.rate)
            self.tts_engine.setProperty('volume', self.config.volume)
            
            # 사용 가능한 음성 목록
            voices = self.tts_engine.getProperty('voices')
            if voices:
                if self.config.voice_id:
                    # 지정된 음성 사용
                    for voice in voices:
                        if self.config.voice_id in voice.id:
                            self.tts_engine.setProperty('voice', voice.id)
                            break
                else:
                    # 한국어 음성 자동 선택
                    for voice in voices:
                        if 'ko' in voice.id.lower() or 'korean' in voice.name.lower():
                            self.tts_engine.setProperty('voice', voice.id)
                            break
            
            # TTS 이벤트 콜백 설정
            self.tts_engine.connect('started-utterance', self._on_utterance_start)
            self.tts_engine.connect('finished-utterance', self._on_utterance_end)
            
            self.logger.info("✅ TTS 엔진 초기화 완료")
            self.logger.info(f"   속도: {self.config.rate} WPM")
            self.logger.info(f"   볼륨: {self.config.volume}")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ TTS 초기화 실패: {e}")
            return False
    
    def set_callbacks(self,
                     on_speech_start: Callable[[str], None] = None,
                     on_speech_end: Callable[[str], None] = None,
                     on_error: Callable[[str], None] = None):
        """콜백 함수 설정"""
        if on_speech_start:
            self.on_speech_start = on_speech_start
        if on_speech_end:
            self.on_speech_end = on_speech_end
        if on_error:
            self.on_error = on_error
    
    def speak_text(self, text: str, priority: int = 2, 
                   callback: Callable[[], None] = None) -> bool:
        """텍스트를 음성으로 출력 (큐에 추가)"""
        try:
            if not text.strip():
                self.logger.warning("⚠️ 빈 텍스트는 음성 출력할 수 없음")
                return False
            
            message = TTSMessage(
                text=text,
                priority=priority,
                callback=callback
            )
            
            # 큐에 메시지 추가
            self.message_queue.put((priority, time.time(), message))
            self.stats["total_messages"] += 1
            self.stats["queue_size"] = self.message_queue.qsize()
            
            self.logger.info(f"📝 TTS 큐에 추가: '{text}' (우선순위: {priority})")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ TTS 큐 추가 실패: {e}")
            return False
    
    def speak_immediately(self, text: str) -> bool:
        """즉시 음성 출력 (현재 재생 중지하고 실행)"""
        try:
            if not self.tts_engine:
                self.logger.error("TTS 엔진이 초기화되지 않음")
                return False
            
            # 현재 음성 중지
            self.stop_current_speech()
            
            # 즉시 실행
            self.logger.info(f"🔊 즉시 TTS 출력: '{text}'")
            self.state = TTSState.SPEAKING
            self.current_message = text
            
            start_time = time.time()
            self.tts_engine.say(text)
            self.tts_engine.runAndWait()
            speech_time = time.time() - start_time
            
            self._update_speech_stats(True, speech_time)
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 즉시 TTS 실행 실패: {e}")
            self._update_speech_stats(False, 0)
            if self.on_error:
                self.on_error(str(e))
            return False
        finally:
            self.state = TTSState.IDLE
            self.current_message = None
    
    def start_queue_processing(self):
        """큐 처리 시작"""
        if self.is_running:
            self.logger.warning("⚠️ 큐 처리가 이미 실행 중")
            return
        
        self.is_running = True
        self.worker_thread = threading.Thread(target=self._process_queue)
        self.worker_thread.daemon = True
        self.worker_thread.start()
        
        self.logger.info("✅ TTS 큐 처리 시작")
    
    def stop_queue_processing(self):
        """큐 처리 중지"""
        self.is_running = False
        if self.worker_thread:
            self.worker_thread.join(timeout=5)
        self.logger.info("🛑 TTS 큐 처리 중지")
    
    def _process_queue(self):
        """큐 처리 워커 스레드"""
        self.logger.info("🔄 TTS 큐 처리 시작")
        
        while self.is_running:
            try:
                # 큐에서 메시지 가져오기 (1초 타임아웃)
                try:
                    priority, timestamp, message = self.message_queue.get(timeout=1)
                except queue.Empty:
                    continue
                
                if not self.is_running:
                    break
                
                # 음성 재생
                self._speak_message(message)
                self.message_queue.task_done()
                
            except Exception as e:
                self.logger.error(f"❌ 큐 처리 오류: {e}")
                time.sleep(0.1)
    
    def _speak_message(self, message: TTSMessage):
        """메시지 음성 출력"""
        try:
            if not self.tts_engine:
                return
            
            self.state = TTSState.SPEAKING
            self.current_message = message.text
            
            self.logger.info(f"🔊 TTS 출력: '{message.text}'")
            
            # 음성 시작 콜백
            if self.on_speech_start:
                self.on_speech_start(message.text)
            
            start_time = time.time()
            self.tts_engine.say(message.text)
            self.tts_engine.runAndWait()
            speech_time = time.time() - start_time
            
            # 음성 완료 콜백
            if self.on_speech_end:
                self.on_speech_end(message.text)
            
            # 메시지별 콜백
            if message.callback:
                message.callback()
            
            self._update_speech_stats(True, speech_time)
            
        except Exception as e:
            self.logger.error(f"❌ TTS 출력 실패: {e}")
            self._update_speech_stats(False, 0)
            if self.on_error:
                self.on_error(str(e))
        finally:
            self.state = TTSState.IDLE
            self.current_message = None
            self.stats["queue_size"] = self.message_queue.qsize()
    
    def stop_current_speech(self):
        """현재 음성 출력 중지"""
        try:
            if self.tts_engine and self.state == TTSState.SPEAKING:
                self.tts_engine.stop()
                self.logger.info("⏸️ 현재 TTS 출력 중지")
        except Exception as e:
            self.logger.error(f"❌ TTS 중지 실패: {e}")
    
    def clear_queue(self):
        """큐 비우기"""
        while not self.message_queue.empty():
            try:
                self.message_queue.get_nowait()
                self.message_queue.task_done()
            except queue.Empty:
                break
        
        self.stats["queue_size"] = 0
        self.logger.info("🗑️ TTS 큐 비움")
    
    def get_available_voices(self) -> List[Dict[str, str]]:
        """사용 가능한 음성 목록"""
        try:
            if not self.tts_engine:
                return []
            
            voices = self.tts_engine.getProperty('voices')
            if not voices:
                return []
            
            voice_list = []
            for voice in voices:
                voice_list.append({
                    'id': voice.id,
                    'name': voice.name,
                    'languages': getattr(voice, 'languages', [])
                })
            
            return voice_list
            
        except Exception as e:
            self.logger.error(f"음성 목록 조회 실패: {e}")
            return []
    
    def _on_utterance_start(self, name):
        """TTS 발화 시작 이벤트"""
        self.logger.debug("🎤 TTS 발화 시작")
    
    def _on_utterance_end(self, name, completed):
        """TTS 발화 완료 이벤트"""
        self.logger.debug("✅ TTS 발화 완료")
    
    def _update_speech_stats(self, success: bool, speech_time: float):
        """음성 통계 업데이트"""
        if success:
            self.stats["successful_speeches"] += 1
            # 평균 음성 시간 계산
            total_successful = self.stats["successful_speeches"]
            current_avg = self.stats["avg_speech_time"]
            self.stats["avg_speech_time"] = (
                (current_avg * (total_successful - 1) + speech_time) / total_successful
            )
        else:
            self.stats["failed_speeches"] += 1
    
    def get_stats(self) -> Dict[str, Any]:
        """통계 정보 반환"""
        total = self.stats["total_messages"]
        success_rate = (self.stats["successful_speeches"] / total * 100) if total > 0 else 0
        
        return {
            **self.stats,
            "success_rate": success_rate,
            "current_state": self.state.value,
            "current_message": self.current_message
        }

def main():
    """테스트용 메인 함수"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    # TTS 플레이어 생성
    config = TTSConfig(rate=150, volume=0.8)
    player = TTSResponsePlayer(config)
    
    # 테스트 콜백
    def on_start(text):
        print(f"🔊 음성 시작: {text}")
    
    def on_end(text):
        print(f"✅ 음성 완료: {text}")
    
    player.set_callbacks(on_speech_start=on_start, on_speech_end=on_end)
    
    print("🔊 TTS 응답 플레이어 테스트")
    print("사용 가능한 음성:", len(player.get_available_voices()))
    
    try:
        # 큐 처리 시작
        player.start_queue_processing()
        
        # 테스트 메시지들
        test_messages = [
            ("안녕하세요, 라즈베리파이입니다.", 1),
            ("AI 서버 연결이 성공했습니다.", 2),
            ("음성 인식이 완료되었습니다.", 3)
        ]
        
        for text, priority in test_messages:
            player.speak_text(text, priority)
            time.sleep(0.5)
        
        # 즉시 출력 테스트
        time.sleep(2)
        player.speak_immediately("긴급 메시지입니다!")
        
        # 큐 처리 대기
        time.sleep(10)
        
    except KeyboardInterrupt:
        print("\n프로그램 종료")
    finally:
        player.stop_queue_processing()
        print("📊 통계:", player.get_stats())

if __name__ == "__main__":
    main()