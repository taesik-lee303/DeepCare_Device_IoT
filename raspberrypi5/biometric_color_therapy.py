"""
Biometric-Based Color Therapy System
====================================

과학적 연구 기반으로 생체지표(심박수, HRV, 체온, 스트레스)에 따른 
최적 색채 치료 추천 시스템

References:
- PMC3863570: Colored Light Stimulation Effects on HRV and Well-Being
- PMC8430831: HRV Stress Response to Environmental Colors  
- ScienceDirect 2010: HRV Reactivity after Colored Light Exposure
- Acta Physiologica 2024: Color in Physiology

Author: Enhanced Thermal rPPG System
Date: January 2025
"""

import numpy as np
import colorsys
import time
from dataclasses import dataclass
from typing import Dict, List, Tuple, Optional
from enum import Enum
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class StressLevel(Enum):
    """스트레스 레벨 정의"""
    VERY_LOW = "very_low"      # 매우 낮음
    LOW = "low"                # 낮음  
    NORMAL = "normal"          # 정상
    MODERATE = "moderate"      # 보통
    HIGH = "high"              # 높음
    VERY_HIGH = "very_high"    # 매우 높음

class HealthStatus(Enum):
    """건강 상태 정의"""
    OPTIMAL = "optimal"        # 최적
    GOOD = "good"             # 양호
    FAIR = "fair"             # 보통
    POOR = "poor"             # 주의
    CRITICAL = "critical"     # 위험

class ColorTherapyMode(Enum):
    """색채 치료 모드"""
    RELAXATION = "relaxation"     # 이완
    ENERGIZING = "energizing"     # 활력
    HEALING = "healing"           # 치유
    BALANCING = "balancing"       # 균형
    ALERTNESS = "alertness"       # 각성

@dataclass
class BiometricData:
    """생체 지표 데이터 클래스"""
    heart_rate: float           # 심박수 (BPM)
    hrv_rmssd: float           # 심박변이도 RMSSD (ms)
    body_temperature: float     # 체온 (°C)
    signal_quality: float      # 신호 품질 (0-1)
    stress_score: float        # 스트레스 점수 (0-1)
    measurement_confidence: float  # 측정 신뢰도 (0-1)

@dataclass 
class ColorRecommendation:
    """색채 추천 결과 클래스"""
    primary_color: Tuple[int, int, int]    # RGB 주색상
    secondary_color: Tuple[int, int, int]  # RGB 보조색상
    intensity: float                       # 밝기 강도 (0-1)
    duration: int                         # 권장 노출 시간 (초)
    therapy_mode: ColorTherapyMode        # 치료 모드
    confidence: float                     # 추천 신뢰도 (0-1)
    reasoning: str                        # 추천 근거

