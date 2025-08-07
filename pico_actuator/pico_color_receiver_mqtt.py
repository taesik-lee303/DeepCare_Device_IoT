"""
Pico WH - Color Therapy Receiver (MQTT)
MQTT를 통해 색상 데이터 수신 및 LED 제어 - 경량화 버전

이 코드는 Pico WH에서 실행됩니다.
MicroPython 환경에서 동작합니다.
"""

import network
import json
import time
import machine
from machine import Pin
import _thread
import gc

# MQTT 라이브러리 (umqtt.simple)
try:
    from umqtt.simple import MQTTClient
    MQTT_AVAILABLE = True
except ImportError:
    print("MQTT 라이브러리 필요: umqtt.simple")
    MQTT_AVAILABLE = False

# LED 핀 설정
LED_PIN = 16
LED_COUNT = 12

try:
    import neopixel
    strip = neopixel.NeoPixel(Pin(LED_PIN), LED_COUNT)
    NEOPIXEL_AVAILABLE = True
except ImportError:
    # 일반 RGB LED 사용
    RED_PIN = 18
    GREEN_PIN = 19  
    BLUE_PIN = 20
    
    red_pwm = machine.PWM(Pin(RED_PIN))
    green_pwm = machine.PWM(Pin(GREEN_PIN))
    blue_pwm = machine.PWM(Pin(BLUE_PIN))
    
    red_pwm.freq(1000)
    green_pwm.freq(1000)
    blue_pwm.freq(1000)
    
    NEOPIXEL_AVAILABLE = False

# WiFi 및 MQTT 설정
WIFI_SSID = "YOUR_WIFI_SSID"
WIFI_PASSWORD = "YOUR_WIFI_PASSWORD"
MQTT_BROKER = "192.168.1.100"  # 라즈베리파이5 IP
MQTT_PORT = 1883
MQTT_CLIENT_ID = "pico_color_receiver"
MQTT_TOPIC_COLOR = "pico/color"
MQTT_TOPIC_STATUS = "pico/status"
MQTT_TOPIC_HEARTBEAT = "pico/heartbeat"

