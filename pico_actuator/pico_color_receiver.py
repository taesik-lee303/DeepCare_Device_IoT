"""
Pico WH - Color Therapy Receiver
WiFi를 통해 색상 데이터 수신 및 LED 제어

이 코드는 Pico WH에서 실행됩니다.
MicroPython 환경에서 동작합니다.
"""

import network
import socket
import json
import time
import machine
from machine import Pin
import _thread
import gc

# LED 핀 설정 (WS2812B/NeoPixel 사용 예제)
# GPIO 핀 번호는 실제 연결에 맞게 수정하세요
LED_PIN = 16
LED_COUNT = 12  # LED 개수

try:
    import neopixel
    strip = neopixel.NeoPixel(Pin(LED_PIN), LED_COUNT)
    NEOPIXEL_AVAILABLE = True
except ImportError:
    # NeoPixel이 없는 경우 일반 RGB LED 사용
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

# WiFi 설정
WIFI_SSID = "YOUR_WIFI_SSID"      # WiFi 이름
WIFI_PASSWORD = "YOUR_WIFI_PASSWORD"  # WiFi 비밀번호

class ColorTherapyReceiver:
    def __init__(self):
        """색채 치료 수신 시스템 초기화"""
        self.current_therapy = None
        self.therapy_active = False
        self.server_socket = None
        
        # WiFi 연결
        self.connect_wifi()
        
        # 웹 서버 시작
        self.start_server()
        
    def connect_wifi(self):
        """WiFi 연결"""
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        
        if not wlan.isconnected():
            print(f'WiFi 연결 중: {WIFI_SSID}')
            wlan.connect(WIFI_SSID, WIFI_PASSWORD)
            
            # 연결 대기
            timeout = 10
            while not wlan.isconnected() and timeout > 0:
                time.sleep(1)
                timeout -= 1
                print('.', end='')
            
            if wlan.isconnected():
                print(f'\nWiFi 연결 성공!')
                print(f'IP 주소: {wlan.ifconfig()[0]}')
            else:
                print('\nWiFi 연결 실패!')
                return False
        
        return True
    
    def start_server(self):
        """HTTP 서버 시작"""
        try:
            self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_socket.bind(('0.0.0.0', 80))
            self.server_socket.listen(5)
            
            print('HTTP 서버 시작됨 (포트 80)')
            
            # 서버 루프를 별도 스레드에서 실행
            _thread.start_new_thread(self.server_loop, ())
            
        except Exception as e:
            print(f'서버 시작 오류: {e}')
    
    def server_loop(self):
        """서버 메인 루프"""
        while True:
            try:
                client_socket, addr = self.server_socket.accept()
                print(f'클라이언트 연결: {addr}')
                
                # 요청 처리를 별도 스레드에서 실행
                _thread.start_new_thread(self.handle_request, (client_socket,))
                
            except Exception as e:
                print(f'서버 루프 오류: {e}')
                time.sleep(1)
    
    def handle_request(self, client_socket):
        """HTTP 요청 처리"""
        try:
            # 요청 데이터 수신
            request = client_socket.recv(1024).decode('utf-8')
            
            if not request:
                return
            
            # HTTP 헤더 파싱
            lines = request.split('\n')
            if len(lines) == 0:
                return
                
            request_line = lines[0]
            method, path, _ = request_line.split(' ')
            
            # 응답 처리
            if method == 'GET' and path == '/status':
                self.send_status_response(client_socket)
                
            elif method == 'POST' and path == '/color':
                # POST 데이터 추출
                content_length = 0
                for line in lines:
                    if line.startswith('Content-Length:'):
                        content_length = int(line.split(':')[1].strip())
                        break
                
                if content_length > 0:
                    # 본문 데이터 수신
                    body_data = client_socket.recv(content_length).decode('utf-8')
                    self.handle_color_data(client_socket, body_data)
                else:
                    self.send_error_response(client_socket, 400, "Bad Request")
            
            else:
                self.send_error_response(client_socket, 404, "Not Found")
                
        except Exception as e:
            print(f'요청 처리 오류: {e}')
            self.send_error_response(client_socket, 500, "Internal Server Error")
        
        finally:
            client_socket.close()
    
    def send_status_response(self, client_socket):
        """상태 응답 전송"""
        status_data = {
            "status": "online",
            "therapy_active": self.therapy_active,
            "led_count": LED_COUNT,
            "neopixel_available": NEOPIXEL_AVAILABLE
        }
        
        response_body = json.dumps(status_data)
        response = f"""HTTP/1.1 200 OK
Content-Type: application/json
Content-Length: {len(response_body)}
Access-Control-Allow-Origin: *

{response_body}"""
        
        client_socket.send(response.encode('utf-8'))
    
    def handle_color_data(self, client_socket, body_data):
        """색상 데이터 처리"""
        try:
            color_data = json.loads(body_data)
            print(f'색상 데이터 수신: {color_data.get("therapy_mode", "unknown")}')
            
            # 현재 치료 중단
            self.therapy_active = False
            time.sleep(0.1)  # 기존 치료 중단 대기
            
            # 새로운 치료 시작
            self.current_therapy = color_data
            self.therapy_active = True
            
            # LED 제어 스레드 시작
            _thread.start_new_thread(self.execute_therapy, ())
            
            # 성공 응답
            response = """HTTP/1.1 200 OK
Content-Type: application/json
Access-Control-Allow-Origin: *

{"status": "success", "message": "Color therapy started"}"""
            
            client_socket.send(response.encode('utf-8'))
            
        except Exception as e:
            print(f'색상 데이터 처리 오류: {e}')
            self.send_error_response(client_socket, 400, "Invalid JSON")
    
    def send_error_response(self, client_socket, code, message):
        """오류 응답 전송"""
        response = f"""HTTP/1.1 {code} {message}
Content-Type: text/plain
Access-Control-Allow-Origin: *

{message}"""
        
        client_socket.send(response.encode('utf-8'))
    
    def execute_therapy(self):
        """색채 치료 실행"""
        if not self.current_therapy:
            return
        
        therapy_data = self.current_therapy
        sequence = therapy_data.get('sequence', [])
        
        print(f'색채 치료 시작: {therapy_data.get("therapy_mode")}')
        
        if sequence:
            # 시퀀스 기반 제어
            for step in sequence:
                if not self.therapy_active:
                    break
                
                color = step.get('color', (255, 255, 255))
                intensity = step.get('intensity', 1.0)
                duration = step.get('duration', 60)
                transition = step.get('transition', 'none')
                
                # LED 색상 설정
                self.set_led_color(color, intensity)
                
                # 지속 시간 대기 (중단 체크)
                for _ in range(duration):
                    if not self.therapy_active:
                        break
                    time.sleep(1)
        
        else:
            # 단순 색상 제어
            primary_color = therapy_data.get('primary_color', {'r': 255, 'g': 255, 'b': 255})
            intensity = therapy_data.get('intensity', 1.0)
            duration = therapy_data.get('duration', 300)
            
            color = (primary_color['r'], primary_color['g'], primary_color['b'])
            self.set_led_color(color, intensity)
            
            # 지속 시간 대기
            for _ in range(duration):
                if not self.therapy_active:
                    break
                time.sleep(1)
        
        # 치료 종료 - LED 끄기
        self.set_led_color((0, 0, 0), 0)
        self.therapy_active = False
        print('색채 치료 완료')
    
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
        
        print(f'LED 색상 설정: RGB({r}, {g}, {b})')

def main():
    """메인 함수"""
    print('=== Pico WH 색채 치료 수신 시스템 ===')
    
    # 시스템 초기화
    receiver = ColorTherapyReceiver()
    
    print('시스템 준비 완료!')
    print('Raspberry Pi 5에서 색상 데이터를 전송하세요.')
    
    # 메인 루프 (시스템 모니터링)
    while True:
        try:
            # 메모리 정리
            gc.collect()
            
            # 상태 출력 (30초마다)
            if receiver.therapy_active:
                print(f'치료 진행 중: {receiver.current_therapy.get("therapy_mode", "unknown")}')
            
            time.sleep(30)
            
        except KeyboardInterrupt:
            print('\n시스템 종료')
            break
        except Exception as e:
            print(f'시스템 오류: {e}')
            time.sleep(5)

if __name__ == "__main__":
    main()