class BiometricColorTherapySystem:
    """생체지표 기반 색채 치료 시스템"""
    
    def __init__(self):
        """색채 치료 시스템 초기화"""
        self.therapy_history = []
        self.calibration_data = {}
        
        # 과학적 연구 기반 색채-생리반응 매핑
        self._initialize_color_mappings()
        
        logger.info("Biometric Color Therapy System initialized")
    
    def _initialize_color_mappings(self):
        """과학적 연구 기반 색채 매핑 초기화"""
        
        # 1. 심박수 기반 색채 매핑 (연구: PMC3863570)
        self.heart_rate_colors = {
            # 낮은 심박수 (40-60 BPM) - 활력 증진 필요
            'low': {
                'colors': [(255, 100, 100), (255, 165, 0)],  # 따뜻한 빨강, 오렌지
                'mode': ColorTherapyMode.ENERGIZING,
                'intensity': 0.7,
                'duration': 300  # 5분
            },
            # 정상 심박수 (60-100 BPM) - 균형 유지
            'normal': {
                'colors': [(100, 255, 150), (135, 206, 235)],  # 연한 녹색, 하늘색
                'mode': ColorTherapyMode.BALANCING,
                'intensity': 0.5,
                'duration': 600  # 10분
            },
            # 높은 심박수 (100-140 BPM) - 진정 필요
            'high': {
                'colors': [(100, 149, 237), (147, 112, 219)],  # 파랑, 보라
                'mode': ColorTherapyMode.RELAXATION,
                'intensity': 0.4,
                'duration': 900  # 15분
            },
            # 매우 높은 심박수 (140+ BPM) - 응급 진정
            'very_high': {
                'colors': [(65, 105, 225), (72, 61, 139)],  # 진한 파랑, 남색
                'mode': ColorTherapyMode.RELAXATION,
                'intensity': 0.3,
                'duration': 1200  # 20분
            }
        }
        
        # 2. HRV 기반 색채 매핑 (연구: PMC8430831)
        self.hrv_colors = {
            # 낮은 HRV (< 20ms) - 스트레스 높음
            'low': {
                'colors': [(173, 216, 230), (240, 248, 255)],  # 연한 파랑, 앨리스 블루
                'mode': ColorTherapyMode.HEALING,
                'intensity': 0.6,
                'duration': 1800  # 30분
            },
            # 보통 HRV (20-50ms) - 균형
            'moderate': {
                'colors': [(152, 251, 152), (144, 238, 144)],  # 연한 녹색
                'mode': ColorTherapyMode.BALANCING,
                'intensity': 0.5,
                'duration': 600  # 10분
            },
            # 높은 HRV (> 50ms) - 건강함
            'high': {
                'colors': [(255, 218, 185), (255, 228, 196)],  # 따뜻한 베이지
                'mode': ColorTherapyMode.BALANCING,
                'intensity': 0.4,
                'duration': 300  # 5분
            }
        }
        
        # 3. 체온 기반 색채 매핑
        self.temperature_colors = {
            # 저체온 (< 36.0°C)
            'hypothermia': {
                'colors': [(255, 69, 0), (255, 140, 0)],  # 빨강-오렌지 (온감)
                'mode': ColorTherapyMode.ENERGIZING,
                'intensity': 0.8,
                'duration': 900  # 15분
            },
            # 정상 체온 (36.0-37.5°C)
            'normal': {
                'colors': [(255, 248, 220), (250, 240, 230)],  # 따뜻한 화이트
                'mode': ColorTherapyMode.BALANCING,
                'intensity': 0.5,
                'duration': 600  # 10분
            },
            # 미열 (37.5-38.5°C)
            'fever_mild': {
                'colors': [(176, 224, 230), (175, 238, 238)],  # 시원한 청록
                'mode': ColorTherapyMode.HEALING,
                'intensity': 0.6,
                'duration': 1200  # 20분
            },
            # 고열 (> 38.5°C)
            'fever_high': {
                'colors': [(70, 130, 180), (100, 149, 237)],  # 진한 파랑 (냉감)
                'mode': ColorTherapyMode.HEALING,
                'intensity': 0.4,
                'duration': 1800  # 30분
            }
        }
        
        # 4. 스트레스 레벨 기반 색채 매핑 (연구: ScienceDirect 2010)
        self.stress_colors = {
            StressLevel.VERY_LOW: {
                'colors': [(255, 215, 0), (255, 223, 0)],  # 골드 (활력)
                'mode': ColorTherapyMode.ENERGIZING,
                'intensity': 0.6,
                'duration': 300
            },
            StressLevel.LOW: {
                'colors': [(173, 255, 47), (154, 205, 50)],  # 연한 녹색 (균형)
                'mode': ColorTherapyMode.BALANCING,
                'intensity': 0.5,
                'duration': 600
            },
            StressLevel.NORMAL: {
                'colors': [(255, 248, 220), (250, 250, 210)],  # 자연색 (유지)
                'mode': ColorTherapyMode.BALANCING,
                'intensity': 0.5,
                'duration': 600
            },
            StressLevel.MODERATE: {
                'colors': [(176, 196, 222), (176, 224, 230)],  # 연한 파랑 (진정)
                'mode': ColorTherapyMode.RELAXATION,
                'intensity': 0.6,
                'duration': 900
            },
            StressLevel.HIGH: {
                'colors': [(106, 90, 205), (123, 104, 238)],  # 보라 (깊은 이완)
                'mode': ColorTherapyMode.RELAXATION,
                'intensity': 0.4,
                'duration': 1200
            },
            StressLevel.VERY_HIGH: {
                'colors': [(25, 25, 112), (0, 0, 139)],  # 진한 남색 (응급 진정)
                'mode': ColorTherapyMode.HEALING,
                'intensity': 0.3,
                'duration': 1800
            }
        }
    
    def analyze_biometric_data(self, data: BiometricData) -> Dict:
        """생체지표 데이터 종합 분석"""
        
        analysis = {
            'heart_rate_status': self._analyze_heart_rate(data.heart_rate),
            'hrv_status': self._analyze_hrv(data.hrv_rmssd),
            'temperature_status': self._analyze_temperature(data.body_temperature),
            'stress_level': self._calculate_stress_level(data),
            'health_status': self._assess_health_status(data),
            'priority_concerns': []
        }
        
        # 우선순위 건강 문제 식별
        if data.body_temperature > 38.5:
            analysis['priority_concerns'].append('high_fever')
        elif data.body_temperature < 36.0:
            analysis['priority_concerns'].append('hypothermia')
            
        if data.heart_rate > 140:
            analysis['priority_concerns'].append('tachycardia')
        elif data.heart_rate < 50:
            analysis['priority_concerns'].append('bradycardia')
            
        if data.stress_score > 0.8:
            analysis['priority_concerns'].append('severe_stress')
            
        return analysis
    
    def _analyze_heart_rate(self, hr: float) -> str:
        """심박수 분석"""
        if hr < 60:
            return 'low'
        elif hr <= 100:
            return 'normal'
        elif hr <= 140:
            return 'high'
        else:
            return 'very_high'
    
    def _analyze_hrv(self, hrv: float) -> str:
        """심박변이도 분석"""
        if hrv < 20:
            return 'low'
        elif hrv <= 50:
            return 'moderate'
        else:
            return 'high'
    
    def _analyze_temperature(self, temp: float) -> str:
        """체온 분석"""
        if temp < 36.0:
            return 'hypothermia'
        elif temp <= 37.5:
            return 'normal'
        elif temp <= 38.5:
            return 'fever_mild'
        else:
            return 'fever_high'
    
    def _calculate_stress_level(self, data: BiometricData) -> StressLevel:
        """종합 스트레스 레벨 계산"""
        
        # 다중 지표 기반 스트레스 점수 계산
        stress_factors = []
        
        # 1. 직접 스트레스 점수
        stress_factors.append(data.stress_score * 0.4)
        
        # 2. HRV 기반 스트레스 (낮을수록 스트레스 높음)
        hrv_stress = max(0, (50 - data.hrv_rmssd) / 50) * 0.3
        stress_factors.append(hrv_stress)
        
        # 3. 심박수 기반 스트레스
        if data.heart_rate > 100:
            hr_stress = min(1.0, (data.heart_rate - 100) / 40) * 0.2
        else:
            hr_stress = 0
        stress_factors.append(hr_stress)
        
        # 4. 신호 품질 기반 (품질 낮으면 스트레스 높을 가능성)
        quality_stress = (1 - data.signal_quality) * 0.1
        stress_factors.append(quality_stress)
        
        combined_stress = sum(stress_factors)
        
        # 스트레스 레벨 분류
        if combined_stress < 0.15:
            return StressLevel.VERY_LOW
        elif combined_stress < 0.3:
            return StressLevel.LOW
        elif combined_stress < 0.5:
            return StressLevel.NORMAL
        elif combined_stress < 0.7:
            return StressLevel.MODERATE
        elif combined_stress < 0.85:
            return StressLevel.HIGH
        else:
            return StressLevel.VERY_HIGH
    
    def _assess_health_status(self, data: BiometricData) -> HealthStatus:
        """종합 건강 상태 평가"""
        
        # 건강 점수 계산 (0-1, 높을수록 건강)
        health_score = 0
        
        # 심박수 점수 (60-80이 최적)
        if 60 <= data.heart_rate <= 80:
            health_score += 0.3
        elif 50 <= data.heart_rate <= 100:
            health_score += 0.2
        elif 40 <= data.heart_rate <= 120:
            health_score += 0.1
        
        # HRV 점수 (높을수록 좋음)
        hrv_score = min(1.0, data.hrv_rmssd / 50) * 0.25
        health_score += hrv_score
        
        # 체온 점수 (36.5-37.0이 최적)
        if 36.5 <= data.body_temperature <= 37.0:
            health_score += 0.2
        elif 36.0 <= data.body_temperature <= 37.5:
            health_score += 0.15
        elif 35.5 <= data.body_temperature <= 38.0:
            health_score += 0.1
        
        # 신호 품질 점수
        health_score += data.signal_quality * 0.15
        
        # 스트레스 점수 (낮을수록 좋음)
        health_score += (1 - data.stress_score) * 0.1
        
        # 건강 상태 분류
        if health_score >= 0.8:
            return HealthStatus.OPTIMAL
        elif health_score >= 0.6:
            return HealthStatus.GOOD
        elif health_score >= 0.4:
            return HealthStatus.FAIR
        elif health_score >= 0.2:
            return HealthStatus.POOR
        else:
            return HealthStatus.CRITICAL
    
    def recommend_color_therapy(self, data: BiometricData) -> ColorRecommendation:
        """생체지표 기반 색채 치료 추천"""
        
        # 생체지표 분석
        analysis = self.analyze_biometric_data(data)
        
        # 우선순위 기반 색채 선택
        if analysis['priority_concerns']:
            return self._handle_priority_concerns(data, analysis)
        else:
            return self._recommend_general_therapy(data, analysis)
    
    def _handle_priority_concerns(self, data: BiometricData, analysis: Dict) -> ColorRecommendation:
        """우선순위 건강 문제 대응 색채 치료"""
        
        concerns = analysis['priority_concerns']
        
        # 응급 상황 처리
        if 'high_fever' in concerns:
            therapy = self.temperature_colors['fever_high']
            return ColorRecommendation(
                primary_color=therapy['colors'][0],
                secondary_color=therapy['colors'][1],
                intensity=therapy['intensity'],
                duration=therapy['duration'],
                therapy_mode=therapy['mode'],
                confidence=0.9,
                reasoning=f"고열 감지 ({data.body_temperature:.1f}°C) - 냉감 색채로 체온 조절 지원"
            )
        
        elif 'hypothermia' in concerns:
            therapy = self.temperature_colors['hypothermia']
            return ColorRecommendation(
                primary_color=therapy['colors'][0],
                secondary_color=therapy['colors'][1],
                intensity=therapy['intensity'],
                duration=therapy['duration'],
                therapy_mode=therapy['mode'],
                confidence=0.9,
                reasoning=f"저체온 감지 ({data.body_temperature:.1f}°C) - 온감 색채로 체온 상승 지원"
            )
        
        elif 'severe_stress' in concerns:
            therapy = self.stress_colors[StressLevel.VERY_HIGH]
            return ColorRecommendation(
                primary_color=therapy['colors'][0],
                secondary_color=therapy['colors'][1],
                intensity=therapy['intensity'],
                duration=therapy['duration'],
                therapy_mode=therapy['mode'],
                confidence=0.85,
                reasoning=f"심각한 스트레스 감지 (점수: {data.stress_score:.2f}) - 깊은 이완 색채 적용"
            )
        
        elif 'tachycardia' in concerns:
            therapy = self.heart_rate_colors['very_high']
            return ColorRecommendation(
                primary_color=therapy['colors'][0],
                secondary_color=therapy['colors'][1],
                intensity=therapy['intensity'],
                duration=therapy['duration'],
                therapy_mode=therapy['mode'],
                confidence=0.8,
                reasoning=f"빈맥 감지 ({data.heart_rate:.0f} BPM) - 진정 색채로 심박수 안정화"
            )
        
        else:  # bradycardia
            therapy = self.heart_rate_colors['low']
            return ColorRecommendation(
                primary_color=therapy['colors'][0],
                secondary_color=therapy['colors'][1],
                intensity=therapy['intensity'],
                duration=therapy['duration'],
                therapy_mode=therapy['mode'],
                confidence=0.8,
                reasoning=f"서맥 감지 ({data.heart_rate:.0f} BPM) - 활력 색채로 심박수 촉진"
            )
    
    def _recommend_general_therapy(self, data: BiometricData, analysis: Dict) -> ColorRecommendation:
        """일반적인 건강 상태 기반 색채 치료 추천"""
        
        # 스트레스 레벨이 가장 중요한 요소
        stress_level = analysis['stress_level']
        therapy = self.stress_colors[stress_level]
        
        # 다른 지표들로 미세 조정
        adjusted_therapy = self._adjust_therapy_parameters(therapy, data, analysis)
        
        # 추천 근거 생성
        reasoning = self._generate_reasoning(data, analysis, stress_level)
        
        return ColorRecommendation(
            primary_color=adjusted_therapy['colors'][0],
            secondary_color=adjusted_therapy['colors'][1],
            intensity=adjusted_therapy['intensity'],
            duration=adjusted_therapy['duration'],
            therapy_mode=adjusted_therapy['mode'],
            confidence=self._calculate_confidence(data),
            reasoning=reasoning
        )
    
    def _adjust_therapy_parameters(self, base_therapy: Dict, data: BiometricData, analysis: Dict) -> Dict:
        """다른 생체지표를 고려한 치료 매개변수 미세 조정"""
        
        adjusted = base_therapy.copy()
        
        # HRV가 매우 낮으면 강도 증가
        if data.hrv_rmssd < 15:
            adjusted['intensity'] = min(1.0, adjusted['intensity'] * 1.2)
            adjusted['duration'] = int(adjusted['duration'] * 1.5)
        
        # 신호 품질이 낮으면 강도 감소 (측정 불확실성 고려)
        if data.signal_quality < 0.7:
            adjusted['intensity'] *= 0.8
            adjusted['confidence'] = 0.6
        
        # 체온 이상이 있으면 색온도 조정
        temp_status = analysis['temperature_status']
        if temp_status == 'fever_mild':
            # 시원한 톤으로 조정
            adjusted['colors'] = self._shift_to_cool_tone(adjusted['colors'])
        elif temp_status == 'hypothermia':
            # 따뜻한 톤으로 조정
            adjusted['colors'] = self._shift_to_warm_tone(adjusted['colors'])
        
        return adjusted
    
    def _shift_to_cool_tone(self, colors: List[Tuple[int, int, int]]) -> List[Tuple[int, int, int]]:
        """색상을 시원한 톤으로 이동"""
        cool_colors = []
        for r, g, b in colors:
            # HSV로 변환 후 색조를 파랑 쪽으로 이동
            h, s, v = colorsys.rgb_to_hsv(r/255.0, g/255.0, b/255.0)
            h = (h + 0.5) % 1.0  # 색조를 180도 이동 (파랑 쪽)
            r, g, b = colorsys.hsv_to_rgb(h, s, v)
            cool_colors.append((int(r*255), int(g*255), int(b*255)))
        return cool_colors
    
    def _shift_to_warm_tone(self, colors: List[Tuple[int, int, int]]) -> List[Tuple[int, int, int]]:
        """색상을 따뜻한 톤으로 이동"""
        warm_colors = []
        for r, g, b in colors:
            # 빨강/노랑 쪽으로 색조 이동
            h, s, v = colorsys.rgb_to_hsv(r/255.0, g/255.0, b/255.0)
            h = (h + 0.1) % 1.0  # 따뜻한 쪽으로 약간 이동
            r, g, b = colorsys.hsv_to_rgb(h, s, v)
            warm_colors.append((int(r*255), int(g*255), int(b*255)))
        return warm_colors
    
    def _generate_reasoning(self, data: BiometricData, analysis: Dict, stress_level: StressLevel) -> str:
        """색채 치료 추천 근거 생성"""
        
        reasons = []
        
        # 스트레스 레벨
        stress_descriptions = {
            StressLevel.VERY_LOW: "매우 낮은 스트레스 - 활력 증진 필요",
            StressLevel.LOW: "낮은 스트레스 - 균형 유지",
            StressLevel.NORMAL: "정상 스트레스 - 현재 상태 유지",
            StressLevel.MODERATE: "보통 스트레스 - 이완 필요",
            StressLevel.HIGH: "높은 스트레스 - 적극적 이완 필요",
            StressLevel.VERY_HIGH: "매우 높은 스트레스 - 집중적 치료 필요"
        }
        reasons.append(stress_descriptions[stress_level])
        
        # 심박수
        hr_status = analysis['heart_rate_status']
        if hr_status == 'high':
            reasons.append(f"높은 심박수 ({data.heart_rate:.0f} BPM) - 진정 효과 필요")
        elif hr_status == 'low':
            reasons.append(f"낮은 심박수 ({data.heart_rate:.0f} BPM) - 활력 증진 필요")
        
        # HRV
        if data.hrv_rmssd < 20:
            reasons.append(f"낮은 HRV ({data.hrv_rmssd:.1f}ms) - 자율신경계 불균형")
        
        # 체온
        temp_status = analysis['temperature_status']
        if temp_status != 'normal':
            temp_descriptions = {
                'fever_mild': f"미열 ({data.body_temperature:.1f}°C) - 해열 지원",
                'fever_high': f"고열 ({data.body_temperature:.1f}°C) - 응급 냉각",
                'hypothermia': f"저체온 ({data.body_temperature:.1f}°C) - 온감 자극"
            }
            reasons.append(temp_descriptions[temp_status])
        
        return " | ".join(reasons)
    
    def _calculate_confidence(self, data: BiometricData) -> float:
        """추천 신뢰도 계산"""
        confidence = 0.5  # 기본 신뢰도
        
        # 신호 품질 반영
        confidence += data.signal_quality * 0.3
        
        # 측정 신뢰도 반영
        confidence += data.measurement_confidence * 0.2
        
        # 극단적 값일수록 신뢰도 높음 (명확한 상태)
        if data.stress_score > 0.8 or data.stress_score < 0.2:
            confidence += 0.1
        
        if data.heart_rate > 120 or data.heart_rate < 60:
            confidence += 0.1
        
        return min(1.0, confidence)
    
    def generate_led_control_sequence(self, recommendation: ColorRecommendation) -> List[Dict]:
        """LED 제어 시퀀스 생성"""
        
        sequence = []
        total_duration = recommendation.duration
        
        # 치료 모드에 따른 시퀀스 패턴
        if recommendation.therapy_mode == ColorTherapyMode.RELAXATION:
            # 점진적 밝기 감소 패턴
            steps = 10
            for i in range(steps):
                intensity = recommendation.intensity * (1 - i * 0.1)
                sequence.append({
                    'color': recommendation.primary_color,
                    'intensity': max(0.1, intensity),
                    'duration': total_duration // steps,
                    'transition': 'fade'
                })
        
        elif recommendation.therapy_mode == ColorTherapyMode.ENERGIZING:
            # 맥동 패턴
            pulse_cycle = 30  # 30초 주기
            cycles = total_duration // pulse_cycle
            
            for cycle in range(cycles):
                # 밝아지기
                sequence.append({
                    'color': recommendation.primary_color,
                    'intensity': recommendation.intensity,
                    'duration': pulse_cycle // 2,
                    'transition': 'smooth'
                })
                # 어두워지기
                sequence.append({
                    'color': recommendation.secondary_color,
                    'intensity': recommendation.intensity * 0.5,
                    'duration': pulse_cycle // 2,
                    'transition': 'smooth'
                })
        
        elif recommendation.therapy_mode == ColorTherapyMode.HEALING:
            # 색상 순환 패턴
            color_cycle = 60  # 1분 주기
            cycles = total_duration // color_cycle
            
            for cycle in range(cycles):
                sequence.append({
                    'color': recommendation.primary_color,
                    'intensity': recommendation.intensity,
                    'duration': color_cycle // 2,
                    'transition': 'fade'
                })
                sequence.append({
                    'color': recommendation.secondary_color,
                    'intensity': recommendation.intensity,
                    'duration': color_cycle // 2,
                    'transition': 'fade'
                })
        
        else:  # BALANCING, ALERTNESS
            # 일정한 색상 유지
            sequence.append({
                'color': recommendation.primary_color,
                'intensity': recommendation.intensity,
                'duration': total_duration,
                'transition': 'none'
            })
        
        return sequence
    
    def log_therapy_session(self, data: BiometricData, recommendation: ColorRecommendation):
        """치료 세션 로그 기록"""
        
        session_log = {
            'timestamp': time.time(),
            'biometric_data': {
                'heart_rate': data.heart_rate,
                'hrv_rmssd': data.hrv_rmssd,
                'body_temperature': data.body_temperature,
                'stress_score': data.stress_score,
                'signal_quality': data.signal_quality
            },
            'recommendation': {
                'primary_color': recommendation.primary_color,
                'therapy_mode': recommendation.therapy_mode.value,
                'intensity': recommendation.intensity,
                'duration': recommendation.duration,
                'confidence': recommendation.confidence,
                'reasoning': recommendation.reasoning
            }
        }
        
        self.therapy_history.append(session_log)
        logger.info(f"Therapy session logged: {recommendation.therapy_mode.value}")
    
    def get_therapy_statistics(self) -> Dict:
        """치료 통계 조회"""
        
        if not self.therapy_history:
            return {'message': 'No therapy sessions recorded'}
        
        # 최근 24시간 세션들
        current_time = time.time()
        recent_sessions = [
            s for s in self.therapy_history 
            if current_time - s['timestamp'] < 86400  # 24시간
        ]
        
        if not recent_sessions:
            return {'message': 'No recent therapy sessions'}
        
        # 통계 계산
        therapy_modes = [s['recommendation']['therapy_mode'] for s in recent_sessions]
        avg_confidence = np.mean([s['recommendation']['confidence'] for s in recent_sessions])
        avg_heart_rate = np.mean([s['biometric_data']['heart_rate'] for s in recent_sessions])
        avg_stress = np.mean([s['biometric_data']['stress_score'] for s in recent_sessions])
        
        return {
            'total_sessions': len(recent_sessions),
            'most_common_therapy': max(set(therapy_modes), key=therapy_modes.count),
            'average_confidence': avg_confidence,
            'average_heart_rate': avg_heart_rate,
            'average_stress_score': avg_stress,
            'therapy_mode_distribution': {
                mode: therapy_modes.count(mode) for mode in set(therapy_modes)
            }
        }