class MQTTColorReceiver:
    def __init__(self):
        """MQTT 색채 치료 수신 시스템 초기화"""
        self.mqtt_client = None
        self.therapy_active = False
        self.current_color = (0, 0, 0)
        self.current_intensity = 1.0
        self.heartbeat_timer = 0
        
        # WiFi 연결
        if not self.connect_wifi():
            return
        
        # MQTT 연결
        if not self.connect_mqtt():
            return
        
        # 하트비트 스레드 시작
        _thread.start_new_thread(self.heartbeat_loop, ())
        
        print("MQTT 색채 치료 수신기 준비 완료!")
    
    def connect_wifi(self):
        """WiFi 연결"""
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        
        if not wlan.isconnected():
            print(f'WiFi 연결 중: {WIFI_SSID}')
            wlan.connect(WIFI_SSID, WIFI_PASSWORD)
            
            timeout = 10
            while not wlan.isconnected() and timeout > 0:
                time.sleep(1)
                timeout -= 1
                print('.', end='')
            
            if wlan.isconnected():
                print(f'\n✅ WiFi 연결 성공! IP: {wlan.ifconfig()[0]}')
                return True
            else:
                print('\n❌ WiFi 연결 실패!')
                return False
        
        return True
    
    def connect_mqtt(self):
        """MQTT 브로커 연결"""
        if not MQTT_AVAILABLE:
            print("❌ MQTT 라이브러리가 없습니다")
            return False
        
        try:
            self.mqtt_client = MQTTClient(
                MQTT_CLIENT_ID, 
                MQTT_BROKER, 
                port=MQTT_PORT,
                keepalive=60
            )
            
            # 메시지 콜백 설정
            self.mqtt_client.set_callback(self.mqtt_callback)
            
            # 브로커 연결
            self.mqtt_client.connect()
            
            # 토픽 구독
            self.mqtt_client.subscribe(MQTT_TOPIC_COLOR)
            
            print(f"✅ MQTT 연결 성공: {MQTT_BROKER}:{MQTT_PORT}")
            print(f"📡 구독 토픽: {MQTT_TOPIC_COLOR}")
            
            # 온라인 상태 알림
            self.publish_status("online")
            
            return True
            
        except Exception as e:
            print(f"❌ MQTT 연결 실패: {e}")
            return False
    
    def mqtt_callback(self, topic, msg):
        """MQTT 메시지 콜백"""
        try:
            topic_str = topic.decode('utf-8')
            msg_str = msg.decode('utf-8')
            
            print(f"📥 MQTT 수신: {topic_str} -> {msg_str}")
            
            if topic_str == MQTT_TOPIC_COLOR:
                self.handle_color_message(msg_str)
                
        except Exception as e:
            print(f"❌ MQTT 콜백 오류: {e}")
    
    def handle_color_message(self, message):
        """색상 메시지 처리"""
        try:
            data = json.loads(message)
            
            # 색상 정보 추출
            if 'r' in data and 'g' in data and 'b' in data:
                # 단순 RGB 형식
                r = int(data.get('r', 0))
                g = int(data.get('g', 0))
                b = int(data.get('b', 0))
                intensity = float(data.get('intensity', 1.0))
                
            elif 'color' in data:
                # 중첩 색상 형식
                color = data['color']
                r = int(color.get('r', 0))
                g = int(color.get('g', 0)) 
                b = int(color.get('b', 0))
                intensity = float(data.get('intensity', 1.0))
                
            else:
                print("⚠️ 잘못된 색상 형식")
                return
            
            # 치료 모드
            therapy_mode = data.get('therapy_mode', 'static')
            duration = int(data.get('duration', 60))
            
            print(f"🎨 색상 적용: RGB({r},{g},{b}) 강도:{intensity:.2f}")
            
            # 현재 색상 업데이트
            self.current_color = (r, g, b)
            self.current_intensity = intensity
            
            # LED 적용
            if therapy_mode == 'static':
                # 정적 색상
                self.set_led_color((r, g, b), intensity)
                
            elif therapy_mode == 'breathing':
                # 호흡 효과
                _thread.start_new_thread(self.breathing_effect, ((r, g, b), intensity, duration))
                
            elif therapy_mode == 'pulse':
                # 펄스 효과
                _thread.start_new_thread(self.pulse_effect, ((r, g, b), intensity, duration))
                
            else:
                # 기본 정적 색상
                self.set_led_color((r, g, b), intensity)
            
            # 상태 응답
            self.publish_status("color_updated")
            
        except Exception as e:
            print(f"❌ 색상 메시지 처리 오류: {e}")
    
    def set_led_color(self, color, intensity):
        """LED 색상 설정"""
        r, g, b = color
        
        # 밝기 조정
        r = int(r * intensity)
        g = int(g * intensity)
        b = int(b * intensity)
        
        # 값 범위 제한
        r = max(0, min(255, r))
        g = max(0, min(255, g))
        b = max(0, min(255, b))
        
        if NEOPIXEL_AVAILABLE:
            # NeoPixel LED 제어
            for i in range(LED_COUNT):
                strip[i] = (r, g, b)
            strip.write()
        else:
            # 일반 RGB LED 제어 (PWM)
            red_pwm.duty_u16(int(r * 65535 / 255))
            green_pwm.duty_u16(int(g * 65535 / 255))
            blue_pwm.duty_u16(int(b * 65535 / 255))
    
    def breathing_effect(self, color, base_intensity, duration):
        """호흡 효과 (부드러운 밝기 변화)"""
        self.therapy_active = True
        r, g, b = color
        
        steps = 50  # 단계 수
        cycle_time = 4  # 한 사이클 시간 (초)
        step_delay = cycle_time / steps
        
        start_time = time.time()
        
        while self.therapy_active and (time.time() - start_time) < duration:
            # 사인파를 이용한 호흡 효과
            for i in range(steps):
                if not self.therapy_active:
                    break
                
                # 0.2 ~ 1.0 사이에서 밝기 변화
                intensity = 0.2 + 0.8 * (0.5 + 0.5 * (i / steps * 6.28))  # sin 근사
                final_intensity = base_intensity * intensity
                
                self.set_led_color((r, g, b), final_intensity)
                time.sleep(step_delay)
        
        self.therapy_active = False
    
    def pulse_effect(self, color, base_intensity, duration):
        """펄스 효과 (빠른 깜박임)"""
        self.therapy_active = True
        r, g, b = color
        
        pulse_interval = 1.0  # 1초 간격
        start_time = time.time()
        
        while self.therapy_active and (time.time() - start_time) < duration:
            # 밝게
            self.set_led_color((r, g, b), base_intensity)
            time.sleep(0.1)
            
            # 어둡게
            self.set_led_color((r, g, b), base_intensity * 0.1)
            time.sleep(pulse_interval - 0.1)
        
        self.therapy_active = False
    
    def publish_status(self, status):
        """상태 발행"""
        try:
            if self.mqtt_client:
                status_data = {
                    "status": status,
                    "timestamp": time.time(),
                    "current_color": {
                        "r": self.current_color[0],
                        "g": self.current_color[1], 
                        "b": self.current_color[2]
                    },
                    "intensity": self.current_intensity,
                    "therapy_active": self.therapy_active
                }
                
                self.mqtt_client.publish(
                    MQTT_TOPIC_STATUS, 
                    json.dumps(status_data)
                )
                
        except Exception as e:
            print(f"❌ 상태 발행 오류: {e}")
    
    def heartbeat_loop(self):
        """하트비트 루프 (30초마다)"""
        while True:
            try:
                if self.mqtt_client:
                    heartbeat_data = {
                        "timestamp": time.time(),
                        "uptime": self.heartbeat_timer * 30,
                        "free_memory": gc.mem_free()
                    }
                    
                    self.mqtt_client.publish(
                        MQTT_TOPIC_HEARTBEAT,
                        json.dumps(heartbeat_data)
                    )
                    
                    self.heartbeat_timer += 1
                
                time.sleep(30)
                
            except Exception as e:
                print(f"❌ 하트비트 오류: {e}")
                time.sleep(30)
    
    def run(self):
        """메인 실행 루프"""
        print("🚀 MQTT 색채 치료 수신기 실행 중...")
        
        while True:
            try:
                # MQTT 메시지 체크
                if self.mqtt_client:
                    self.mqtt_client.check_msg()
                
                # 메모리 정리
                gc.collect()
                
                time.sleep(0.1)  # CPU 사용량 조절
                
            except OSError as e:
                # 네트워크 연결 오류
                print(f"❌ 네트워크 오류: {e}")
                print("🔄 MQTT 재연결 시도...")
                
                try:
                    self.mqtt_client.disconnect()
                except:
                    pass
                
                time.sleep(5)
                
                if self.connect_mqtt():
                    print("✅ MQTT 재연결 성공")
                else:
                    print("❌ MQTT 재연결 실패")
                    time.sleep(10)
                    
            except KeyboardInterrupt:
                print("\n🛑 시스템 종료")
                break
                
            except Exception as e:
                print(f"❌ 시스템 오류: {e}")
                time.sleep(5)
        
        # 정리
        self.cleanup()
    
    def cleanup(self):
        """시스템 정리"""
        try:
            # LED 끄기
            self.set_led_color((0, 0, 0), 0)
            
            # 오프라인 알림
            if self.mqtt_client:
                self.publish_status("offline")
                self.mqtt_client.disconnect()
            
            print("✅ 시스템 정리 완료")
            
        except Exception as e:
            print(f"⚠️ 정리 중 오류: {e}")

def main():
    """메인 함수"""
    print('=== Pico WH MQTT 색채 치료 수신기 ===')
    
    if not MQTT_AVAILABLE:
        print("❌ MQTT 라이브러리를 설치하세요:")
        print("   upip.install('micropython-umqtt.simple')")
        return
    
    # 시스템 시작
    receiver = MQTTColorReceiver()
    
    if receiver.mqtt_client:
        receiver.run()
    else:
        print("❌ 시스템 초기화 실패")

if __name__ == "__main__":
    main()