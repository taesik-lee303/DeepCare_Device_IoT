#!/usr/bin/env python3
"""
최적화된 색채 치료 전송 시스템
biometric_color_therapy.py의 완성된 추천 데이터를 단순 전송하는 경량 시스템

Author: Enhanced Thermal rPPG System
Date: January 2025
"""

import json
import time
import logging
from typing import Optional
from dataclasses import asdict

# MQTT 라이브러리
try:
    import paho.mqtt.client as mqtt
    MQTT_AVAILABLE = True
except ImportError:
    print("⚠️ MQTT 라이브러리 설치 필요: pip install paho-mqtt")
    MQTT_AVAILABLE = False

# 생체지표 색채 치료 시스템 임포트
from biometric_color_therapy import ColorRecommendation, BiometricColorTherapySystem

# 로깅 설정
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class OptimizedColorSender:
    
    def __init__(self, broker_host: str = "localhost", broker_port: int = 1883):
        """
        최적화된 전송 시스템 초기화
        
        Args:
            broker_host: MQTT 브로커 주소
            broker_port: MQTT 브로커 포트
        """
        self.broker_host = broker_host
        self.broker_port = broker_port
        
        # MQTT 토픽 - 단순화
        self.topic_color = "pico/color"
        self.topic_status = "pico/status"
        
        # MQTT 클라이언트
        self.mqtt_client = None
        self.connected = False
        
        # 상태 추적 - 최소화
        self.pico_online = False
        self.last_send_time = 0
        
        # 초기화
        self._initialize_mqtt()
    
    def _initialize_mqtt(self) -> bool:
        """MQTT 클라이언트 초기화"""
        if not MQTT_AVAILABLE:
            logger.error("MQTT 라이브러리 없음")
            return False
        
        try:
            self.mqtt_client = mqtt.Client("raspi5_color_therapy")
            
            # 콜백 설정 - 최소한만
            self.mqtt_client.on_connect = self._on_connect
            self.mqtt_client.on_message = self._on_message
            
            # 연결
            self.mqtt_client.connect(self.broker_host, self.broker_port, 60)
            self.mqtt_client.loop_start()
            
            logger.info(f"✅ MQTT 초기화 완료: {self.broker_host}:{self.broker_port}")
            return True
            
        except Exception as e:
            logger.error(f"❌ MQTT 초기화 실패: {e}")
            return False
    
    def _on_connect(self, client, userdata, flags, rc):
        """MQTT 연결 콜백"""
        if rc == 0:
            self.connected = True
            client.subscribe(self.topic_status)  # 상태만 구독
            logger.info("✅ MQTT 연결 성공")
        else:
            self.connected = False
            logger.error(f"❌ MQTT 연결 실패: {rc}")
    
    def _on_message(self, client, userdata, msg):
        """MQTT 메시지 수신 - Pico 온라인 상태만 추적"""
        try:
            if msg.topic == self.topic_status:
                payload = json.loads(msg.payload.decode('utf-8'))
                status = payload.get("status", "unknown")
                
                if status == "online":
                    self.pico_online = True
                elif status == "offline":
                    self.pico_online = False
                    
        except Exception as e:
            logger.warning(f"메시지 처리 오류: {e}")
    
    def send_color_therapy(self, recommendation: ColorRecommendation) -> bool:
        """
        색채 치료 추천 데이터 전송 - 핵심 기능
        
        Args:
            recommendation: biometric_color_therapy.py에서 생성된 완성된 추천
            
        Returns:
            bool: 전송 성공 여부
        """
        if not self.connected:
            logger.error("MQTT 연결 안됨")
            return False
        
        try:
            # 단순한 데이터 구조 - Pico에서 바로 사용 가능
            color_data = {
                # 주색상 RGB
                "r": recommendation.primary_color[0],
                "g": recommendation.primary_color[1],
                "b": recommendation.primary_color[2],
                
                # 기본 설정
                "intensity": recommendation.intensity,
                "duration": recommendation.duration,
                
                # 치료 모드 - 간단한 문자열
                "therapy_mode": self._convert_mode(recommendation.therapy_mode.value),
                
                # 메타데이터
                "timestamp": time.time(),
                "confidence": recommendation.confidence
            }
            
            # MQTT 전송
            result = self.mqtt_client.publish(
                self.topic_color,
                json.dumps(color_data),
                qos=1  # 최소 한 번 전달 보장
            )
            
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                self.last_send_time = time.time()
                logger.info(f"📤 색채 치료 전송: RGB({color_data['r']},{color_data['g']},{color_data['b']}) "
                          f"강도:{color_data['intensity']:.2f} 모드:{color_data['therapy_mode']}")
                return True
            else:
                logger.error(f"❌ 전송 실패: {result.rc}")
                return False
                
        except Exception as e:
            logger.error(f"❌ 전송 오류: {e}")
            return False
    
    def _convert_mode(self, therapy_mode: str) -> str:
        """치료 모드를 Pico에서 사용할 단순 모드로 변환"""
        mode_mapping = {
            "relaxation": "breathing",    # 이완 -> 호흡 효과
            "energizing": "pulse",        # 활력 -> 펄스 효과  
            "healing": "static",          # 치유 -> 정적 색상
            "balancing": "breathing",     # 균형 -> 호흡 효과
            "alertness": "pulse"          # 각성 -> 펄스 효과
        }
        return mode_mapping.get(therapy_mode, "static")
    
    def send_simple_rgb(self, r: int, g: int, b: int, 
                       intensity: float = 1.0, duration: int = 60) -> bool:
        """
        간단한 RGB 색상 전송 (테스트용)
        
        Args:
            r, g, b: RGB 색상값 (0-255)
            intensity: 밝기 (0.0-1.0)
            duration: 지속시간 (초)
        """
        if not self.connected:
            return False
        
        simple_data = {
            "r": r, "g": g, "b": b,
            "intensity": intensity,
            "duration": duration,
            "therapy_mode": "static",
            "timestamp": time.time()
        }
        
        try:
            result = self.mqtt_client.publish(self.topic_color, json.dumps(simple_data), qos=1)
            return result.rc == mqtt.MQTT_ERR_SUCCESS
        except:
            return False
    
    def turn_off(self) -> bool:
        """LED 끄기"""
        return self.send_simple_rgb(0, 0, 0, 0, 1)
    
    def is_pico_online(self) -> bool:
        """Pico 온라인 상태 확인"""
        return self.pico_online
    
    def wait_for_pico(self, timeout: int = 10) -> bool:
        """Pico 온라인 대기"""
        logger.info(f"⏳ Pico 온라인 대기 중... ({timeout}초)")
        
        start_time = time.time()
        while (time.time() - start_time) < timeout:
            if self.is_pico_online():
                logger.info("✅ Pico 온라인")
                return True
            time.sleep(0.5)
        
        logger.warning("⏰ Pico 온라인 대기 시간 초과")
        return False
    
    def get_status(self) -> dict:
        """시스템 상태 반환"""
        return {
            "mqtt_connected": self.connected,
            "pico_online": self.pico_online,
            "last_send": self.last_send_time,
            "broker": f"{self.broker_host}:{self.broker_port}"
        }
    
    def close(self):
        """연결 해제"""
        if self.mqtt_client:
            self.mqtt_client.loop_stop()
            self.mqtt_client.disconnect()
        logger.info("연결 해제 완료")

