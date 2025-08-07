import time
import json
import gc  # 가비지 컬렉션
from machine import Pin, ADC, reset
import dht
from umqtt.robust import MQTTClient
from wifimodule import WiFiManager

class StableSensorMQTTClient:
    def __init__(self):
        # WiFi 매니저 초기화
        self.wifi = WiFiManager()
        
        # 센서 초기화
        self.noise_sensor = ADC(Pin(26))                # 소음센서 (GP26)
        self.dht_sensor   = dht.DHT22(Pin(15))          # 온습도센서 (GP15)
        self.ir_sensor    = Pin(16, Pin.IN, Pin.PULL_UP)  # 적외선센서 (GP16)
        
        # MQTT 설정
        self.mqtt_server   = "203.250.148.52"
        self.mqtt_port     = 20516
        self.client_id     = "pico_sensors_stable"
        self.mqtt_user     = ""
        self.mqtt_password = ""
        
        # MQTT 토픽
        self.topics = {
            "noise":       "sensors/noise",
            "temperature": "sensors/temperature",
            "humidity":    "sensors/humidity",
            "motion":      "sensors/motion",
            "all":         "sensors/all",
            "status":      "sensors/status"
        }
        
        self.mqtt_client = None
        
        # 상태 추적
        self.wifi_connected       = False
        self.mqtt_connected       = False
        self.last_successful_publish = 0
        self.consecutive_failures = 0
        self.publish_count        = 0
        
        # 통계
        self.stats = {
            "total_attempts":       0,
            "successful_publishes": 0,
            "mqtt_reconnects":      0,
            "wifi_reconnects":      0
        }
    
    def check_memory(self):
        """메모리 사용량 체크 및 정리"""
        gc.collect()
        free_mem = gc.mem_free()
        print(f"💾 사용 가능 메모리: {free_mem} bytes")
        if free_mem < 10000:
            print("⚠️ 메모리 부족! 가비지 컬렉션 강제 실행")
            gc.collect()
    
    def check_wifi_connection(self):
        """WiFi 연결 상태 확인 및 복구"""
        try:
            if self.wifi.wlan.isconnected():
                if not self.wifi_connected:
                    print("✅ WiFi 연결 복구됨")
                    self.wifi_connected = True
                return True
            else:
                if self.wifi_connected:
                    print("❌ WiFi 연결 끊어짐")
                print("🔄 WiFi 재연결 시도...")
                if self.wifi.connect():
                    self.wifi_connected = True
                    self.stats["wifi_reconnects"] += 1
                    print("✅ WiFi 재연결 성공!")
                    return True
                else:
                    print("❌ WiFi 재연결 실패")
                    return False
        except Exception as e:
            print(f"❌ WiFi 상태 확인 오류: {e}")
            self.wifi_connected = False
            return False
    
    def check_mqtt_connection(self):
        """MQTT 연결 상태 확인"""
        try:
            if not self.mqtt_client:
                return False
            # 더미 발행으로 ping
            test_data = {"ping": time.time()}
            self.mqtt_client.publish(self.topics["status"], json.dumps(test_data), qos=1)
            print("🏓 MQTT 연결 상태 양호")
            return True
        except Exception as e:
            print(f"❌ MQTT 연결 체크 실패: {e}")
            self.mqtt_connected = False
            return False
    
    def connect_wifi(self):
        """WiFi 연결 (자동/수동)"""
        print("=== WiFi 연결 시작 ===")
        if self.wifi.connect():
            self.wifi_connected = True
            return True
        # 수동 네트워크 선택
        networks = self.wifi.scan_networks()
        print("\n사용할 네트워크를 선택하세요:")
        try:
            choice = int(input("번호 입력: ")) - 1
            if 0 <= choice < len(networks):
                ssid = networks[choice][0].decode()
                pwd  = input(f"{ssid} 비밀번호: ")
                if self.wifi.connect(ssid, pwd):
                    self.wifi_connected = True
                    return True
        except:
            print("잘못된 입력입니다.")
        return False
    
    def connect_mqtt(self):
        """MQTT 서버 연결"""
        try:
            print("🔄 MQTT 서버 연결 중...")
            if self.mqtt_client:
                try:
                    self.mqtt_client.disconnect()
                except:
                    pass
                self.mqtt_client = None
            
            self.mqtt_client = MQTTClient(
                client_id=self.client_id,
                server=self.mqtt_server,
                port=self.mqtt_port,
                user=self.mqtt_user,
                password=self.mqtt_password,
                keepalive=30
            )
            self.mqtt_client.connect()
            self.mqtt_connected = True
            self.stats["mqtt_reconnects"] += 1
            print("✅ MQTT 연결 성공!")
            # 상태 메시지 발행
            status_msg = {
                "device_id":    self.client_id,
                "status":       "connected",
                "timestamp":    int(time.time()),
                "reconnects":   self.stats["mqtt_reconnects"]
            }
            self.mqtt_client.publish(self.topics["status"], json.dumps(status_msg), qos=1)
            return True
        except Exception as e:
            print(f"❌ MQTT 연결 실패: {e}")
            self.mqtt_connected = False
            self.mqtt_client = None
            return False
    
    def safe_publish(self, topic, data, max_retries=2):
        """안전한 MQTT 발행 (QoS1 + 재시도)"""
        self.stats["total_attempts"] += 1
        payload = json.dumps(data)
        
        for attempt in range(1, max_retries + 1):
            try:
                if not self.mqtt_connected:
                    print("❌ MQTT 연결 없음 - 재연결 시도")
                    if not self.connect_mqtt():
                        continue
                print(f"📤 발행: {topic} (시도 {attempt})")
                self.mqtt_client.publish(topic, payload, qos=1)
                time.sleep(0.1)
                self.last_successful_publish = time.time()
                self.consecutive_failures = 0
                self.stats["successful_publishes"] += 1
                print("✅ 발행 성공")
                return True
            except Exception as e:
                print(f"❌ 발행 실패 (시도 {attempt}): {e}")
                self.mqtt_connected = False
                if attempt < max_retries:
                    print("🔄 재시도 중...")
                    time.sleep(1)
        
        self.consecutive_failures += 1
        print(f"❌ 발행 최종 실패 (연속 실패: {self.consecutive_failures})")
        return False
    
    def read_all_sensors(self):
        """센서 값을 읽어서 딕셔너리로 반환"""
        data = {}
        # 소음
        try:
            raw = self.noise_sensor.read_u16()
            data["noise"] = round((raw / 65535) * 100, 2)
            print(f"🔊 소음: {data['noise']}%")
        except Exception as e:
            print(f"❌ 소음센서 오류: {e}")
            data["noise"] = None
        # 온습도
        try:
            self.dht_sensor.measure()
            t = self.dht_sensor.temperature()
            h = self.dht_sensor.humidity()
            data["temperature"] = round(t, 2) if t is not None else None
            data["humidity"]    = round(h, 2) if h is not None else None
            print(f"🌡️ 온도: {data['temperature']}°C  💧 습도: {data['humidity']}%")
        except Exception as e:
            print(f"❌ 온습도센서 오류: {e}")
            data["temperature"] = data["humidity"] = None
        # 모션
        try:
            m = not self.ir_sensor.value()
            data["motion"] = m
            print(f"🚶 움직임: {'감지' if m else '없음'}")
        except Exception as e:
            print(f"❌ 모션센서 오류: {e}")
            data["motion"] = False
        return data
    
    def publish_sensor_data(self):
    """센서 데이터 묶음 발행 (최적화)"""
    try:
        start_time = time.time()
        print(f"\n📊 센서 데이터 수집 중... (#{self.publish_count + 1})")
        
        if not self.check_wifi_connection():
            print("❌ WiFi 연결 실패 - 건너뜀")
            return False
        
        # 센서 데이터 읽기
        sensors = self.read_all_sensors()
        
        # 통합 페이로드 생성
        payload = {
            "device_id": self.client_id,
            "timestamp": int(time.time())
        }
        payload.update(sensors)
        
        # 통합 데이터만 발행 (개별 발행 생략으로 속도 향상)
        if not self.safe_publish(self.topics["all"], payload):
            print("❌ 통합 센서 데이터 발행 실패")
            return False
        
        elapsed = time.time() - start_time
        print(f"📈 통합 센서 데이터 발행 성공 (소요시간: {elapsed:.2f}초)")
        
        self.publish_count += 1
        return True
        
    except Exception as e:
        print(f"❌ 센서 데이터 발행 오류: {e}")
        return False

