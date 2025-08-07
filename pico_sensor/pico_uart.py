from machine import UART, Pin, ADC, I2C
import time
import json

# DHT22 라이브러리 (MicroPython용)
try:
    import dht
    DHT_AVAILABLE = True
except ImportError:
    print("⚠️ DHT 라이브러리가 없습니다. DHT22 비활성화")
    DHT_AVAILABLE = False

# UART0: TX=GP0, RX=GP1, 보드레이트 115200
uart = UART(0, baudrate=115200, tx=Pin(0), rx=Pin(1))

# 센서 초기화
noise_sensor = ADC(Pin(26))                # 소음센서 (GP26)
ir_sensor = Pin(16, Pin.IN, Pin.PULL_UP)   # 적외선센서 (GP16)

# PM2008M 센서 (I2C 통신)
try:
    i2c = I2C(0, scl=Pin(1), sda=Pin(0), freq=100000)  # I2C0: SCL=GP1, SDA=GP0
    PM2008M_ADDR = 0x28  # PM2008M I2C 주소
    PM2008M_AVAILABLE = True
    print("✅ PM2008M I2C 초기화 완료")
except:
    PM2008M_AVAILABLE = False
    print("⚠️ PM2008M I2C 초기화 실패")

# DHT22 센서 (디지털 핀)
if DHT_AVAILABLE:
    try:
        dht_sensor = dht.DHT22(Pin(2))  # GP2에 DHT22 연결
        DHT22_AVAILABLE = True
        print("✅ DHT22 초기화 완료")
    except:
        DHT22_AVAILABLE = False
        print("⚠️ DHT22 초기화 실패")
else:
    DHT22_AVAILABLE = False

# 임계값 설정
NOISE_THRESHOLD = 70.0    # 소음 임계값 (%)
MOTION_DETECTED = True    # 움직임 감지 상태

# 마지막 이벤트 시간 (중복 방지)
last_noise_alert = 0
last_motion_alert = 0
last_sensor_data_send = 0
ALERT_COOLDOWN = 5  # 5초 쿨다운
SENSOR_DATA_INTERVAL = 10  # 10초마다 센서 데이터 전송

def send_event(event_type, value, extra_data=None):
    payload = {
        "type": event_type,
        "value": value,
        "timestamp": time.time()
    }
    if extra_data:
        payload.update(extra_data)
    
    uart.write(json.dumps(payload) + "\n")
    print(f"📤 이벤트 전송: {event_type} = {value}")

def read_noise_sensor():
    """소음센서 값 읽기 (0-100%)"""
    raw = noise_sensor.read_u16()
    return round((raw / 65535) * 100, 2)

def read_motion_sensor():
    """적외선 움직임 센서 값 읽기"""
    return not ir_sensor.value()  # LOW일 때 움직임 감지

def read_pm2008m():
    """PM2008M 미세먼지 센서 데이터 읽기"""
    if not PM2008M_AVAILABLE:
        return None
    
    try:
        # PM2008M 읽기 명령 전송
        i2c.writeto(PM2008M_ADDR, bytes([0x11, 0x02, 0x0B, 0x01, 0xE1]))
        time.sleep(0.1)  # 응답 대기
        
        # 32바이트 데이터 읽기
        data = i2c.readfrom(PM2008M_ADDR, 32)
        
        if len(data) >= 32 and data[0] == 0x16 and data[1] == 0x11:
            # 체크섬 검증
            checksum = sum(data[0:30]) & 0xFF
            if checksum == data[30]:
                # PM 데이터 추출 (μg/m³)
                pm1_0 = (data[6] << 8) | data[7]
                pm2_5 = (data[8] << 8) | data[9]
                pm10 = (data[10] << 8) | data[11]
                
                # 입자 개수 (0.1L당)
                particles_0_3 = (data[12] << 8) | data[13]
                particles_2_5 = (data[16] << 8) | data[17]
                particles_10 = (data[20] << 8) | data[21]
                
                return {
                    "pm1_0": pm1_0,
                    "pm2_5": pm2_5,
                    "pm10": pm10,
                    "particles_0_3": particles_0_3,
                    "particles_2_5": particles_2_5,
                    "particles_10": particles_10,
                    "status": "ok"
                }
        
        return {"status": "error", "message": "Invalid data"}
        
    except Exception as e:
        print(f"❌ PM2008M 읽기 오류: {e}")
        return {"status": "error", "message": str(e)}

