import network
import time
import json
from machine import Pin, reset

class WiFiManager:
    def __init__(self):
        self.wlan = network.WLAN(network.STA_IF)
        self.led = Pin("LED", Pin.OUT)
        self.config_file = "wifi_config.json"
        
    def scan_networks(self):
        """주변 Wi-Fi 네트워크 스캔"""
        print("📡 Wi-Fi 네트워크 스캔 중...")
        self.wlan.active(True)
        networks = self.wlan.scan()
        
        print(f"발견된 네트워크: {len(networks)}개")
        for i, net in enumerate(networks):
            ssid = net[0].decode('utf-8')
            channel = net[2]
            rssi = net[3]
            print(f"{i+1}. {ssid} (채널: {channel}, 신호강도: {rssi}dBm)")
        
        return networks
    
    def save_config(self, ssid, password):
        """Wi-Fi 설정 저장"""
        config = {"ssid": ssid, "password": password}
        try:
            with open(self.config_file, 'w') as f:
                json.dump(config, f)
            print("✓ Wi-Fi 설정 저장됨")
        except:
            print("✗ 설정 저장 실패")
    
    def load_config(self):
        """저장된 Wi-Fi 설정 불러오기"""
        try:
            with open(self.config_file, 'r') as f:
                return json.load(f)
        except:
            return None
    
    def connect(self, ssid=None, password=None, save=True):
        """Wi-Fi 연결"""
        # 매개변수가 없으면 저장된 설정 사용
        if ssid is None or password is None:
            config = self.load_config()
            if config:
                ssid = config['ssid']
                password = config['password']
                print(f"저장된 설정 사용: {ssid}")
            else:
                print("✗ 저장된 Wi-Fi 설정이 없습니다")
                return False
        
        self.wlan.active(True)
        
        if self.wlan.isconnected():
            print("✓ 이미 연결됨")
            return True
        
        print(f"🔄 Wi-Fi 연결 중: {ssid}")
        self.wlan.connect(ssid, password)
        
        # 연결 시도 (30초 타임아웃)
        timeout = 30
        while not self.wlan.isconnected() and timeout > 0:
            print(".", end="")
            self.led.toggle()  # LED 깜빡이며 연결 시도 중 표시
            time.sleep(1)
            timeout -= 1
        
        print()
        
        if self.wlan.isconnected():
            print("✅ Wi-Fi 연결 성공!")
            config = self.wlan.ifconfig()
            print(f"📍 네트워크 정보:")
            print(f"   IP: {config[0]}")
            print(f"   Subnet: {config[1]}")
            print(f"   Gateway: {config[2]}")
            print(f"   DNS: {config[3]}")
            
            # 설정 저장
            if save:
                self.save_config(ssid, password)
            
            self.led.on()  # 연결 성공시 LED 켜기
            return True
        else:
            print("❌ Wi-Fi 연결 실패")
            # 에러 시그널 (3번 깜빡임)
            for _ in range(3):
                self.led.on()
                time.sleep(0.3)
                self.led.off()
                time.sleep(0.3)
            return False
    
    def disconnect(self):
        """Wi-Fi 연결 해제"""
        if self.wlan.isconnected():
            self.wlan.disconnect()
            print("📡 Wi-Fi 연결 해제됨")
        self.led.off()
    
    def status(self):
        """현재 연결 상태 확인"""
        if self.wlan.isconnected():
            config = self.wlan.ifconfig()
            print("📶 Wi-Fi 상태: 연결됨")
            print(f"🌐 IP 주소: {config[0]}")
            print(f"📡 신호 강도: {self.wlan.status('rssi') if hasattr(self.wlan, 'status') else 'N/A'}dBm")
        else:
            print("📵 Wi-Fi 상태: 연결 안됨")