def handle_connection_issues(self):
    """연결 문제 발생 시 복구 시도 (재부팅 조건 완화)"""
    print("🔧 연결 문제 진단 및 복구...")
    
    if self.consecutive_failures >= 3:  # 5 → 3으로 단축
        print("⚠️ 연속 실패 3회 이상 - 전체 연결 재설정")
        self.mqtt_connected = False
        if not (self.check_wifi_connection() and self.connect_mqtt()):
            print("❌ 복구 실패")
        else:
            print("✅ 복구 성공")
            self.consecutive_failures = 0
    
    # 재부팅 조건을 더 엄격하게 변경 (10 → 20)
    elif self.consecutive_failures >= 20:
        print("🔄 시스템 재부팅... (연속 실패 20회)")
        time.sleep(2)
        reset()

def read_all_sensors(self):
    """센서 값을 읽어서 딕셔너리로 반환 (시간 측정 추가)"""
    data = {}
    start_time = time.time()
    
    # 소음
    try:
        raw = self.noise_sensor.read_u16()
        data["noise"] = round((raw / 65535) * 100, 2)
        print(f"🔊 소음: {data['noise']}%")
    except Exception as e:
        print(f"❌ 소음센서 오류: {e}")
        data["noise"] = None
    
    # 온습도 (가장 시간이 오래 걸리는 센서)
    try:
        dht_start = time.time()
        self.dht_sensor.measure()
        t = self.dht_sensor.temperature()
        h = self.dht_sensor.humidity()
        dht_elapsed = time.time() - dht_start
        
        data["temperature"] = round(t, 2) if t is not None else None
        data["humidity"] = round(h, 2) if h is not None else None
        print(f"🌡️ 온도: {data['temperature']}°C  💧 습도: {data['humidity']}% (소요: {dht_elapsed:.2f}초)")
    except Exception as e:
        print(f"❌ 온습도센서 오류: {e}")
        data["temperature"] = data["humidity"] = None
    
    # 모션
    try:
        m = not self.ir_sensor.value()
        data["motion"] = m
        print(f"🚶 움직임: {'감지' if m else '없음'}")
    except Exception as e:
        print(f"❌ 모션센서 오류: {e}")
        data["motion"] = False
    
    total_elapsed = time.time() - start_time
    print(f"⏱️ 전체 센서 읽기 소요시간: {total_elapsed:.2f}초")
    return data

