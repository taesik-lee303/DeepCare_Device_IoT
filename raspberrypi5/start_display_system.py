#!/usr/bin/env python3
"""
환경 센서 디스플레이 시스템 통합 실행 스크립트
PM2008M(미세먼지) + DHT22(온습도) 데이터를 원형 디스플레이에 표시
"""

import subprocess
import time
import signal
import sys
import os
from pathlib import Path

# 실행할 컴포넌트들
COMPONENTS = {
    "kafka": {
        "name": "Kafka 브로커",
        "command": ["sudo", "systemctl", "start", "kafka"],
        "check": ["sudo", "systemctl", "is-active", "kafka"],
        "required": True
    },
    "rasp_uart": {
        "name": "라즈베리파이 UART 수신기",
        "command": ["python3", "raspberrypi5/rasp_uart.py"],
        "required": True,
        "delay": 2
    },
    "circular_display": {
        "name": "원형 디스플레이",
        "command": ["python3", "raspberrypi5/circular_display.py"],
        "required": False,
        "delay": 3
    }
}

class DisplaySystemManager:
    def __init__(self):
        self.processes = {}
        self.running = True
        
        # 신호 핸들러 등록
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)
    
    def signal_handler(self, signum, frame):
        """시그널 핸들러 (Ctrl+C 등)"""
        print(f"\n🛑 시그널 {signum} 수신 - 시스템 종료 중...")
        self.shutdown()
        sys.exit(0)
    
    def check_service(self, component_name, component_info):
        """서비스 상태 확인"""
        if "check" not in component_info:
            return True
        
        try:
            result = subprocess.run(
                component_info["check"],
                capture_output=True,
                text=True,
                timeout=5
            )
            return result.returncode == 0
        except:
            return False
    
    def start_component(self, component_name, component_info):
        """컴포넌트 시작"""
        print(f"🚀 {component_info['name']} 시작 중...")
        
        try:
            # 이미 실행 중인지 확인
            if self.check_service(component_name, component_info):
                print(f"✅ {component_info['name']}이 이미 실행 중")
                return True
            
            # 시스템 서비스인 경우
            if component_name == "kafka":
                subprocess.run(component_info["command"], check=True, timeout=30)
                time.sleep(5)  # 서비스 시작 대기
                
                if self.check_service(component_name, component_info):
                    print(f"✅ {component_info['name']} 시작 완료")
                    return True
                else:
                    print(f"❌ {component_info['name']} 시작 실패")
                    return False
            
            # Python 스크립트인 경우
            else:
                process = subprocess.Popen(
                    component_info["command"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True
                )
                
                self.processes[component_name] = process
                print(f"✅ {component_info['name']} 시작 완료 (PID: {process.pid})")
                
                # 딜레이
                if "delay" in component_info:
                    time.sleep(component_info["delay"])
                
                return True
                
        except subprocess.TimeoutExpired:
            print(f"⏰ {component_info['name']} 시작 타임아웃")
            return False
        except subprocess.CalledProcessError as e:
            print(f"❌ {component_info['name']} 시작 실패: {e}")
            return False
        except Exception as e:
            print(f"❌ {component_info['name']} 오류: {e}")
            return False
    
    def check_prerequisites(self):
        """사전 요구사항 확인"""
        print("🔍 사전 요구사항 확인 중...")
        
        # Python 스크립트 존재 확인
        scripts = [
            "raspberrypi5/rasp_uart.py",
            "raspberrypi5/circular_display.py"
        ]
        
        for script in scripts:
            if not Path(script).exists():
                print(f"❌ 필수 스크립트 없음: {script}")
                return False
        
        # Python 패키지 확인
        required_packages = ["kafka-python", "tkinter"]
        missing_packages = []
        
        for package in required_packages:
            try:
                if package == "tkinter":
                    import tkinter
                else:
                    __import__(package.replace("-", "_"))
            except ImportError:
                missing_packages.append(package)
        
        if missing_packages:
            print(f"❌ 필요한 패키지 설치: pip install {' '.join(missing_packages)}")
            return False
        
        print("✅ 사전 요구사항 확인 완료")
        return True
    
    def start_system(self):
        """전체 시스템 시작"""
        print("=" * 60)
        print("🌡️ 환경 센서 디스플레이 시스템 시작")
        print("=" * 60)
        print("📋 구성요소:")
        print("  - PM2008M 미세먼지 센서 (Pico)")
        print("  - DHT22 온습도 센서 (Pico)")
        print("  - Kafka 메시지 브로커")
        print("  - 원형 디스플레이 (2.1인치)")
        print()
        
        # 사전 요구사항 확인
        if not self.check_prerequisites():
            print("❌ 사전 요구사항 확인 실패")
            return False
        
        # 컴포넌트들을 순서대로 시작
        success_count = 0
        for component_name, component_info in COMPONENTS.items():
            success = self.start_component(component_name, component_info)
            
            if success:
                success_count += 1
            elif component_info.get("required", False):
                print(f"❌ 필수 컴포넌트 {component_info['name']} 실패")
                return False
        
        print(f"\n✅ {success_count}/{len(COMPONENTS)} 컴포넌트 시작 완료")
        print("\n📋 사용 방법:")
        print("1. Pico에서 pico_uart.py 실행 (센서 데이터 전송)")
        print("2. 원형 디스플레이에서 실시간 데이터 확인")
        print("3. Ctrl+C로 전체 시스템 종료")
        print("\n시스템이 실행 중입니다... 종료하려면 Ctrl+C를 누르세요.")
        
        return True
    
    def monitor_processes(self):
        """프로세스 모니터링"""
        while self.running:
            try:
                time.sleep(5)
                
                # 프로세스 상태 확인
                for name, process in list(self.processes.items()):
                    if process.poll() is not None:
                        print(f"⚠️ {name} 프로세스 종료됨 (코드: {process.returncode})")
                        del self.processes[name]
                
            except KeyboardInterrupt:
                break
            except Exception as e:
                print(f"❌ 모니터링 오류: {e}")
                time.sleep(1)
    
    def shutdown(self):
        """시스템 종료"""
        print("\n🛑 시스템 종료 중...")
        self.running = False
        
        # Python 프로세스들 종료
        for name, process in self.processes.items():
            try:
                print(f"🔄 {name} 종료 중...")
                process.terminate()
                process.wait(timeout=5)
                print(f"✅ {name} 종료 완료")
            except subprocess.TimeoutExpired:
                print(f"⚠️ {name} 강제 종료")
                process.kill()
            except Exception as e:
                print(f"❌ {name} 종료 오류: {e}")
        
        print("✅ 시스템 종료 완료")
    
    def run(self):
        """메인 실행"""
        if self.start_system():
            try:
                self.monitor_processes()
            except KeyboardInterrupt:
                pass
        
        self.shutdown()

def main():
    """메인 함수"""
    # 작업 디렉토리 확인
    if not Path("raspberrypi5").exists():
        print("❌ raspberrypi5 폴더를 찾을 수 없습니다")
        print("이 스크립트를 deepcarecode 폴더에서 실행하세요")
        sys.exit(1)
    
    # 시스템 매니저 실행
    manager = DisplaySystemManager()
    manager.run()

if __name__ == "__main__":
    main()