#!/usr/bin/env python3
"""
STT 전용 음성 인식 모듈
사람의 음성을 텍스트로 변환하여 서버로 전송하는 시스템
"""

import time
import logging
import threading
import json
import wave
import pyaudio
from typing import Optional, Dict, Any, Callable
from dataclasses import dataclass
from enum import Enum

try:
    import speech_recognition as sr
    STT_AVAILABLE = True
except ImportError:
    print("⚠️ STT 라이브러리 설치 필요: pip install SpeechRecognition pyaudio")
    STT_AVAILABLE = False

class RecordingState(Enum):
    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    ERROR = "error"

@dataclass
class STTConfig:
    """STT 설정"""
    language: str = "ko-KR"  # 한국어
    timeout: int = 10  # 음성 입력 타임아웃
    phrase_time_limit: int = 15  # 최대 녹음 시간
    energy_threshold: int = 300  # 음성 감지 임계값
    dynamic_energy_threshold: bool = True  # 동적 임계값 조정
    pause_threshold: float = 0.8  # 침묵 감지 임계값

class STTVoiceRecorder:
    def __init__(self, config: STTConfig = None):
        """STT 음성 인식기 초기화"""
        self.logger = logging.getLogger("STTVoiceRecorder")
        self.config = config or STTConfig()
        
        # STT 인식기 초기화
        self.recognizer = None
        self.microphone = None
        self.state = RecordingState.IDLE
        
        # 오디오 설정
        self.audio_format = pyaudio.paInt16
        self.channels = 1
        self.rate = 16000
        self.chunk = 1024
        
        # 콜백 함수들
        self.on_text_recognized: Optional[Callable[[str, float], None]] = None
        self.on_recording_start: Optional[Callable[[], None]] = None
        self.on_recording_end: Optional[Callable[[], None]] = None
        self.on_error: Optional[Callable[[str], None]] = None
        
        # 통계
        self.stats = {
            "total_recordings": 0,
            "successful_recognitions": 0,
            "failed_recognitions": 0,
            "avg_confidence": 0.0
        }
        
        self.initialize_stt()
    
    def initialize_stt(self) -> bool:
        """STT 시스템 초기화"""
        try:
            if not STT_AVAILABLE:
                self.logger.error("STT 라이브러리가 설치되지 않음")
                return False
            
            # 음성 인식기 초기화
            self.recognizer = sr.Recognizer()
            
            # 마이크 초기화
            self.microphone = sr.Microphone()
            
            # 환경 소음 조정
            with self.microphone as source:
                self.logger.info("🎤 환경 소음 조정 중...")
                self.recognizer.adjust_for_ambient_noise(source, duration=2)
            
            # 음성 감지 임계값 설정
            self.recognizer.energy_threshold = self.config.energy_threshold
            self.recognizer.dynamic_energy_threshold = self.config.dynamic_energy_threshold
            self.recognizer.pause_threshold = self.config.pause_threshold
            
            self.logger.info("✅ STT 시스템 초기화 완료")
            self.logger.info(f"   언어: {self.config.language}")
            self.logger.info(f"   에너지 임계값: {self.recognizer.energy_threshold}")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ STT 초기화 실패: {e}")
            return False
    
    def set_callbacks(self, 
                     on_text_recognized: Callable[[str, float], None] = None,
                     on_recording_start: Callable[[], None] = None,
                     on_recording_end: Callable[[], None] = None,
                     on_error: Callable[[str], None] = None):
        """콜백 함수 설정"""
        if on_text_recognized:
            self.on_text_recognized = on_text_recognized
        if on_recording_start:
            self.on_recording_start = on_recording_start
        if on_recording_end:
            self.on_recording_end = on_recording_end
        if on_error:
            self.on_error = on_error
    
    def record_and_recognize(self, timeout: int = None) -> Optional[Dict[str, Any]]:
        """음성 녹음 및 텍스트 인식"""
        if not self.recognizer or not self.microphone:
            error_msg = "STT 시스템이 초기화되지 않음"
            self.logger.error(error_msg)
            if self.on_error:
                self.on_error(error_msg)
            return None
        
        timeout = timeout or self.config.timeout
        
        try:
            self.state = RecordingState.LISTENING
            self.stats["total_recordings"] += 1
            
            # 녹음 시작 콜백
            if self.on_recording_start:
                self.on_recording_start()
            
            self.logger.info(f"🎤 음성 녹음 시작 (타임아웃: {timeout}초)")
            
            with self.microphone as source:
                # 음성 데이터 캡처
                audio_data = self.recognizer.listen(
                    source, 
                    timeout=timeout,
                    phrase_time_limit=self.config.phrase_time_limit
                )
            
            # 녹음 종료 콜백
            if self.on_recording_end:
                self.on_recording_end()
            
            self.state = RecordingState.PROCESSING
            self.logger.info("🔄 음성 인식 처리 중...")
            
            # Google STT로 음성 인식
            start_time = time.time()
            recognized_text = self.recognizer.recognize_google(
                audio_data, 
                language=self.config.language
            )
            processing_time = time.time() - start_time
            
            # 신뢰도 계산 (실제로는 Google STT에서 제공하지 않으므로 추정)
            confidence = min(0.95, max(0.7, 1.0 - (processing_time / 10.0)))
            
            self.state = RecordingState.IDLE
            self.stats["successful_recognitions"] += 1
            self.stats["avg_confidence"] = (
                (self.stats["avg_confidence"] * (self.stats["successful_recognitions"] - 1) + confidence) / 
                self.stats["successful_recognitions"]
            )
            
            result = {
                "text": recognized_text,
                "confidence": confidence,
                "processing_time": processing_time,
                "timestamp": time.time()
            }
            
            self.logger.info(f"✅ 음성 인식 성공: '{recognized_text}' (신뢰도: {confidence:.2f})")
            
            # 인식 완료 콜백
            if self.on_text_recognized:
                self.on_text_recognized(recognized_text, confidence)
            
            return result
            
        except sr.WaitTimeoutError:
            error_msg = "음성 입력 시간 초과"
            self.logger.warning(f"⏰ {error_msg}")
            self.state = RecordingState.IDLE
            self.stats["failed_recognitions"] += 1
            if self.on_error:
                self.on_error(error_msg)
            return None
            
        except sr.UnknownValueError:
            error_msg = "음성을 인식할 수 없음"
            self.logger.warning(f"❓ {error_msg}")
            self.state = RecordingState.IDLE
            self.stats["failed_recognitions"] += 1
            if self.on_error:
                self.on_error(error_msg)
            return None
            
        except sr.RequestError as e:
            error_msg = f"STT 서비스 오류: {e}"
            self.logger.error(f"❌ {error_msg}")
            self.state = RecordingState.ERROR
            self.stats["failed_recognitions"] += 1
            if self.on_error:
                self.on_error(error_msg)
            return None
            
        except Exception as e:
            error_msg = f"음성 인식 실패: {e}"
            self.logger.error(f"❌ {error_msg}")
            self.state = RecordingState.ERROR
            self.stats["failed_recognitions"] += 1
            if self.on_error:
                self.on_error(error_msg)
            return None
    
    def record_and_recognize_async(self, timeout: int = None, callback: Callable[[Dict[str, Any]], None] = None):
        """비동기 음성 인식"""
        def async_task():
            result = self.record_and_recognize(timeout)
            if callback and result:
                callback(result)
        
        thread = threading.Thread(target=async_task)
        thread.daemon = True
        thread.start()
        return thread
    
    def save_audio_to_file(self, filename: str, duration: int = 5) -> bool:
        """음성을 파일로 저장 (디버깅용)"""
        try:
            audio = pyaudio.PyAudio()
            
            # 녹음 스트림 시작
            stream = audio.open(
                format=self.audio_format,
                channels=self.channels,
                rate=self.rate,
                input=True,
                frames_per_buffer=self.chunk
            )
            
            self.logger.info(f"🎙️ {duration}초간 오디오 파일 저장 중: {filename}")
            
            frames = []
            for _ in range(0, int(self.rate / self.chunk * duration)):
                data = stream.read(self.chunk)
                frames.append(data)
            
            # 스트림 정리
            stream.stop_stream()
            stream.close()
            audio.terminate()
            
            # WAV 파일로 저장
            with wave.open(filename, 'wb') as wf:
                wf.setnchannels(self.channels)
                wf.setsampwidth(audio.get_sample_size(self.audio_format))
                wf.setframerate(self.rate)
                wf.writeframes(b''.join(frames))
            
            self.logger.info(f"✅ 오디오 파일 저장 완료: {filename}")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 오디오 파일 저장 실패: {e}")
            return False
    
    def get_microphone_info(self) -> Dict[str, Any]:
        """마이크 정보 조회"""
        try:
            if not self.microphone:
                return {"error": "마이크가 초기화되지 않음"}
            
            # 사용 가능한 마이크 목록
            mic_list = sr.Microphone.list_microphone_names()
            
            return {
                "available_microphones": mic_list,
                "current_energy_threshold": self.recognizer.energy_threshold if self.recognizer else None,
                "dynamic_energy_threshold": self.recognizer.dynamic_energy_threshold if self.recognizer else None,
                "pause_threshold": self.recognizer.pause_threshold if self.recognizer else None
            }
            
        except Exception as e:
            return {"error": f"마이크 정보 조회 실패: {e}"}
    
    def get_stats(self) -> Dict[str, Any]:
        """통계 정보 반환"""
        total = self.stats["total_recordings"]
        success_rate = (self.stats["successful_recognitions"] / total * 100) if total > 0 else 0
        
        return {
            **self.stats,
            "success_rate": success_rate,
            "current_state": self.state.value
        }
    
    def reset_stats(self):
        """통계 초기화"""
        self.stats = {
            "total_recordings": 0,
            "successful_recognitions": 0,
            "failed_recognitions": 0,
            "avg_confidence": 0.0
        }
        self.logger.info("📊 통계 정보 초기화됨")

