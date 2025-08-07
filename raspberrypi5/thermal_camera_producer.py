#!/usr/bin/env python3
"""
열화상 카메라 데이터 프로듀서
라즈베리파이5에 연결된 열화상 카메라에서 데이터를 수집하여 카프카로 전송
"""

import time
import cv2
import numpy as np
import logging
import threading
import uuid
from typing import Optional, Dict, Any, Tuple
from kafka import KafkaProducer
from kafka_config import (
    KafkaTopics, KAFKA_PRODUCER_CONFIG, KafkaMessage, 
    EventPriority, DeviceType, get_device_config
)

class ThermalCameraProducer:
    def __init__(self, device_id: str = "thermal_camera_001", camera_index: int = 0):
        """
        열화상 카메라 프로듀서 초기화
        
        Args:
            device_id: 장치 식별자
            camera_index: 카메라 인덱스 (USB 카메라의 경우)
        """
        self.device_id = device_id
        self.camera_index = camera_index
        self.config = get_device_config(device_id)
        
        # 로깅 설정
        self.logger = logging.getLogger(f"ThermalCamera-{device_id}")
        
        # 카프카 프로듀서
        self.producer = KafkaProducer(**KAFKA_PRODUCER_CONFIG)
        
        # 카메라 객체
        self.camera = None
        self.is_running = False
        self.capture_thread = None
        
        # 온도 임계값 설정
        self.temp_thresholds = {
            "high_temp": 38.0,    # 고온 임계값 (°C)
            "low_temp": 35.0,     # 저온 임계값 (°C)
            "critical_temp": 40.0  # 위험 온도 (°C)
        }
        
        # 통계
        self.stats = {
            "frames_captured": 0,
            "messages_sent": 0,
            "alerts_sent": 0,
            "errors": 0,
            "start_time": time.time()
        }
        
        # 마지막 알림 시간 (중복 방지)
        self.last_alert_time = 0
        self.alert_cooldown = 30  # 30초 쿨다운
    
    def initialize_camera(self) -> bool:
        """카메라 초기화"""
        try:
            # OpenCV로 카메라 연결 시도
            self.camera = cv2.VideoCapture(self.camera_index)
            
            if not self.camera.isOpened():
                self.logger.error(f"카메라 {self.camera_index} 열기 실패")
                return False
            
            # 카메라 설정
            self.camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            self.camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            self.camera.set(cv2.CAP_PROP_FPS, 30)
            
            self.logger.info(f"✅ 열화상 카메라 초기화 완료: {self.device_id}")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 카메라 초기화 실패: {e}")
            return False
    
    def simulate_thermal_data(self, frame: np.ndarray) -> Dict[str, Any]:
        """
        일반 카메라 이미지를 열화상 데이터로 시뮬레이션
        실제 열화상 카메라가 없을 때 테스트용
        """
        # 그레이스케일 변환
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        
        # 온도 매핑 (픽셀 밝기를 온도로 변환)
        # 0-255 픽셀값을 20-45°C 온도 범위로 매핑
        temp_map = (gray.astype(np.float32) / 255.0) * 25.0 + 20.0
        
        # 통계 계산
        min_temp = float(np.min(temp_map))
        max_temp = float(np.max(temp_map))
        avg_temp = float(np.mean(temp_map))
        
        # 열점 탐지 (상위 5% 온도 영역)
        hot_threshold = np.percentile(temp_map, 95)
        hot_spots = np.where(temp_map > hot_threshold)
        hot_spot_count = len(hot_spots[0])
        
        return {
            "temperature_map": temp_map.tolist(),  # 2D 온도 배열
            "min_temperature": min_temp,
            "max_temperature": max_temp,
            "avg_temperature": avg_temp,
            "hot_spot_count": hot_spot_count,
            "hot_spot_threshold": float(hot_threshold),
            "frame_shape": temp_map.shape,
            "capture_time": time.time()
        }
    
    def detect_temperature_alerts(self, thermal_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """온도 이상 상황 감지"""
        max_temp = thermal_data["max_temperature"]
        avg_temp = thermal_data["avg_temperature"]
        hot_spots = thermal_data["hot_spot_count"]
        
        alert_data = None
        
        # 위험 온도 감지
        if max_temp > self.temp_thresholds["critical_temp"]:
            alert_data = {
                "alert_type": "critical_temperature",
                "max_temperature": max_temp,
                "threshold": self.temp_thresholds["critical_temp"],
                "hot_spots": hot_spots,
                "priority": EventPriority.CRITICAL
            }
        # 고온 감지
        elif max_temp > self.temp_thresholds["high_temp"]:
            alert_data = {
                "alert_type": "high_temperature",
                "max_temperature": max_temp,
                "avg_temperature": avg_temp,
                "threshold": self.temp_thresholds["high_temp"],
                "hot_spots": hot_spots,
                "priority": EventPriority.HIGH
            }
        # 다수 열점 감지
        elif hot_spots > 50:  # 50개 이상의 열점
            alert_data = {
                "alert_type": "multiple_hot_spots",
                "hot_spots": hot_spots,
                "max_temperature": max_temp,
                "priority": EventPriority.MEDIUM
            }
        
        return alert_data
    
    def send_thermal_data(self, thermal_data: Dict[str, Any]) -> bool:
        """열화상 데이터를 카프카로 전송"""
        try:
            message = KafkaMessage(
                device_id=self.device_id,
                device_type=DeviceType.THERMAL_CAMERA.value,
                timestamp=time.time(),
                data=thermal_data,
                priority=EventPriority.MEDIUM,
                message_id=str(uuid.uuid4())
            )
            
            # 원시 데이터 전송
            self.producer.send(
                KafkaTopics.THERMAL_CAMERA_RAW,
                key=self.device_id,
                value=message.to_dict()
            )
            
            self.stats["messages_sent"] += 1
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 열화상 데이터 전송 실패: {e}")
            self.stats["errors"] += 1
            return False
    
    def send_temperature_alert(self, alert_data: Dict[str, Any]) -> bool:
        """온도 알림을 카프카로 전송"""
        try:
            current_time = time.time()
            
            # 쿨다운 체크
            if current_time - self.last_alert_time < self.alert_cooldown:
                return False
            
            message = KafkaMessage(
                device_id=self.device_id,
                device_type=DeviceType.THERMAL_CAMERA.value,
                timestamp=current_time,
                data=alert_data,
                priority=alert_data.get("priority", EventPriority.MEDIUM),
                message_id=str(uuid.uuid4())
            )
            
            # 알림 전송
            self.producer.send(
                KafkaTopics.THERMAL_ALERTS,
                key=self.device_id,
                value=message.to_dict()
            )
            
            self.last_alert_time = current_time
            self.stats["alerts_sent"] += 1
            
            self.logger.warning(f"🌡️ 온도 알림 전송: {alert_data['alert_type']} - {alert_data.get('max_temperature', 'N/A')}°C")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 온도 알림 전송 실패: {e}")
            self.stats["errors"] += 1
            return False
    
    def capture_and_process(self):
        """카메라 캡처 및 처리 스레드"""
        self.logger.info("🎥 열화상 카메라 캡처 시작")
        
        while self.is_running:
            try:
                # 프레임 캡처
                ret, frame = self.camera.read()
                if not ret:
                    self.logger.warning("⚠️ 프레임 캡처 실패")
                    time.sleep(0.1)
                    continue
                
                self.stats["frames_captured"] += 1
                
                # 열화상 데이터 시뮬레이션
                thermal_data = self.simulate_thermal_data(frame)
                
                # 데이터 전송
                self.send_thermal_data(thermal_data)
                
                # 온도 알림 체크
                alert_data = self.detect_temperature_alerts(thermal_data)
                if alert_data:
                    self.send_temperature_alert(alert_data)
                
                # 샘플링 레이트에 따른 지연
                if self.config and self.config.sampling_rate > 0:
                    time.sleep(1.0 / self.config.sampling_rate)
                else:
                    time.sleep(0.5)  # 기본 2Hz
                
            except Exception as e:
                self.logger.error(f"❌ 캡처 처리 오류: {e}")
                self.stats["errors"] += 1
                time.sleep(1)
    
    def start(self) -> bool:
        """열화상 카메라 프로듀서 시작"""
        if self.is_running:
            self.logger.warning("⚠️ 이미 실행 중입니다")
            return False
        
        if not self.initialize_camera():
            return False
        
        self.is_running = True
        self.capture_thread = threading.Thread(target=self.capture_and_process)
        self.capture_thread.daemon = True
        self.capture_thread.start()
        
        self.logger.info(f"🚀 열화상 카메라 프로듀서 시작됨: {self.device_id}")
        return True
    
    def stop(self):
        """열화상 카메라 프로듀서 중지"""
        self.logger.info("🛑 열화상 카메라 프로듀서 중지 중...")
        
        self.is_running = False
        
        if self.capture_thread:
            self.capture_thread.join(timeout=5)
        
        if self.camera:
            self.camera.release()
        
        if self.producer:
            self.producer.close()
        
        self.print_stats()
        self.logger.info("✅ 열화상 카메라 프로듀서 중지됨")
    
    def print_stats(self):
        """통계 정보 출력"""
        runtime = time.time() - self.stats["start_time"]
        fps = self.stats["frames_captured"] / runtime if runtime > 0 else 0
        
        self.logger.info(f"📊 통계 정보:")
        self.logger.info(f"  실행시간: {runtime:.1f}초")
        self.logger.info(f"  캡처된 프레임: {self.stats['frames_captured']} ({fps:.1f} FPS)")
        self.logger.info(f"  전송된 메시지: {self.stats['messages_sent']}")
        self.logger.info(f"  알림 전송: {self.stats['alerts_sent']}")
        self.logger.info(f"  오류 발생: {self.stats['errors']}")

def main():
    """메인 실행 함수"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    # 열화상 카메라 프로듀서 생성 및 시작
    producer = ThermalCameraProducer()
    
    try:
        if producer.start():
            print("열화상 카메라 프로듀서가 시작되었습니다.")
            print("Ctrl+C로 중지하세요.")
            
            # 주기적 상태 출력
            while producer.is_running:
                time.sleep(30)  # 30초마다
                producer.print_stats()
        else:
            print("열화상 카메라 프로듀서 시작 실패")
            
    except KeyboardInterrupt:
        print("\n사용자에 의해 중단됨")
    finally:
        producer.stop()

if __name__ == "__main__":
    main()