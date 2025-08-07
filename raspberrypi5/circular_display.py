#!/usr/bin/env python3
"""
Wisecoco 2.1인치 원형 디스플레이 시스템
미세먼지, 온습도 센서 데이터를 Kafka에서 받아서 원형 UI로 표시
"""

import time
import json
import logging
import threading
from typing import Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime
import math

# GUI 라이브러리
try:
    import tkinter as tk
    from tkinter import ttk
    import tkinter.font as tkFont
    GUI_AVAILABLE = True
except ImportError:
    print("⚠️ tkinter GUI 라이브러리가 없습니다")
    GUI_AVAILABLE = False

# Kafka 라이브러리
try:
    from kafka import KafkaConsumer
    KAFKA_AVAILABLE = True
except ImportError:
    print("⚠️ Kafka 라이브러리 설치 필요: pip install kafka-python")
    KAFKA_AVAILABLE = False

# 원형 디스플레이 설정
DISPLAY_SIZE = 240  # 2.1인치 = 240x240 pixels
CENTER_X = DISPLAY_SIZE // 2
CENTER_Y = DISPLAY_SIZE // 2
OUTER_RADIUS = 115
INNER_RADIUS = 80

@dataclass
class SensorData:
    """센서 데이터 클래스"""
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    pm2_5: Optional[int] = None
    pm10: Optional[int] = None
    pm1_0: Optional[int] = None
    noise_level: Optional[float] = None
    motion_detected: bool = False
    aqi_level: Optional[str] = None
    aqi_color: Optional[str] = None
    comfort_level: Optional[str] = None
    timestamp: Optional[float] = None