# 통합 시스템 클래스
class IntegratedColorTherapySystem:
    """생체지표 측정부터 색채 치료까지 통합 시스템"""
    
    def __init__(self, broker_host: str = "localhost"):
        """통합 시스템 초기화"""
        # 생체지표 색채 치료 시스템
        self.therapy_system = BiometricColorTherapySystem()
        
        # 최적화된 전송 시스템
        self.color_sender = OptimizedColorSender(broker_host)
        
        logger.info("🎨 통합 색채 치료 시스템 초기화 완료")
    
    def process_biometric_data(self, biometric_data) -> bool:
        """
        생체지표 데이터를 받아서 색채 치료까지 완전 자동 처리
        
        Args:
            biometric_data: BiometricData 객체 (thermal_rppg_enhanced.py에서 받음)
            
        Returns:
            bool: 처리 성공 여부
        """
        try:
            # 1. 생체지표 기반 색채 치료 추천
            recommendation = self.therapy_system.recommend_color_therapy(biometric_data)
            
            # 2. 추천 결과 로깅
            logger.info(f"🧠 생체지표 분석 완료:")
            logger.info(f"   심박수: {biometric_data.heart_rate:.1f} BPM")
            logger.info(f"   스트레스: {biometric_data.stress_score:.2f}")
            logger.info(f"   추천 치료: {recommendation.therapy_mode.value}")
            logger.info(f"   추천 색상: RGB{recommendation.primary_color}")
            logger.info(f"   신뢰도: {recommendation.confidence:.2f}")
            
            # 3. 최적화된 전송
            success = self.color_sender.send_color_therapy(recommendation)
            
            if success:
                # 4. 세션 기록
                self.therapy_system.log_therapy_session(biometric_data, recommendation)
                logger.info("✅ 색채 치료 전송 완료")
            else:
                logger.error("❌ 색채 치료 전송 실패")
            
            return success
            
        except Exception as e:
            logger.error(f"❌ 통합 처리 오류: {e}")
            return False
    
    def get_system_status(self) -> dict:
        """전체 시스템 상태"""
        sender_status = self.color_sender.get_status()
        therapy_history = len(self.therapy_system.therapy_history)
        
        return {
            **sender_status,
            "therapy_sessions": therapy_history,
            "system_ready": sender_status["mqtt_connected"] and sender_status["pico_online"]
        }
    
    def close(self):
        """시스템 종료"""
        self.color_sender.close()
        logger.info("통합 시스템 종료")

