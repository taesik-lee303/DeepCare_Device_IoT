#!/usr/bin/env python3
"""
오디오(스피커/마이크) 데이터 프로듀서
라즈베리파이5의 마이크 입력을 처리하고 스피커 출력을 제어
"""

import time
import pyaudio
import numpy as np
import logging
import threading
import uuid
import wave
import io
from typing import Optional, Dict, Any, List
from kafka import KafkaProducer
from kafka_config import (
    KafkaTopics, KAFKA_PRODUCER_CONFIG, KafkaMessage, 
    EventPriority, DeviceType, get_device_config
)

class AudioProducer:
    def __init__(self, device_id_prefix: str = "audio"):
        """
        오디오 프로듀서 초기화
        
        Args:
            device_id_prefix: 장치 ID 접두사
        """
        self.mic_device_id = f"{device_id_prefix}_microphone_001"
        self.speaker_device_id = f"{device_id_prefix}_speaker_001"
        
        # 설정
        self.mic_config = get_device_config("microphone_001")
        self.speaker_config = get_device_config("speaker_001")
        
        # 로깅 설정
        self.logger = logging.getLogger("AudioProducer")
        
        # 카프카 프로듀서
        self.producer = KafkaProducer(**KAFKA_PRODUCER_CONFIG)
        
        # 오디오 설정
        self.audio_format = pyaudio.paInt16
        self.channels = 1
        self.sample_rate = 44100
        self.chunk_size = 1024
        
        # PyAudio 객체
        self.audio = None
        self.mic_stream = None
        self.speaker_stream = None
        
        # 제어 플래그
        self.is_recording = False
        self.is_playing = False
        self.recording_thread = None
        
        # 음성 분석 설정
        self.noise_threshold = 500    # 소음 임계값
        self.voice_threshold = 1000   # 음성 감지 임계값
        self.silence_duration = 2.0   # 침묵 지속시간 (초)
        
        # 통계
        self.stats = {
            "audio_chunks_processed": 0,
            "voice_events_detected": 0,
            "noise_events_detected": 0,
            "commands_sent": 0,
            "alerts_sent": 0,
            "errors": 0,
            "start_time": time.time()
        }
        
        # 상태 추적
        self.last_voice_time = 0
        self.last_noise_alert = 0
        self.alert_cooldown = 10  # 10초 쿨다운
        
        # 음성 명령 패턴 (간단한 키워드 기반)
        self.voice_commands = {
            "emergency": ["help", "emergency", "위험", "도와"],
            "control": ["turn on", "turn off", "켜", "꺼"],
            "status": ["status", "check", "상태", "확인"]
        }
    
    def initialize_audio(self) -> bool:
        """오디오 시스템 초기화"""
        try:
            self.audio = pyaudio.PyAudio()
            
            # 마이크 스트림 초기화
            self.mic_stream = self.audio.open(
                format=self.audio_format,
                channels=self.channels,
                rate=self.sample_rate,
                input=True,
                frames_per_buffer=self.chunk_size
            )
            
            # 스피커 스트림 초기화
            self.speaker_stream = self.audio.open(
                format=self.audio_format,
                channels=self.channels,
                rate=self.sample_rate,
                output=True,
                frames_per_buffer=self.chunk_size
            )
            
            self.logger.info("✅ 오디오 시스템 초기화 완료")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 오디오 초기화 실패: {e}")
            return False
    
    def calculate_audio_level(self, audio_data: bytes) -> float:
        """오디오 레벨 계산 (RMS)"""
        try:
            # 바이트를 numpy 배열로 변환
            audio_array = np.frombuffer(audio_data, dtype=np.int16)
            
            # RMS 계산
            rms = np.sqrt(np.mean(audio_array.astype(np.float32) ** 2))
            return float(rms)
            
        except Exception as e:
            self.logger.error(f"❌ 오디오 레벨 계산 실패: {e}")
            return 0.0
    
    def detect_voice_activity(self, audio_level: float, audio_data: bytes) -> Dict[str, Any]:
        """음성 활동 감지"""
        current_time = time.time()
        
        activity_data = {
            "audio_level": audio_level,
            "timestamp": current_time,
            "activity_type": "silence"
        }
        
        # 음성 감지
        if audio_level > self.voice_threshold:
            activity_data["activity_type"] = "voice"
            self.last_voice_time = current_time
            self.stats["voice_events_detected"] += 1
            
        # 소음 감지
        elif audio_level > self.noise_threshold:
            activity_data["activity_type"] = "noise"
            self.stats["noise_events_detected"] += 1
            
        # 침묵 감지
        elif current_time - self.last_voice_time > self.silence_duration:
            activity_data["activity_type"] = "silence"
            activity_data["silence_duration"] = current_time - self.last_voice_time
        
        return activity_data
    
    def analyze_for_commands(self, audio_data: bytes, audio_level: float) -> Optional[Dict[str, Any]]:
        """간단한 음성 명령 감지 (볼륨 기반)"""
        if audio_level < self.voice_threshold:
            return None
        
        # 실제로는 음성인식 라이브러리를 사용해야 하지만,
        # 여기서는 오디오 패턴으로 시뮬레이션
        command_data = {
            "audio_level": audio_level,
            "duration": len(audio_data) / (self.sample_rate * 2),  # 초 단위
            "timestamp": time.time()
        }
        
        # 볼륨 레벨에 따른 명령 추정
        if audio_level > 3000:
            command_data["command_type"] = "emergency"
            command_data["confidence"] = 0.8
        elif audio_level > 2000:
            command_data["command_type"] = "control"
            command_data["confidence"] = 0.6
        elif audio_level > 1500:
            command_data["command_type"] = "status"
            command_data["confidence"] = 0.4
        else:
            return None
        
        return command_data
    
    def send_audio_input(self, audio_data: bytes, activity_data: Dict[str, Any]) -> bool:
        """마이크 입력 데이터를 카프카로 전송"""
        try:
            # 오디오 데이터를 base64로 인코딩하여 전송 (실제로는 압축된 형태 사용)
            import base64
            audio_base64 = base64.b64encode(audio_data[:100]).decode('utf-8')  # 샘플만
            
            data = {
                "audio_sample": audio_base64,
                "audio_level": activity_data["audio_level"],
                "activity_type": activity_data["activity_type"],
                "sample_rate": self.sample_rate,
                "channels": self.channels,
                "chunk_size": len(audio_data),
                **activity_data
            }
            
            message = KafkaMessage(
                device_id=self.mic_device_id,
                device_type=DeviceType.MICROPHONE.value,
                timestamp=time.time(),
                data=data,
                priority=EventPriority.LOW if activity_data["activity_type"] == "silence" else EventPriority.MEDIUM,
                message_id=str(uuid.uuid4())
            )
            
            self.producer.send(
                KafkaTopics.AUDIO_INPUT,
                key=self.mic_device_id,
                value=message.to_dict()
            )
            
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 오디오 입력 전송 실패: {e}")
            self.stats["errors"] += 1
            return False
    
    def send_voice_command(self, command_data: Dict[str, Any]) -> bool:
        """음성 명령을 카프카로 전송"""
        try:
            message = KafkaMessage(
                device_id=self.mic_device_id,
                device_type=DeviceType.MICROPHONE.value,
                timestamp=time.time(),
                data=command_data,
                priority=EventPriority.HIGH if command_data["command_type"] == "emergency" else EventPriority.MEDIUM,
                message_id=str(uuid.uuid4())
            )
            
            self.producer.send(
                KafkaTopics.AUDIO_COMMANDS,
                key=self.mic_device_id,
                value=message.to_dict()
            )
            
            self.stats["commands_sent"] += 1
            self.logger.info(f"🎤 음성 명령 감지: {command_data['command_type']} (신뢰도: {command_data['confidence']})")
            
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 음성 명령 전송 실패: {e}")
            self.stats["errors"] += 1
            return False
    
    def send_audio_alert(self, alert_type: str, data: Dict[str, Any]) -> bool:
        """오디오 알림 전송"""
        try:
            current_time = time.time()
            
            # 쿨다운 체크
            if current_time - self.last_noise_alert < self.alert_cooldown:
                return False
            
            alert_data = {
                "alert_type": alert_type,
                "timestamp": current_time,
                **data
            }
            
            message = KafkaMessage(
                device_id=self.mic_device_id,
                device_type=DeviceType.MICROPHONE.value,
                timestamp=current_time,
                data=alert_data,
                priority=EventPriority.HIGH,
                message_id=str(uuid.uuid4())
            )
            
            self.producer.send(
                KafkaTopics.AUDIO_ALERTS,
                key=self.mic_device_id,
                value=message.to_dict()
            )
            
            self.last_noise_alert = current_time
            self.stats["alerts_sent"] += 1
            
            self.logger.warning(f"🔊 오디오 알림: {alert_type}")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 오디오 알림 전송 실패: {e}")
            self.stats["errors"] += 1
            return False
    
    def record_and_process(self):
        """오디오 녹음 및 처리 스레드"""
        self.logger.info("🎤 오디오 녹음 시작")
        
        while self.is_recording:
            try:
                # 오디오 청크 읽기
                audio_data = self.mic_stream.read(self.chunk_size, exception_on_overflow=False)
                self.stats["audio_chunks_processed"] += 1
                
                # 오디오 레벨 계산
                audio_level = self.calculate_audio_level(audio_data)
                
                # 음성 활동 감지
                activity_data = self.detect_voice_activity(audio_level, audio_data)
                
                # 오디오 입력 전송 (활동이 있는 경우만)
                if activity_data["activity_type"] != "silence":
                    self.send_audio_input(audio_data, activity_data)
                
                # 음성 명령 분석
                command_data = self.analyze_for_commands(audio_data, audio_level)
                if command_data:
                    self.send_voice_command(command_data)
                
                # 고음량 알림
                if audio_level > 4000:  # 매우 높은 소음
                    self.send_audio_alert("high_noise", {
                        "audio_level": audio_level,
                        "threshold": 4000
                    })
                
                # 샘플링 레이트 조절
                if self.mic_config and self.mic_config.sampling_rate > 0:
                    time.sleep(1.0 / self.mic_config.sampling_rate)
                
            except Exception as e:
                self.logger.error(f"❌ 오디오 처리 오류: {e}")
                self.stats["errors"] += 1
                time.sleep(0.1)
    
    def play_audio_feedback(self, message: str = "Alert"):
        """간단한 오디오 피드백 재생 (비프음)"""
        try:
            # 간단한 비프음 생성 (1000Hz, 0.5초)
            duration = 0.5
            frequency = 1000
            sample_rate = 44100
            
            t = np.linspace(0, duration, int(sample_rate * duration), False)
            wave_data = np.sin(frequency * 2 * np.pi * t) * 0.3
            audio_data = (wave_data * 32767).astype(np.int16).tobytes()
            
            # 스피커로 재생
            self.speaker_stream.write(audio_data)
            
            self.logger.info(f"🔊 오디오 피드백 재생: {message}")
            
        except Exception as e:
            self.logger.error(f"❌ 오디오 재생 실패: {e}")
    
    def start_recording(self) -> bool:
        """오디오 녹음 시작"""
        if self.is_recording:
            self.logger.warning("⚠️ 이미 녹음 중입니다")
            return False
        
        if not self.initialize_audio():
            return False
        
        self.is_recording = True
        self.recording_thread = threading.Thread(target=self.record_and_process)
        self.recording_thread.daemon = True
        self.recording_thread.start()
        
        self.logger.info(f"🚀 오디오 프로듀서 시작됨")
        return True
    
    def stop_recording(self):
        """오디오 녹음 중지"""
        self.logger.info("🛑 오디오 프로듀서 중지 중...")
        
        self.is_recording = False
        
        if self.recording_thread:
            self.recording_thread.join(timeout=5)
        
        if self.mic_stream:
            self.mic_stream.stop_stream()
            self.mic_stream.close()
        
        if self.speaker_stream:
            self.speaker_stream.stop_stream()
            self.speaker_stream.close()
        
        if self.audio:
            self.audio.terminate()
        
        if self.producer:
            self.producer.close()
        
        self.print_stats()
        self.logger.info("✅ 오디오 프로듀서 중지됨")
    
    def print_stats(self):
        """통계 정보 출력"""
        runtime = time.time() - self.stats["start_time"]
        
        self.logger.info(f"📊 오디오 통계:")
        self.logger.info(f"  실행시간: {runtime:.1f}초")
        self.logger.info(f"  처리된 오디오 청크: {self.stats['audio_chunks_processed']}")
        self.logger.info(f"  음성 이벤트: {self.stats['voice_events_detected']}")
        self.logger.info(f"  소음 이벤트: {self.stats['noise_events_detected']}")
        self.logger.info(f"  명령 전송: {self.stats['commands_sent']}")
        self.logger.info(f"  알림 전송: {self.stats['alerts_sent']}")
        self.logger.info(f"  오류 발생: {self.stats['errors']}")

def main():
    """메인 실행 함수"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    # 오디오 프로듀서 생성 및 시작
    producer = AudioProducer()
    
    try:
        if producer.start_recording():
            print("오디오 프로듀서가 시작되었습니다.")
            print("마이크에 대고 말하거나 소음을 만들어보세요.")
            print("Ctrl+C로 중지하세요.")
            
            # 주기적 상태 출력
            while producer.is_recording:
                time.sleep(30)  # 30초마다
                producer.print_stats()
        else:
            print("오디오 프로듀서 시작 실패")
            
    except KeyboardInterrupt:
        print("\n사용자에 의해 중단됨")
    finally:
        producer.stop_recording()

if __name__ == "__main__":
    main()