class CircularDisplay:
    def __init__(self, kafka_topic="display-data"):
        """원형 디스플레이 초기화"""
        self.logger = logging.getLogger("CircularDisplay")
        
        # GUI 초기화
        if not GUI_AVAILABLE:
            raise Exception("GUI 라이브러리가 없습니다")
        
        self.root = tk.Tk()
        self.root.title("환경 센서 모니터")
        self.root.geometry(f"{DISPLAY_SIZE + 50}x{DISPLAY_SIZE + 100}")
        self.root.configure(bg='black')
        
        # 캔버스 생성 (원형 디스플레이)
        self.canvas = tk.Canvas(
            self.root,
            width=DISPLAY_SIZE,
            height=DISPLAY_SIZE,
            bg='black',
            highlightthickness=0
        )
        self.canvas.pack(pady=10)
        
        # 상태 표시 라벨
        self.status_label = tk.Label(
            self.root,
            text="센서 데이터 수신 대기 중...",
            fg='white',
            bg='black',
            font=('Arial', 10)
        )
        self.status_label.pack()
        
        # 센서 데이터
        self.sensor_data = SensorData()
        self.last_update = 0
        
        # Kafka 설정
        self.kafka_topic = kafka_topic
        self.kafka_consumer = None
        self.kafka_thread = None
        self.running = False
        
        # 색상 설정
        self.colors = {
            'good': '#00FF00',      # 좋음 - 초록
            'moderate': '#FFFF00',  # 보통 - 노랑
            'bad': '#FF8000',       # 나쁨 - 주황
            'very_bad': '#FF0000',  # 매우나쁨 - 빨강
            'text': '#FFFFFF',      # 텍스트 - 흰색
            'arc': '#333333',       # 배경 호 - 회색
            'border': '#666666'     # 테두리 - 회색
        }
        
        self.initialize_kafka()
        self.draw_base_layout()
    
    def initialize_kafka(self):
        """Kafka 컨슈머 초기화"""
        if not KAFKA_AVAILABLE:
            self.logger.error("Kafka 라이브러리가 없습니다")
            return False
        
        try:
            self.kafka_consumer = KafkaConsumer(
                self.kafka_topic,
                bootstrap_servers=['localhost:9092'],
                value_deserializer=lambda m: json.loads(m.decode('utf-8')),
                auto_offset_reset='latest',
                group_id='circular_display'
            )
            
            self.logger.info(f"✅ Kafka 컨슈머 초기화: {self.kafka_topic}")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ Kafka 초기화 실패: {e}")
            return False
    
    def draw_base_layout(self):
        """기본 원형 레이아웃 그리기"""
        self.canvas.delete("all")
        
        # 외곽 테두리 원
        self.canvas.create_oval(
            CENTER_X - OUTER_RADIUS, CENTER_Y - OUTER_RADIUS,
            CENTER_X + OUTER_RADIUS, CENTER_Y + OUTER_RADIUS,
            outline=self.colors['border'], width=2, fill='black'
        )
        
        # 내곽 원 (중앙 영역)
        self.canvas.create_oval(
            CENTER_X - INNER_RADIUS, CENTER_Y - INNER_RADIUS,
            CENTER_X + INNER_RADIUS, CENTER_Y + INNER_RADIUS,
            outline=self.colors['border'], width=1, fill='#111111'
        )
        
        # 섹션 구분선 그리기 (4분할)
        for angle in [0, 90, 180, 270]:
            rad = math.radians(angle)
            x1 = CENTER_X + INNER_RADIUS * math.cos(rad)
            y1 = CENTER_Y + INNER_RADIUS * math.sin(rad)
            x2 = CENTER_X + OUTER_RADIUS * math.cos(rad)
            y2 = CENTER_Y + OUTER_RADIUS * math.sin(rad)
            
            self.canvas.create_line(
                x1, y1, x2, y2,
                fill=self.colors['border'], width=1
            )
        
        # 기본 라벨들
        self.draw_section_labels()
        self.draw_center_info()
    
    def draw_section_labels(self):
        """섹션 라벨 그리기"""
        # 상단: 미세먼지
        self.canvas.create_text(
            CENTER_X, CENTER_Y - OUTER_RADIUS + 20,
            text="미세먼지", fill=self.colors['text'],
            font=('Arial', 10, 'bold')
        )
        
        # 우측: 온도
        self.canvas.create_text(
            CENTER_X + OUTER_RADIUS - 20, CENTER_Y,
            text="온도", fill=self.colors['text'],
            font=('Arial', 10, 'bold'), angle=270
        )
        
        # 하단: 습도
        self.canvas.create_text(
            CENTER_X, CENTER_Y + OUTER_RADIUS - 20,
            text="습도", fill=self.colors['text'],
            font=('Arial', 10, 'bold')
        )
        
        # 좌측: 소음
        self.canvas.create_text(
            CENTER_X - OUTER_RADIUS + 20, CENTER_Y,
            text="소음", fill=self.colors['text'],
            font=('Arial', 10, 'bold'), angle=90
        )
    
    def draw_center_info(self):
        """중앙 정보 표시"""
        if self.sensor_data.timestamp:
            # 시간 표시
            dt = datetime.fromtimestamp(self.sensor_data.timestamp)
            time_str = dt.strftime("%H:%M")
            
            self.canvas.create_text(
                CENTER_X, CENTER_Y - 20,
                text=time_str, fill=self.colors['text'],
                font=('Arial', 16, 'bold')
            )
            
            # 대기질 상태
            if self.sensor_data.aqi_level:
                color = self.get_aqi_color(self.sensor_data.aqi_level)
                self.canvas.create_text(
                    CENTER_X, CENTER_Y + 10,
                    text=self.sensor_data.aqi_level, fill=color,
                    font=('Arial', 12, 'bold')
                )
        else:
            self.canvas.create_text(
                CENTER_X, CENTER_Y,
                text="데이터\n수신 대기", fill=self.colors['text'],
                font=('Arial', 12)
            )
    
    def draw_arc_gauge(self, start_angle, extent, value, max_value, color, label):
        """호 게이지 그리기"""
        if value is None:
            # 데이터 없음
            self.canvas.create_arc(
                CENTER_X - OUTER_RADIUS + 10, CENTER_Y - OUTER_RADIUS + 10,
                CENTER_X + OUTER_RADIUS - 10, CENTER_Y + OUTER_RADIUS - 10,
                start=start_angle, extent=extent,
                outline=self.colors['arc'], width=6, style='arc'
            )
            return
        
        # 배경 호
        self.canvas.create_arc(
            CENTER_X - OUTER_RADIUS + 10, CENTER_Y - OUTER_RADIUS + 10,
            CENTER_X + OUTER_RADIUS - 10, CENTER_Y + OUTER_RADIUS - 10,
            start=start_angle, extent=extent,
            outline=self.colors['arc'], width=6, style='arc'
        )
        
        # 값 호 (진행률에 따라)
        progress = min(value / max_value, 1.0)
        value_extent = extent * progress
        
        self.canvas.create_arc(
            CENTER_X - OUTER_RADIUS + 10, CENTER_Y - OUTER_RADIUS + 10,
            CENTER_X + OUTER_RADIUS - 10, CENTER_Y + OUTER_RADIUS - 10,
            start=start_angle, extent=value_extent,
            outline=color, width=6, style='arc'
        )
        
        # 값 텍스트
        angle_rad = math.radians(start_angle + extent/2)
        text_radius = OUTER_RADIUS - 35
        text_x = CENTER_X + text_radius * math.cos(angle_rad)
        text_y = CENTER_Y + text_radius * math.sin(angle_rad)
        
        self.canvas.create_text(
            text_x, text_y,
            text=f"{int(value)}", fill=color,
            font=('Arial', 12, 'bold')
        )
    
    def get_aqi_color(self, aqi_level):
        """대기질 레벨에 따른 색상 반환"""
        color_map = {
            '좋음': self.colors['good'],
            '보통': self.colors['moderate'],
            '나쁨': self.colors['bad'],
            '매우 나쁨': self.colors['very_bad']
        }
        return color_map.get(aqi_level, self.colors['text'])
    
    def get_temp_color(self, temperature):
        """온도에 따른 색상 반환"""
        if temperature < 15:
            return '#0080FF'  # 파랑 (추움)
        elif temperature < 25:
            return '#00FF00'  # 초록 (적당)
        elif temperature < 30:
            return '#FFFF00'  # 노랑 (따뜻)
        else:
            return '#FF0000'  # 빨강 (더움)
    
    def update_display(self):
        """디스플레이 업데이트"""
        self.draw_base_layout()
        
        # 미세먼지 (상단, -90도부터 90도)
        if self.sensor_data.pm2_5 is not None:
            color = self.get_aqi_color(self.sensor_data.aqi_level or '보통')
            self.draw_arc_gauge(-135, 90, self.sensor_data.pm2_5, 100, color, "PM2.5")
            
            # PM2.5 수치 표시
            self.canvas.create_text(
                CENTER_X, CENTER_Y - OUTER_RADIUS + 40,
                text=f"PM2.5: {self.sensor_data.pm2_5}μg/m³",
                fill=color, font=('Arial', 8)
            )
        
        # 온도 (우측, -45도부터 90도)
        if self.sensor_data.temperature is not None:
            color = self.get_temp_color(self.sensor_data.temperature)
            self.draw_arc_gauge(-45, 90, self.sensor_data.temperature, 40, color, "온도")
            
            # 온도 수치 표시
            angle_rad = math.radians(0)  # 우측
            text_x = CENTER_X + (OUTER_RADIUS - 50)
            text_y = CENTER_Y
            self.canvas.create_text(
                text_x, text_y,
                text=f"{self.sensor_data.temperature}°C",
                fill=color, font=('Arial', 8)
            )
        
        # 습도 (하단, 45도부터 90도)
        if self.sensor_data.humidity is not None:
            if self.sensor_data.humidity < 30:
                color = '#FF8000'  # 건조 - 주황
            elif self.sensor_data.humidity > 70:
                color = '#0080FF'  # 습함 - 파랑
            else:
                color = '#00FF00'  # 적당 - 초록
            
            self.draw_arc_gauge(45, 90, self.sensor_data.humidity, 100, color, "습도")
            
            # 습도 수치 표시
            self.canvas.create_text(
                CENTER_X, CENTER_Y + OUTER_RADIUS - 40,
                text=f"{self.sensor_data.humidity}%",
                fill=color, font=('Arial', 8)
            )
        
        # 소음 (좌측, 135도부터 90도)
        if self.sensor_data.noise_level is not None:
            if self.sensor_data.noise_level < 30:
                color = '#00FF00'  # 조용 - 초록
            elif self.sensor_data.noise_level < 60:
                color = '#FFFF00'  # 보통 - 노랑
            else:
                color = '#FF0000'  # 시끄러움 - 빨강
            
            self.draw_arc_gauge(135, 90, self.sensor_data.noise_level, 100, color, "소음")
            
            # 소음 수치 표시
            angle_rad = math.radians(180)  # 좌측
            text_x = CENTER_X - (OUTER_RADIUS - 50)
            text_y = CENTER_Y
            self.canvas.create_text(
                text_x, text_y,
                text=f"{int(self.sensor_data.noise_level)}%",
                fill=color, font=('Arial', 8)
            )
        
        # 중앙 정보 다시 그리기
        self.draw_center_info()
        
        # 움직임 감지 표시
        if self.sensor_data.motion_detected:
            self.canvas.create_text(
                CENTER_X, CENTER_Y + 35,
                text="🚶 움직임 감지", fill='#FF00FF',
                font=('Arial', 8)
            )
    
    def process_kafka_message(self, data):
        """Kafka 메시지 처리"""
        try:
            # 센서 데이터 업데이트
            if data.get('air_quality'):
                air_data = data['air_quality']
                self.sensor_data.pm2_5 = air_data.get('pm2_5')
                self.sensor_data.pm10 = air_data.get('pm10')
                self.sensor_data.pm1_0 = air_data.get('pm1_0')
                self.sensor_data.aqi_level = air_data.get('aqi_level')
                self.sensor_data.aqi_color = air_data.get('aqi_color')
            
            if data.get('climate'):
                climate_data = data['climate']
                self.sensor_data.temperature = climate_data.get('temperature')
                self.sensor_data.humidity = climate_data.get('humidity')
                self.sensor_data.comfort_level = climate_data.get('comfort_level')
            
            self.sensor_data.noise_level = data.get('noise_level')
            self.sensor_data.motion_detected = data.get('motion_detected', False)
            self.sensor_data.timestamp = data.get('timestamp', time.time())
            
            # 상태 업데이트
            status_text = f"마지막 업데이트: {datetime.now().strftime('%H:%M:%S')}"
            if self.sensor_data.aqi_level:
                status_text += f" | 대기질: {self.sensor_data.aqi_level}"
            if self.sensor_data.comfort_level:
                status_text += f" | 쾌적도: {self.sensor_data.comfort_level}"
            
            self.status_label.config(text=status_text)
            
            # 디스플레이 업데이트 (메인 스레드에서)
            self.root.after(0, self.update_display)
            
            self.logger.info("📺 디스플레이 업데이트 완료")
            
        except Exception as e:
            self.logger.error(f"❌ 메시지 처리 오류: {e}")
    
    def kafka_consumer_loop(self):
        """Kafka 컨슈머 루프"""
        self.logger.info("📡 Kafka 메시지 수신 시작")
        
        try:
            for message in self.kafka_consumer:
                if not self.running:
                    break
                
                self.process_kafka_message(message.value)
                
        except Exception as e:
            self.logger.error(f"❌ Kafka 컨슈머 오류: {e}")
    
    def start(self):
        """디스플레이 시스템 시작"""
        if not KAFKA_AVAILABLE:
            self.logger.error("Kafka 없이 데모 모드로 실행")
            self.demo_mode()
        else:
            self.running = True
            self.kafka_thread = threading.Thread(target=self.kafka_consumer_loop)
            self.kafka_thread.daemon = True
            self.kafka_thread.start()
        
        # GUI 메인 루프
        self.logger.info("🖥️ 원형 디스플레이 시작")
        self.root.mainloop()
    
    def demo_mode(self):
        """데모 모드 (테스트용 가상 데이터)"""
        def update_demo_data():
            import random
            
            # 가상 센서 데이터
            self.sensor_data.temperature = round(random.uniform(18, 28), 1)
            self.sensor_data.humidity = round(random.uniform(40, 70), 1)
            self.sensor_data.pm2_5 = random.randint(5, 80)
            self.sensor_data.pm10 = random.randint(10, 100)
            self.sensor_data.noise_level = round(random.uniform(20, 80), 1)
            self.sensor_data.motion_detected = random.choice([True, False])
            self.sensor_data.timestamp = time.time()
            
            # 대기질 레벨 설정
            if self.sensor_data.pm2_5 <= 15:
                self.sensor_data.aqi_level = "좋음"
            elif self.sensor_data.pm2_5 <= 35:
                self.sensor_data.aqi_level = "보통"
            elif self.sensor_data.pm2_5 <= 75:
                self.sensor_data.aqi_level = "나쁨"
            else:
                self.sensor_data.aqi_level = "매우 나쁨"
            
            self.update_display()
            self.status_label.config(text=f"데모 모드 | {datetime.now().strftime('%H:%M:%S')}")
            
            # 5초마다 업데이트
            self.root.after(5000, update_demo_data)
        
        # 첫 업데이트
        update_demo_data()
    
    def stop(self):
        """시스템 중지"""
        self.running = False
        if self.kafka_consumer:
            self.kafka_consumer.close()
        self.root.quit()

def main():
    """메인 실행 함수"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    print("🖥️ Wisecoco 2.1인치 원형 디스플레이 시스템")
    print("=" * 50)
    
    try:
        display = CircularDisplay()
        display.start()
        
    except KeyboardInterrupt:
        print("\n사용자에 의해 중단됨")
    except Exception as e:
        print(f"❌ 오류 발생: {e}")

if __name__ == "__main__":
    main()