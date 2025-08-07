#!/usr/bin/env python3
"""
TTS/STT 전용 오디오 관리자
pico_uart 신호에 따라 TTS/STT을 실행하는 단순화된 시스템
"""

import time
import logging
import threading
import json
from typing import Optional, Dict, Any
from kafka import KafkaConsumer, KafkaProducer
from kafka_config import KafkaTopics, KAFKA_CONSUMER_CONFIG, KAFKA_PRODUCER_CONFIG

try:
    import pyttsx3  # TTS
    import speech_recognition as sr  # STT
    import pyaudio
    TTS_AVAILABLE = True
    STT_AVAILABLE = True
except ImportError as e:
    print(f"⚠️ TTS/STT 라이브러리 설치 필요: pip install pyttsx3 SpeechRecognition pyaudio")
    TTS_AVAILABLE = False
    STT_AVAILABLE = False

class TTSSTTManager:
    def __init__(self):
        """TTS/STT 매니저 초기화"""
        self.logger = logging.getLogger("TTSSTTManager")
        
        # TTS 엔진 초기화
        self.tts_engine = None
        if TTS_AVAILABLE:
            try:
                self.tts_engine = pyttsx3.init()
                self.tts_engine.setProperty('rate', 150)  # 말하기 속도
                self.tts_engine.setProperty('volume', 0.8)  # 볼륨
            except Exception as e:
                self.logger.error(f"TTS 엔진 초기화 실패: {e}")
        
        # STT 인식기 초기화
        self.stt_recognizer = None
        self.microphone = None
        if STT_AVAILABLE:
            try:
                self.stt_recognizer = sr.Recognizer()
                self.microphone = sr.Microphone()
                # 주변 소음 조정
                with self.microphone as source:
                    self.stt_recognizer.adjust_for_ambient_noise(source)
            except Exception as e:
                self.logger.error(f"STT 초기화 실패: {e}")
        
        # 카프카 설정
        consumer_config = KAFKA_CONSUMER_CONFIG.copy()
        consumer_config['group_id'] = 'tts-stt-manager'
        
        self.consumer = KafkaConsumer(
            KafkaTopics.AUDIO_COMMANDS,
            **consumer_config
        )
        
        self.producer = KafkaProducer(**KAFKA_PRODUCER_CONFIG)
        
        # 실행 제어
        self.is_running = False
        self.processing_thread = None
        
        # 통계
        self.stats = {
            "tts_requests": 0,
            "stt_requests": 0,
            "successful_recognition": 0,
            "errors": 0
        }
        
        self.logger.info("TTS/STT 매니저 초기화 완료")
    
    def speak_text(self, text: str) -> bool:
        """텍스트를 음성으로 출력 (TTS)"""
        try:
            if not self.tts_engine:
                self.logger.error("TTS 엔진이 초기화되지 않음")
                return False
            
            self.logger.info(f"🔊 TTS 출력: {text}")
            self.tts_engine.say(text)
            self.tts_engine.runAndWait()
            
            self.stats["tts_requests"] += 1
            return True
            
        except Exception as e:
            self.logger.error(f"❌ TTS 실행 실패: {e}")
            self.stats["errors"] += 1
            return False
    
    def listen_for_speech(self, timeout: int = 5) -> Optional[str]:
        """음성을 텍스트로 변환 (STT)"""
        try:
            if not self.stt_recognizer or not self.microphone:
                self.logger.error("STT가 초기화되지 않음")
                return None
            
            self.logger.info(f"🎤 음성 인식 시작 (제한시간: {timeout}초)")
            
            with self.microphone as source:
                # 음성 캡처
                audio = self.stt_recognizer.listen(source, timeout=timeout, phrase_time_limit=10)
            
            # 구글 STT 사용 (오프라인 대안도 가능)
            try:
                text = self.stt_recognizer.recognize_google(audio, language='ko-KR')
                self.logger.info(f"✅ 인식된 텍스트: {text}")
                self.stats["successful_recognition"] += 1
                return text
                
            except sr.UnknownValueError:
                self.logger.warning("⚠️ 음성을 인식할 수 없음")
                return None
                
            except sr.RequestError as e:
                self.logger.error(f"❌ STT 서비스 오류: {e}")
                return None
            
        except sr.WaitTimeoutError:
            self.logger.warning("⏰ 음성 입력 시간 초과")
            return None
            
        except Exception as e:
            self.logger.error(f"❌ STT 실행 실패: {e}")
            self.stats["errors"] += 1
            return None
        finally:
            self.stats["stt_requests"] += 1
    
    def execute_tts_stt_session(self, initial_message: str = "안녕하세요"):
        """TTS/STT 세션 실행"""
        try:
            self.logger.info("🚀 TTS/STT 세션 시작")
            
            # 1. TTS로 인사 메시지
            if not self.speak_text(initial_message):
                return
            
            # 2. STT로 사용자 응답 대기
            user_input = self.listen_for_speech(timeout=10)
            
            # 3. 결과 처리
            if user_input:
                # 인식된 텍스트를 카프카로 전송
                self.send_stt_result(user_input)
                
                # 간단한 응답
                response = self.generate_response(user_input)
                self.speak_text(response)
            else:
                self.speak_text("음성을 인식하지 못했습니다.")
            
            self.logger.info("✅ TTS/STT 세션 완료")
            
        except Exception as e:
            self.logger.error(f"❌ TTS/STT 세션 실행 실패: {e}")
            self.stats["errors"] += 1
    
    def generate_response(self, user_input: str) -> str:
        """사용자 입력에 대한 간단한 응답 생성"""
        user_input_lower = user_input.lower()
        
        if "안녕" in user_input_lower or "hello" in user_input_lower:
            return "안녕하세요!"
        elif "상태" in user_input_lower or "status" in user_input_lower:
            return "시스템이 정상 작동 중입니다."
        elif "고마워" in user_input_lower or "감사" in user_input_lower:
            return "천만에요!"
        elif "종료" in user_input_lower or "끝" in user_input_lower:
            return "세션을 종료합니다."
        else:
            return f"{user_input}를 잘 들었습니다."
    
    def send_stt_result(self, text: str):
        """STT 결과를 카프카로 전송"""
        try:
            stt_result = {
                "action": "stt_result",
                "recognized_text": text,
                "timestamp": time.time(),
                "confidence": 0.8  # 임시값
            }
            
            self.producer.send(
                KafkaTopics.AUDIO_INPUT,
                value=stt_result
            )
            self.producer.flush()
            
            self.logger.info(f"📤 STT 결과 전송: {text}")
            
        except Exception as e:
            self.logger.error(f"❌ STT 결과 전송 실패: {e}")
    
    def process_commands(self):
        """카프카 명령 처리 루프"""
        self.logger.info("🎧 카프카 명령 수신 시작")
        
        try:
            for message in self.consumer:
                if not self.is_running:
                    break
                
                try:
                    command = message.value
                    if not command:
                        continue
                    
                    action = command.get("action", "")
                    
                    if action == "start_tts_stt":
                        # TTS/STT 세션 시작
                        initial_message = command.get("message", "센서가 활성화되었습니다")
                        
                        # 별도 스레드에서 실행 (블로킹 방지)
                        session_thread = threading.Thread(
                            target=self.execute_tts_stt_session,
                            args=(initial_message,)
                        )
                        session_thread.daemon = True
                        session_thread.start()
                    
                    elif action == "tts_only":
                        # TTS만 실행
                        text = command.get("text", "알림")
                        threading.Thread(target=self.speak_text, args=(text,)).start()
                    
                    elif action == "stt_only":
                        # STT만 실행
                        def stt_task():
                            result = self.listen_for_speech()
                            if result:
                                self.send_stt_result(result)
                        
                        threading.Thread(target=stt_task).start()
                    
                except Exception as e:
                    self.logger.error(f"❌ 명령 처리 실패: {e}")
                    self.stats["errors"] += 1
        
        except Exception as e:
            self.logger.error(f"❌ 명령 처리 루프 오류: {e}")
    
    def start(self) -> bool:
        """TTS/STT 매니저 시작"""
        if self.is_running:
            self.logger.warning("⚠️ 이미 실행 중입니다")
            return False
        
        if not TTS_AVAILABLE or not STT_AVAILABLE:
            self.logger.error("❌ TTS/STT 라이브러리가 설치되지 않음")
            return False
        
        self.is_running = True
        self.processing_thread = threading.Thread(target=self.process_commands)
        self.processing_thread.daemon = True
        self.processing_thread.start()
        
        self.logger.info("✅ TTS/STT 매니저 시작됨")
        return True
    
    def stop(self):
        """TTS/STT 매니저 중지"""
        self.logger.info("🛑 TTS/STT 매니저 중지 중...")
        
        self.is_running = False
        
        if self.processing_thread:
            self.processing_thread.join(timeout=5)
        
        if self.consumer:
            self.consumer.close()
        
        if self.producer:
            self.producer.close()
        
        if self.tts_engine:
            self.tts_engine.stop()
        
        self.print_stats()
        self.logger.info("✅ TTS/STT 매니저 중지됨")
    
    def print_stats(self):
        """통계 정보 출력"""
        self.logger.info(f"📊 TTS/STT 통계:")
        self.logger.info(f"  TTS 요청: {self.stats['tts_requests']}")
        self.logger.info(f"  STT 요청: {self.stats['stt_requests']}")
        self.logger.info(f"  성공적 인식: {self.stats['successful_recognition']}")
        self.logger.info(f"  오류 발생: {self.stats['errors']}")

def main():
    """메인 실행 함수"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    # TTS/STT 매니저 생성 및 시작
    manager = TTSSTTManager()
    
    try:
        if manager.start():
            print("TTS/STT 매니저가 시작되었습니다.")
            print("pico_uart에서 신호가 오면 자동으로 TTS/STT가 실행됩니다.")
            print("Ctrl+C로 중지하세요.")
            
            # 메인 루프
            while manager.is_running:
                time.sleep(1)
        else:
            print("TTS/STT 매니저 시작 실패")
            
    except KeyboardInterrupt:
        print("\n사용자에 의해 중단됨")
    finally:
        manager.stop()

if __name__ == "__main__":
    main()