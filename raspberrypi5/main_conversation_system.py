#!/usr/bin/env python3
"""
통합 대화 시스템
pico_uart 트리거 또는 수동 트리거로 STT -> 서버 -> TTS 대화 시스템 실행
"""

import time
import logging
import json
import threading
import signal
import sys
from pathlib import Path
from typing import Dict, Any, Optional
from logging.handlers import RotatingFileHandler

from conversation_manager import ConversationManager, ConversationConfig
from stt_voice_recorder import STTConfig
from ai_server_client import ServerConfig
from tts_response_player import TTSConfig

class MainConversationSystem:
    def __init__(self, config_file: str = "config.json"):
        """메인 대화 시스템 초기화"""
        # 설정 로드
        self.config = self._load_config(config_file)
        
        # 로깅 설정
        self._setup_logging()
        self.logger = logging.getLogger("MainSystem")
        
        # 대화 매니저
        self.conversation_manager = None
        
        # 실행 상태
        self.is_running = False
        self.trigger_thread = None
        
        # 통계
        self.system_stats = {
            "start_time": None,
            "total_sessions": 0,
            "manual_triggers": 0,
            "pico_triggers": 0,
            "errors": 0
        }
        
        # 신호 핸들러 설정
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        self.logger.info("🚀 메인 대화 시스템 초기화 완료")
    
    def _load_config(self, config_file: str) -> Dict[str, Any]:
        """설정 파일 로드"""
        try:
            config_path = Path(config_file)
            if not config_path.exists():
                # 기본 설정 생성
                default_config = {
                    "conversation": {
                        "stt_timeout": 10,
                        "stt_language": "ko-KR",
                        "server_url": "http://localhost:8000/api",
                        "server_timeout": 30,
                        "api_key": None,
                        "tts_rate": 150,
                        "tts_volume": 0.8,
                        "auto_continue": True,
                        "max_conversation_turns": 10,
                        "conversation_timeout": 300
                    },
                    "audio": {
                        "input_device_index": None,
                        "output_device_index": None,
                        "sample_rate": 16000,
                        "channels": 1,
                        "chunk_size": 1024
                    },
                    "logging": {
                        "level": "INFO",
                        "file": "conversation.log",
                        "max_size_mb": 10,
                        "backup_count": 5
                    },
                    "triggers": {
                        "pico_uart_enabled": True,
                        "manual_trigger_enabled": True,
                        "keyword_trigger_enabled": False,
                        "keywords": ["헬로", "안녕"]
                    }
                }
                
                with open(config_file, 'w', encoding='utf-8') as f:
                    json.dump(default_config, f, indent=2, ensure_ascii=False)
                
                print(f"✅ 기본 설정 파일 생성: {config_file}")
                return default_config
            
            with open(config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
            
            print(f"✅ 설정 파일 로드: {config_file}")
            return config
            
        except Exception as e:
            print(f"❌ 설정 파일 로드 실패: {e}")
            raise
    
    def _setup_logging(self):
        """로깅 설정"""
        try:
            log_config = self.config.get("logging", {})
            log_level = getattr(logging, log_config.get("level", "INFO"))
            log_file = log_config.get("file", "conversation.log")
            max_size = log_config.get("max_size_mb", 10) * 1024 * 1024
            backup_count = log_config.get("backup_count", 5)
            
            # 루트 로거 설정
            logger = logging.getLogger()
            logger.setLevel(log_level)
            
            # 기존 핸들러 제거
            for handler in logger.handlers[:]:
                logger.removeHandler(handler)
            
            # 파일 핸들러 (로테이션)
            file_handler = RotatingFileHandler(
                log_file, 
                maxBytes=max_size,
                backupCount=backup_count,
                encoding='utf-8'
            )
            file_formatter = logging.Formatter(
                '%(asctime)s [%(levelname)8s] %(name)s: %(message)s'
            )
            file_handler.setFormatter(file_formatter)
            logger.addHandler(file_handler)
            
            # 콘솔 핸들러
            console_handler = logging.StreamHandler(sys.stdout)
            console_formatter = logging.Formatter(
                '%(asctime)s [%(levelname)s] %(name)s: %(message)s'
            )
            console_handler.setFormatter(console_formatter)
            logger.addHandler(console_handler)
            
            print(f"✅ 로깅 설정 완료: {log_file} ({log_level})")
            
        except Exception as e:
            print(f"❌ 로깅 설정 실패: {e}")
            raise
    
    def initialize_conversation_manager(self) -> bool:
        """대화 매니저 초기화"""
        try:
            conv_config = self.config.get("conversation", {})
            
            # 대화 설정 생성
            conversation_config = ConversationConfig(
                stt_timeout=conv_config.get("stt_timeout", 10),
                stt_language=conv_config.get("stt_language", "ko-KR"),
                server_url=conv_config.get("server_url", "http://localhost:8000/api"),
                server_timeout=conv_config.get("server_timeout", 30),
                api_key=conv_config.get("api_key"),
                tts_rate=conv_config.get("tts_rate", 150),
                tts_volume=conv_config.get("tts_volume", 0.8),
                auto_continue=conv_config.get("auto_continue", True),
                max_conversation_turns=conv_config.get("max_conversation_turns", 10),
                conversation_timeout=conv_config.get("conversation_timeout", 300)
            )
            
            # 대화 매니저 생성
            self.conversation_manager = ConversationManager(conversation_config)
            
            # 콜백 설정
            self.conversation_manager.on_conversation_start = self._on_conversation_start
            self.conversation_manager.on_conversation_end = self._on_conversation_end
            self.conversation_manager.on_user_speech = self._on_user_speech
            self.conversation_manager.on_ai_response = self._on_ai_response
            self.conversation_manager.on_error = self._on_conversation_error
            
            self.logger.info("✅ 대화 매니저 초기화 완료")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 대화 매니저 초기화 실패: {e}")
            return False
    
    def start_system(self) -> bool:
        """시스템 시작"""
        try:
            self.logger.info("🚀 메인 대화 시스템 시작")
            
            # 대화 매니저 초기화
            if not self.initialize_conversation_manager():
                return False
            
            self.is_running = True
            self.system_stats["start_time"] = time.time()
            
            # 트리거 모니터링 시작
            self._start_trigger_monitoring()
            
            self.logger.info("✅ 시스템 시작 완료")
            self.logger.info("📋 사용 가능한 명령:")
            self.logger.info("  - 's' 또는 'start': 수동으로 대화 시작")
            self.logger.info("  - 'q' 또는 'quit': 시스템 종료")
            self.logger.info("  - 'stats': 통계 정보 출력")
            
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 시스템 시작 실패: {e}")
            return False
    
    def stop_system(self):
        """시스템 중지"""
        self.logger.info("🛑 메인 대화 시스템 중지 중...")
        
        self.is_running = False
        
        # 현재 대화 중지
        if self.conversation_manager and self.conversation_manager.conversation_active:
            self.conversation_manager.stop_conversation()
        
        # 트리거 모니터링 중지
        if self.trigger_thread:
            self.trigger_thread.join(timeout=5)
        
        # 대화 매니저 정리
        if self.conversation_manager:
            self.conversation_manager.cleanup()
        
        self._print_final_stats()
        self.logger.info("✅ 시스템 중지 완료")
    
    def _start_trigger_monitoring(self):
        """트리거 모니터링 시작"""
        self.trigger_thread = threading.Thread(target=self._trigger_monitor_loop)
        self.trigger_thread.daemon = True
        self.trigger_thread.start()
    
    def _trigger_monitor_loop(self):
        """트리거 모니터링 루프"""
        self.logger.info("🔍 트리거 모니터링 시작")
        
        while self.is_running:
            try:
                # 수동 트리거 체크 (콘솔 입력)
                if self.config.get("triggers", {}).get("manual_trigger_enabled", True):
                    # 비블로킹 입력 처리는 여기서는 생략
                    # 실제로는 별도 스레드에서 input()을 처리하거나 
                    # 키보드 이벤트를 모니터링해야 함
                    pass
                
                # pico_uart 트리거 체크
                if self.config.get("triggers", {}).get("pico_uart_enabled", True):
                    # 실제로는 카프카나 UART에서 신호를 받아야 함
                    # 여기서는 시뮬레이션
                    pass
                
                time.sleep(0.1)  # CPU 사용량 조절
                
            except Exception as e:
                self.logger.error(f"❌ 트리거 모니터링 오류: {e}")
                self.system_stats["errors"] += 1
                time.sleep(1)
    
    def trigger_conversation_manual(self, greeting: str = None) -> bool:
        """수동으로 대화 트리거"""
        try:
            if not self.conversation_manager:
                self.logger.error("대화 매니저가 초기화되지 않음")
                return False
            
            if self.conversation_manager.conversation_active:
                self.logger.warning("⚠️ 대화가 이미 진행 중입니다")
                return False
            
            self.logger.info("🎯 수동 대화 트리거")
            self.system_stats["manual_triggers"] += 1
            
            greeting = greeting or "안녕하세요! 무엇을 도와드릴까요?"
            return self.conversation_manager.start_conversation(greeting)
            
        except Exception as e:
            self.logger.error(f"❌ 수동 트리거 실패: {e}")
            self.system_stats["errors"] += 1
            return False
    
    def trigger_conversation_pico(self) -> bool:
        """pico_uart 신호로 대화 트리거"""
        try:
            self.logger.info("📡 pico_uart 대화 트리거")
            self.system_stats["pico_triggers"] += 1
            
            greeting = "센서가 활성화되었습니다. 무엇을 도와드릴까요?"
            return self.conversation_manager.start_conversation(greeting)
            
        except Exception as e:
            self.logger.error(f"❌ pico 트리거 실패: {e}")
            self.system_stats["errors"] += 1
            return False
    
    def _on_conversation_start(self):
        """대화 시작 콜백"""
        self.logger.info("🚀 대화 세션 시작됨")
        self.system_stats["total_sessions"] += 1
    
    def _on_conversation_end(self, session_info: Dict[str, Any]):
        """대화 종료 콜백"""
        self.logger.info(f"🏁 대화 세션 종료: {session_info}")
    
    def _on_user_speech(self, text: str):
        """사용자 음성 콜백"""
        self.logger.info(f"👤 사용자: {text}")
    
    def _on_ai_response(self, text: str):
        """AI 응답 콜백"""
        self.logger.info(f"🤖 AI: {text}")
    
    def _on_conversation_error(self, error: str):
        """대화 오류 콜백"""
        self.logger.error(f"❌ 대화 오류: {error}")
        self.system_stats["errors"] += 1
    
    def _signal_handler(self, signum, frame):
        """시그널 핸들러"""
        self.logger.info(f"신호 {signum} 수신 - 시스템 종료 중...")
        self.stop_system()
        sys.exit(0)
    
    def get_system_stats(self) -> Dict[str, Any]:
        """시스템 통계 반환"""
        runtime = time.time() - self.system_stats["start_time"] if self.system_stats["start_time"] else 0
        
        stats = {
            **self.system_stats,
            "runtime_seconds": runtime,
            "is_running": self.is_running
        }
        
        if self.conversation_manager:
            stats["conversation_stats"] = self.conversation_manager.get_stats()
        
        return stats
    
    def _print_final_stats(self):
        """최종 통계 출력"""
        stats = self.get_system_stats()
        
        self.logger.info("📊 최종 시스템 통계:")
        self.logger.info(f"  실행 시간: {stats['runtime_seconds']:.1f}초")
        self.logger.info(f"  총 대화 세션: {stats['total_sessions']}")
        self.logger.info(f"  수동 트리거: {stats['manual_triggers']}")
        self.logger.info(f"  pico 트리거: {stats['pico_triggers']}")
        self.logger.info(f"  오류 발생: {stats['errors']}")

def main():
    """메인 실행 함수"""
    print("🎤 라즈베리파이5 AI 대화 시스템")
    print("=" * 50)
    
    # 시스템 생성
    system = MainConversationSystem()
    
    try:
        # 시스템 시작
        if not system.start_system():
            print("❌ 시스템 시작 실패")
            return
        
        print("✅ 시스템 시작 완료!")
        print("\n명령어:")
        print("  's' 또는 'start' - 대화 시작")
        print("  'q' 또는 'quit' - 프로그램 종료")  
        print("  'stats' - 통계 정보")
        print()
        
        # 메인 루프
        while system.is_running:
            try:
                user_input = input("명령 입력> ").strip().lower()
                
                if user_input in ['q', 'quit', 'exit']:
                    break
                elif user_input in ['s', 'start']:
                    system.trigger_conversation_manual()
                elif user_input == 'stats':
                    stats = system.get_system_stats()
                    print(f"📊 통계: {json.dumps(stats, indent=2, ensure_ascii=False)}")
                elif user_input:
                    print("❓ 알 수 없는 명령입니다")
                    
            except EOFError:
                break
            except KeyboardInterrupt:
                break
    
    except Exception as e:
        print(f"❌ 시스템 오류: {e}")
    
    finally:
        system.stop_system()

if __name__ == "__main__":
    main()