def run(self, interval=5):
    """메인 루프 시작 (디버깅 정보 강화)"""
    print("🚀 안정화된 센서 MQTT 클라이언트 시작")
    if not (self.connect_wifi() and self.connect_mqtt()):
        print("❌ 초기 연결 실패 - 프로그램 종료")
        return
    
    print("✅ 모든 연결 완료. 모니터링 시작...")
    try:
        count = 0
        while True:
            loop_start = time.time()
            count += 1
            print(f"\n{'='*50}")
            print(f"🔄 루프 #{count} 시작 (시간: {time.time()})")
            
            # 주기적 메모리 체크
            if count % 10 == 0:
                self.check_memory()
            
            # 센서 데이터 발행
            publish_success = self.publish_sensor_data()
            if not publish_success:
                self.handle_connection_issues()
            
            # 주기적 통계 출력
            if count % 10 == 0:  # 20 → 10으로 더 자주 출력
                print(f"\n📊 통계: 시도={self.stats['total_attempts']}, 성공={self.stats['successful_publishes']}, WiFi재연결={self.stats['wifi_reconnects']}, MQTT재연결={self.stats['mqtt_reconnects']}")
            
            loop_elapsed = time.time() - loop_start
            print(f"⏱️ 루프 #{count} 완료 (소요시간: {loop_elapsed:.2f}초)")
            print(f"😴 {interval}초 대기 중...")
            
            time.sleep(interval)
            
    except KeyboardInterrupt:
        print("\n🛑 프로그램 중단됨")
    except Exception as e:
        print(f"\n❌ 예상치 못한 오류: {e}")
        print("🔄 5초 후 루프 재시작...")
        time.sleep(5)
        # 예외 발생해도 루프 재시작 (무한 재시작은 위험할 수 있음)
    finally:
        self.cleanup()
        
if __name__ == "__main__":
    client = StableSensorMQTTClient()
    client.run()