#!/usr/bin/env python3
"""
통합 이벤트 처리 컨슈머
모든 카프카 토픽에서 오는 이벤트들을 통합적으로 처리하고 
장치 간 연동 및 자동 대응 시스템
"""

import time
import json
import logging
import threading
from collections import defaultdict, deque
from typing import Dict, List, Any, Callable, Optional
from kafka import KafkaConsumer
from kafka_config import (
    KafkaTopics, KAFKA_CONSUMER_CONFIG, KafkaMessage,
    EventPriority, DeviceType, get_all_topics
)

class EventProcessor:
    def __init__(self, consumer_group: str = "event-processor-group"):
        """
        통합 이벤트 처리기 초기화
        
        Args:
            consumer_group: 카프카 컨슈머 그룹명
        """
        self.consumer_group = consumer_group
        self.logger = logging.getLogger("EventProcessor")
        
        # 카프카 컨슈머 설정
        consumer_config = KAFKA_CONSUMER_CONFIG.copy()
        consumer_config['group_id'] = consumer_group
        consumer_config['auto_offset_reset'] = 'latest'
        
        # 다중 토픽 컨슈머
        self.consumer = KafkaConsumer(
            KafkaTopics.SENSOR_EVENTS,
            KafkaTopics.THERMAL_CAMERA_RAW,
            KafkaTopics.THERMAL_ALERTS,
            KafkaTopics.AUDIO_INPUT,
            KafkaTopics.AUDIO_COMMANDS,
            KafkaTopics.AUDIO_ALERTS,
            **consumer_config
        )
        
        # 이벤트 처리 핸들러 등록
        self.event_handlers: Dict[str, List[Callable]] = defaultdict(list)
        self.register_default_handlers()
        
        # 이벤트 히스토리 (최근 100개)
        self.event_history = deque(maxlen=100)
        
        # 장치 상태 추적
        self.device_states = {}
        
        # 알림 상태 추적
        self.active_alerts = {}
        self.alert_priorities = {
            EventPriority.CRITICAL: 1,
            EventPriority.HIGH: 2, 
            EventPriority.MEDIUM: 3,
            EventPriority.LOW: 4
        }
        
        # 자동 대응 규칙
        self.response_rules = self.setup_response_rules()
        
        # 통계
        self.stats = {
            "events_processed": 0,
            "alerts_triggered": 0,
            "responses_executed": 0,
            "errors": 0,
            "start_time": time.time()
        }
        
        # 실행 제어
        self.is_running = False
        self.processing_thread = None
    
    def register_default_handlers(self):
        """기본 이벤트 핸들러 등록"""
        # 센서 이벤트 핸들러
        self.event_handlers[KafkaTopics.SENSOR_EVENTS].extend([
            self.handle_sensor_event,
            self.log_sensor_event
        ])
        
        # 열화상 카메라 핸들러
        self.event_handlers[KafkaTopics.THERMAL_CAMERA_RAW].extend([
            self.handle_thermal_data,
            self.analyze_thermal_patterns
        ])
        
        self.event_handlers[KafkaTopics.THERMAL_ALERTS].extend([
            self.handle_thermal_alert,
            self.trigger_thermal_response
        ])
        
        # 오디오 핸들러
        self.event_handlers[KafkaTopics.AUDIO_INPUT].extend([
            self.handle_audio_input,
            self.analyze_audio_patterns
        ])
        
        self.event_handlers[KafkaTopics.AUDIO_COMMANDS].extend([
            self.handle_voice_command,
            self.execute_voice_command
        ])
        
        self.event_handlers[KafkaTopics.AUDIO_ALERTS].extend([
            self.handle_audio_alert,
            self.trigger_audio_response
        ])
    
    def setup_response_rules(self) -> Dict[str, Dict[str, Any]]:
        """pico_uart 신호 기반 대응 규칙"""
        return {
            # pico_uart에서 소음/움직임 감지 시 TTS/STT + rPPG 시작
            "sensor_trigger_response": {
                "triggers": ["noise_alert", "motion_alert"],
                "actions": [
                    {"type": "start_tts_stt", "message": "센서 활성화됨"},
                    {"type": "start_rppg", "duration": 60}
                ],
                "cooldown": 30  # 30초 쿨다운
            }
        }
    
    def handle_sensor_event(self, topic: str, message: Dict[str, Any]):
        """센서 이벤트 처리"""
        try:
            event_type = message.get("data", {}).get("type", "unknown")
            device_id = message.get("device_id", "unknown")
            
            self.logger.info(f"📡 센서 이벤트: {event_type} from {device_id}")
            
            # 장치 상태 업데이트
            self.device_states[device_id] = {
                "last_event": event_type,
                "timestamp": message.get("timestamp", time.time()),
                "data": message.get("data", {})
            }
            
            # 자동 대응 규칙 확인
            self.check_response_rules(event_type, message)
            
        except Exception as e:
            self.logger.error(f"❌ 센서 이벤트 처리 실패: {e}")
            self.stats["errors"] += 1
    
    def handle_thermal_data(self, topic: str, message: Dict[str, Any]):
        """열화상 데이터 처리"""
        try:
            data = message.get("data", {})
            max_temp = data.get("max_temperature", 0)
            avg_temp = data.get("avg_temperature", 0)
            
            self.logger.debug(f"🌡️ 열화상 데이터: 최고={max_temp}°C, 평균={avg_temp}°C")
            
            # 온도 트렌드 분석을 위한 히스토리 저장
            device_id = message.get("device_id", "thermal_camera")
            if device_id not in self.device_states:
                self.device_states[device_id] = {"temp_history": deque(maxlen=10)}
            
            self.device_states[device_id]["temp_history"].append({
                "timestamp": message.get("timestamp", time.time()),
                "max_temp": max_temp,
                "avg_temp": avg_temp
            })
            
        except Exception as e:
            self.logger.error(f"❌ 열화상 데이터 처리 실패: {e}")
            self.stats["errors"] += 1
    
    def handle_thermal_alert(self, topic: str, message: Dict[str, Any]):
        """열화상 알림 처리"""
        try:
            data = message.get("data", {})
            alert_type = data.get("alert_type", "unknown")
            priority = message.get("priority", EventPriority.MEDIUM.value)
            
            self.logger.warning(f"🔥 열화상 알림: {alert_type} (우선순위: {priority})")
            
            # 활성 알림 등록
            alert_id = f"thermal_{int(time.time())}"
            self.active_alerts[alert_id] = {
                "type": alert_type,
                "priority": priority,
                "timestamp": message.get("timestamp", time.time()),
                "data": data
            }
            
            self.stats["alerts_triggered"] += 1
            
            # 자동 대응 실행
            self.check_response_rules(alert_type, message)
            
        except Exception as e:
            self.logger.error(f"❌ 열화상 알림 처리 실패: {e}")
            self.stats["errors"] += 1
    
    def handle_audio_input(self, topic: str, message: Dict[str, Any]):
        """오디오 입력 처리"""
        try:
            data = message.get("data", {})
            activity_type = data.get("activity_type", "unknown")
            audio_level = data.get("audio_level", 0)
            
            self.logger.debug(f"🎤 오디오 입력: {activity_type} (레벨: {audio_level})")
            
            # 오디오 활동 추적
            device_id = message.get("device_id", "microphone")
            self.device_states[device_id] = {
                "last_activity": activity_type,
                "audio_level": audio_level,
                "timestamp": message.get("timestamp", time.time())
            }
            
        except Exception as e:
            self.logger.error(f"❌ 오디오 입력 처리 실패: {e}")
            self.stats["errors"] += 1
    
    def handle_voice_command(self, topic: str, message: Dict[str, Any]):
        """음성 명령 처리"""
        try:
            data = message.get("data", {})
            command_type = data.get("command_type", "unknown")
            confidence = data.get("confidence", 0)
            
            self.logger.info(f"🗣️ 음성 명령: {command_type} (신뢰도: {confidence})")
            
            # 높은 신뢰도 명령만 처리
            if confidence > 0.5:
                self.check_response_rules(f"{command_type}_command", message)
            
        except Exception as e:
            self.logger.error(f"❌ 음성 명령 처리 실패: {e}")
            self.stats["errors"] += 1
    
    def handle_audio_alert(self, topic: str, message: Dict[str, Any]):
        """오디오 알림 처리"""
        try:
            data = message.get("data", {})
            alert_type = data.get("alert_type", "unknown")
            
            self.logger.warning(f"🔊 오디오 알림: {alert_type}")
            
            # 자동 대응 실행
            self.check_response_rules(alert_type, message)
            
        except Exception as e:
            self.logger.error(f"❌ 오디오 알림 처리 실패: {e}")
            self.stats["errors"] += 1
    
    def check_response_rules(self, event_type: str, message: Dict[str, Any]):
        """자동 대응 규칙 확인 및 실행"""
        try:
            current_time = time.time()
            
            for rule_name, rule in self.response_rules.items():
                # 트리거 조건 확인
                if event_type in rule["triggers"]:
                    
                    # 쿨다운 확인
                    last_executed = getattr(self, f"last_{rule_name}", 0)
                    if current_time - last_executed < rule.get("cooldown", 60):
                        continue
                    
                    # 조건부 규칙 확인
                    if "conditions" in rule:
                        if not self.check_rule_conditions(rule["conditions"], event_type):
                            continue
                    
                    # 대응 액션 실행
                    self.execute_response_actions(rule["actions"], message)
                    setattr(self, f"last_{rule_name}", current_time)
                    
                    self.stats["responses_executed"] += 1
                    self.logger.info(f"🤖 자동 대응 실행: {rule_name}")
            
        except Exception as e:
            self.logger.error(f"❌ 자동 대응 규칙 처리 실패: {e}")
            self.stats["errors"] += 1
    
    def check_rule_conditions(self, conditions: Dict[str, Any], event_type: str) -> bool:
        """규칙 조건 확인"""
        try:
            # 시간 윈도우 내 최소 이벤트 수 확인
            if "time_window" in conditions and "min_events" in conditions:
                time_window = conditions["time_window"]
                min_events = conditions["min_events"]
                current_time = time.time()
                
                # 최근 이벤트 히스토리에서 조건에 맞는 이벤트 카운트
                recent_events = [
                    evt for evt in self.event_history
                    if current_time - evt.get("timestamp", 0) <= time_window
                ]
                
                if len(recent_events) >= min_events:
                    return True
            
            return False
            
        except Exception as e:
            self.logger.error(f"❌ 규칙 조건 확인 실패: {e}")
            return False
    
    def execute_response_actions(self, actions: List[Dict[str, Any]], trigger_message: Dict[str, Any]):
        """대응 액션 실행"""
        try:
            for action in actions:
                action_type = action.get("type", "unknown")
                
                if action_type == "start_tts_stt":
                    self.start_tts_stt_system(action.get("message", "센서 활성화"))
                
                elif action_type == "start_rppg":
                    self.start_rppg_measurement(action.get("duration", 60))
                
                self.logger.info(f"⚡ 액션 실행: {action_type}")
            
        except Exception as e:
            self.logger.error(f"❌ 대응 액션 실행 실패: {e}")
            self.stats["errors"] += 1
    
    def start_tts_stt_system(self, message: str):
        """TTS/STT 시스템 시작"""
        try:
            # 카프카로 TTS/STT 시작 명령 전송
            from kafka import KafkaProducer
            import json
            
            tts_stt_data = {
                "action": "start_tts_stt",
                "message": message,
                "timestamp": time.time()
            }
            
            # 오디오 시스템으로 명령 전송
            producer = KafkaProducer(
                bootstrap_servers=['localhost:9092'],
                value_serializer=lambda v: json.dumps(v).encode('utf-8')
            )
            
            producer.send(KafkaTopics.AUDIO_COMMANDS, value=tts_stt_data)
            producer.flush()
            producer.close()
            
            self.logger.info(f"🎤 TTS/STT 시스템 시작: {message}")
            
        except Exception as e:
            self.logger.error(f"❌ TTS/STT 시작 실패: {e}")
    
    def start_rppg_measurement(self, duration: int):
        """rPPG 측정 시작"""
        try:
            # 카프카로 rPPG 시작 명령 전송
            from kafka import KafkaProducer
            import json
            
            rppg_data = {
                "action": "start_rppg",
                "duration": duration,
                "timestamp": time.time()
            }
            
            # 열화상 카메라로 명령 전송
            producer = KafkaProducer(
                bootstrap_servers=['localhost:9092'],
                value_serializer=lambda v: json.dumps(v).encode('utf-8')
            )
            
            producer.send(KafkaTopics.DEVICE_CONTROL, value=rppg_data)
            producer.flush()
            producer.close()
            
            self.logger.info(f"📸 rPPG 측정 시작: {duration}초간")
            
        except Exception as e:
            self.logger.error(f"❌ rPPG 시작 실패: {e}")
    
    def log_sensor_event(self, topic: str, message: Dict[str, Any]):
        """센서 이벤트 로깅"""
        try:
            # 상세 로깅을 위한 별도 핸들러
            event_data = message.get("data", {})
            device_id = message.get("device_id", "unknown")
            
            self.logger.debug(f"📊 센서 로그: {device_id} - {json.dumps(event_data, indent=2)}")
            
        except Exception as e:
            self.logger.error(f"❌ 센서 이벤트 로깅 실패: {e}")
    
    def analyze_thermal_patterns(self, topic: str, message: Dict[str, Any]):
        """열화상 패턴 분석"""
        try:
            device_id = message.get("device_id", "thermal_camera")
            
            if device_id in self.device_states and "temp_history" in self.device_states[device_id]:
                history = list(self.device_states[device_id]["temp_history"])
                
                if len(history) >= 3:
                    # 온도 상승 트렌드 감지
                    recent_temps = [h["max_temp"] for h in history[-3:]]
                    if all(recent_temps[i] < recent_temps[i+1] for i in range(len(recent_temps)-1)):
                        self.logger.warning("📈 온도 상승 트렌드 감지됨")
            
        except Exception as e:
            self.logger.error(f"❌ 열화상 패턴 분석 실패: {e}")
    
    def analyze_audio_patterns(self, topic: str, message: Dict[str, Any]):
        """오디오 패턴 분석"""
        try:
            # 오디오 패턴 분석 로직 (예: 연속된 고음량 감지)
            data = message.get("data", {})
            audio_level = data.get("audio_level", 0)
            
            if audio_level > 2000:
                self.logger.info("📈 고음량 오디오 패턴 감지")
            
        except Exception as e:
            self.logger.error(f"❌ 오디오 패턴 분석 실패: {e}")
    
    def process_events(self):
        """이벤트 처리 메인 루프"""
        self.logger.info("🚀 이벤트 처리기 시작")
        
        try:
            for message in self.consumer:
                if not self.is_running:
                    break
                
                try:
                    # 메시지 파싱
                    topic = message.topic
                    value = message.value
                    
                    if not value:
                        continue
                    
                    # 이벤트 히스토리에 추가
                    event_record = {
                        "timestamp": time.time(),
                        "topic": topic,
                        "data": value
                    }
                    self.event_history.append(event_record)
                    
                    # 등록된 핸들러 실행
                    handlers = self.event_handlers.get(topic, [])
                    for handler in handlers:
                        try:
                            handler(topic, value)
                        except Exception as e:
                            self.logger.error(f"❌ 핸들러 실행 실패 ({handler.__name__}): {e}")
                    
                    self.stats["events_processed"] += 1
                    
                except Exception as e:
                    self.logger.error(f"❌ 메시지 처리 실패: {e}")
                    self.stats["errors"] += 1
        
        except Exception as e:
            self.logger.error(f"❌ 이벤트 처리 루프 오류: {e}")
    
    def start(self) -> bool:
        """이벤트 처리기 시작"""
        if self.is_running:
            self.logger.warning("⚠️ 이미 실행 중입니다")
            return False
        
        self.is_running = True
        self.processing_thread = threading.Thread(target=self.process_events)
        self.processing_thread.daemon = True
        self.processing_thread.start()
        
        self.logger.info("✅ 이벤트 처리기 시작됨")
        return True
    
    def stop(self):
        """이벤트 처리기 중지"""
        self.logger.info("🛑 이벤트 처리기 중지 중...")
        
        self.is_running = False
        
        if self.processing_thread:
            self.processing_thread.join(timeout=5)
        
        if self.consumer:
            self.consumer.close()
        
        self.print_stats()
        self.logger.info("✅ 이벤트 처리기 중지됨")
    
    def print_stats(self):
        """통계 정보 출력"""
        runtime = time.time() - self.stats["start_time"]
        
        self.logger.info(f"📊 이벤트 처리 통계:")
        self.logger.info(f"  실행시간: {runtime:.1f}초")
        self.logger.info(f"  처리된 이벤트: {self.stats['events_processed']}")
        self.logger.info(f"  발생한 알림: {self.stats['alerts_triggered']}")
        self.logger.info(f"  실행된 대응: {self.stats['responses_executed']}")
        self.logger.info(f"  활성 알림: {len(self.active_alerts)}")
        self.logger.info(f"  오류 발생: {self.stats['errors']}")

def main():
    """메인 실행 함수"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    # 이벤트 처리기 생성 및 시작
    processor = EventProcessor()
    
    try:
        if processor.start():
            print("통합 이벤트 처리기가 시작되었습니다.")
            print("모든 카프카 토픽을 모니터링하고 자동 대응합니다.")
            print("Ctrl+C로 중지하세요.")
            
            # 주기적 상태 출력
            while processor.is_running:
                time.sleep(60)  # 60초마다
                processor.print_stats()
        else:
            print("이벤트 처리기 시작 실패")
            
    except KeyboardInterrupt:
        print("\n사용자에 의해 중단됨")
    finally:
        processor.stop()

if __name__ == "__main__":
    main()