def main():
    """테스트용 메인 함수"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    # STT 인식기 생성
    config = STTConfig(timeout=5, phrase_time_limit=10)
    recorder = STTVoiceRecorder(config)
    
    # 테스트 콜백 함수들
    def on_text(text: str, confidence: float):
        print(f"📝 인식된 텍스트: {text} (신뢰도: {confidence:.2f})")
    
    def on_start():
        print("🔴 녹음 시작...")
    
    def on_end():
        print("⏸️ 녹음 종료")
    
    def on_error(error: str):
        print(f"❌ 오류: {error}")
    
    # 콜백 설정
    recorder.set_callbacks(
        on_text_recognized=on_text,
        on_recording_start=on_start,
        on_recording_end=on_end,
        on_error=on_error
    )
    
    print("🎤 STT 음성 인식기 테스트")
    print("마이크 정보:", recorder.get_microphone_info())
    print("\n음성을 말하세요 (5초 타임아웃)...")
    
    try:
        while True:
            result = recorder.record_and_recognize()
            if result:
                print(f"결과: {result}")
            
            print("\n다시 시도하려면 Enter, 종료하려면 'q'를 입력하세요:")
            user_input = input()
            if user_input.lower() == 'q':
                break
                
    except KeyboardInterrupt:
        print("\n프로그램 종료")
    
    print("📊 최종 통계:", recorder.get_stats())

if __name__ == "__main__":
    main()