def read_dht22():
    """DHT22 온습도 센서 데이터 읽기"""
    if not DHT22_AVAILABLE:
        return None
    
    try:
        dht_sensor.measure()
        temperature = dht_sensor.temperature()
        humidity = dht_sensor.humidity()
        
        return {
            "temperature": round(temperature, 1),
            "humidity": round(humidity, 1),
            "status": "ok"
        }
        
    except Exception as e:
        print(f"❌ DHT22 읽기 오류: {e}")
        return {"status": "error", "message": str(e)}

def check_noise_threshold():
    """소음 임계값 체크 및 알림 전송"""
    global last_noise_alert
    
    noise_level = read_noise_sensor()
    current_time = time.time()
    
    if noise_level > NOISE_THRESHOLD:
        # 쿨다운 체크
        if current_time - last_noise_alert > ALERT_COOLDOWN:
            send_event("noise_alert", noise_level, {
                "threshold": NOISE_THRESHOLD,
                "exceeded_by": round(noise_level - NOISE_THRESHOLD, 2)
            })
            last_noise_alert = current_time
            return True
    return False

def check_motion_threshold():
    """움직임 감지 및 알림 전송"""
    global last_motion_alert
    
    motion_detected = read_motion_sensor()
    current_time = time.time()
    
    if motion_detected:
        # 쿨다운 체크
        if current_time - last_motion_alert > ALERT_COOLDOWN:
            send_event("motion_alert", True, {
                "detection_time": current_time
            })
            last_motion_alert = current_time
            return True
    return False

def send_sensor_data():
    """모든 센서 데이터 전송"""
    global last_sensor_data_send
    
    current_time = time.time()
    
    # 10초마다 센서 데이터 전송
    if current_time - last_sensor_data_send > SENSOR_DATA_INTERVAL:
        # 기본 센서 데이터
        noise_level = read_noise_sensor()
        motion_detected = read_motion_sensor()
        
        # PM2008M 데이터
        pm_data = read_pm2008m()
        
        # DHT22 데이터  
        dht_data = read_dht22()
        
        # 통합 센서 데이터 패키지
        sensor_payload = {
            "noise_level": noise_level,
            "motion_detected": motion_detected,
            "air_quality": pm_data,
            "climate": dht_data,
            "timestamp": current_time
        }
        
        send_event("sensor_data", sensor_payload)
        last_sensor_data_send = current_time
        
        # 데이터 출력
        print(f"📊 센서 데이터:")
        print(f"  🔊 소음: {noise_level}%")
        print(f"  🚶 움직임: {'감지' if motion_detected else '없음'}")
        
        if pm_data and pm_data.get("status") == "ok":
            print(f"  🌫️ 미세먼지 PM2.5: {pm_data['pm2_5']} μg/m³")
            print(f"  🌫️ 미세먼지 PM10: {pm_data['pm10']} μg/m³")
        else:
            print(f"  🌫️ 미세먼지: {'오류' if pm_data else '비활성화'}")
        
        if dht_data and dht_data.get("status") == "ok":
            print(f"  🌡️ 온도: {dht_data['temperature']}°C")
            print(f"  💧 습도: {dht_data['humidity']}%")
        else:
            print(f"  🌡️ 온습도: {'오류' if dht_data else '비활성화'}")
        
        return True
    
    return False

def main_loop():
    """메인 센서 모니터링 루프"""
    print("🚀 센서 임계값 모니터링 및 데이터 수집 시작")
    print(f"📊 소음 임계값: {NOISE_THRESHOLD}%")
    print(f"⏱️ 알림 쿨다운: {ALERT_COOLDOWN}초")
    print(f"📡 센서 데이터 전송 간격: {SENSOR_DATA_INTERVAL}초")
    print(f"🌫️ PM2008M: {'활성화' if PM2008M_AVAILABLE else '비활성화'}")
    print(f"🌡️ DHT22: {'활성화' if DHT22_AVAILABLE else '비활성화'}")
    
    while True:
        try:
            # 소음 센서 체크 (임계값 초과시 즉시 알림)
            noise_alert = check_noise_threshold()
            
            # 움직임 센서 체크 (감지시 즉시 알림)
            motion_alert = check_motion_threshold()
            
            # 정기적 센서 데이터 전송 (10초마다)
            sensor_data_sent = send_sensor_data()
            
            time.sleep(0.5)  # 0.5초마다 체크
            
        except KeyboardInterrupt:
            print("\n🛑 모니터링 중단됨")
            break
        except Exception as e:
            print(f"❌ 오류 발생: {e}")
            time.sleep(1)

if __name__ == "__main__":
    main_loop()