# 사용 예제
def demo_color_therapy_system():
    """색채 치료 시스템 데모"""
    
    # 시스템 초기화
    therapy_system = BiometricColorTherapySystem()
    
    # 예제 생체 데이터
    test_scenarios = [
        # 1. 정상 상태
        BiometricData(
            heart_rate=72.0,
            hrv_rmssd=45.0,
            body_temperature=36.8,
            signal_quality=0.9,
            stress_score=0.3,
            measurement_confidence=0.85
        ),
        
        # 2. 고스트레스 상태
        BiometricData(
            heart_rate=105.0,
            hrv_rmssd=18.0,
            body_temperature=37.2,
            signal_quality=0.8,
            stress_score=0.85,
            measurement_confidence=0.9
        ),
        
        # 3. 발열 상태
        BiometricData(
            heart_rate=88.0,
            hrv_rmssd=32.0,
            body_temperature=38.8,
            signal_quality=0.7,
            stress_score=0.6,
            measurement_confidence=0.8
        ),
        
        # 4. 저활력 상태
        BiometricData(
            heart_rate=52.0,
            hrv_rmssd=55.0,
            body_temperature=36.2,
            signal_quality=0.9,
            stress_score=0.15,
            measurement_confidence=0.9
        )
    ]
    
    scenario_names = ["정상", "고스트레스", "발열", "저활력"]
    
    print("=== 생체지표 기반 색채 치료 시스템 데모 ===\n")
    
    for i, (data, name) in enumerate(zip(test_scenarios, scenario_names)):
        print(f"[Test {i+1}] {name} 상태")
        print(f"   심박수: {data.heart_rate:.0f} BPM")
        print(f"   HRV: {data.hrv_rmssd:.1f} ms")
        print(f"   체온: {data.body_temperature:.1f}C")
        print(f"   스트레스: {data.stress_score:.2f}")
        
        # 색채 치료 추천
        recommendation = therapy_system.recommend_color_therapy(data)
        
        print(f"\n[Recommendation] 추천 색채 치료:")
        print(f"   주색상: RGB{recommendation.primary_color}")
        print(f"   보조색상: RGB{recommendation.secondary_color}")
        print(f"   치료 모드: {recommendation.therapy_mode.value}")
        print(f"   강도: {recommendation.intensity:.1f}")
        print(f"   지속시간: {recommendation.duration//60}분 {recommendation.duration%60}초")
        print(f"   신뢰도: {recommendation.confidence:.2f}")
        print(f"   근거: {recommendation.reasoning}")
        
        # LED 제어 시퀀스 생성
        led_sequence = therapy_system.generate_led_control_sequence(recommendation)
        print(f"   LED 제어 단계: {len(led_sequence)}개")
        
        # 세션 로그
        therapy_system.log_therapy_session(data, recommendation)
        
        print("-" * 80)
    
    # 통계 조회
    stats = therapy_system.get_therapy_statistics()
    print("\n[Statistics] 치료 세션 통계:")
    for key, value in stats.items():
        print(f"   {key}: {value}")

if __name__ == "__main__":
    demo_color_therapy_system()