def main():
    """테스트 및 데모"""
    print("=== 최적화된 색채 치료 전송 시스템 ===\n")
    
    # 통합 시스템 초기화
    integrated_system = IntegratedColorTherapySystem("localhost")
    
    try:
        # Pico 온라인 대기
        if not integrated_system.color_sender.wait_for_pico(15):
            print("❌ Pico WH 오프라인. 연결을 확인하세요.")
            return
        
        # 시스템 상태 출력
        status = integrated_system.get_system_status()
        print(f"📊 시스템 상태:")
        for key, value in status.items():
            print(f"   {key}: {value}")
        print()
        
        # 테스트 데이터로 색채 치료 실행
        from biometric_color_therapy import BiometricData
        
        test_scenarios = [
            {
                "name": "스트레스 상황",
                "data": BiometricData(
                    heart_rate=95.0, hrv_rmssd=25.0, body_temperature=37.2,
                    signal_quality=0.9, stress_score=0.8, measurement_confidence=0.9
                )
            },
            {
                "name": "이완 상황", 
                "data": BiometricData(
                    heart_rate=65.0, hrv_rmssd=45.0, body_temperature=36.8,
                    signal_quality=0.95, stress_score=0.3, measurement_confidence=0.95
                )
            },
            {
                "name": "활력 부족",
                "data": BiometricData(
                    heart_rate=55.0, hrv_rmssd=35.0, body_temperature=36.5,
                    signal_quality=0.85, stress_score=0.4, measurement_confidence=0.85
                )
            }
        ]
        
        for scenario in test_scenarios:
            print(f"🧪 테스트: {scenario['name']}")
            success = integrated_system.process_biometric_data(scenario['data'])
            print(f"   결과: {'✅ 성공' if success else '❌ 실패'}")
            print()
            time.sleep(3)  # 다음 테스트까지 대기
        
        # LED 끄기
        print("💡 LED 끄기")
        integrated_system.color_sender.turn_off()
        
        print("\n✅ 테스트 완료!")
        
    except KeyboardInterrupt:
        print("\n프로그램 중단")
    except Exception as e:
        print(f"❌ 오류: {e}")
    finally:
        integrated_system.close()

if __name__ == "__main__":
    main()