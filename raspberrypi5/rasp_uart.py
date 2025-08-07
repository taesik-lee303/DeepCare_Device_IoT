#!/usr/bin/env python3
import serial
import json
import logging
import time
from kafka import KafkaProducer

# ——— 설정 ———
SERIAL_PORT = "/dev/ttyAMA0"    # 혹은 /dev/serial0
BAUDRATE    = 115200
KAFKA_TOPIC = "sensor-events"
KAFKA_SERVERS = ["localhost:9092"]

# 처리할 이벤트 타입 필터 (임계값 초과 이벤트 + 센서 데이터)
ALLOWED_EVENT_TYPES = {
    "noise_alert",      # 소음 임계값 초과
    "motion_alert",     # 움직임 감지
    "sensor_data",      # 정기 센서 데이터 (미세먼지, 온습도 포함)
}

# Kafka 토픽 설정
SENSOR_DATA_TOPIC = "sensor-data"      # 센서 데이터 전용 토픽
DISPLAY_DATA_TOPIC = "display-data"    # 디스플레이용 데이터 토픽

# 로깅 설정
logging.basicConfig(
    level=logging.INFO, 
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("rasp_uart.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class ThresholdEventProcessor:
    def __init__(self):
        # Kafka Producer 초기화
        self.producer = KafkaProducer(
            bootstrap_servers=KAFKA_SERVERS,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
            retries=5,
            retry_backoff_ms=100
        )
        
        # 직렬 포트 초기화
        self.serial_port = None
        self.connect_serial()
        
        # 통계
        self.stats = {
            "total_received": 0,
            "filtered_events": 0,
            "kafka_sent": 0,
            "errors": 0
        }
    
    def connect_serial(self):
        """직렬 포트 연결"""
        try:
            self.serial_port = serial.Serial(SERIAL_PORT, BAUDRATE, timeout=1)
            logger.info(f"✅ 직렬 포트 연결: {SERIAL_PORT} at {BAUDRATE}bps")
        except Exception as e:
            logger.error(f"❌ 직렬 포트 연결 실패: {e}")
            raise
    
    def is_threshold_event(self, event):
        """임계값 이벤트인지 확인"""
        event_type = event.get("type", "")
        return event_type in ALLOWED_EVENT_TYPES
    
    def process_noise_alert(self, event):
        """소음 알림 이벤트 처리"""
        value = event.get("value", 0)
        threshold = event.get("threshold", 0)
        exceeded_by = event.get("exceeded_by", 0)
        
        logger.warning(f"🔊 소음 임계값 초과: {value}% (임계값: {threshold}%, 초과분: +{exceeded_by}%)")
        
        # 카프카로 전송할 데이터 강화
        enhanced_event = {
            **event,
            "alert_level": "high" if exceeded_by > 20 else "medium",
            "device_location": "sensor_room",
            "processed_at": time.time()
        }
        return enhanced_event
    
    def process_motion_alert(self, event):
        """움직임 알림 이벤트 처리"""
        detection_time = event.get("detection_time", time.time())
        
        logger.warning(f"🚶 움직임 감지됨 (감지시간: {detection_time})")
        
        # 카프카로 전송할 데이터 강화
        enhanced_event = {
            **event,
            "alert_level": "medium",
            "device_location": "sensor_room",
            "processed_at": time.time()
        }
        return enhanced_event
    
    def process_sensor_data(self, event):
        """센서 데이터 이벤트 처리 (미세먼지, 온습도 포함)"""
        sensor_payload = event.get("value", {})
        
        # 센서 데이터 추출
        noise_level = sensor_payload.get("noise_level", 0)
        motion_detected = sensor_payload.get("motion_detected", False)
        air_quality = sensor_payload.get("air_quality", {})
        climate = sensor_payload.get("climate", {})
        
        logger.info(f"📊 센서 데이터 수신:")
        logger.info(f"  🔊 소음: {noise_level}%")
        logger.info(f"  🚶 움직임: {'감지' if motion_detected else '없음'}")
        
        # 미세먼지 데이터 처리
        if air_quality and air_quality.get("status") == "ok":
            pm2_5 = air_quality.get("pm2_5", 0)
            pm10 = air_quality.get("pm10", 0)
            pm1_0 = air_quality.get("pm1_0", 0)
            
            logger.info(f"  🌫️ PM1.0: {pm1_0} μg/m³")
            logger.info(f"  🌫️ PM2.5: {pm2_5} μg/m³")
            logger.info(f"  🌫️ PM10: {pm10} μg/m³")
            
            # 대기질 지수 계산 (PM2.5 기준)
            if pm2_5 <= 15:
                aqi_level = "좋음"
                aqi_color = "green"
            elif pm2_5 <= 35:
                aqi_level = "보통"
                aqi_color = "yellow"
            elif pm2_5 <= 75:
                aqi_level = "나쁨"
                aqi_color = "orange"
            else:
                aqi_level = "매우 나쁨"
                aqi_color = "red"
            
            air_quality["aqi_level"] = aqi_level
            air_quality["aqi_color"] = aqi_color
            
        else:
            logger.warning("  🌫️ 미세먼지: 데이터 없음")
        
        # 온습도 데이터 처리
        if climate and climate.get("status") == "ok":
            temperature = climate.get("temperature", 0)
            humidity = climate.get("humidity", 0)
            
            logger.info(f"  🌡️ 온도: {temperature}°C")
            logger.info(f"  💧 습도: {humidity}%")
            
            # 쾌적도 지수 계산
            comfort_level = "쾌적"
            if temperature < 18 or temperature > 26:
                comfort_level = "불쾌적"
            elif humidity < 40 or humidity > 70:
                comfort_level = "건조" if humidity < 40 else "습함"
            
            climate["comfort_level"] = comfort_level
            
        else:
            logger.warning("  🌡️ 온습도: 데이터 없음")
        
        # 디스플레이용 데이터 생성
        display_data = {
            "timestamp": time.time(),
            "noise_level": noise_level,
            "motion_detected": motion_detected,
            "air_quality": air_quality if air_quality and air_quality.get("status") == "ok" else None,
            "climate": climate if climate and climate.get("status") == "ok" else None,
            "device_location": "sensor_room",
            "data_type": "environmental"
        }
        
        # 별도로 디스플레이용 토픽으로 전송
        self.send_to_display(display_data)
        
        return {
            **event,
            "display_data": display_data,
            "processed_at": time.time()
        }
    
    def send_to_display(self, display_data):
        """디스플레이용 데이터를 별도 토픽으로 전송"""
        try:
            self.producer.send(DISPLAY_DATA_TOPIC, value=display_data)
            self.producer.flush()
            logger.debug(f"📺 디스플레이 데이터 전송: {DISPLAY_DATA_TOPIC}")
        except Exception as e:
            logger.error(f"❌ 디스플레이 데이터 전송 실패: {e}")
    
    def send_to_kafka(self, event):
        """카프카로 이벤트 전송"""
        try:
            # 이벤트 타입별 처리
            if event["type"] == "noise_alert":
                processed_event = self.process_noise_alert(event)
            elif event["type"] == "motion_alert":
                processed_event = self.process_motion_alert(event)
            elif event["type"] == "sensor_data":
                processed_event = self.process_sensor_data(event)
            else:
                processed_event = event
            
            # 카프카 전송
            self.producer.send(KAFKA_TOPIC, value=processed_event)
            self.producer.flush()  # 즉시 전송 보장
            
            self.stats["kafka_sent"] += 1
            logger.info(f"📤 Kafka 전송 완료: {processed_event['type']}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Kafka 전송 실패: {e}")
            self.stats["errors"] += 1
            return False
    
    def print_stats(self):
        """통계 정보 출력"""
        logger.info(f"📊 통계: 총수신={self.stats['total_received']}, 필터됨={self.stats['filtered_events']}, Kafka전송={self.stats['kafka_sent']}, 오류={self.stats['errors']}")
    
    def run(self):
        """메인 처리 루프"""
        logger.info("🚀 임계값 이벤트 처리기 시작")
        logger.info(f"📋 허용된 이벤트 타입: {', '.join(ALLOWED_EVENT_TYPES)}")
        
        try:
            while True:
                # UART에서 데이터 읽기
                line = self.serial_port.readline().decode("utf-8").strip()
                if not line:
                    continue
                
                self.stats["total_received"] += 1
                
                try:
                    # JSON 파싱
                    event = json.loads(line)
                    
                    # 임계값 이벤트 필터링
                    if self.is_threshold_event(event):
                        self.stats["filtered_events"] += 1
                        logger.info(f"🎯 임계값 이벤트 수신: {event}")
                        
                        # 카프카로 전송
                        self.send_to_kafka(event)
                    else:
                        # 필터링된 이벤트는 로그만 남김
                        logger.debug(f"🚫 필터됨: {event.get('type', 'unknown')} 이벤트")
                    
                    # 10개 이벤트마다 통계 출력
                    if self.stats["total_received"] % 10 == 0:
                        self.print_stats()
                        
                except json.JSONDecodeError as e:
                    logger.warning(f"⚠️ 잘못된 JSON 형식: {line}")
                    self.stats["errors"] += 1
                
        except KeyboardInterrupt:
            logger.info("🛑 사용자에 의해 중단됨")
        except Exception as e:
            logger.error(f"❌ 예상치 못한 오류: {e}")
        finally:
            self.cleanup()
    
    def cleanup(self):
        """리소스 정리"""
        logger.info("🧹 리소스 정리 중...")
        
        if self.serial_port and self.serial_port.is_open:
            self.serial_port.close()
            logger.info("✅ 직렬 포트 닫음")
        
        if self.producer:
            self.producer.close()
            logger.info("✅ Kafka Producer 닫음")
        
        self.print_stats()
        logger.info("👋 프로그램 종료")

if __name__ == "__main__":
    processor = ThresholdEventProcessor()
    processor.run()
